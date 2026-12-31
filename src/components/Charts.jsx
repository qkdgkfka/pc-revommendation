import React, { lazy, Suspense, useId, useState } from "react";
import { nonNegativeNumber } from "../domain/numbers.js";
import { GRAPHICS_OPTIONS } from "../domain/options.js";
import {
  suitabilityFromScore,
  workFillClass,
  workScore,
} from "../domain/performance.js";
import LowOneMetric from "./LowOneMetric.jsx";
import "./charts.css";

const GraphicsDetails = lazy(() => import("./GraphicsDetails.jsx"));

/** The full width of the bars, unless a frame rate is higher. */
const LEAST_SCALE = 60;

function GraphicsToggle({ fps }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const technology =
    fps.graphics_modes?.find((mode) => mode.technology)?.technology ||
    "업스케일링";
  return (
    <div className="graphics-details">
      <button
        type="button"
        className="graphics-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        {technology} · 프레임 생성 {open ? "접기 −" : "보기 +"}
      </button>
      {open ? (
        <Suspense
          fallback={
            <p role="status" className="chart-note">
              그래픽 옵션을 불러오는 중…
            </p>
          }
        >
          <GraphicsDetails fps={fps} id={id} />
        </Suspense>
      ) : null}
    </div>
  );
}

function FpsBar({ label, value, max, compact }) {
  return (
    <div className={compact ? "fb-row" : "chart-row"}>
      <span className={compact ? "fb-lbl" : "chart-lbl"}>{label}</span>
      {value === null ? (
        <span className="chart-note">측정 정보 없음</span>
      ) : (
        <>
          <div className={compact ? "fb-bg" : "chart-bg"}>
            <div
              className={compact ? "fb-fill" : "chart-fill"}
              style={{ width: `${Math.min(100, (value / max) * 100)}%` }}
            />
          </div>
          <span className={compact ? "fb-val" : "chart-val"}>
            {value}
            {compact ? "fps" : " fps"}
          </span>
        </>
      )}
    </div>
  );
}

/** The frame rate of a build with each graphics option; `compact` fits the cards of recommendations. */
export function FpsChart({ fps, game, resolution, compact = false }) {
  const values = fps?.fps_by_option;
  if (!values)
    return (
      <p className="chart-note">해당 구성의 FPS 자료를 확인하지 못했습니다.</p>
    );
  const max = Math.max(
    LEAST_SCALE,
    ...Object.values(values).map(nonNegativeNumber),
  );
  return (
    <>
      <div className={compact ? "fps-section" : "chart-wrap"}>
        {compact ? (
          <div className="fps-hdr">
            <span className="fps-title">예상 FPS · {resolution}p</span>
            <span className="fps-tag">{game}</span>
          </div>
        ) : (
          <div className="chart-context">
            {game} · {resolution}p
          </div>
        )}
        {GRAPHICS_OPTIONS.map(({ key, label }) => (
          <FpsBar
            key={key}
            label={label}
            value={nonNegativeNumber(values[key])}
            max={max}
            compact={compact}
          />
        ))}
        {fps.frame_cap ? (
          <div className="chart-note">
            게임 기본 {fps.frame_cap}fps 제한 반영
          </div>
        ) : null}
        {fps.fps_source_label ? (
          <p className="chart-note">{fps.fps_source_label}</p>
        ) : null}
        {fps.preset_comparison_note ? (
          <p className="chart-note">{fps.preset_comparison_note}</p>
        ) : null}
        <LowOneMetric fps={fps} />
      </div>
      <GraphicsToggle key={`${fps.game}-${resolution}`} fps={fps} />
    </>
  );
}

/** Read the server's rating of a build for a kind of work, or rate it here if there is none. */
function workRating(entry, parts, work) {
  const { gpu, cpu, ram, storage } = parts;
  const score =
    entry == null
      ? workScore(gpu, cpu, ram, storage, work)
      : Number(entry.score ?? entry) || 0;
  const { label, level } = suitabilityFromScore(score);
  return {
    score,
    label: entry?.label || label,
    level: (entry?.label && entry.level) || level,
  };
}

export function WorkChart({
  profiles,
  selected,
  parts,
  scores,
  compact = false,
}) {
  return (
    <div className={compact ? "work-section" : "chart-wrap"}>
      {compact ? (
        <div className="work-hdr">
          작업 적합도 · {profiles[selected]?.name || "선택 작업"}
        </div>
      ) : null}
      {Object.entries(profiles).map(([key, { name }]) => {
        const { score, label, level } = workRating(scores?.[key], parts, key);
        return (
          <div
            className={`work-chart-row ${compact ? "wb-row" : "chart-row"}${key === selected ? " is-selected" : ""}`}
            key={key}
          >
            <span className={compact ? "wb-lbl" : "chart-lbl"}>{name}</span>
            <div className={compact ? "wb-bg" : "chart-bg"}>
              <div
                className={`${compact ? "wb-fill" : "chart-fill"} ${workFillClass(score)}`}
                style={{ width: `${score}%` }}
              />
            </div>
            <span className={`${compact ? "wb-val" : "chart-val"} ${level}`}>
              {label}
            </span>
          </div>
        );
      })}
      <div className="chart-note">
        * 내부 점수를 5단계 적합도로 변환한 추정치입니다
      </div>
    </div>
  );
}
