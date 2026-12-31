// Models and generations of graphics cards, read from the names of products.
const MODEL =
  /\b(RTX|GTX|RX)\s*[- ]?\s*(\d{4})\s*(Ti\s*Super|Ti|Super|XTX|XT|GRE)?\b/i;
const NVIDIA_WORDS = ["nvidia", "geforce", "rtx", "gtx"];
const AMD_WORDS = ["amd", "radeon", "rx"];

/** The maker of the chip: "nvidia", "amd", or whatever else the product says. */
export function gpuBrand(item) {
  const text = String(
    item?.brand || item?.vendor || item?.name || "",
  ).toLowerCase();
  if (NVIDIA_WORDS.some((word) => text.includes(word))) return "nvidia";
  if (AMD_WORDS.some((word) => text.includes(word))) return "amd";
  return text || "unknown";
}

/** The model that a text names, such as "RTX 4070 Ti Super", or "". */
export function gpuModelIn(text) {
  const match = String(text || "").match(MODEL);
  if (!match) return "";
  const suffix = (match[3] || "")
    .toUpperCase()
    .replace(/TI\s*SUPER/, "Ti Super")
    .replace("TI", "Ti")
    .replace("SUPER", "Super");
  return `${match[1].toUpperCase()} ${match[2]}${suffix ? ` ${suffix}` : ""}`;
}

/** The model of a product; what the shop states as the chipset counts before its name. */
export function gpuModelToken(part) {
  return (
    [
      part?.chipset,
      part?.gpu_model,
      part?.model,
      part?.product_name,
      part?.name,
    ]
      .map(gpuModelIn)
      .find(Boolean) || ""
  );
}

/** The generation of a product, such as "RTX 40" or "RX 7000". */
export function gpuSeriesToken(part) {
  const model = gpuModelToken(part);
  if (!model) return "";
  const [family, number] = model.split(" ");
  // Workstation RTX 4500/6000-style numbers are not GeForce generation models.
  if (family === "RTX" && Number(number[2]) < 5) return "";
  const stated = String(part?.series || "")
    .replace(/\s+Series$/i, "")
    .trim()
    .toUpperCase();
  if (/^(?:RTX|GTX) \d{2}$|^RX \d000$/.test(stated)) return stated;
  return family === "RX"
    ? `RX ${number[0]}000`
    : `${family} ${number.slice(0, 2)}`;
}

const byNumber = (a, b) => a.localeCompare(b, "en", { numeric: true });

/** The generations among the given products with their models, NVIDIA first. */
export function gpuSeriesGroups(items) {
  const groups = new Map();
  for (const item of items) {
    const series = gpuSeriesToken(item);
    if (!series) continue;
    const model = gpuModelToken(item);
    const label = `${series} Series`;
    const vendor = model.startsWith("RX") ? "AMD" : "NVIDIA";
    if (!groups.has(label)) groups.set(label, { vendor, label, models: [] });
    const { models } = groups.get(label);
    if (!models.includes(model)) models.push(model);
  }
  return [...groups.values()]
    .sort(
      (a, b) =>
        b.vendor.localeCompare(a.vendor, "en") || byNumber(a.label, b.label),
    )
    .map((group) => ({ ...group, models: group.models.sort(byNumber) }));
}
