import React from "react";
import { cartName, fullProductName } from "../../domain/names.js";
import { BUILDER_PARTS } from "../../domain/parts.js";
import {
  pricePerFrame,
  workScore,
  workValueText,
} from "../../domain/performance.js";
import {
  buildPrice,
  effectivePrice,
  money,
  priceProvenance,
  wonText,
} from "../../domain/prices.js";
import { useApp, useStore } from "../../state/context.jsx";
import { Compatibility } from "../Compatibility.jsx";
import { Button, Icon, ShopLink } from "../Controls.jsx";
import AnimatedNumber from "../motion/AnimatedNumber.jsx";
import { ProductImage } from "../ProductImage.jsx";

function priceNote(selected) {
  const statuses = selected.map((part) => priceProvenance(part).status);
  if (statuses.includes("unavailable"))
    return "가격 미확인 부품을 제외한 합계입니다.";
  if (statuses.includes("estimated"))
    return "참고가가 포함된 예상 합계입니다. 판매처에서 현재 가격을 확인해주세요.";
  return statuses.includes("stale")
    ? "구매 전 최신 가격을 다시 확인해주세요."
    : "배송비 및 조립비 별도";
}

function valueNote({ csMode, csRes, csWork, fps }, parts, { total, missing }) {
  const { gpu, cpu, ram, storage } = parts;
  if (!total || missing || !gpu || !cpu || !ram)
    return "전체 부품 가격과 게임 FPS가 확인되면 1프레임당 가격을 계산합니다.";
  if (csMode !== "game")
    return workValueText(workScore(gpu, cpu, ram, storage, csWork), total);
  const value = pricePerFrame(total, fps.data?.fps_by_option?.high);
  return value === null
    ? "1프레임당 가격 · 계산 대기"
    : `1프레임당 가격 · ${wonText(value)} · ${csRes}p · 풀옵`;
}

function CartItem({ part, type, label, current, onOpen }) {
  const store = useStore();
  const price = effectivePrice(part);
  return (
    <div
      className={`pc-cart-item${part ? " has-selection" : ""}${current ? " is-current" : ""}`}
    >
      <Button className="pc-cart-select" onClick={() => store.setPart(type)}>
        {part ? (
          <ProductImage part={part} type={type} />
        ) : (
          <Icon name={type} size={19} />
        )}
        <span className="pc-cart-name">
          <b>{label}</b>
          {part ? (
            <span title={fullProductName(part)}>{cartName(part, type)}</span>
          ) : null}
        </span>
        {part ? null : <span className="pc-cart-prompt">제품 선택</span>}
      </Button>
      {part ? (
        <div className="pc-cart-item-bottom">
          <ShopLink part={part}>
            {price === null ? "가격 미확인" : money(price)}
          </ShopLink>
          <Button
            className="pc-cart-detail"
            aria-label={`${label} 상세 보기와 가격 추이`}
            aria-haspopup="dialog"
            onClick={() => onOpen({ part, type })}
          >
            <Icon name="trend" size={15} />
            가격 추이
          </Button>
          <Button
            className="pc-icon-button"
            aria-label={`${label} 선택 해제`}
            onClick={() => store.clearProduct(type)}
          >
            <Icon name="close" size={14} />
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** The build so far, with what it costs and whether its parts fit together. */
function Cart({ parts, onOpen }) {
  const { state, store } = useApp([
    "builderPart",
    "csMode",
    "csRes",
    "csWork",
    "fps",
    "partsCheck",
  ]);
  const selected = Object.values(parts).filter(Boolean);
  const price = buildPrice(selected);
  return (
    <section className="pc-cart ui-panel">
      <div className="pc-cart-head">
        <h3>내 견적</h3>
        <span>
          {selected.length} / {BUILDER_PARTS.length}
        </span>
        <Button className="pc-text-button" onClick={store.clearBuild}>
          전체 비우기
        </Button>
      </div>
      <Compatibility
        parts={parts}
        check={state.partsCheck.data}
        id="manualCompatibility"
      />
      <div className="pc-cart-rows" id="buildCart">
        {BUILDER_PARTS.map(({ key, label }) => (
          <CartItem
            key={key}
            part={parts[key]}
            type={key}
            label={label}
            current={state.builderPart === key}
            onOpen={onOpen}
          />
        ))}
      </div>
      <div className="pc-cart-total">
        <span>부품 합계</span>
        <strong>
          <AnimatedNumber
            value={price.total}
            from={price.total}
            format={money}
          />
          {price.missing ? " + 미확인" : ""}
        </strong>
      </div>
      {state.partsCheck.error ? (
        <p className="pc-cart-note" role="status">
          파워 용량과 호환성을 확인하지 못했습니다.{" "}
          <Button
            className="pc-text-button"
            onClick={() => store.checkParts(true)}
          >
            다시 확인
          </Button>
        </p>
      ) : null}
      <p className="pc-cart-note">{priceNote(selected)}</p>
      <p className="pc-cart-note">{valueNote(state, parts, price)}</p>
    </section>
  );
}

export default React.memo(Cart);
