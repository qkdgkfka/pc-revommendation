// The few specifications that tell similar products apart, as short labels.
import { capacityText } from "./numbers.js";
import { builderSpecs } from "./specs.js";

const MAX_LABELS = 6;
const COLORS = { White: "화이트", Black: "블랙", Silver: "실버", Red: "레드" };
const LIGHTING = { yes: "LED 포함", no: "LED 없음" };
const CABLES = { Full: "풀모듈러", Semi: "세미모듈러", Fixed: "고정 케이블" };

const KEYS = {
  cpu: ["socket", "cpu_family", "memory_type"],
  mb: ["chipset", "socket", "memory_type", "form_factor"],
  ram: ["memory_type", "kit", "capacity_gb", "speed", "cl"],
  gpu: ["chipset", "vram_gb"],
  storage: ["form_factor", "interface", "capacity_gb", "nand"],
  psu: ["watt", "rating", "modular", "atx_version"],
  hdd: ["usage", "capacity_gb", "rpm"],
};
const FORMATS = {
  capacity_gb: capacityText,
  vram_gb: capacityText,
  speed: (value) => `${value}MT/s`,
  cl: (value) => `CL${value}`,
  watt: (value) => `${value}W`,
  rpm: (value) => `${value} RPM`,
};

const known = (value) => (value && value !== "unknown" ? value : "");
const speedText = (label, speed) =>
  speed ? `${label} ${speed.toLocaleString("ko-KR")} MB/s` : `${label} 미확인`;

/** The labels of products whose specifications are read from their descriptions. */
const BADGES = {
  cpu: (part, specs) => [known(specs.socket), ...specs.memoryTypes],
  ram: (part, specs) => [
    ...specs.memoryTypes,
    part.gb && `${part.gb}GB`,
    part.speed && `${part.speed}MT/s`,
    COLORS[specs.color],
    LIGHTING[specs.led],
  ],
  mb: (part) => [part.socket, part.ram_type, part.brand],
  storage: (part, specs) => [
    part.capacity && capacityText(part.capacity),
    known(specs.formFactor),
    known(specs.interface),
    known(specs.pcie) && `PCIe ${specs.pcie}.0`,
    speedText("읽기", specs.readSpeed),
    speedText("쓰기", specs.writeSpeed),
  ],
  hdd: (part) => [
    part.capacity ? `${part.capacity / 1000}TB` : "추가 안 함",
    part.rpm && `${part.rpm}RPM`,
    part.brand,
  ],
  psu: (part, specs) => [
    specs.watt && `${specs.watt}W`,
    known(specs.rating) ? `80 PLUS ${specs.rating}` : "인증 미확인",
    CABLES[specs.modular],
    known(specs.atx) && `ATX ${specs.atx}`,
  ],
  case: (part) => [part.form_factor, part.color, part.brand],
  software: (part) => [
    part.license === "none" ? "추가 안 함" : part.license,
    part.brand,
  ],
};

export const productBadges = (part, type) =>
  (BADGES[type]?.(part, builderSpecs(part, type)) || []).filter(Boolean);

export function productSpecs(part, type) {
  if (!part.specs) return productBadges(part, type);
  return (KEYS[type] || [])
    .flatMap((key) => {
      const value = part.specs[key];
      if (!value || Array.isArray(value)) return value || [];
      return FORMATS[key] ? FORMATS[key](value) : value;
    })
    .slice(0, MAX_LABELS);
}
