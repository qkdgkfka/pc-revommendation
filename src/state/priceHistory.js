import { errorMessage, runRequest } from "./requests.js";

const MAX_URL_LENGTH = 2000;
/** Load what parts have cost on earlier days. Known prices stay while they are loaded again. */
export function createPriceHistory({
  getState,
  publish,
  requests,
  json,
  timeout,
}) {
  /** The parts are given as {part, type}. */
  function loadPriceHistory(parts) {
    const items = [
      ...new Map(
        parts
          .filter(({ part }) => part?.id)
          .map(({ part, type }) => [
            part.id,
            {
              id: part.id,
              type,
              url: String(part.url || "").slice(0, MAX_URL_LENGTH),
            },
          ]),
      ).values(),
    ];
    if (!items.length) return Promise.resolve();
    const key = JSON.stringify(items);
    const settle = (result) => {
      const { priceHistory } = getState();
      const changed = items.map(({ id }) => [
        id,
        { ...priceHistory[id], loading: false, error: "", ...result(id) },
      ]);
      publish({
        priceHistory: { ...priceHistory, ...Object.fromEntries(changed) },
      });
    };
    // Different parts can be looked at together, so no request replaces another.
    const entry = requests.start(
      "priceHistory:" + key,
      key,
      (signal) => json("/api/price-history", signal, { items }),
      timeout ?? 10000,
    );
    return runRequest(entry, {
      onStart: () => settle(() => ({ loading: true })),
      onSuccess: ({ results }) => {
        const points = new Map(
          (results || []).map((result) => [result.id, result.points]),
        );
        settle((id) => ({ points: points.get(id) || [] }));
      },
      onError: (error) => settle(() => ({ error: errorMessage(error) })),
    });
  }
  return { loadPriceHistory };
}
