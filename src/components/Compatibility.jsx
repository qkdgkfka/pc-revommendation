import React from "react";
import { socketCompatibility } from "../domain/specs.js";
import { fullProductName } from "../domain/products.js";

const h = React.createElement;
const socketLabel = (socket) => (socket === "unknown" ? "소켓 미확인" : socket);

/** Return a title and lines about what must be changed, or null if nothing has to. */
function problem(parts, check) {
  const socket = socketCompatibility(parts.cpu, parts.mb);
  if (["incompatible", "unknown"].includes(socket.status))
    return {
      serious: socket.status === "incompatible",
      title:
        socket.status === "incompatible"
          ? "CPU와 메인보드의 소켓이 호환되지 않습니다"
          : "소켓 정보 확인이 필요합니다",
      lines: [
        `CPU: ${fullProductName(parts.cpu)} · ${socketLabel(socket.cpuSocket)}`,
        `메인보드: ${fullProductName(parts.mb)} · ${socketLabel(socket.motherboardSocket)}`,
      ],
    };
  const failed = [
    ...(check?.data?.compatibility?.checks || []),
    ...(check?.data?.power?.checks || []),
  ].filter((item) => item.status === "fail");
  return failed.length
    ? {
        serious: true,
        title: "함께 쓸 수 없는 부품이 있습니다",
        lines: failed.map((item) => `${item.label}: ${item.message}`),
      }
    : null;
}

export function Compatibility({ parts, check, inline = false }) {
  const found = problem(parts, check);
  if (!found) return null;
  return h(
    "div",
    {
      className:
        "pc-compatibility " + (found.serious ? "is-warning" : "is-unknown"),
      role: "status",
      "aria-live": "polite",
      id: inline ? "manualCompatibilityInline" : "manualCompatibility",
    },
    h("strong", null, found.title),
    found.lines.map((line) => h("p", { key: line }, line)),
  );
}
