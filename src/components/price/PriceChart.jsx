import React, { useRef, useState } from "react";
import { dayText, percentText, pointNote } from "../../domain/priceTrend.js";
import { money } from "../../domain/products.js";
import { useBrowserLayoutEffect } from "../motion/motion.js";
import { dayTicks, priceRange, priceTicks, shortPrice } from "./scales.js";
import "./price.css";

/** Longer times without a price are drawn as a dashed line. */
const GAP_DAYS = 14;
const MAX_DOTS = 40;
const LABEL_HEIGHT = 18;
const FULL = { height: 280, top: 30, bottom: 52, left: 10, right: 82 };
const COMPACT = { height: 138, top: 12, bottom: 32, left: 6, right: 60 };

/** Split a record where the line changes between solid and dashed. */
function runsOf(points) {
  const runs = [];
  points.slice(1).forEach((to, index) => {
    const from = points[index];
    const dashed = Boolean(
      from.estimated || to.estimated || to.day - from.day > GAP_DAYS,
    );
    if (runs.at(-1)?.dashed === dashed) runs.at(-1).points.push(to);
    else runs.push({ dashed, points: [from, to] });
  });
  return runs;
}
const comparison = (price, average) =>
  Math.abs(price / average - 1) < 0.005
    ? "평균과 비슷해요"
    : `평균보다 ${percentText(price / average - 1)} ${price < average ? "싸요" : "비싸요"}`;

/**
 * The prices of a record over time, like a share price: hover, touch or use the
 * arrow keys to read a day. Without an average there is no line for it.
 */
export default function PriceChart({
  points,
  average,
  label,
  compact = false,
}) {
  const frame = useRef(null);
  const [width, setWidth] = useState(compact ? 280 : 640);
  const [activeDay, setActiveDay] = useState(null);
  useBrowserLayoutEffect(() => {
    const measure = () => setWidth(frame.current.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  const space = compact ? COMPACT : FULL;
  const right = Math.max(space.left + 1, width - space.right);
  const floor = space.height - space.bottom;
  const start = points[0].day;
  const now = points.at(-1);
  const prices = points.map(({ price }) => price);
  const range = priceRange(average ? [...prices, average] : prices);
  const x = (day) =>
    now.day === start
      ? (space.left + right) / 2
      : space.left + ((day - start) / (now.day - start)) * (right - space.left);
  const y = (price) =>
    floor - ((price - range[0]) / (range[1] - range[0])) * (floor - space.top);
  const path = (part) =>
    part.map(({ day, price }) => `${x(day)},${y(price)}`).join(" L");

  const seen = points.filter(({ between }) => !between);
  const pick = (better) =>
    seen.reduce((best, point) =>
      better(point.price, best.price) ? point : best,
    );
  // A shorter period can begin on the line from a price beyond these, which is then out of sight.
  const low = pick((a, b) => a < b);
  const high = pick((a, b) => a > b);
  const change = now.price / points[0].price - 1;
  const direction =
    Math.abs(change) < 0.005 ? "is-flat" : change > 0 ? "is-up" : "is-down";

  // The labels of the axis make room for the two that matter most.
  const nowY = y(now.price);
  const averageY = average ? y(average) : nowY;
  const averageLabelY =
    average && Math.abs(averageY - nowY) < LABEL_HEIGHT + 2
      ? nowY + (averageY > nowY ? 1 : -1) * (LABEL_HEIGHT + 2)
      : averageY;
  const ticks = priceTicks(range, compact ? 2 : 4).filter((price) =>
    [nowY, averageLabelY].every(
      (taken) => Math.abs(y(price) - taken) > LABEL_HEIGHT - 2,
    ),
  );
  const tickDigits = ticks.every((price) => price % 10000 === 0)
    ? 0
    : ticks.every((price) => price % 1000 === 0)
      ? 1
      : 2;

  const active = seen.findIndex(({ day }) => day === activeDay);
  const shown = seen[active];
  const read = (event) => {
    const { left } = event.currentTarget.getBoundingClientRect();
    const position = event.clientX - left;
    setActiveDay(
      seen.reduce((best, point) =>
        Math.abs(x(point.day) - position) < Math.abs(x(best.day) - position)
          ? point
          : best,
      ).day,
    );
  };
  const step = (event) => {
    const from = active < 0 ? seen.length - 1 : active;
    const to = {
      ArrowLeft: from - 1,
      ArrowDown: from - 1,
      ArrowRight: from + 1,
      ArrowUp: from + 1,
      Home: 0,
      End: seen.length - 1,
    }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    setActiveDay(seen[Math.max(0, Math.min(seen.length - 1, to))].day);
  };
  const described = shown || seen.at(-1);
  const extreme = (point, name, above) => {
    const at = x(point.day);
    const side = at < 60 ? "start" : at > right - 60 ? "end" : "middle";
    return (
      <text
        className="price-chart-extreme"
        x={
          side === "start" ? Math.max(0, at - 6) : side === "end" ? at + 6 : at
        }
        y={y(point.price) + (above ? -11 : 23)}
        textAnchor={side}
      >
        {name} {money(point.price)}
      </text>
    );
  };

  return (
    <div
      ref={frame}
      className={`price-chart ${direction}${compact ? " is-compact" : ""}`}
      style={{ height: space.height }}
    >
      <svg width={width} height={space.height} aria-hidden="true">
        {ticks.map((price) => (
          <g key={price}>
            <line
              className="price-chart-grid"
              x1={space.left}
              x2={right}
              y1={y(price)}
              y2={y(price)}
            />
            <text className="price-chart-tick" x={right + 10} y={y(price) + 5}>
              {shortPrice(price, tickDigits)}
            </text>
          </g>
        ))}
        {dayTicks(start, now.day, compact ? 2 : width < 480 ? 3 : 5).map(
          ({ day, text }, index, all) => (
            <text
              key={day}
              className="price-chart-tick"
              x={x(day)}
              y={space.height - 8}
              textAnchor={
                now.day === start
                  ? "middle"
                  : index === 0 && x(day) < 20
                    ? "start"
                    : index === all.length - 1 && x(day) > right - 20
                      ? "end"
                      : "middle"
              }
            >
              {text}
            </text>
          ),
        )}
        <g className="price-chart-line">
          <path
            className="price-chart-area"
            d={`M${x(start)},${floor + 8} L${path(points)} L${x(now.day)},${floor + 8} Z`}
          />
          {runsOf(points).map((run) => (
            <path
              key={run.points[0].day}
              className={run.dashed ? "is-dashed" : ""}
              d={`M${path(run.points)}`}
            />
          ))}
        </g>
        {average ? (
          <>
            <line
              className="price-chart-average"
              x1={space.left}
              x2={right}
              y1={averageY}
              y2={averageY}
            />
            <text
              className="price-chart-average-label"
              x={right + 10}
              y={averageLabelY + 5}
            >
              {compact ? "평균" : `평균 ${shortPrice(average)}`}
            </text>
          </>
        ) : null}
        {shown ? (
          <line
            className="price-chart-crosshair"
            x1={x(shown.day)}
            x2={x(shown.day)}
            y1={space.top - 8}
            y2={floor + 8}
          />
        ) : null}
        {seen.length <= MAX_DOTS
          ? seen
              .slice(0, -1)
              .filter(({ estimated }) => !compact || !estimated)
              .map((point) => (
                <circle
                  key={point.day}
                  className={`price-chart-dot${point.estimated ? " is-estimated" : ""}`}
                  cx={x(point.day)}
                  cy={y(point.price)}
                  r={compact ? 2.5 : 3.5}
                />
              ))
          : null}
        {!compact && high.price > low.price ? (
          <>
            {high.price < points[0].price ? null : extreme(high, "최고", true)}
            {low.price > points[0].price ? null : extreme(low, "최저", false)}
          </>
        ) : null}
        <circle
          className="price-chart-now"
          cx={x(described.day)}
          cy={y(described.price)}
          r="5"
        />
        <g className="price-chart-now-label">
          <rect
            x={right + 6}
            y={nowY - 11}
            width={space.right - 8}
            height="22"
            rx="5"
          />
          <text
            x={right + 6 + (space.right - 8) / 2}
            y={nowY + 5}
            textAnchor="middle"
          >
            {shortPrice(now.price)}
          </text>
        </g>
      </svg>
      <div
        className="price-chart-reader"
        role="slider"
        tabIndex={0}
        aria-label={label}
        aria-orientation="horizontal"
        aria-valuemin={0}
        aria-valuemax={seen.length - 1}
        aria-valuenow={active < 0 ? seen.length - 1 : active}
        aria-valuetext={`${dayText(described.day, now.day)}${pointNote(described)} ${money(described.price)}${average ? `, ${comparison(described.price, average)}` : ""}`}
        onPointerDown={read}
        onPointerMove={read}
        // A finger is lifted to read what it pointed at.
        onPointerLeave={(event) => {
          if (event.pointerType !== "touch") setActiveDay(null);
        }}
        onKeyDown={step}
        onBlur={() => setActiveDay(null)}
      />
      {shown ? (
        <div
          className={`price-chart-tooltip${y(shown.price) < 100 ? " is-below" : ""}`}
          style={{
            left: Math.max(84, Math.min(width - 84, x(shown.day))),
            top: y(shown.price),
          }}
          aria-hidden="true"
        >
          <strong>{money(shown.price)}</strong>
          <span>
            {dayText(shown.day, now.day)}
            {pointNote(shown)}
          </span>
          {average ? <span>{comparison(shown.price, average)}</span> : null}
        </div>
      ) : null}
    </div>
  );
}
