import React, { useEffect, useMemo } from "react";
import { useApp } from "../../state/context.jsx";
import {
  BUILDER_META,
  effectivePrice,
  fullProductName,
  marketName,
  money,
  partUrl,
  priceProvenance,
} from "../../domain/products.js";
import { koreanDay, priceRecord, priceTrend } from "../../domain/priceTrend.js";
import { Button, Icon } from "../Controls.jsx";
import Dialog from "../Dialog.jsx";
import { ProductImage } from "../ProductImage.jsx";
import PriceTrend from "../price/PriceTrend.jsx";
import { productSpecs } from "./productSpecs.js";

function History({ part, history, onRetry }) {
  const today = koreanDay(Date.now());
  const points = history?.points;
  const trend = useMemo(
    () => (points ? priceTrend(priceRecord(part, points), today) : null),
    [part, points, today],
  );
  if (trend)
    return (
      <PriceTrend
        trend={trend}
        today={today}
        label={`${fullProductName(part)}의 날짜별 가격`}
      />
    );
  if (history?.error)
    return (
      <div className="price-missing" role="status">
        <p>가격 기록을 불러오지 못했어요.</p>
        <Button className="mini-btn" onClick={onRetry}>
          다시 시도
        </Button>
      </div>
    );
  if (points)
    return (
      <p className="price-missing" role="status">
        아직 이 제품의 가격 기록이 없어요. 판매처 가격이 확인되면 그날부터
        기록돼요.
      </p>
    );
  return (
    <div
      className="price-loading"
      role="status"
      aria-label="가격 기록 불러오는 중"
    />
  );
}

/** Everything about one product: what it is, what it costs, and whether that is a good price. */
export default function PartDetail({ part, type, selected, onClose }) {
  const { state, store } = useApp(["priceHistory"]);
  const load = () => void store.loadPriceHistory([{ part, type }]);
  useEffect(load, [store, part.id, type]);
  const price = effectivePrice(part);
  const provenance = priceProvenance(part);
  const shop = partUrl(part);
  return (
    <Dialog title={`${BUILDER_META[type].label} 상세 보기`} onClose={onClose}>
      <div className="part-detail">
        <ProductImage part={part} type={type} />
        <div className="part-detail-info">
          <p className="part-detail-name">{fullProductName(part)}</p>
          <div className="pc-specs">
            {productSpecs(part, type).map((spec, index) => (
              <span key={index}>{spec}</span>
            ))}
          </div>
        </div>
        <div className="part-detail-buy">
          <p>
            <strong>{price == null ? "가격 미확인" : money(price)}</strong>
            {provenance.text ? <span>{provenance.text}</span> : null}
          </p>
          <a href={shop} target="_blank" rel="noopener noreferrer">
            {marketName(shop)}에서 보기
            <Icon name="link" size={15} />
          </a>
          <Button
            className={selected ? "pc-added" : "pc-add"}
            aria-pressed={selected}
            onClick={() =>
              selected
                ? store.clearProduct(type)
                : store.selectProduct(type, part.id)
            }
          >
            <Icon name={selected ? "check" : "close"} size={14} />
            {selected ? "선택됨" : "담기"}
          </Button>
        </div>
      </div>
      <h4 className="part-detail-heading">가격 추이</h4>
      <History
        part={part}
        history={state.priceHistory[part.id]}
        onRetry={load}
      />
    </Dialog>
  );
}
