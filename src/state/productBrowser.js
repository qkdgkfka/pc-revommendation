import { gpuSeriesToken } from "../domain/gpuModels.js";
import { BUILDER_META, uniqueProducts, withPartType } from "../domain/parts.js";
import { marketName } from "../domain/urls.js";
import { RequestError, errorMessage, runRequest } from "./requests.js";

const PAGE_SIZE = 50;
const GRAPHICS_CRITERIA = ["series", "model", "maker", "vendor", "vram"];

/** What went wrong at the shops themselves, although the server answered. */
function shopError(data, source) {
  if (data.status !== "unavailable") return { error: "", errorKind: "" };
  return data.error_kind === "timeout"
    ? {
        error: errorMessage(new RequestError("timeout", "")),
        errorKind: "timeout",
      }
    : {
        error: `${marketName(source)} 검색에 연결하지 못했습니다.`,
        errorKind: "upstream",
      };
}

/** The product lists of the shops, one for each kind of part. */
export function createProductBrowser({
  getState,
  publish,
  update,
  domain,
  requests,
  json,
  timeout = 30000,
}) {
  function patchBrowse(type, patch, extra = {}) {
    const { browse } = getState();
    publish({
      ...extra,
      browse: { ...browse, [type]: { ...browse[type], ...patch } },
    });
  }

  function searchParams(type, { query, source, page, cursor, refresh }) {
    const { productSort, builderFilters } = getState();
    const params = new URLSearchParams({
      type,
      query,
      source,
      page,
      limit: PAGE_SIZE,
      sort: productSort || "popular",
    });
    if (cursor) params.set("cursor", cursor);
    if (type === "gpu")
      for (const key of GRAPHICS_CRITERIA) {
        const values = domain().filterValues(type, key);
        if (values.length) params.set(key, values.join(","));
      }
    else params.set("filters", JSON.stringify(builderFilters[type] || {}));
    if (refresh) params.set("refresh", "1");
    return params;
  }

  /** Search the shops for the current choices; `append` adds the next page of the same search. */
  function loadProducts(type = getState().builderPart, options = {}) {
    if (!BUILDER_META[type]) return Promise.resolve();
    const state = getState();
    const query = String(options.query ?? state.productQuery).trim();
    const source = options.source || state.productSource;
    const requestKey = domain().builderSearchKey(type, query, source);
    const shown = state.browse[type] || {};
    const append = Boolean(
      options.append && shown.loaded && shown.requestKey === requestKey,
    );
    if (append && !shown.hasMore) return Promise.resolve();
    const page = append ? Math.max(1, Number(shown.page || 0) + 1) : 1;
    const params = searchParams(type, {
      query,
      source,
      page,
      cursor: append && shown.cursor,
      refresh: options.force,
    });
    const emptied = append ? {} : { items: [], loaded: false, hasMore: false };

    function showPage(data) {
      const items = withPartType(data.items, type);
      const earlier =
        append && !data.reset ? getState().browse[type]?.items || [] : [];
      const facets = type !== "gpu" && data.facets;
      patchBrowse(
        type,
        {
          items: uniqueProducts([...earlier, ...items]),
          page: data.reset ? 1 : page,
          cursor: data.cursor || "",
          requestKey,
          query,
          requestedSource: source,
          hasMore: Boolean(data.has_more),
          partial: Boolean(data.partial),
          total: data.total == null ? null : Number(data.total),
          status: data.status || (items.length ? "live" : "empty"),
          sourceStatus: data.source_status || {},
          source,
          sortLabel: data.sort_label || "검색처 기본순",
          loaded: true,
          loadedAt: Date.now(),
          loading: false,
          ...shopError(data, source),
        },
        facets
          ? { productFacets: { ...getState().productFacets, [type]: facets } }
          : {},
      );
    }

    const entry = requests.start(
      `products:${type}`,
      params.toString(),
      (signal) => json(`/api/products?${params}`, signal),
      timeout,
    );
    return runRequest(entry, {
      onStart: () =>
        patchBrowse(type, {
          loading: true,
          error: "",
          errorKind: "",
          pendingKey: requestKey,
          ...emptied,
        }),
      onSuccess: showPage,
      onError: (error) =>
        patchBrowse(type, {
          loading: false,
          error: errorMessage(error),
          errorKind: error.kind || "upstream",
          ...emptied,
          ...(!append && { status: "unavailable" }),
        }),
    });
  }

  /** Go to another kind of part. Each kind keeps its own search text. */
  function setPart(type) {
    if (!BUILDER_META[type]) return;
    const state = getState();
    const previous = state.builderPart;
    if (type !== previous) {
      const queries = {
        ...state.productQueries,
        [previous]: state.productQuery,
      };
      const drafts = { ...state.productDrafts, [previous]: state.productDraft };
      requests.cancel(`products:${previous}`);
      if (state.browse[previous]?.loading)
        patchBrowse(previous, { loading: false });
      update({
        builderPart: type,
        productQueries: queries,
        productDrafts: drafts,
        productQuery: queries[type] || "",
        productDraft: drafts[type] ?? queries[type] ?? "",
      });
    }
    void loadProducts(type);
  }

  function setFilters(type, filters, extra = {}) {
    const { builderFilters } = getState();
    update({
      builderFilters: { ...builderFilters, [type]: filters },
      ...extra,
    });
    void loadProducts(type);
  }
  const chosenFilters = (type) => getState().builderFilters[type];

  function toggleFilter(type, key, value) {
    const option = String(value);
    const current = domain().filterValues(type, key);
    const values = current.includes(option)
      ? current.filter((other) => other !== option)
      : [...current, option];
    setFilters(
      type,
      { ...chosenFilters(type), [key]: values },
      type === "gpu" && key === "maker" ? { csGpuMakers: values } : {},
    );
  }

  function selectGpuSeries(label) {
    if (getState().builderPart !== "gpu") return;
    setFilters("gpu", {
      ...chosenFilters("gpu"),
      series: [label.replace(/\s+Series$/i, "")],
      model: [],
    });
  }

  const selectGpuModel = (model) =>
    setFilters("gpu", {
      ...chosenFilters("gpu"),
      model: [model],
      series: [gpuSeriesToken({ chipset: model })],
    });

  function resetFilters() {
    const type = getState().builderPart;
    setFilters(type, {}, type === "gpu" ? { csGpuMakers: [] } : {});
  }

  return {
    loadProducts,
    setPart,
    toggleFilter,
    selectGpuSeries,
    selectGpuModel,
    resetFilters,
  };
}
