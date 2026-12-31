import React, { useState } from "react";
import {
  averageText,
  dayText,
  percentText,
  periodsOf,
  pointNote,
  pointsWithin,
  priceVerdict,
} from "../../domain/priceTrend.js";
import { money } from "../../domain/products.js";
import { SegmentedControl } from "../Controls.jsx";
import PriceChart from "./PriceChart.jsx";
import PriceVerdict from "./PriceVerdict.jsx";
import "./price.css";

/** Where the price now lies between the lowest and the highest one. */
function PriceScale({ trend }) {
  const { low, high, now, average } = trend;
  if (low.price === high.price) return null;
  const at = (price) =>
    Math.max(
      0,
      Math.min(100, ((price - low.price) / (high.price - low.price)) * 100),
    );
  const place = (price) => ({ left: `${at(price)}%` });
  return (
    <div className="price-scale">
      <div className="price-scale-track" aria-hidden="true">
        {Math.abs(at(average) - at(now.price)) > 12 ? (
          <i style={place(average)}>평균</i>
        ) : null}
        <b style={place(now.price)}>지금</b>
      </div>
      <dl>
        <div>
          <dt>최저 · {dayText(low.day, now.day)}</dt>
          <dd>{money(low.price)}</dd>
        </div>
        <div>
          <dt>최고 · {dayText(high.day, now.day)}</dt>
          <dd>{money(high.price)}</dd>
        </div>
      </dl>
    </div>
  );
}

/** How the price changed since the first day that is shown. */
function PriceChange({ points }) {
  const [from] = points;
  const now = points.at(-1);
  const amount = now.price - from.price;
  if (from.day === now.day) return <p className="price-change" />;
  const direction = amount > 0 ? "is-up" : amount < 0 ? "is-down" : "is-flat";
  const size =
    from.between || from.estimated
      ? `약 ${averageText(Math.abs(amount))}`
      : money(Math.abs(amount));
  return (
    <p className={"price-change " + direction}>
      {dayText(from.day, now.day)}보다{" "}
      <strong>
        {amount
          ? `${amount > 0 ? "▲" : "▼"} ${size} (${percentText(amount / from.price)})`
          : "변동 없음"}
      </strong>
    </p>
  );
}

function PriceTable({ trend }) {
  const seen = trend.points.filter(({ between }) => !between).reverse();
  return (
    <details className="price-table">
      <summary>날짜별 가격을 표로 보기</summary>
      <table>
        <thead>
          <tr>
            <th scope="col">확인한 날</th>
            <th scope="col">가격</th>
            <th scope="col">평균과 비교</th>
          </tr>
        </thead>
        <tbody>
          {seen.map((point) => (
            <tr key={point.day}>
              <th scope="row">
                {dayText(point.day, trend.now.day)}
                {pointNote(point)}
              </th>
              <td>{money(point.price)}</td>
              <td>
                {point.price < trend.average ? "−" : "+"}
                {percentText(point.price / trend.average - 1)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** Tells whether the price of a part, or of a whole build, is a good one now, and shows how it got there. */
export default function PriceTrend({ trend, today, label, whole = false }) {
  const [chosen, choose] = useState("6m");
  const verdict = priceVerdict(trend, today, whole);
  const periods = periodsOf(trend.points);
  const period =
    periods.find(({ value }) => value === chosen) || periods.at(-1);
  const points = pointsWithin(trend.points, period.days);
  return (
    <div className="price-trend">
      <div className={"price-summary is-" + verdict.level}>
        <PriceVerdict verdict={verdict} />
        <p>{verdict.advice}</p>
        {verdict.reasons.length ? (
          <ul>
            {verdict.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        ) : null}
        {trend.missing === "few" ? null : <PriceScale trend={trend} />}
      </div>
      <div className="price-toolbar">
        <PriceChange points={points} />
        {periods.length > 1 ? (
          <SegmentedControl
            label="그래프 기간"
            className="price-periods"
            options={periods}
            value={period.value}
            onChange={choose}
          />
        ) : null}
      </div>
      <PriceChart
        points={points}
        average={trend.missing === "few" ? null : trend.average}
        label={label}
      />
      <p className="price-note">
        실선은 가격을 확인한 기간, 점선은 확인한 가격이 없는 기간이에요.
        {trend.estimated
          ? whole
            ? " 기록이 짧은 부품의 이전 가격은 같은 모델의 가격 변화로 추정했어요."
            : " 이 제품의 기록이 짧아, 이전 가격은 같은 모델의 가격 변화로 추정했어요."
          : ""}{" "}
        지나온 가격과 비교한 결과로, 앞으로의 가격을 예측하지는 않아요.
      </p>
      <PriceTable trend={trend} />
    </div>
  );
}
