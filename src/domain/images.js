// Pictures of products, which the browser loads through the server.
import { partUrl, safeExternalUrl } from "./urls.js";

const SERVER_IMAGE = "/api/part-image";
const NO_IMAGE = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="120" viewBox="0 0 160 120"><rect width="160" height="120" rx="12" fill="#edf2f8"/><rect x="44" y="20" width="72" height="50" rx="8" fill="#c3d4e8"/><path d="M54 58l16-18 13 12 10-9 15 15" fill="none" stroke="#43628b" stroke-width="4"/><text x="80" y="96" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#43628b">이미지 없음</text></svg>',
)}`;

/** The address of a product's picture on the server, with what it needs to find one again. */
export function partImageUrl(part, type = "") {
  const name = part?.product_name || part?.name;
  if (!name) return "";
  const imageUrl = safeExternalUrl(part.image_url);
  const params = {
    name,
    type: type || part.part_type || part.type || "",
    image_url: imageUrl.includes(SERVER_IMAGE) ? "" : imageUrl,
    product_url: partUrl(part),
  };
  const query = Object.entries(params)
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join("&");
  return `${SERVER_IMAGE}?${query}`;
}

/** Show a drawing in place of a picture that could not be loaded. */
export function showNoImage({ currentTarget: image }) {
  if (image.dataset.failed) return;
  image.dataset.failed = "1";
  image.src = NO_IMAGE;
}

/** Prefer a shop's own picture to an address on the server, and the newer one of two alike. */
export function bestProductImageUrl(current, candidate) {
  const fromShop = (url) =>
    /^https?:\/\//i.test(url || "") && !String(url).includes(SERVER_IMAGE);
  return [candidate, current].find(fromShop) || candidate || current || "";
}
