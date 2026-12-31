import React from "react";
import { nonNegativeNumber, oneDecimal } from "../../domain/numbers.js";
import AnimatedNumber from "../motion/AnimatedNumber.jsx";

export default function FpsValue({ value, large = false }) {
  const number = nonNegativeNumber(value);
  return number === null ? (
    <span className="fpr-missing">자료 없음</span>
  ) : (
    <span className={large ? "fpr-value fpr-value-large" : "fpr-value"}>
      {large ? (
        <AnimatedNumber value={number} format={oneDecimal} />
      ) : (
        oneDecimal(number)
      )}{" "}
      <small>FPS</small>
    </span>
  );
}
