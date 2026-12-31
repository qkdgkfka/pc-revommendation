// Which products of a list fit the visitor's choices. The server sends the filters of most parts together
// with the products and their specifications; those of graphics cards are defined here.
import { gpuBrand, gpuModelToken, gpuSeriesToken } from "./gpuModels.js";
import { GPU_MAKERS } from "./options.js";
import { productMatchesQuery } from "./productSearch.js";

const GENERATION =
  /^\s*(RTX|GTX|RX)\s*[- ]?\s*(\d{2}|\d000)(?:\s+series)?\s*$/i;
const GRAPHICS_FACTS = {
  vendor: gpuBrand,
  series: gpuSeriesToken,
  model: gpuModelToken,
  vram: (part) => part.vram,
  maker: cardMakers,
};

function cardMakers(part) {
  const text = [part.name, part.product_name, part.brand, part.manufacturer]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  return GPU_MAKERS.filter(({ names }) =>
    names.some((name) => text.includes(name)),
  ).map(({ value }) => value);
}

/** The filters of graphics cards, with the models and sizes that the given ones have. */
export function graphicsFilters(cards) {
  const found = (valueOf) => [
    ...new Set(cards.map(valueOf).filter(Boolean).map(String)),
  ];
  return [
    {
      key: "vendor",
      label: "GPU 칩 제조사",
      options: [
        ["nvidia", "NVIDIA"],
        ["amd", "AMD"],
      ],
    },
    {
      key: "model",
      label: "GPU 모델",
      options: found(gpuModelToken).map((model) => [model, model]),
    },
    {
      key: "vram",
      label: "VRAM",
      options: found((card) => card.vram)
        .sort((a, b) => a - b)
        .map((size) => [size, `${size}GB`]),
    },
    {
      key: "maker",
      label: "그래픽카드 브랜드",
      options: GPU_MAKERS.map(({ value, label }) => [value, label]),
    },
  ];
}

export function matchesGraphicsFilters(card, chosen) {
  return Object.entries(GRAPHICS_FACTS).every(([key, factOf]) => {
    const wanted = chosen[key] || [];
    if (!wanted.length) return true;
    return [factOf(card)].flat().some((fact) => wanted.includes(String(fact)));
  });
}

/** Compare the specifications from the server with the filters from the server. */
export function matchesSpecs(specs, chosen) {
  return Object.entries(chosen).every(([key, wanted]) => {
    if (!wanted.length) return true;
    const stated = Array.isArray(specs[key])
      ? specs[key]
      : [String(specs[key] ?? "")];
    return wanted.some(
      (value) =>
        stated.includes(value) ||
        // The filter "NVMe" stands for every version, such as "NVMe 2.0".
        (key === "protocol" &&
          value === "NVMe" &&
          stated.some((version) => version.startsWith("NVMe"))),
    );
  });
}

/** Whether a product answers the text in the search field. "RTX 50" asks for a whole generation. */
export function matchesSearch(type, part, query) {
  const [, family = "", number = ""] =
    (type === "gpu" && String(query || "").match(GENERATION)) || [];
  // The generations of RX cards are written with four digits, the others with two.
  if (family && (family.toUpperCase() === "RX") === (number.length === 4))
    return gpuSeriesToken(part) === `${family.toUpperCase()} ${number}`;
  return productMatchesQuery(query, part);
}
