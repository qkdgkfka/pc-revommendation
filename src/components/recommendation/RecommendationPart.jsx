import React from "react";
import { displayName, fullProductName } from "../../domain/names.js";
import { effectivePrice, money, priceProvenance } from "../../domain/prices.js";
import { Icon, ShopLink } from "../Controls.jsx";
import PartPreview from "../PartPreview.jsx";
import { ProductImage } from "../ProductImage.jsx";

export default function RecommendationPart({ part, type, label }) {
  if (!part?.name && !part?.product_name) return null;
  const price = effectivePrice(part);
  const provenance = priceProvenance(part);
  return (
    <PartPreview part={part} type={type}>
      <div className="part-row">
        <span className="part-lbl" title={label} aria-label={label}>
          <Icon name={type} size={20} />
        </span>
        <ProductImage part={part} type={type} />
        <span className="part-name">
          <span className="part-title" title={fullProductName(part)}>
            <ShopLink part={part} className="part-link">
              {displayName(part)}
            </ShopLink>
          </span>
          {provenance.text && (
            <span className={`price-provenance ${provenance.status}`}>
              {provenance.text}
            </span>
          )}
        </span>
        <span className="part-price">
          {price == null ? "가격 미확인" : money(price)}
        </span>
      </div>
    </PartPreview>
  );
}
