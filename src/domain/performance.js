// How well a build suits a kind of work, and what its performance costs. The server supplies frame rates.
import { finiteNumber } from "./numbers.js";
import { WORK_PROFILES } from "./options.js";

// The strongest parts of the catalog score 100 percent.
const MAX_GPU_PERF = 3000;
const MAX_CPU_PERF = 1720;
const MAX_RAM_PERF = 680;
const PERCENTAGE_LIMIT = 120;

const percentOf = (value, most) => Math.min(100, (value / most) * 100);
const sizeIn = (name, unit) =>
  Number(String(name || "").match(unit)?.[1]) || null;

export function ramGbValue(ram) {
  return finiteNumber(ram?.gb) ?? sizeIn(ram?.name, /(\d+)\s*GB/i) ?? 16;
}

function storageTbValue(storage) {
  const capacity = finiteNumber(storage?.capacity);
  if (capacity > 0) return capacity / 1000;
  const gigabytes = sizeIn(storage?.name, /(\d+)\s*GB/i);
  return (
    sizeIn(storage?.name, /(\d+(?:\.\d+)?)\s*TB/i) ??
    (gigabytes ? gigabytes / 1000 : 1)
  );
}

// The catalog of the browser holds raw scores, that of the server percentages.
function gpuPerf(gpu) {
  const own = finiteNumber(gpu?.perf);
  if (own > PERCENTAGE_LIMIT) return own;
  const percentage =
    [finiteNumber(gpu?.perf_1440), own].find((value) => value > 0) || 0;
  return (percentage / 100) * MAX_GPU_PERF;
}

function cpuPerf(cpu) {
  const perf = finiteNumber(cpu?.perf, 0);
  return perf <= PERCENTAGE_LIMIT ? (perf / 100) * MAX_CPU_PERF : perf;
}

function ramPerf(ram) {
  const perf = finiteNumber(ram?.perf);
  if (perf > 0) return perf;
  const type = String(ram?.type || ram?.name || "").toUpperCase();
  const speed = finiteNumber(ram?.speed, 0);
  let score = Math.min(MAX_RAM_PERF, (ramGbValue(ram) / 64) * MAX_RAM_PERF);
  if (type.includes("DDR5")) score *= speed >= 5600 ? 1.08 : 1.04;
  else if (speed >= 3200) score *= 1.02;
  return Math.min(MAX_RAM_PERF, score);
}

/** Rate a build for a kind of work from 0 to 100, with deductions where it misses the requirements. */
export function workScore(gpu, cpu, ram, storage, work) {
  const { w: weights, req: needed } =
    WORK_PROFILES[work] || WORK_PROFILES.video_4k;
  const graphics = percentOf(gpuPerf(gpu), MAX_GPU_PERF);
  const processor = percentOf(cpuPerf(cpu), MAX_CPU_PERF);
  const memoryGb = ramGbValue(ram);
  const storageTb = storageTbValue(storage);
  let score =
    weights.gpu * graphics +
    weights.cpu * processor +
    weights.ram * percentOf(ramPerf(ram), MAX_RAM_PERF) +
    weights.storage * percentOf(storageTb, 2);
  if (graphics < needed.gpu)
    score -= Math.min(22, (needed.gpu - graphics) * 0.36);
  if (processor < needed.cpu)
    score -= Math.min(18, (needed.cpu - processor) * 0.3);
  if (memoryGb < needed.ramGb) score -= memoryGb >= needed.ramGb * 0.5 ? 8 : 16;
  if (storageTb < needed.storageTb) score -= 4;
  return Math.max(0, Math.min(100, Math.round(score)));
}

export function suitabilityFromScore(score) {
  const value = Number(score) || 0;
  if (value >= 85) return { label: "매우 적합", level: "excellent" };
  if (value >= 70) return { label: "적합", level: "good" };
  if (value >= 50) return { label: "보통", level: "normal" };
  if (value >= 35) return { label: "부적합", level: "poor" };
  return { label: "매우 부적합", level: "bad" };
}

export function workFillClass(score) {
  if (score >= 75) return "work-great";
  if (score >= 55) return "work-good";
  return score >= 35 ? "work-ok" : "work-poor";
}

/** Say how much work performance every 10,000 won buys. */
export function workValueText(score, price) {
  const value = score / Math.max(1, price / 10000);
  const grade = value >= 3.5 ? "좋음" : value >= 2 ? "보통" : "낮음";
  return `작업 성능 1만원당 ${value.toFixed(2)} 지수 · ${grade}`;
}

export function pricePerFrame(price, fps) {
  const [won, frames] = [price, fps].map(Number);
  return won > 0 && frames > 0 && Number.isFinite(won / frames)
    ? won / frames
    : null;
}
