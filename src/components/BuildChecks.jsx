import React from "react";
import "./build-checks.css";

const STATUSES = {
  pass: { mark: "✓", text: "확인됨" },
  warning: { mark: "!", text: "주의" },
  unknown: { mark: "?", text: "확인 필요" },
  missing: { mark: "!", text: "선택 필요" },
  fail: { mark: "✕", text: "맞지 않음" },
};

function CheckList({ checks }) {
  if (!checks.length) return null;
  return (
    <ul className="build-check-list">
      {checks.map(({ label, status, message }) => {
        const { mark, text } = STATUSES[status] || STATUSES.unknown;
        return (
          <li key={label} className={"is-" + status}>
            <span className="build-check-mark" role="img" aria-label={text}>
              {mark}
            </span>
            <span>
              <b>{label}</b> {message}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** Show what the server found out about a build: do its parts fit, and how much power do they need? */
export default function BuildChecks({ compatibility, power }) {
  const checks = [...(power?.checks || []), ...(compatibility?.checks || [])];
  if (!checks.length) return null;
  const passed = checks.filter((check) => check.status === "pass");
  return (
    <section className="build-checks" aria-label="파워 용량과 호환성">
      {power ? (
        <>
          <p className="build-power">
            <span>필요 파워 용량</span>
            <strong>{power.required_watt.toLocaleString("ko-KR")}W 이상</strong>
          </p>
          <p>{power.basis}</p>
        </>
      ) : null}
      <CheckList checks={checks.filter((check) => check.status !== "pass")} />
      {passed.length ? (
        <details>
          <summary>확인된 항목 {passed.length}개</summary>
          <CheckList checks={passed} />
        </details>
      ) : null}
    </section>
  );
}
