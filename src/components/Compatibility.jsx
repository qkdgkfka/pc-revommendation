import React from "react";
import { fullProductName } from "../domain/names.js";
import { socketCompatibility } from "../domain/specs.js";

/** Return a title and lines about parts that cannot work together, or null if none are known. */
function problem(parts, check) {
  const socket = socketCompatibility(parts.cpu, parts.mb);
  if (socket.status === "incompatible")
    return {
      title: "CPU와 메인보드의 소켓이 호환되지 않습니다",
      lines: [
        `CPU: ${fullProductName(parts.cpu)} · ${socket.cpuSocket}`,
        `메인보드: ${fullProductName(parts.mb)} · ${socket.motherboardSocket}`,
      ],
    };
  const failed = [
    ...(check?.compatibility?.checks || []),
    ...(check?.power?.checks || []),
  ].filter((item) => item.status === "fail");
  return failed.length
    ? {
        title: "함께 쓸 수 없는 부품이 있습니다",
        lines: failed.map((item) => `${item.label}: ${item.message}`),
      }
    : null;
}

/** Warn about parts that do not fit; `check` is what the server found out about them. */
export function Compatibility({ parts, check, id }) {
  const found = problem(parts, check);
  if (!found) return null;
  return (
    <div className="pc-compatibility" role="status" aria-live="polite" id={id}>
      <strong>{found.title}</strong>
      {found.lines.map((line) => (
        <p key={line}>{line}</p>
      ))}
    </div>
  );
}
