// The kinds of parts that a PC is built from.
import { gpuBrand } from "./gpuModels.js";
import { builderSpecs } from "./specs.js";

/** In the order of the screens; `short` is the label where space is scarce. */
export const BUILDER_PARTS = [
  { key: "cpu", label: "CPU", short: "CPU" },
  { key: "mb", label: "메인보드", short: "MB" },
  { key: "gpu", label: "GPU", short: "GPU" },
  { key: "ram", label: "RAM", short: "RAM" },
  { key: "storage", label: "SSD", short: "SSD" },
  { key: "hdd", label: "HDD", short: "HDD" },
  { key: "psu", label: "파워", short: "PSU" },
  { key: "case", label: "케이스", short: "CASE" },
  { key: "software", label: "소프트웨어", short: "SW" },
];
export const BUILDER_META = Object.fromEntries(
  BUILDER_PARTS.map((item) => [item.key, item]),
);

/** State the kind of the given products, and what their specifications say about fitting together. */
export function withPartType(items, type) {
  return (items || []).map((item) => {
    const { socket, memoryTypes, watt } = builderSpecs(item, type);
    const fitted = {
      ...item,
      type: type === "ram" ? memoryTypes[0] || "" : type,
      part_type: type,
      component_type: type,
      brand: type === "gpu" ? gpuBrand(item) : item.brand,
    };
    if (type === "psu" && watt) fitted.watt = watt;
    if (["cpu", "mb"].includes(type) && socket !== "unknown")
      fitted.socket = socket;
    if (type === "mb" && memoryTypes.length === 1)
      fitted.ram_type = memoryTypes[0];
    return fitted;
  });
}

/** The products with an id, each id once. */
export function uniqueProducts(items) {
  const byId = new Map();
  for (const item of items || []) {
    const id = String(item?.id || "");
    if (id && !byId.has(id)) byId.set(id, item);
  }
  return [...byId.values()];
}
