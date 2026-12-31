// Whether a price is a good one is said from recorded prices, and only when there are enough of them.
import { mock, test } from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { render } from "./jsx-support.js";
import {
  buildTrend,
  dayNumber,
  dayText,
  koreanDay,
  periodsOf,
  pointsWithin,
  priceOn,
  priceRecord,
  priceTrend,
  priceVerdict,
} from "../src/domain/priceTrend.js";
import {
  dayTicks,
  priceRange,
  priceTicks,
  shortPrice,
} from "../src/components/price/scales.js";
import { createAppStore } from "../src/state/store.js";
const { AppContext } = await import("../src/state/context.jsx");
const { default: PriceTrend } =
  await import("../src/components/price/PriceTrend.jsx");
const { default: PriceChart } =
  await import("../src/components/price/PriceChart.jsx");
const { default: BuildPriceTrend } =
  await import("../src/components/recommendation/BuildPriceTrend.jsx");
const { default: PartDetail } =
  await import("../src/components/manual/PartDetail.jsx");

const TODAY = dayNumber("2026-12-31");
/** A record from {days ago: price}. */
const record = (prices) =>
  Object.entries(prices)
    .map(([ago, price]) => ({ day: TODAY - ago, price }))
    .sort((a, b) => a.day - b.day);
const recorded = (prices) =>
  Object.entries(prices).map(([date, price]) => ({ date, price }));
const part = (price, seen, changes) => ({
  id: "danawa_gpu_1",
  name: "GeForce RTX 5070",
  price,
  price_status: "verified",
  price_checked_at: seen,
  url: "https://prod.danawa.com/info/?pcode=1",
  ...changes,
});
const levelOf = (prices) => priceTrend(record(prices), TODAY).level;
const near = (actual, expected) =>
  assert.ok(Math.abs(actual - expected) < 1e-6, `${actual} ≠ ${expected}`);

test("the price that is shown ends the record, on its day at the shops", () => {
  const history = recorded({ "2026-12-01": 100, "2026-12-30": 110 });
  assert.deepEqual(
    priceRecord(part(120, "2026-12-29T15:30:00Z"), history),
    record({ 30: 100, 1: 120 }),
  );
  assert.deepEqual(
    priceRecord(part(120, "2026-12-30T15:30:00Z"), history),
    record({ 30: 100, 1: 110, 0: 120 }),
  );
  assert.equal(koreanDay(Date.parse("2026-12-30T14:59:59Z")), TODAY - 1);
});

test("a price that no shop asked for is not part of the record", () => {
  const history = recorded({ "2026-12-01": 100 });
  for (const changes of [
    { price_status: "", price: null, base_price: 500 },
    { price_status: "", price_source: "catalog" },
    { price_checked_at: "" },
    { price: 0 },
  ])
    assert.deepEqual(
      priceRecord(part(500, "2026-12-30T03:00:00Z", changes), history),
      record({ 30: 100 }),
    );
  assert.deepEqual(priceRecord(part(null, ""), []), []);
});

test("an absurd offer is dropped, a lasting change is not", () => {
  const prices = (entries) =>
    priceRecord(part(null, ""), recorded(entries)).map(({ price }) => price);
  assert.deepEqual(
    prices({ "2026-09-01": 900, "2026-10-01": 200, "2026-11-01": 210 }),
    [200, 210],
  );
  assert.deepEqual(
    prices({ "2026-09-01": 200, "2026-10-01": 900, "2026-11-01": 210 }),
    [200, 210],
  );
  assert.deepEqual(
    prices({ "2026-09-01": 200, "2026-10-01": 400, "2026-11-01": 410 }),
    [200, 400, 410],
  );
  // The last one is what the product costs now.
  assert.deepEqual(prices({ "2026-09-01": 200, "2026-10-01": 900 }), [900]);
});

test("an offer of a few days neither bends the line nor counts for the average", () => {
  const points = priceRecord(
    part(null, ""),
    recorded({
      "2026-09-14": 1000,
      "2026-09-24": 800,
      "2026-09-25": 810,
      "2026-12-24": 1000,
      "2026-12-31": 1000,
    }),
  );
  assert.deepEqual(
    points.map(({ price, between, offer }) => [price, offer || between]),
    [
      [1000, undefined],
      [1000, true],
      [800, "low"],
      [810, "low"],
      [1000, true],
      [1000, undefined],
      [1000, undefined],
    ],
  );
  assert.equal(points[1].day, dayNumber("2026-09-23"));
  assert.equal(points[4].day, dayNumber("2026-09-26"));
  const trend = priceTrend(points, TODAY);
  assert.equal(trend.average, 1000);
  assert.deepEqual([trend.low.price, trend.level], [800, "usual"]);
  assert.equal(trend.days, 5);
});

test("a price that lasts longer than a week is a price and not an offer", () => {
  const points = priceRecord(
    part(null, ""),
    recorded({
      "2026-09-14": 1000,
      "2026-10-01": 800,
      "2026-10-09": 800,
      "2026-12-31": 1000,
    }),
  );
  assert.ok(points.every(({ offer, between }) => !offer && !between));
});

test("discounts for Seollal do not count for the average, a lasting change does", () => {
  const average = (prices) => {
    const points = priceRecord({}, recorded(prices));
    return priceTrend(points, points.at(-1).day).average;
  };
  const around = { "2027-01-05": 100, "2027-01-20": 100 };
  const sale = { "2027-01-26": 90, "2027-02-02": 88, "2027-02-08": 90 };
  near(average({ ...around, ...sale, "2027-02-20": 100 }), 100);
  // While the sale lasts, the price now is compared with the usual one.
  near(average({ ...around, ...sale }), 100);
  assert.ok(average({ ...around, ...sale, "2027-02-20": 90 }) < 97);
  assert.ok(average({ ...around, "2027-02-02": 98, "2027-02-20": 100 }) < 100);
  // The same prices in another month are ordinary ones.
  assert.ok(
    average({
      "2027-04-05": 100,
      "2027-04-20": 100,
      "2027-04-26": 90,
      "2027-05-02": 88,
      "2027-05-08": 90,
      "2027-05-20": 100,
    }) < 98,
  );
});
test("many prices of one week do not outweigh the other weeks", () => {
  // Each price stands for the days around it, up to a week on either side.
  near(priceTrend(record({ 100: 100, 0: 200 }), TODAY).average, 150);
  const often = { 100: 100, 60: 100, 3: 200, 2: 200, 1: 200, 0: 200 };
  const { average } = priceTrend(record(often), TODAY);
  near(average, ((8 + 15) * 100 + (8 + 3) * 200) / 34);
});

test("a price is judged by its distance from the average of six months", () => {
  assert.equal(levelOf({ 100: 100, 50: 100, 0: 90 }), "good");
  assert.equal(levelOf({ 100: 100, 50: 100, 0: 99 }), "usual");
  assert.equal(levelOf({ 100: 100, 50: 100, 0: 110 }), "high");
  // What it cost before that time does not count.
  const old = { 400: 300, 200: 300 };
  assert.equal(levelOf({ ...old, 100: 100, 50: 100, 0: 110 }), "high");
});

test("a short or an old record is not judged", () => {
  const missing = (prices) => priceTrend(record(prices), TODAY).missing;
  assert.equal(missing({ 100: 100, 0: 50 }), "few");
  assert.equal(missing({ 13: 100, 5: 100, 0: 50 }), "few");
  assert.equal(missing({ 14: 100, 5: 100, 0: 50 }), "");
  assert.equal(missing({ 100: 100, 50: 100, 7: 50 }), "");
  assert.equal(missing({ 100: 100, 50: 100, 8: 50 }), "old");
  assert.equal(priceTrend([], TODAY), null);
  assert.equal(levelOf({ 100: 100, 0: 50 }), "unknown");
  const words = (prices) =>
    priceVerdict(priceTrend(record(prices), TODAY), TODAY);
  assert.match(words({ 100: 100, 0: 50 }).advice, /확인한 날이 아직 2일/);
  assert.match(words({ 100: 100, 50: 100, 8: 50 }).advice, /8일이 지났어요/);
  assert.deepEqual(words({ 100: 100, 0: 50 }).reasons, []);
});

test("a build costs what its parts cost on each day, and on average", () => {
  const trend = buildTrend(
    [record({ 100: 700, 50: 700, 0: 600 }), record({ 100: 300, 0: 300 })],
    TODAY,
  );
  assert.deepEqual(
    trend.points.map(({ day, price }) => [TODAY - day, price]),
    [
      [100, 1000],
      [50, 1000],
      [0, 900],
    ],
  );
  near(
    trend.average,
    priceTrend(record({ 100: 700, 50: 700, 0: 600 }), TODAY).average + 300,
  );
  // The second part was seen on two days only and is a third of the price.
  assert.equal(trend.missing, "few");
  assert.equal(buildTrend([], TODAY), null);
  assert.equal(buildTrend([[], []], TODAY), null);
});

test("the prices of a build are judged by a smaller margin than those of a part", () => {
  const prices = { 100: 1000, 50: 1000, 0: 950 };
  assert.equal(levelOf(prices), "usual");
  assert.equal(buildTrend([record(prices)], TODAY).level, "good");
});

test("the line of a build begins when most of its price is known", () => {
  const start = (...records) =>
    TODAY - buildTrend(records.map(record), TODAY).points[0].day;
  assert.equal(start({ 100: 800, 0: 800 }, { 20: 200, 0: 200 }), 100);
  assert.equal(start({ 100: 700, 0: 700 }, { 20: 300, 0: 300 }), 20);
});

test("a build is judged only if most of its price can be", () => {
  const long = (price) => record({ 100: price, 50: price, 0: price });
  const missing = (...records) => buildTrend(records, TODAY).missing;
  assert.equal(missing(long(800), record({ 0: 200 })), "");
  assert.equal(missing(long(700), record({ 0: 300 })), "few");
  assert.equal(missing(long(700), record({ 90: 300, 60: 300, 9: 300 })), "old");
});

test("a build is marked as estimated while its parts mostly are", () => {
  const estimated = record({ 100: 800, 50: 800 }).map((point) => ({
    ...point,
    estimated: true,
  }));
  const trend = buildTrend(
    [
      [...estimated, ...record({ 0: 800 })],
      record({ 100: 200, 50: 200, 0: 200 }),
    ],
    TODAY,
  );
  assert.deepEqual(
    trend.points.map((point) => point.estimated),
    [true, true, false],
  );
  assert.equal(trend.estimated, true);
});

test("a period begins on the line, even between two prices", () => {
  const points = record({ 100: 100, 60: 200, 0: 300 });
  assert.equal(priceOn(points, TODAY - 80), 150);
  assert.equal(priceOn(points, TODAY - 200), 100);
  assert.deepEqual(
    periodsOf(points).map(({ label }) => label),
    ["1개월", "3개월", "전체"],
  );
  const cut = pointsWithin(points, 30);
  assert.deepEqual(
    cut.map(({ day, price, between }) => [TODAY - day, price, between]),
    [
      [30, 250, true],
      [0, 300, undefined],
    ],
  );
  assert.deepEqual(pointsWithin(points, 60), points.slice(1));
  assert.deepEqual(pointsWithin(points, Infinity), points);
  const single = record({ 0: 100 });
  assert.deepEqual(
    periodsOf(single).map(({ label }) => label),
    ["전체"],
  );
});

test("the verdict names the numbers behind it", () => {
  const verdict = (prices) =>
    priceVerdict(priceTrend(record(prices), TODAY), TODAY);
  const good = verdict({ 100: 110000, 50: 110000, 0: 90000 });
  assert.equal(good.title, "지금 사기 좋은 가격");
  assert.deepEqual(good.reasons, [
    "9월 22일 이후 평균 ₩104,800보다 14.2% 싸요",
    "9월 22일 이후 가장 싼 가격이에요",
    "11월 11일보다 ₩20,000 내렸어요",
  ]);
  const high = verdict({ 170: 90000, 50: 90000, 0: 110000 });
  assert.equal(high.title, "지금은 비싼 편");
  assert.match(high.reasons[0], /^최근 6개월 평균 .* 비싸요$/);
  assert.match(high.reasons[1], /가장 비싼 가격/);
  const usual = verdict({ 100: 100000, 50: 100000, 0: 100000 });
  assert.equal(usual.title, "평소와 비슷한 가격");
  assert.deepEqual(usual.reasons, [
    "9월 22일 이후 평균 ₩100,000과 거의 같아요",
  ]);
  assert.equal(dayText(dayNumber("2025-03-01"), TODAY), "2025년 3월 1일");
});

test("the axes are round, inside the chart and calm for small changes", () => {
  const [low, high] = priceRange([1000, 1001]);
  assert.ok(low < 1000 && high > 1001 && high - low >= 60);
  assert.deepEqual(priceTicks([95, 412], 3), [200, 400]);
  assert.deepEqual(
    priceTicks([655000, 731000], 4),
    [660000, 680000, 700000, 720000],
  );
  assert.deepEqual(
    [9900, 65400, 729000, 2345678, 12345678].map((price) => shortPrice(price)),
    ["9,900", "6.54만", "72.9만", "234.6만", "1,235만"],
  );
  const texts = (from, to, count) =>
    dayTicks(dayNumber(from), dayNumber(to), count).map(({ text }) => text);
  assert.deepEqual(texts("2026-12-01", "2026-12-31", 4), [
    "12.1",
    "12.11",
    "12.21",
    "12.31",
  ]);
  assert.deepEqual(texts("2026-09-14", "2027-02-10", 5), [
    "10월",
    "11월",
    "12월",
    "2027년 1월",
    "2월",
  ]);
  assert.deepEqual(texts("2026-12-31", "2026-12-31", 5), ["12.31"]);
});

const trendOf = (prices) => priceTrend(record(prices), TODAY);

test("the trend of a part shows its verdict, its range and every price in a table", () => {
  const html = render(PriceTrend, {
    trend: trendOf({ 100: 110000, 50: 120000, 0: 90000 }),
    today: TODAY,
    label: "RTX 5070의 날짜별 가격",
  });
  assert.match(html, /지금 사기 좋은 가격/);
  assert.match(html, /최고 · 11월 11일/);
  assert.match(html, /9월 22일보다 <strong>▼ ₩20,000 \(18\.2%\)/);
  assert.equal(html.match(/<tr>/g).length, 4);
  assert.match(html, /aria-label="RTX 5070의 날짜별 가격"/);
  assert.doesNotMatch(html, /추정|NaN|Infinity|undefined/);
});

test("estimated prices are called that wherever they are shown", () => {
  const points = record({ 100: 110000, 50: 120000, 0: 90000 });
  points[0].estimated = points[1].estimated = true;
  const html = render(PriceTrend, {
    trend: priceTrend(points, TODAY),
    today: TODAY,
    label: "x",
  });
  assert.match(html, /이전 가격은 같은 모델의 가격 변화로 추정했어요/);
  assert.equal(html.match(/ \(추정\)/g).length, 2);
  assert.match(html, /▼ 약 ₩20,000/);
});

test("a single price is shown without a comparison", () => {
  const html = render(PriceTrend, {
    trend: trendOf({ 0: 90000 }),
    today: TODAY,
    label: "x",
  });
  assert.match(html, /아직 판단하기 일러요/);
  assert.doesNotMatch(html, /평균 [\d₩]|price-scale|NaN|Infinity/);
  assert.match(html, /aria-valuetext="12월 31일 ₩90,000"/);
});

test("the lowest and the highest price are only named where the line shows them", () => {
  const names = (points) => {
    const html = render(PriceChart, { points, average: 100000, label: "x" });
    return ["최고", "최저"].filter((name) => html.includes(name + " ₩"));
  };
  const points = record({ 90: 80000, 10: 100000, 5: 104000, 0: 102000 });
  assert.deepEqual(names(points), ["최고", "최저"]);
  // The last month begins on the way up from a lower price.
  assert.deepEqual(names(pointsWithin(points, 30)), ["최고"]);
});

test("prices of parts are asked for once and stay while they are asked for again", async () => {
  const requests = [];
  const waiting = [];
  const store = createAppStore({
    fetch: (url, { body }) => {
      requests.push({ url: String(url), ...JSON.parse(body) });
      return new Promise((resolve, reject) => {
        waiting.push({
          answer: (results) =>
            resolve({ ok: true, json: async () => ({ results }) }),
          fail: () => reject(new TypeError("network")),
        });
      });
    },
  });
  const known = () => store.getState().priceHistory;
  const parts = [
    {
      part: { id: "a", url: "https://prod.danawa.com/info/?pcode=1" },
      type: "gpu",
    },
    { part: { id: "b" }, type: "cpu" },
    {
      part: { id: "a", url: "https://prod.danawa.com/info/?pcode=1" },
      type: "gpu",
    },
    { part: null, type: "ram" },
  ];
  await store.loadPriceHistory([]);
  assert.equal(requests.length, 0);

  const first = store.loadPriceHistory(parts);
  store.loadPriceHistory(parts);
  assert.equal(requests.length, 1);
  assert.match(requests[0].url, /\/api\/price-history$/);
  assert.deepEqual(requests[0].items, [
    { id: "a", type: "gpu", url: "https://prod.danawa.com/info/?pcode=1" },
    { id: "b", type: "cpu", url: "" },
  ]);
  assert.deepEqual(known().a, { loading: true, error: "" });
  const points = [{ date: "2026-12-31", price: 5 }];
  waiting[0].answer([{ id: "a", points }]);
  await first;
  assert.deepEqual(known().a, { points, loading: false, error: "" });
  assert.deepEqual(known().b.points, []);

  const second = store.loadPriceHistory(parts.slice(0, 1));
  assert.deepEqual(known().a, { points, loading: true, error: "" });
  waiting[1].fail();
  await second;
  assert.equal(known().a.points, points);
  assert.ok(known().a.error);
});

const build = {
  gpu: part(900000, "2026-12-31T01:00:00Z"),
  cpu: part(300000, "2026-12-31T01:00:00Z", {
    id: "danawa_cpu_2",
    name: "Ryzen 5 7600",
  }),
  software: { id: "software_none", name: "선택 안 함", price: 0 },
};
function withHistory(priceHistory, component, props) {
  const store = createAppStore({ fetch: async () => assert.fail("request") });
  store.update({ priceHistory });
  return renderToStaticMarkup(
    React.createElement(
      AppContext.Provider,
      { value: store },
      React.createElement(component, props),
    ),
  );
}

test("a recommended build shows the added up prices of all its parts", (context) => {
  mock.timers.enable({
    apis: ["Date"],
    now: Date.parse("2026-12-31T03:00:00Z"),
  });
  context.after(() => mock.timers.reset());
  const show = (priceHistory) =>
    withHistory(priceHistory, BuildPriceTrend, {
      title: "가성비 추천",
      parts: build,
    });
  const points = (price) =>
    recorded({ "2026-09-14": price, "2026-11-01": price });
  const html = show({
    danawa_gpu_1: { points: points(1000000) },
    danawa_cpu_2: { points: points(330000) },
  });
  assert.match(html, /aria-label="전체 가격 추이"/);
  assert.match(html, /<h5>가격 추이<\/h5>/);
  assert.match(
    html,
    /부품 전체 합계 <b>₩1,200,000<\/b> · 평균 <b>₩[\d,]+<\/b>/,
  );
  assert.match(html, /지금 사기 좋은 가격/);
  assert.match(html, /9월 14일 이후 평균 ₩[\d,]+보다 [\d.]+% 싸요/);
  assert.match(html, /aria-valuetext="12월 31일 ₩1,200,000, 평균보다/);
  assert.doesNotMatch(html, /<dialog|NaN/);

  // Nothing is claimed before all prices have arrived, and nothing if they do not.
  const half = { danawa_gpu_1: { points: points(1000000) } };
  assert.match(show(half), /^<div class="build-trend is-loading"/);
  assert.equal(show({ ...half, danawa_cpu_2: { error: "오류" } }), "");
});

test("the details of a part lead with its price and say when there is no record", () => {
  const show = (item, history) =>
    withHistory({ [item.id]: history }, PartDetail, {
      part: item,
      type: "gpu",
      selected: false,
      onClose() {},
    });
  const priced = show(build.gpu, { points: [] });
  assert.match(priced, /₩900,000/);
  assert.match(priced, /다나와에서 보기/);
  assert.match(priced, /아직 판단하기 일러요/);
  const unpriced = part(null, "", { price_status: "" });
  assert.match(
    show(unpriced, { points: [] }),
    /아직 이 제품의 가격 기록이 없어요/,
  );
  assert.match(show(unpriced, undefined), /가격 기록 불러오는 중/);
  assert.match(show(unpriced, { error: "오류" }), /다시 시도/);
});
