/**
 * What the recorded prices of a part, or of a whole build, say about its price now.
 *
 * A record is a list of {day, price}, the oldest first. A point is `estimated`
 * where other products of the same model stand in for this one, an `offer`
 * ("low" or "high") if its price was gone the next time, and `between` if no
 * price was seen on that day at all: such a point only shapes the line.
 */
import { effectivePrice, money, priceProvenance } from "./prices.js";

const DAY = 24 * 60 * 60 * 1000;
const KOREA = 9 * 60 * 60 * 1000;
/** Prices are judged against the last six months, whichever period is shown. */
const JUDGED_DAYS = 182;
// The server continues shorter records with the prices of the same model.
const NEEDED_PRICES = 3;
const NEEDED_DAYS = 14;
/** A price that is gone within a week was an offer, or a gap in the stock. */
const OFFER_DAYS = 7;
/** Seollal (설날) in Korea, where it can be a day later than in China. Add the next years in time. */
const SEOLLAL = [
  "2026-02-17",
  "2027-02-07",
  "2028-01-27",
  "2029-02-13",
  "2030-02-03",
  "2031-01-23",
  "2032-02-11",
  "2033-01-31",
  "2034-02-19",
  "2035-02-08",
];
/** The shops lower their prices from two weeks before the holiday until it ends. */
const SALE_DAYS_BEFORE = 14;
const SALE_DAYS_AFTER = 3;
/** How far below the prices around the holiday a price is a discount. */
const SALE_DISCOUNT = 0.03;
/** After a week without a new price, nothing is said about buying now. */
const MAX_AGE_DAYS = 7;
/** How far from its average a price is cheap or expensive. The prices of several parts even out. */
const PART_MARGIN = 0.05;
const BUILD_MARGIN = 0.03;
/** The share of a build's price that has to be known for its trend to mean something. */
const NEEDED_SHARE = 0.8;

const PERIODS = [
  { value: "1m", label: "1개월", days: 30 },
  { value: "3m", label: "3개월", days: 91 },
  { value: "6m", label: "6개월", days: JUDGED_DAYS },
  { value: "1y", label: "1년", days: 365 },
];
const WHOLE_PERIOD = { value: "all", label: "전체", days: Infinity };

const sum = (values) => values.reduce((total, value) => total + value, 0);
const distance = (price, other) => Math.abs(Math.log(price / other));

export const dayNumber = (date) => Date.parse(date + "T00:00:00Z") / DAY;
/** Days are counted as they are at the shops, wherever the browser is. */
export const koreanDay = (time) => Math.floor((time + KOREA) / DAY);
export function dayParts(day) {
  const date = new Date(day * DAY);
  return {
    year: date.getUTCFullYear(),
    month: date.getUTCMonth() + 1,
    date: date.getUTCDate(),
  };
}
/** A date; its year is left out if that is the one of the reference day. */
export function dayText(day, reference = day) {
  const { year, month, date } = dayParts(day);
  return `${year === dayParts(reference).year ? "" : `${year}년 `}${month}월 ${date}일`;
}

export const percentText = (ratio) => `${Math.abs(ratio * 100).toFixed(1)}%`;
export const averageText = (price) => money(Math.round(price / 100) * 100);

/** The price on a day; between two known prices it is taken to change evenly. */
export function priceOn(points, day) {
  const next = points.findIndex((point) => point.day >= day);
  if (next === -1) return points.at(-1).price;
  if (next === 0 || points[next].day === day) return points[next].price;
  const from = points[next - 1];
  const to = points[next];
  return (
    from.price +
    ((to.price - from.price) * (day - from.day)) / (to.day - from.day)
  );
}

/** How far a price lies above or below both of its neighbours; 0 if it is between them. */
const standsOut = (price, before, after) =>
  (price - before) * (price - after) > 0
    ? Math.min(distance(price, before), distance(price, after))
    : 0;
/** When a product is almost sold out, one absurd offer can stay in the list for a while. */
const withoutAbsurdPrices = (points) =>
  points.filter(({ price }, index) => {
    const before = points[index - 1]?.price;
    const after = points[index + 1]?.price;
    if (!after) return true;
    // The first one is compared with the next two: its neighbour can be the absurd one.
    if (!before)
      return points
        .slice(1, 3)
        .some((next) => distance(price, next.price) < Math.log(3));
    return standsOut(price, before, after) < Math.log(1.6);
  });
/** The last point of an offer that starts here: for a few days the price leaves the usual one and then returns. */
function offerEnd(points, start) {
  const before = points[start - 1];
  for (
    let end = start;
    before &&
    points[end + 1] &&
    points[end].day - points[start].day < OFFER_DAYS;
    end += 1
  ) {
    const after = points[end + 1];
    if (
      distance(before.price, after.price) <= 0.1 &&
      points
        .slice(start, end + 1)
        .every(
          ({ price }) => standsOut(price, before.price, after.price) >= 0.12,
        )
    )
      return end;
  }
  return -1;
}
/** An offer of a few days says nothing about the weeks without a price next to it. */
function withShortOffers(points) {
  const result = [];
  for (let index = 0; index < points.length; index += 1) {
    const end = offerEnd(points, index);
    if (end < 0) {
      result.push(points[index]);
      continue;
    }
    const before = points[index - 1];
    const after = points[end + 1];
    const usual = (day) => ({
      day,
      price: Math.round(priceOn([before, after], day)),
      between: true,
    });
    if (points[index].day - before.day > 1)
      result.push(usual(points[index].day - 1));
    for (const point of points.slice(index, end + 1))
      result.push({
        ...point,
        offer: point.price < before.price ? "low" : "high",
      });
    if (after.day - points[end].day > 1)
      result.push(usual(points[end].day + 1));
    index = end;
  }
  return result;
}

/** Mark the discounts for Seollal, however long they last: they say nothing about the usual price. */
function withSeollalSales(points) {
  let result = points;
  for (const holiday of SEOLLAL.map(dayNumber)) {
    const start = holiday - SALE_DAYS_BEFORE;
    const end = holiday + SALE_DAYS_AFTER;
    const usual = [
      points.filter(({ day, offer }) => day < start && !offer).at(-1),
      points.find(({ day, offer }) => day > end && !offer),
    ].filter(Boolean);
    if (!usual.length) continue;
    // A price that stays low after the holiday is a lasting change and not a discount.
    const limit =
      Math.min(...usual.map(({ price }) => price)) * (1 - SALE_DISCOUNT);
    result = result.map((point) =>
      point.day >= start && point.day <= end && point.price <= limit
        ? { ...point, offer: "low" }
        : point,
    );
  }
  return result;
}

/** Join the recorded prices of a part with the price that is shown for it, which ends the record. */
export function priceRecord(part, recorded = []) {
  const points = recorded.map(({ date, price, estimated }) => ({
    day: dayNumber(date),
    price,
    ...(estimated ? { estimated } : {}),
  }));
  const price = effectivePrice(part);
  const seen = Date.parse(
    part?.price_checked_at || part?.scraped_at || part?.checked_at || "",
  );
  const { status } = priceProvenance(part);
  const quoted = ["verified", "cached", "stale"].includes(status);
  const day = koreanDay(seen);
  return withSeollalSales(
    withShortOffers(
      withoutAbsurdPrices(
        quoted && price > 0 && Number.isFinite(seen)
          ? [...points.filter((point) => point.day < day), { day, price }]
          : points,
      ),
    ),
  );
}

/** The average price; each one stands for the days around it, up to a week on either side. */
function averagePrice(points) {
  const daysTo = (point, neighbour) =>
    neighbour ? Math.min(7, (Math.abs(neighbour.day - point.day) - 1) / 2) : 0;
  const onlyOffers = points.every(({ offer }) => offer);
  const weights = points.map((point, index) =>
    point.offer && !onlyOffers
      ? 0
      : 1 + daysTo(point, points[index - 1]) + daysTo(point, points[index + 1]),
  );
  return (
    sum(points.map(({ price }, index) => price * weights[index])) / sum(weights)
  );
}

const lowest = (points) =>
  points.reduce((best, point) => (point.price < best.price ? point : best));
const highest = (points) =>
  points.reduce((best, point) => (point.price > best.price ? point : best));

function judged(points, { average, margin, missing }) {
  const now = points.at(-1);
  const recent = points.filter(({ day }) => day > now.day - JUDGED_DAYS);
  const seen = recent.filter(({ between }) => !between);
  const before = seen
    .filter(
      ({ day, estimated, offer }) => day <= now.day - 7 && !estimated && !offer,
    )
    .at(-1);
  const difference = now.price / average - 1;
  return {
    points,
    now,
    average,
    difference,
    low: lowest(seen),
    high: highest(seen),
    since: seen[0].day,
    days: seen.length,
    estimated: seen.some(({ estimated }) => estimated),
    move: before
      ? { from: before.day, amount: now.price - before.price }
      : null,
    missing,
    level: missing
      ? "unknown"
      : difference <= -margin
        ? "good"
        : difference >= margin
          ? "high"
          : "usual",
  };
}

/** Compare the last price of a record with the ones before it; null without any price. */
export function priceTrend(points, today) {
  if (!points.length) return null;
  const now = points.at(-1);
  const recent = points.filter(({ day }) => day > now.day - JUDGED_DAYS);
  return judged(points, {
    average: averagePrice(recent),
    margin: PART_MARGIN,
    missing:
      today - now.day > MAX_AGE_DAYS
        ? "old"
        : recent.length < NEEDED_PRICES || now.day - recent[0].day < NEEDED_DAYS
          ? "few"
          : "",
  });
}

/** Add up the prices of the parts of a build, day by day, and their averages. */
export function buildTrend(records, today) {
  const parts = records
    .map((points) => priceTrend(points, today))
    .filter(Boolean);
  if (!parts.length) return null;
  const total = sum(parts.map(({ now }) => now.price));
  const shareOf = (counted) =>
    sum(parts.filter(counted).map(({ now }) => now.price)) / total;
  const recordedFrom = new Map(
    parts.map((part) => [
      part,
      part.points.find(({ estimated }) => !estimated).day,
    ]),
  );
  const days = [
    ...new Set(parts.flatMap(({ points }) => points.map(({ day }) => day))),
  ].sort((a, b) => a - b);
  const start = days.find(
    (day) => shareOf(({ points }) => points[0].day <= day) >= NEEDED_SHARE,
  );
  const points = days
    .filter((day) => day >= start)
    .map((day) => {
      const seen = parts.flatMap(({ points }) =>
        points.filter((point) => point.day === day),
      );
      return {
        day,
        price: Math.round(sum(parts.map(({ points }) => priceOn(points, day)))),
        estimated:
          shareOf((part) => recordedFrom.get(part) <= day) < NEEDED_SHARE,
        between: seen.every(({ between }) => between),
        offer: seen.find(({ offer }) => offer)?.offer,
      };
    });
  return judged(points, {
    average: sum(parts.map(({ average }) => average)),
    margin: BUILD_MARGIN,
    missing:
      shareOf(({ missing }) => !missing) >= NEEDED_SHARE
        ? ""
        : shareOf(({ missing }) => missing === "old") > 1 - NEEDED_SHARE
          ? "old"
          : "few",
  });
}

/** The periods worth choosing between: a longer one than the record would show the same again. */
export function periodsOf(points) {
  const known = points.at(-1).day - points[0].day;
  return [...PERIODS.filter(({ days }) => days < known), WHOLE_PERIOD];
}
/** Cut a record to its last days. A period that begins between two prices starts with one in between. */
export function pointsWithin(points, days) {
  const start = points.at(-1).day - days;
  const inside = points.filter(({ day }) => day >= start);
  return inside.length < points.length && inside[0].day > start
    ? [
        {
          day: start,
          price: Math.round(priceOn(points, start)),
          between: true,
          estimated: inside[0].estimated,
        },
        ...inside,
      ]
    : inside;
}

const VERDICTS = {
  good: {
    title: "지금 사기 좋은 가격",
    advice: "평소보다 싸게 살 수 있는 때예요.",
  },
  usual: {
    title: "평소와 비슷한 가격",
    advice: "필요한 때에 사도 괜찮아요.",
  },
  high: {
    title: "지금은 비싼 편",
    advice: "급하지 않다면 조금 더 지켜보세요.",
  },
  unknown: { title: "아직 판단하기 일러요" },
};
/** What sets the price of a day apart from the others. */
export const pointNote = ({ estimated, offer }) =>
  estimated
    ? " (추정)"
    : offer
      ? offer === "low"
        ? " (일시 특가)"
        : " (일시 상승)"
      : "";
/** What the prices are compared with: the last six months, once the record is that long. */
const periodName = (trend) =>
  trend.now.day - trend.since > JUDGED_DAYS - 30
    ? "최근 6개월"
    : `${dayText(trend.since, trend.now.day)} 이후`;
const missingAdvice = ({ missing, now, days }, today, whole) =>
  missing === "old"
    ? `가격을 확인한 지 ${today - now.day}일이 지났어요. 제품을 다시 검색하면 최신 가격으로 비교해요.`
    : whole
      ? "가격 기록이 짧은 부품이 있어요. 기록이 더 쌓이면 알려드릴게요."
      : `가격을 확인한 날이 아직 ${days}일뿐이에요. 기록이 더 쌓이면 알려드릴게요.`;
/** Put the comparison into words: a title, advice, and the numbers behind them. */
export function priceVerdict(trend, today, whole = false) {
  const { level, difference, average, now, low, high, move } = trend;
  const verdict = { level, ...VERDICTS[level], reasons: [] };
  if (level === "unknown")
    return { ...verdict, advice: missingAdvice(trend, today, whole) };
  const period = periodName(trend);
  verdict.reasons.push(
    Math.abs(difference) < 0.005
      ? `${period} 평균 ${averageText(average)}과 거의 같아요`
      : `${period} 평균 ${averageText(average)}보다 ${percentText(difference)} ${difference < 0 ? "싸요" : "비싸요"}`,
  );
  if (high.price > low.price * 1.02 && now.price === low.price)
    verdict.reasons.push(`${period} 가장 싼 가격이에요`);
  else if (high.price > low.price * 1.02 && now.price === high.price)
    verdict.reasons.push(`${period} 가장 비싼 가격이에요`);
  if (move && Math.abs(move.amount) >= now.price * 0.01)
    verdict.reasons.push(
      `${dayText(move.from, now.day)}보다 ${money(Math.abs(move.amount))} ${move.amount < 0 ? "내렸어요" : "올랐어요"}`,
    );
  return verdict;
}
