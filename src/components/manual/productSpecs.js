import { productBadges } from "../../domain/products.js";

/** The few specifications that tell similar products apart. */
export function productSpecs(part, type) {
  if (!part.specs) return productBadges(part, type);
  const s = part.specs;
  const keys =
    {
      cpu: ["socket", "cpu_family", "memory_type"],
      mb: ["chipset", "socket", "memory_type", "form_factor"],
      ram: ["memory_type", "kit", "capacity_gb", "speed", "cl"],
      gpu: ["chipset", "vram_gb"],
      storage: ["form_factor", "interface", "capacity_gb", "nand"],
      psu: ["watt", "rating", "modular", "atx_version"],
      hdd: ["usage", "capacity_gb", "rpm"],
    }[type] || [];
  return keys
    .flatMap((key) => {
      const value = s[key];
      if (!value) return [];
      if (Array.isArray(value)) return value;
      return [
        key === "capacity_gb" || key === "vram_gb"
          ? Number(value) >= 1000
            ? `${Number(value) / 1000}TB`
            : `${value}GB`
          : key === "speed"
            ? `${value}MT/s`
            : key === "cl"
              ? `CL${value}`
              : key === "watt"
                ? `${value}W`
                : key === "rpm"
                  ? `${value} RPM`
                  : value,
      ];
    })
    .slice(0, 6);
}
