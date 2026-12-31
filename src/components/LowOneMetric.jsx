import React from "react";
import { lowOneDetails } from "../domain/lowOne.js";
import { oneDecimal } from "../domain/numbers.js";
import { GRAPHICS_OPTIONS } from "../domain/options.js";
import "./low-one.css";

/** The 1% Low of every graphics option that the chart above it shows. */
export default function LowOneMetric({ fps }) {
  return (
    <dl className="pc-low1-metric" aria-label="그래픽 옵션별 1% Low">
      {GRAPHICS_OPTIONS.map(({ key, label }) => {
        const { value } = lowOneDetails(fps, key);
        return (
          <div key={key}>
            <dt>{label} · 1% Low</dt>
            <dd>{value === null ? "자료 없음" : `${oneDecimal(value)} FPS`}</dd>
          </div>
        );
      })}
    </dl>
  );
}
