import React, { useMemo, useState } from "react";
import { displayName } from "../../domain/names.js";
import { BUILDER_PARTS } from "../../domain/parts.js";
import { effectivePrice, money } from "../../domain/prices.js";
import {
  averageText,
  buildTrend,
  koreanDay,
  percentText,
  priceRecord,
  priceTrend,
  priceVerdict,
} from "../../domain/priceTrend.js";
import { useApp } from "../../state/context.jsx";
import { Button, Icon } from "../Controls.jsx";
import Dialog from "../Dialog.jsx";
import PriceChart from "../price/PriceChart.jsx";
import PriceTrend from "../price/PriceTrend.jsx";
import PriceVerdict from "../price/PriceVerdict.jsx";

const Difference = ({ price, average }) => {
  const ratio = price / average - 1;
  const small = Math.abs(ratio) < 0.005;
  return (
    <span className={small ? "" : ratio < 0 ? "is-down" : "is-up"}>
      {small ? "비슷" : `${ratio < 0 ? "▼" : "▲"} ${percentText(ratio)}`}
    </span>
  );
};

/** The price of each part beside its average, and what they add up to. */
function PartPrices({ rows, trend }) {
  return (
    <table className="build-prices">
      <caption>부품별 현재 가격과 평균 가격</caption>
      <thead>
        <tr>
          <th scope="col">부품</th>
          <th scope="col">지금</th>
          <th scope="col">평균</th>
          <th scope="col">차이</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ meta, part, trend: { now, average } }) => (
          <tr key={meta.key}>
            <th scope="row">
              <b>{meta.label}</b>
              <span>{displayName(part)}</span>
            </th>
            <td>{money(now.price)}</td>
            <td>{averageText(average)}</td>
            <td>
              <Difference price={now.price} average={average} />
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th scope="row">합계</th>
          <td>{money(trend.now.price)}</td>
          <td>{averageText(trend.average)}</td>
          <td>
            <Difference price={trend.now.price} average={trend.average} />
          </td>
        </tr>
      </tfoot>
    </table>
  );
}

/** How the price of a whole recommended build has moved, from the prices of all its parts. */
export default function BuildPriceTrend({ title, parts }) {
  const { state } = useApp(["priceHistory"]);
  const [open, setOpen] = useState(false);
  const today = koreanDay(Date.now());
  const priced = BUILDER_PARTS.map((meta) => ({
    meta,
    part: parts[meta.key],
  })).filter(({ part }) => effectivePrice(part) > 0);
  const histories = priced.map(({ part }) => state.priceHistory[part.id]);
  const { rows, trend } = useMemo(() => {
    if (!histories.every((history) => history?.points)) return {};
    const records = priced.map(({ part }, index) => {
      const record = priceRecord(part, histories[index].points);
      return record.length
        ? record
        : [{ day: today, price: effectivePrice(part) }];
    });
    return {
      rows: priced.map((row, index) => ({
        ...row,
        trend: priceTrend(records[index], today),
      })),
      trend: buildTrend(records, today),
    };
  }, [parts, today, ...histories.map((history) => history?.points)]);
  if (!trend)
    return histories.some((history) => history?.error) ? null : (
      <div className="build-trend is-loading" aria-hidden="true" />
    );
  const verdict = priceVerdict(trend, today, true);
  const average = trend.missing === "few" ? null : trend.average;
  const label = `${title} 전체 부품의 날짜별 가격 합계`;
  return (
    <section className="build-trend" aria-label="전체 가격 추이">
      <h5>가격 추이</h5>
      <p className="build-trend-summary">
        부품 전체 합계 <b>{money(trend.now.price)}</b>
        {average ? (
          <>
            {" · "}평균 <b>{averageText(average)}</b>
          </>
        ) : null}
      </p>
      <header>
        <PriceVerdict verdict={verdict} />
        <Button
          className="build-trend-more"
          aria-haspopup="dialog"
          onClick={() => setOpen(true)}
        >
          <Icon name="trend" size={15} />
          자세히
        </Button>
      </header>
      <PriceChart
        points={trend.points}
        average={average}
        label={label}
        compact
      />
      <p>{verdict.reasons[0] || verdict.advice}</p>
      {open ? (
        <Dialog title={`${title} 가격 추이`} onClose={() => setOpen(false)}>
          <p className="build-trend-total">
            <strong>{money(trend.now.price)}</strong>
            <span>부품 {rows.length}개의 가격을 날짜별로 더했어요</span>
          </p>
          <PriceTrend trend={trend} today={today} label={label} whole />
          <PartPrices rows={rows} trend={trend} />
        </Dialog>
      ) : null}
    </section>
  );
}
