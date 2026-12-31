// What products and their makers are called.
import { gpuModelIn } from "./gpuModels.js";

const CHIP_MAKERS = ["nvidia", "amd"];
const MAKERS = [
  ["GIGABYTE", /gigabyte|기가바이트/i],
  ["ASUS", /asus|아수스|에이수스/i],
  ["MSI", /\bmsi\b/i],
  ["ZOTAC", /zotac|조텍/i],
  ["GALAX", /galax|갤럭시/i],
  ["이엠텍", /emtek|이엠텍/i],
  ["PALIT", /palit|팰릿/i],
  ["COLORFUL", /colorful|컬러풀/i],
  ["SAPPHIRE", /sapphire|사파이어/i],
  ["PowerColor", /powercolor|파워컬러/i],
  ["XFX", /\bxfx\b/i],
  ["삼성", /samsung|삼성/i],
  ["SK하이닉스", /sk\s*hynix|하이닉스/i],
  ["마이크론", /micron|crucial|마이크론/i],
  ["WD", /western digital|\bwd\b|웨스턴디지털/i],
  ["Seagate", /seagate|씨게이트/i],
  ["G.SKILL", /g\.?skill|지스킬/i],
  ["CORSAIR", /corsair|커세어/i],
  ["TeamGroup", /teamgroup|팀그룹/i],
  ["ESSENCORE KLEVV", /(?:essencore\s+)?klevv|essencore|에센코어|클레브/i],
  ["Kingston", /kingston|킹스톤/i],
  ["Lexar", /lexar|렉사/i],
  ["ADATA", /adata|에이데이타/i],
  ["KIOXIA", /kioxia|키오시아/i],
  ["PATRIOT", /patriot|패트리어트/i],
  ["Toshiba", /toshiba|도시바/i],
  ["GeIL", /geil|게일/i],
  ["OLOy", /oloy|올로와이/i],
  ["마이크로닉스", /micronics|마이크로닉스/i],
  ["FSP", /\bfsp\b/i],
  ["Seasonic", /seasonic|시소닉/i],
  ["SuperFlower", /superflower|슈퍼플라워/i],
  ["ASRock", /asrock|애즈락/i],
  ["Intel", /intel|인텔/i],
  ["AMD", /\bamd\b|라이젠|ryzen/i],
];
const INTEL = /intel|인텔|core\s*i[3579]/i;
const INTEL_CORE =
  /(?:i[3579]\s*[- ]?\s*|코어\s*i[3579]\s*)?(\d{4,5}(?:KF|KS|K|F|T|HX|H|U)?)\b/i;
const CORE_ULTRA = /(?:ultra|울트라)\s*([3579])?\s*[- ]?\s*(\d{3}[A-Z]*)/i;
const RYZEN =
  /(?:ryzen|라이젠)[^\d]*(?:[3579]\s+)?(\d{4}(?:X3D|XT|X|G|F|GE)?)/i;
const MEMORY_TYPE = /^DDR[345]$/i;
const NOTES = /\([^)]*\)|\[[^\]]*\]/g;
const SHOP_WORDS = /벌크|정품|병행수입|해외구매|공식인증|당일발송|무료배송/g;
const MAX_LENGTH = 46;
// For the narrow list of the build.
const CPU_MODEL =
  /i[3579][- ]?\d{4,5}[a-z]*|\b\d{4}(?:X3D2?|XT|X|G|F)\b|\b\d{3}[KFT]+(?:\s+Plus)?/i;
const SELLER_WORDS =
  /대원씨티에스|인텍앤컴퍼니|제이씨현|피씨디렉트|코잇|에즈윈|디앤디컴|STCOM|대양케이스|서린|정품|멀티팩|벌크|병행수입|병행|해외구매|트라이프로져\d*|듀러블에디션/gi;
const GRAPHICS_WORDS = /지포스|GeForce|라데온|Radeon|\bD[567]X?\b/gi;

/** The name of the product, with its brand in front when the name lacks it. */
export function fullProductName(item) {
  const name = String(item?.product_name || item?.name || "-");
  const brand = String(item?.brand || "").trim();
  if (!brand || CHIP_MAKERS.includes(brand.toLowerCase())) return name;
  return name.toLowerCase().includes(brand.toLowerCase())
    ? name
    : `${brand} ${name}`;
}

/** The maker of a product and, if it is a known one, the pattern that finds it in names. */
export function productManufacturer(item) {
  const text = [
    item.manufacturer,
    item.maker,
    fullProductName(item),
    item.brand,
  ]
    .filter(Boolean)
    .join(" ");
  const known = MAKERS.find(([, pattern]) => pattern.test(text));
  if (known) return { label: known[0], pattern: known[1] };
  const stated = String(item.manufacturer || item.maker || item.brand || "");
  return { label: CHIP_MAKERS.includes(stated.toLowerCase()) ? "" : stated };
}

function graphicsCardName(item, name, maker) {
  const model = gpuModelIn(name);
  if (!model) return "";
  // These models were sold with two amounts of memory.
  const memory = /[45]060 Ti/.test(model) && item.vram ? ` ${item.vram}GB` : "";
  return `${maker || (model.startsWith("RX") ? "AMD" : "NVIDIA")} - ${model}${memory}`;
}

function processorName(name) {
  const core = INTEL.test(name) && name.match(INTEL_CORE);
  if (core) return `Intel - ${core[1].toUpperCase()}`;
  const ultra = name.match(CORE_ULTRA);
  if (ultra)
    return `Intel - Ultra ${ultra[1] ? `${ultra[1]} ` : ""}${ultra[2].toUpperCase()}`;
  const ryzen = name.match(RYZEN);
  return ryzen ? `AMD - Ryzen ${ryzen[1].toUpperCase()}` : "";
}

function memoryName(item, name) {
  const kind = item.part_type || item.component_type || item.type || "";
  if (!item.gb || !(kind === "ram" || MEMORY_TYPE.test(kind))) return "";
  const type =
    item.ram_type ||
    (MEMORY_TYPE.test(item.type) ? item.type : name.match(/DDR[345]/i)?.[0]);
  return [type, `${item.gb}GB`, item.speed].filter(Boolean).join(" ");
}

function shortName(name, { label, pattern }) {
  let short = name
    .replace(NOTES, "")
    .replace(SHOP_WORDS, "")
    .replace(/\s+/g, " ")
    .trim();
  if (pattern) short = short.replace(pattern, "").trim();
  return label && short.toLowerCase().startsWith(label.toLowerCase())
    ? short.slice(label.length).trim()
    : short;
}

/** A short name for lists: the maker, then the model or what remains of the full name. */
export function displayName(item) {
  const name = fullProductName(item);
  if (!item || /추가 안 함|직접 선택/.test(name)) return name;
  const maker = productManufacturer(item);
  const chip = graphicsCardName(item, name, maker.label) || processorName(name);
  if (chip) return chip;
  const withMaker = (text) => (maker.label ? `${maker.label} - ${text}` : text);
  const memory = memoryName(item, name);
  if (memory) return withMaker(memory);
  const label = withMaker(shortName(name, maker));
  return label.length > MAX_LENGTH
    ? `${label.slice(0, MAX_LENGTH - 3).trim()}…`
    : label;
}

function processorLabel(name, statedFamily) {
  const model = name.match(CPU_MODEL)?.[0];
  if (!model) return "";
  const family = /라이젠|Ryzen/i.test(name)
    ? "Ryzen"
    : /울트라|Ultra/i.test(name)
      ? "Core Ultra"
      : "Intel Core";
  // "Core i5 i5-14600K" names the line twice.
  return `${statedFamily || family} ${model}`.replace(
    /(Core i[3579]) i[3579][- ]/i,
    "$1-",
  );
}

/** The name without its notes, sellers and trademarks, for the narrow list of the build. */
export function cartName(part, type) {
  const name = fullProductName(part);
  const processor =
    type === "cpu" && processorLabel(name, part.specs?.cpu_family);
  if (processor) return processor;
  const short = name
    .replace(/^\[([^\]]+)\]\s*/, "$1 ")
    .replace(NOTES, "")
    .replace(SELLER_WORDS, "")
    .replace(GRAPHICS_WORDS, "")
    .replace(/\s+/g, " ")
    .trim();
  return short || name;
}
