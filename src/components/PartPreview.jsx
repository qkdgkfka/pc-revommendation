import React, { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { partImageUrl, showNoImage } from "../domain/images.js";
import { fullProductName } from "../domain/names.js";
import { effectivePrice, money, priceProvenance } from "../domain/prices.js";
import "./part-preview.css";

const DELAY = 220;
const MARGIN = 12;
const WIDTH = 260;
const HEIGHT = 300;

/** Find the place beside a row, on its left where the right has no room, and always inside the window. */
function besideRow({ top, left, right }) {
  const lastLeft = window.innerWidth - WIDTH - MARGIN;
  const lastTop = window.innerHeight - HEIGHT - MARGIN;
  const beside =
    right + MARGIN > lastLeft ? left - WIDTH - MARGIN : right + MARGIN;
  return {
    left: Math.max(MARGIN, Math.min(beside, lastLeft)),
    top: Math.max(MARGIN, Math.min(top, lastTop)),
  };
}

function Popover({ part, type, id, position }) {
  const price = effectivePrice(part);
  const provenance = priceProvenance(part);
  return createPortal(
    <div
      className="part-preview-popover"
      id={id}
      role="tooltip"
      style={position}
    >
      <div className="preview-image-wrap">
        <img
          src={partImageUrl(part, type)}
          alt={`${fullProductName(part)} 대표 이미지`}
          onError={showNoImage}
        />
      </div>
      <div className="preview-caption">
        <strong className="preview-name">{fullProductName(part)}</strong>
        <span className="preview-price">
          {price == null ? "가격 미확인" : money(price)}
        </span>
        {provenance.text && (
          <span className="preview-source">{provenance.text}</span>
        )}
      </div>
    </div>,
    document.body,
  );
}

/** Recommendation rows retain the delayed photo/price preview and keyboard access. */
export default function PartPreview({ part, type, children }) {
  const [position, setPosition] = useState(null);
  const target = useRef(null);
  const timer = useRef(null);
  const id = useId();
  const open = Boolean(position);
  const close = () => {
    clearTimeout(timer.current);
    setPosition(null);
  };
  const show = () => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const rect = target.current?.getBoundingClientRect();
      if (rect) setPosition(besideRow(rect));
    }, DELAY);
  };
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (!open) return;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("keydown", closeOnEscape);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("keydown", closeOnEscape);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [open]);
  return (
    <div
      ref={target}
      className="part-preview-target"
      aria-describedby={open ? id : undefined}
      onMouseEnter={show}
      onMouseLeave={close}
      onFocus={show}
      onBlur={close}
    >
      {children}
      {open ? (
        <Popover part={part} type={type} id={id} position={position} />
      ) : null}
    </div>
  );
}
