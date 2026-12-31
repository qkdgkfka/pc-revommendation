// What a product costs, and how sure that price is.
import { finiteNumber, nonNegativeNumber } from "./numbers.js";
import { bestProductImageUrl } from "./images.js";
import { shopSearchUrl } from "./urls.js";

// Prices of the catalog itself, which no shop has confirmed.
const CATALOG_SOURCES = ["catalog_fallback", "catalog_search", "danawa_search"];
const PRICE_NOTES = {
  verified: "",
  cached: "",
  stale: "가격 재확인 필요",
  estimated: "참고가 · 현재 판매가 미확인",
};

export function money(value) {
  const amount = finiteNumber(value);
  return amount === null ? "-" : `₩${amount.toLocaleString("ko-KR")}`;
}

export const wonText = (value) =>
  `${Math.round(value).toLocaleString("ko-KR")}원`;

/** The current price, else the reference price, else null. */
export function effectivePrice(item) {
  return nonNegativeNumber(item?.price) ?? nonNegativeNumber(item?.base_price);
}

/** What the given parts cost together, and whether the price of any of them is missing. */
export function buildPrice(parts) {
  const prices = parts.map(effectivePrice);
  return {
    total: prices.reduce((sum, price) => sum + (price || 0), 0),
    missing: prices.includes(null),
  };
}

function priceStatus(item) {
  if (item.price_status === "stale" || item.price_stale || item.stale)
    return "stale";
  if (item.price_status === "cached") return "cached";
  if (item.price == null) return "estimated";
  if (item.price_status === "verified") return "verified";
  const checked =
    item.price_checked_at || item.scraped_at || item.checked_at || NaN;
  return /(?:danawa|compuzone).*(?:live|browse)/.test(item.price_source) &&
    Number.isFinite(new Date(checked).getTime())
    ? "verified"
    : "estimated";
}

/** How a price came about, with a note for the reader when it may not be the current one. */
export function priceProvenance(item) {
  const price = effectivePrice(item);
  if (price === null)
    return { status: "unavailable", text: "가격 미확인 · 판매처 확인 필요" };
  if (price === 0 && /none$/.test(item.id))
    return { status: "optional", text: "추가 안 함" };
  const status = priceStatus(item);
  return { status, text: PRICE_NOTES[status] };
}

/** Prepare parts of the catalog: their prices only count as a reference until a shop confirms them. */
export function seedCatalogItems(items) {
  return (items || []).map((item) => {
    const confirmed =
      item.price_source && !CATALOG_SOURCES.includes(item.price_source);
    const free = Number(item.price) === 0 ? 0 : null;
    return {
      ...item,
      base_price:
        [item.base_price, item.price].map(Number).find(Number.isFinite) ?? null,
      price: confirmed ? item.price : free,
      price_source: item.price_source || "catalog_fallback",
      url: item.url || shopSearchUrl(item.name),
      image_url: item.image_url || "",
      shop: item.shop || "Danawa",
      currency: item.currency || "KRW",
    };
  });
}

/** Return the part with what a price lookup found out about it. */
export function withPriceObservation(part, result) {
  const observed = { ...part };
  if (result.price != null) observed.price = Number(result.price);
  for (const key of ["url", "shop", "currency", "price_source", "product_name"])
    if (result[key]) observed[key] = result[key];
  if (result.image_url)
    observed.image_url = bestProductImageUrl(part.image_url, result.image_url);
  for (const key of [
    "price_status",
    "price_checked_at",
    "scraped_at",
    "source_url",
  ])
    if (result[key] != null) observed[key] = result[key];
  const observedAt = result.price_checked_at || result.scraped_at;
  if (observedAt) observed.price_checked_at = observedAt;
  if (["verified", "cached", "stale"].includes(result.price_status)) {
    observed.stale = result.price_status === "stale";
    observed.price_stale = observed.stale;
  }
  return observed;
}
