// Addresses of products at the shops.

/** Browser links only. Server-side fetches require a separate destination allowlist. */
export function safeExternalUrl(value) {
  if (typeof value !== "string" || value.length > 2048) return "";
  const raw = value.replace(/^ +| +$/g, "");
  if (!raw || /[\u0000-\u0020\u007f\\]/.test(raw)) return "";
  try {
    const url = new URL(raw);
    return ["http:", "https:"].includes(url.protocol) &&
      url.hostname &&
      !url.username &&
      !url.password &&
      url.port !== "0"
      ? url.href
      : "";
  } catch {
    return "";
  }
}

export function shopSearchUrl(name) {
  const query = String(name || "")
    .trim()
    .replace(/\s+/g, " ");
  return query
    ? `https://search.danawa.com/dsearch.php?query=${encodeURIComponent(query)}`
    : "#";
}

/** The page of the product at its shop, else a search for its name. */
export function partUrl(part) {
  return (
    [part?.source_url, part?.url, part?.shop_url, part?.product_url]
      .map(safeExternalUrl)
      .find(Boolean) || shopSearchUrl(part?.name)
  );
}

/** The shop that an address or a source belongs to. */
export function marketName(source) {
  const text = String(source || "").toLowerCase();
  if (text.includes("compuzone") || text.includes("컴퓨존")) return "컴퓨존";
  if (text.includes("danawa") || text.includes("다나와")) return "다나와";
  return "다나와 + 컴퓨존";
}
