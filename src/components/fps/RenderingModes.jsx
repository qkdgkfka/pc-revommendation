import React, { useId, useState } from "react";
import { lowOneDetails } from "../../domain/lowOne.js";
import { nonNegativeNumber, oneDecimal } from "../../domain/numbers.js";
import FpsValue from "./FpsValue.jsx";
import { METHODS } from "./labels.js";

/** The modes to choose from, each with its estimate or the reason why there is none. */
function renderingModes(fps) {
  const rows = Array.isArray(fps?.graphics_modes) ? fps.graphics_modes : [];
  const rowOf = (id) => rows.find((row) => row.id === id);
  const technology =
    rows.find((row) => row.technology)?.technology || "DLSS / FSR";
  const average = fps?.fps_by_option?.high;
  const native = {
    id: "native",
    label: "기본 · Native",
    supported: true,
    avg_fps: average,
    render_fps: average,
    method: fps?.fps_source,
  };
  return [
    { id: "native", label: native.label, row: rowOf("native") || native },
    { id: "upscale", label: `${technology} Quality`, row: rowOf("upscale") },
    { id: "fg2", label: "프레임 생성 · FG 2×", row: rowOf("fg2") },
    { id: "mfg4", label: "다중 프레임 생성 · MFG 4×", row: rowOf("mfg4") },
  ].map(({ id, label, row }) => {
    const unavailable = rowOf(`${id}_unavailable`);
    const named = id === "upscale" && (row?.label || unavailable?.label);
    return {
      id,
      label: named || label,
      row,
      available: Boolean(
        row?.supported && nonNegativeNumber(row.avg_fps) !== null,
      ),
      reason:
        unavailable?.note ||
        row?.note ||
        "이 게임·GPU 조합의 기능 지원 또는 검증 자료가 확인되지 않아 예측값을 제공하지 않습니다.",
    };
  });
}

function ModeEstimate({ mode, fps }) {
  const { row } = mode;
  const generated = Boolean(row.generated);
  const low = mode.id === "native" ? lowOneDetails(fps).value : row.low1_fps;
  const minimum = nonNegativeNumber(row.range?.min);
  const maximum = nonNegativeNumber(row.range?.max);
  return (
    <div className="fpr-mode-panel">
      <div className="fpr-mode-heading">
        <h4>{row.label || mode.label}</h4>
        <span>{METHODS[row.method] || "예측 근거 확인 필요"}</span>
      </div>
      <div className="fpr-mode-values">
        <div>
          <span>{generated ? "생성 프레임 포함 · 표시 FPS" : "평균 FPS"}</span>
          <FpsValue value={row.avg_fps} />
        </div>
        {generated ? (
          <div>
            <span>게임이 실제 렌더링하는 FPS</span>
            <FpsValue value={row.render_fps} />
          </div>
        ) : null}
        <div>
          <span>1% Low</span>
          <FpsValue value={low} />
        </div>
      </div>
      {nonNegativeNumber(low) === null ? (
        <p className="fpr-footnote">
          이 렌더링 모드의 1% Low 자료가 없어 별도로 계산하지 않습니다.
        </p>
      ) : null}
      {generated ? (
        <p className="fpr-footnote">
          표시 FPS에는 생성된 프레임이 포함돼요. 조작 반응과 1% Low는 실제
          렌더링 FPS를 따라가서 표시 FPS만큼 오르지 않아요.
        </p>
      ) : null}
      {minimum !== null && maximum !== null ? (
        <p className="fpr-footnote">
          참고 예상 범위 {oneDecimal(minimum)}–{oneDecimal(maximum)} FPS ·
          통계적 신뢰구간이 아닙니다.
        </p>
      ) : null}
      {row.calibration_basis ? (
        <p className="fpr-mode-basis">{row.calibration_basis}</p>
      ) : null}
      {[row.calibration_workload_note, row.support_note, row.note]
        .filter(Boolean)
        .map((note, index) => (
          <p className="fpr-footnote" key={index}>
            {note}
          </p>
        ))}
    </div>
  );
}

/** Compares upscaling and frame generation with the original resolution. */
export default function RenderingModes({ fps }) {
  const [chosen, setChosen] = useState("native");
  const headingId = useId();
  const modes = renderingModes(fps);
  const available = modes.filter((mode) => mode.available);
  const unavailable = modes.filter((mode) => !mode.available);
  const selected = available.find((mode) => mode.id === chosen) || available[0];
  return (
    <section
      className="fpr-extra-section fpr-rendering"
      aria-labelledby={headingId}
    >
      <div className="fpr-options-heading">
        <h3 id={headingId}>DLSS / FSR · 프레임 생성</h3>
        <span className="fpr-section-tag">고옵 · High 기준</span>
      </div>
      <p className="fpr-section-description">
        위 표는 원본 해상도 기준입니다. 아래에서 지원되는 렌더링 모드를 따로
        비교할 수 있어요.
      </p>
      <div
        className="fpr-mode-buttons"
        role="group"
        aria-label="렌더링 모드 선택"
      >
        {modes.map((mode) => (
          <button
            key={mode.id}
            type="button"
            disabled={!mode.available}
            aria-pressed={mode === selected}
            onClick={() => setChosen(mode.id)}
          >
            {mode.label}
          </button>
        ))}
      </div>
      {selected ? (
        <ModeEstimate mode={selected} fps={fps} />
      ) : (
        <p className="fpr-notice">렌더링 모드별 예상 성능 자료가 없습니다.</p>
      )}
      {unavailable.length ? (
        <details className="fpr-unavailable">
          <summary>선택할 수 없는 모드와 사유</summary>
          <ul>
            {unavailable.map((mode) => (
              <li key={mode.id}>
                <strong>{mode.label}</strong> · {mode.reason}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
