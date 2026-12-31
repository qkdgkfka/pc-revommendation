import React, { useId, useState } from "react";
import { nonNegativeNumber, oneDecimal } from "../../domain/numbers.js";
import BottleneckHelp from "./BottleneckHelp.jsx";
import FpsValue from "./FpsValue.jsx";
import { OPTIONS } from "./labels.js";

const SUMMARIES = {
  cpu: "CPU 처리 성능의 제한 영향이 더 큽니다.",
  gpu: "GPU 렌더링 성능의 제한 영향이 더 큽니다.",
  balanced: "CPU와 GPU의 성능 여유가 비교적 균형을 이룹니다.",
  frame_cap: "게임의 FPS 상한에 도달했습니다.",
  unknown: "병목을 판단할 비교 자료가 부족합니다.",
};

/** How much one component holds back the frame rate. */
function Limit({ component, percent, ceiling, compared, capped }) {
  const share = nonNegativeNumber(percent);
  return (
    <div className="fpr-limit">
      <div className="fpr-limit-heading">
        <strong>{component} 제한 영향</strong>
        <span>{share === null ? "자료 없음" : `${oneDecimal(share)}%`}</span>
      </div>
      <div
        className={`fpr-bar${component === "GPU" ? " fpr-bar-low" : ""}`}
        aria-hidden="true"
      >
        <span style={{ width: `${Math.min(100, share ?? 0)}%` }} />
      </div>
      <div className="fpr-ceiling">
        <span>{compared ? "비교 구성 FPS" : "단독 처리 상한 추정"}</span>
        <FpsValue value={ceiling} />
      </div>
      <BottleneckHelp
        component={component}
        compared={compared}
        capped={capped}
      />
    </div>
  );
}

function Limits({ row, cap, average }) {
  const capped = cap > 0 && average !== null && average >= cap;
  const compared = row.method === "matched_hardware_comparison";
  const summary = SUMMARIES[row.limiting_component];
  return (
    <>
      {summary ? <p className="fpr-bottleneck-summary">{summary}</p> : null}
      <div className="fpr-bottleneck-values">
        <Limit
          component="CPU"
          percent={row.cpu_percent ?? row.cpu_penalty_pct}
          ceiling={compared ? row.cpu_reference_fps : row.cpu_fps_ceiling}
          compared={compared}
          capped={capped}
        />
        <Limit
          component="GPU"
          percent={row.gpu_percent ?? row.gpu_penalty_pct}
          ceiling={compared ? row.gpu_reference_fps : row.gpu_fps_ceiling}
          compared={compared}
          capped={capped}
        />
      </div>
      {capped ? (
        <p className="fpr-notice">
          현재 예상 FPS는 게임의 {oneDecimal(cap)} FPS 상한에 도달했습니다. 현재
          표시 성능은 게임의 상한에 제한됩니다.
        </p>
      ) : null}
      <p className="fpr-footnote">
        {compared
          ? "같은 테스트에서 해당 부품을 바꾼 최상위 실측 구성과의 차이입니다."
          : "선택한 게임·해상도·옵션의 처리 상한으로 추정한 값입니다."}{" "}
        실제 사용률이 아니며, DLSS / FSR·프레임 생성은 포함하지 않습니다.
      </p>
    </>
  );
}

export default function BottleneckPanel({ fps }) {
  const [option, setOption] = useState("high");
  const headingId = useId();
  const row =
    fps?.bottleneck_by_option?.[option] ||
    (option === "high" ? fps?.bottleneck : null);
  return (
    <section
      className="fpr-extra-section fpr-bottleneck"
      aria-labelledby={headingId}
    >
      <div className="fpr-options-heading">
        <h3 id={headingId}>CPU / GPU 병목 예측</h3>
        <span className="fpr-section-tag">
          {row?.method === "matched_hardware_comparison"
            ? "Native · 실측 구성 비교"
            : "Native · 추정값"}
        </span>
      </div>
      <div
        className="fpr-option-buttons"
        role="group"
        aria-label="병목 계산 그래픽 옵션"
      >
        {OPTIONS.map(({ key, label }) => (
          <button
            type="button"
            key={key}
            aria-pressed={option === key}
            onClick={() => setOption(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {row ? (
        <Limits
          row={row}
          cap={nonNegativeNumber(fps.frame_cap)}
          average={nonNegativeNumber(fps.fps_by_option?.[option])}
        />
      ) : (
        <p className="fpr-notice">선택한 옵션의 병목 추정 자료가 없습니다.</p>
      )}
    </section>
  );
}
