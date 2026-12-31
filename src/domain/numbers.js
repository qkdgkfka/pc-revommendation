/** Missing observations must stay missing rather than becoming zero. */
export function finiteNumber(value, fallback = null) {
  if (typeof value !== "number" && typeof value !== "string") return fallback;
  if (typeof value === "string" && !value.trim()) return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

export function nonNegativeNumber(value) {
  const number = finiteNumber(value);
  return number !== null && number >= 0 ? number : null;
}

/** Write a figure such as a frame rate, with one decimal at most. */
export const oneDecimal = new Intl.NumberFormat("ko-KR", {
  maximumFractionDigits: 1,
}).format;

export const capacityText = (gigabytes) =>
  gigabytes >= 1000 ? `${gigabytes / 1000}TB` : `${gigabytes}GB`;
