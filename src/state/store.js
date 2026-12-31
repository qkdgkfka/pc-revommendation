import { createBuilderDomain } from "../domain/builder.js";
import { createBuildSelection } from "./buildSelection.js";
import { catalogPatch } from "./catalog.js";
import { createFpsCalculator } from "./fpsCalculator.js";
import {
  gameCategoryFor,
  initialState,
  recommendationDefaults,
} from "./initialState.js";
import { createManualFps } from "./manualFps.js";
import { createPartsCheck } from "./partsCheck.js";
import { createPriceHistory } from "./priceHistory.js";
import { createProductBrowser } from "./productBrowser.js";
import { createRecommendations } from "./recommendations.js";
import {
  createJsonClient,
  createRequestManager,
  errorMessage,
  runRequest,
  settled,
} from "./requests.js";

const CATALOG_TIMEOUT = 5000;
// A change of one of these ends the requests that were made for the earlier choice.
const PRODUCT_CHOICES = [
  "productQuery",
  "productSource",
  "productSort",
  "builderFilters",
];
const FPS_CHOICES = ["csGame", "csRes", "csMode", "refresh"];
const RECOMMENDATION_CHOICES = Object.keys(recommendationDefaults);
// The product list is worked out from these.
const DOMAIN_KEYS = [
  ...PRODUCT_CHOICES,
  ...["browse", "builderPart", "catalogs", "pinned", "productFacets"],
];

export function createAppStore(options = {}) {
  const listeners = new Set();
  const requests = createRequestManager();
  const fetcher = options.fetch || ((...args) => globalThis.fetch(...args));
  const json = createJsonClient(fetcher, options.baseUrl);
  let state = initialState(options.catalogs);
  const getState = () => state;

  let domainState, builderDomain;
  function domain() {
    if (DOMAIN_KEYS.some((key) => domainState?.[key] !== state[key])) {
      domainState = state;
      builderDomain = createBuilderDomain(state);
    }
    return builderDomain;
  }

  function publish(patch) {
    if (Object.keys(patch).every((key) => Object.is(state[key], patch[key])))
      return;
    state = { ...state, ...patch };
    listeners.forEach((listener) => listener());
  }

  function stopLoadingProducts(browse) {
    const stopped = { ...browse };
    for (const [type, list] of Object.entries(state.browse))
      if (list.loading) {
        requests.cancel(`products:${type}`);
        stopped[type] = { ...list, loading: false };
      }
    return stopped;
  }

  /** Take over choices of the visitor. */
  function update(patch) {
    const changes = Object.fromEntries(
      Object.entries(patch).filter(
        ([key, value]) => !Object.is(state[key], value),
      ),
    );
    const affects = (choices) => choices.some((key) => key in changes);
    if (
      affects(PRODUCT_CHOICES) &&
      Object.values(state.browse).some(({ loading }) => loading)
    )
      changes.browse = stopLoadingProducts(changes.browse || state.browse);
    if (affects(FPS_CHOICES)) {
      requests.cancel("fps");
      if (state.fps.loading) changes.fps = { ...state.fps, loading: false };
    }
    if (affects(RECOMMENDATION_CHOICES) && state.recommendation.loading) {
      requests.cancel("recommendation");
      changes.recommendation = settled({
        error: "요청을 취소했습니다.",
        kind: "cancelled",
      });
    }
    publish(changes);
  }

  function loadCatalog() {
    const entry = requests.start(
      "catalog",
      "compact",
      (signal) => json("/api/catalog?compact=1", signal),
      CATALOG_TIMEOUT,
    );
    return runRequest(entry, {
      onSuccess: (data) => publish(catalogPatch(data, state)),
      onError: (error) => publish({ catalogError: errorMessage(error) }),
    });
  }

  function chooseGameCategory(category, manual = false) {
    const first = state.games.find(
      ({ id }) => gameCategoryFor(id, state.games) === category,
    )?.id;
    update(
      manual
        ? { csGameCategory: category, csGame: first || state.csGame }
        : { gameCategory: category, game: first || state.game },
    );
  }

  const services = {
    getState,
    publish,
    update,
    domain,
    requests,
    json,
    timeout: options.timeout,
  };
  const manualFps = createManualFps(services);
  const browser = createProductBrowser(services);
  const shared = { ...services, ...manualFps, ...browser };

  return {
    getState,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    domain,
    update,
    setView: (activeView) => update({ activeView }),
    loadCatalog,
    chooseGameCategory,
    ...browser,
    retryProducts: (type) => browser.loadProducts(type, { force: true }),
    ...createBuildSelection(shared),
    ...manualFps,
    ...createFpsCalculator(services),
    ...createPartsCheck(services),
    ...createPriceHistory(services),
    ...createRecommendations(shared),
    destroy: () => {
      requests.cancelAll();
      listeners.clear();
    },
  };
}
