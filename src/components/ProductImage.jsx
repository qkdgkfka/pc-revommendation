import React from "react";
import { partImageUrl, showNoImage } from "../domain/images.js";
import { fullProductName } from "../domain/names.js";

export function ProductImage({ part, type }) {
  return (
    <span className="pc-product-image">
      <img
        src={partImageUrl(part, type)}
        alt={`${fullProductName(part)} 제품 이미지`}
        loading="lazy"
        decoding="async"
        onError={showNoImage}
      />
    </span>
  );
}
