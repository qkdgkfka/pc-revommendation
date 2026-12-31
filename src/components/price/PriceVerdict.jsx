import React from "react";
import { Icon } from "../Controls.jsx";
import "./price.css";

const ICONS = { good: "check", usual: "equal", high: "up", unknown: "wait" };

/** Whether the price now is a good one, never by its colour alone. */
export default function PriceVerdict({ verdict }) {
  return (
    <strong className={"price-verdict is-" + verdict.level}>
      <Icon name={ICONS[verdict.level]} size={18} />
      {verdict.title}
    </strong>
  );
}
