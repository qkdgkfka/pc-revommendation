import { withPartType } from "../domain/parts.js";
import {
  effectivePrice,
  priceProvenance,
  withPriceObservation,
} from "../domain/prices.js";
import { runRequest } from "./requests.js";

const KNOWN_PRICES = ["verified", "cached", "stale"];
const FPS_PARTS = ["cpu", "gpu", "ram"];

/** The parts of the visitor's own build. */
export function createBuildSelection({
  getState,
  publish,
  domain,
  requests,
  json,
  cancelFps,
  timeout = 20000,
}) {
  const pin = (pinned, type, part) => ({
    ...pinned,
    [type]: { ...pinned[type], [part.id]: part },
  });

  function change(type, part) {
    if (FPS_PARTS.includes(type)) cancelFps();
    requests.cancel("prices");
    const { selected, pinned } = getState();
    publish({
      selected: { ...selected, [type]: part },
      ...(part && { pinned: pin(pinned, type, part) }),
    });
    void refreshSelectedPrices();
  }

  function selectProduct(type, partOrId) {
    const part =
      typeof partOrId === "string"
        ? domain().findPartById(type, partOrId)
        : withPartType([partOrId], type)[0];
    if (part) change(type, part);
  }

  const clearProduct = (type) => change(type, null);

  function clearBuild() {
    cancelFps();
    requests.cancel("prices");
    publish({ selected: {} });
  }

  /** Look up the prices of the selected parts that no shop has confirmed. */
  function refreshSelectedPrices() {
    const { selected, csGpuMakers, productSource } = getState();
    const items = Object.entries(selected)
      .filter(
        ([, part]) =>
          part &&
          !KNOWN_PRICES.includes(priceProvenance(part).status) &&
          effectivePrice(part) !== 0,
      )
      .map(([type, part]) => ({
        id: part.id,
        type,
        name: part.name,
        base_price: part.base_price ?? part.price ?? null,
      }));
    if (!items.length) return Promise.resolve();
    const payload = { items, gpu_brands: csGpuMakers, source: productSource };
    const entry = requests.start(
      "prices",
      JSON.stringify(payload),
      (signal) => json("/api/price-lookup", signal, payload),
      timeout,
    );
    return runRequest(entry, {
      onSuccess: (data) => {
        const selected = { ...getState().selected };
        let { pinned } = getState();
        for (const result of data.results || []) {
          const type = Object.keys(selected).find(
            (key) => selected[key]?.id === result.id,
          );
          if (!type) continue;
          selected[type] = withPriceObservation(selected[type], result);
          pinned = pin(pinned, type, selected[type]);
        }
        publish({ selected, pinned });
      },
    });
  }

  return { selectProduct, clearProduct, clearBuild, refreshSelectedPrices };
}
