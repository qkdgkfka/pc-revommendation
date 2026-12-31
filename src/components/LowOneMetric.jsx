import React from "react";
import { lowOneDetails } from "../domain/lowOne.js";
import "./low-one.css";

const format = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 1 });
const OPTIONS = [
  ["low", "저옵"],
  ["medium", "중옵"],
  ["high", "풀옵"],
];

/** The 1% Low of every graphics option that the chart above it shows. */
export default function LowOneMetric({ fps }) {
  return (
    <dl className="pc-low1-metric" aria-label="그래픽 옵션별 1% Low">
      {OPTIONS.map(([option, label]) => {
        const { value } = lowOneDetails(fps, option);
        return (
          <div key={option}>
            <dt>{label} · 1% Low</dt>
            <dd>
              {value === null ? "자료 없음" : `${format.format(value)} FPS`}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}
