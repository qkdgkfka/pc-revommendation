import React, { useId } from "react";
import { lowOneDetails } from "../../domain/lowOne.js";
import { nonNegativeNumber, oneDecimal } from "../../domain/numbers.js";
import { useReveal } from "../motion/motion.js";
import BottleneckPanel from "./BottleneckPanel.jsx";
import Evidence from "./Evidence.jsx";
import "./fps-results.css";
import FpsValue from "./FpsValue.jsx";
import { METHODS, OPTIONS } from "./labels.js";
import RayTracingPanel from "./RayTracingPanel.jsx";
import RenderingModes from "./RenderingModes.jsx";

function Heading({ id, gameName, resolution, source }) {
  return (
    <header className="fpr-heading">
      <div>
        <p className="fpr-eyebrow">예측 결과</p>
        <h2 id={id}>{gameName || "선택한 게임"}</h2>
        <p className="fpr-context">
          {resolution === "2160" ? "4K 2160p" : `${resolution}p`} · 원본 해상도
          · 레이 트레이싱 / 프레임 생성 OFF
        </p>
      </div>
      {source ? <span className="fpr-source-tag">{source}</span> : null}
    </header>
  );
}

function Hardware({ cpuName, gpuName, ramLabel }) {
  return (
    <div className="fpr-hardware">
      <span>
        <b>CPU</b> {cpuName || "선택 정보 없음"}
      </span>
      <span>
        <b>GPU</b> {gpuName || "선택 정보 없음"}
      </span>
      {ramLabel ? (
        <span>
          <b>RAM</b> {ramLabel} 기준
        </span>
      ) : null}
    </div>
  );
}

function Summary({ average, low }) {
  return (
    <div className="fpr-high-summary">
      <div className="fpr-summary-item">
        <span>고옵 · 평균 FPS</span>
        <FpsValue value={average} large />
        <p>일반적인 플레이 성능</p>
      </div>
      <div className="fpr-summary-item fpr-summary-low">
        <span>고옵 · 1% Low</span>
        <FpsValue value={low} large />
        <p>느린 1% 구간의 성능 · 높을수록 프레임 저하가 적어요</p>
      </div>
    </div>
  );
}

function BarCell({ value, maximum, low = false }) {
  return (
    <td>
      <FpsValue value={value} />
      <div className={`fpr-bar${low ? " fpr-bar-low" : ""}`} aria-hidden="true">
        <span style={{ width: `${((value ?? 0) / maximum) * 100}%` }} />
      </div>
    </td>
  );
}

function OptionTable({ rows }) {
  const maximum = Math.max(1, ...rows.flatMap((row) => [row.average, row.low]));
  return (
    <>
      <div className="fpr-options-heading">
        <h3>그래픽 옵션별 예상 성능 · Native</h3>
        <div className="fpr-legend" aria-hidden="true">
          <span>
            <i />
            평균 FPS
          </span>
          <span>
            <i />
            1% Low
          </span>
        </div>
      </div>
      <table className="fpr-table">
        <caption className="fpr-sr-only">
          그래픽 옵션별 평균 FPS 및 1% Low 비교
        </caption>
        <thead>
          <tr>
            <th scope="col">옵션</th>
            <th scope="col">평균 FPS</th>
            <th scope="col">1% Low</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, label, english, average, low }) => (
            <tr key={key} className={key === "high" ? "fpr-row-high" : ""}>
              <th scope="row">
                {label}
                <small>{english}</small>
              </th>
              <BarCell value={average} maximum={maximum} />
              <BarCell value={low} maximum={maximum} low />
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

/** Independent calculator output; all values come from the shared FPS service. */
export default function FpsPredictionResults({
  fps,
  gameName,
  resolution,
  cpuName,
  gpuName,
  ramLabel,
}) {
  const headingId = useId();
  const sections = useReveal();
  const rows = OPTIONS.map((option) => ({
    ...option,
    average: nonNegativeNumber(fps?.fps_by_option?.[option.key]),
    low: lowOneDetails(fps, option.key).value,
    evidence: fps?.option_evidence?.[option.key],
  }));
  const high = rows.find(({ key }) => key === "high");
  const frameCap = nonNegativeNumber(fps?.frame_cap);
  // The panels start anew with their first choice when the setup changes.
  const setup = [fps?.game, resolution, cpuName, gpuName].join("-");
  return (
    <section ref={sections} className="fpr-results" aria-labelledby={headingId}>
      <Heading
        id={headingId}
        gameName={gameName}
        resolution={resolution}
        source={fps?.fps_source_label || METHODS[high.evidence?.method]}
      />
      <Hardware cpuName={cpuName} gpuName={gpuName} ramLabel={ramLabel} />
      <Summary average={high.average} low={high.low} />
      <OptionTable rows={rows} />
      {frameCap > 0 ? (
        <p className="fpr-notice">
          이 게임의 기본 {oneDecimal(frameCap)} FPS 제한을 반영했습니다.
        </p>
      ) : null}
      {fps?.preset_comparison_note ? (
        <p className="fpr-notice">{fps.preset_comparison_note}</p>
      ) : null}
      <p className="fpr-footnote">
        실제 성능은 게임 패치, 플레이 장면, 메모리와 드라이버에 따라 달라질 수
        있습니다. 1% Low는 순간 최저 FPS와 다릅니다.
      </p>
      <RayTracingPanel key={`rt-${setup}`} fps={fps} />
      <RenderingModes key={`rendering-${setup}`} fps={fps} />
      <BottleneckPanel key={`bottleneck-${setup}`} fps={fps} />
      <details className="fpr-evidence">
        <summary>옵션별 예측 근거</summary>
        <div className="fpr-evidence-options">
          {rows.map(({ key, label, english, evidence }) => (
            <section className="fpr-evidence-option" key={key}>
              <h4>
                {label} · {english}
              </h4>
              <Evidence evidence={evidence} />
            </section>
          ))}
        </div>
      </details>
    </section>
  );
}
