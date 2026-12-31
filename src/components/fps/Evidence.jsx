import React from "react";
import { nonNegativeNumber, oneDecimal } from "../../domain/numbers.js";
import { METHODS } from "./labels.js";

const CONFIDENCE = { high: "높음", medium: "보통", low: "낮음" };

function EstimatedRange({ range, method }) {
  const minimum = nonNegativeNumber(range?.min);
  const maximum = nonNegativeNumber(range?.max);
  if (minimum === null || maximum === null) return null;
  return (
    <p>
      참고 예상 범위 {oneDecimal(minimum)}–{oneDecimal(maximum)} FPS
      <span className="fpr-range-note">
        {" "}
        {method === "hidden_measurement_error"
          ? "· 학습에서 숨긴 실측 10건 중 9건이 들어온 오차 폭입니다."
          : "· 환경 차이를 고려한 범위이며 통계적 신뢰구간은 아닙니다."}
      </span>
    </p>
  );
}

/** What an estimate is based on. */
export default function Evidence({ evidence }) {
  if (!evidence) return <p>이 옵션의 계산 근거 자료가 없습니다.</p>;
  const confidence = CONFIDENCE[evidence.confidence];
  const reference = [evidence.reference_cpu, evidence.reference_gpu].filter(
    Boolean,
  );
  const notes = Array.isArray(evidence.notes)
    ? [...new Set(evidence.notes.filter((note) => typeof note === "string"))]
    : [];
  return (
    <div className="fpr-evidence-body">
      <p className="fpr-evidence-method">
        {METHODS[evidence.method] || "예측 근거 확인 필요"}
        {confidence ? ` · 신뢰 수준 ${confidence}` : ""}
      </p>
      {evidence.conditions ? <p>{evidence.conditions}</p> : null}
      {reference.length ? <p>기준 구성 · {reference.join(" / ")}</p> : null}
      <EstimatedRange range={evidence.range} method={evidence.range_method} />
      {notes.length ? (
        <ul>
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
