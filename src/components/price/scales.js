import { dayParts } from "../../domain/priceTrend.js";

/** The range of the price axis. It covers at least 6 % of the price, so that small changes look small. */
export function priceRange(prices) {
  const low = Math.min(...prices);
  const high = Math.max(...prices);
  const space = Math.max((high - low) * 0.1, (high * 0.06 - (high - low)) / 2);
  return [low - space, high + space];
}

/** Round prices that divide a range evenly. */
export function priceTicks([low, high], count) {
  const wanted = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(wanted));
  const step = [1, 2, 2.5, 5, 10]
    .map((factor) => factor * power)
    .find((size) => size >= wanted);
  const first = Math.ceil(low / step);
  return Array.from(
    { length: Math.max(0, Math.floor(high / step) - first + 1) },
    (_, index) => (first + index) * step,
  );
}

/** A price as short as an axis needs it: 92.5만. */
export function shortPrice(
  price,
  digits = price < 1e5 ? 2 : price < 1e7 ? 1 : 0,
) {
  return price < 10000
    ? Math.round(price).toLocaleString("ko-KR")
    : (price / 10000).toLocaleString("ko-KR", {
        maximumFractionDigits: digits,
      }) + "만";
}

/** The first days of months in a long period, evenly spread days in a short one. */
export function dayTicks(start, end, count) {
  const days = Array.from({ length: end - start }, (_, i) => start + 1 + i);
  const months = days.filter((day) => dayParts(day).date === 1);
  if (months.length >= 2) {
    const step = Math.ceil(months.length / count);
    return months
      .filter((_, index) => (months.length - 1 - index) % step === 0)
      .map((day) => {
        const { year, month } = dayParts(day);
        return { day, text: `${month === 1 ? `${year}년 ` : ""}${month}월` };
      });
  }
  const steps = Math.min(count - 1, end - start);
  return Array.from({ length: steps + 1 }, (_, index) => {
    const day =
      start + (steps ? Math.round((index * (end - start)) / steps) : 0);
    const { month, date } = dayParts(day);
    return { day, text: `${month}.${date}` };
  });
}
