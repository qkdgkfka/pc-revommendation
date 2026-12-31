import React, { useRef } from "react";
import { canAnimate, useBrowserLayoutEffect } from "./motion.js";

const DURATION = 700;
const easeOut = (progress) => 1 - (1 - progress) ** 4;

/** A number that runs from what it showed before to its new value. */
export default function AnimatedNumber({ value, format, from = 0 }) {
  const element = useRef(null);
  const shown = useRef(from);
  useBrowserLayoutEffect(() => {
    const start = shown.current;
    if (start === value || !canAnimate()) {
      shown.current = value;
      return;
    }
    const decimals = Number.isInteger(value) ? 1 : 10;
    const startedAt = performance.now();
    let frame = 0;
    const draw = (now) => {
      const progress = Math.min(1, Math.max(0, (now - startedAt) / DURATION));
      const current = start + (value - start) * easeOut(progress);
      shown.current =
        progress === 1 ? value : Math.round(current * decimals) / decimals;
      element.current.textContent = format(shown.current);
      if (progress < 1) frame = requestAnimationFrame(draw);
    };
    draw(startedAt);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return (
    <span ref={element} className="motion-number">
      {format(value)}
    </span>
  );
}
