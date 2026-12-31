// The product list of the manual builder, worked out from the state of the app.
import { displayName } from "./names.js";
import { uniqueProducts } from "./parts.js";
import { effectivePrice } from "./prices.js";
import {
  graphicsFilters,
  matchesGraphicsFilters,
  matchesSearch,
  matchesSpecs,
} from "./productFilters.js";

const byName = (a, b) => a.value.localeCompare(b.value, "ko");
// Products without a price come last in both directions.
const byPrice = (direction) => (a, b) =>
  a.value === null || b.value === null
    ? (a.value === null) - (b.value === null)
    : direction * (a.value - b.value);
const SORTS = {
  name: [displayName, byName],
  price_asc: [effectivePrice, byPrice(1)],
  price_desc: [effectivePrice, byPrice(-1)],
};

export function createBuilderDomain(state) {
  const catalogFor = (type) => state.catalogs[type] || [];
  const pinnedFor = (type) => Object.values(state.pinned[type] || {});
  const chosenFilters = (type) => state.builderFilters[type] || {};
  const filterValues = (type, key) => chosenFilters(type)[key] || [];
  const browseStateFor = (type) =>
    state.browse[type] || { items: [], loaded: false };

  /** Identify a search, so that an answer is only shown for the choices it was made with. */
  function builderSearchKey(
    type,
    query = state.productQuery,
    source = state.productSource,
  ) {
    const filters = Object.entries(chosenFilters(type))
      .filter(([, values]) => values.length)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([key, values]) => [key, [...values].sort()]);
    return JSON.stringify([
      type,
      String(query || "").trim(),
      source,
      state.productSort || "popular",
      filters,
    ]);
  }

  function browseProductsFor(type) {
    const browse = browseStateFor(type);
    return browse.loaded && browse.requestKey === builderSearchKey(type)
      ? browse.items
      : [];
  }

  const allKnownProductsFor = (type) =>
    uniqueProducts([
      ...(browseStateFor(type).items || []),
      ...pinnedFor(type),
      ...catalogFor(type),
    ]);

  function findPartById(type, id) {
    if (!id) return undefined;
    const key = String(id);
    const matches = (part) => part?.id && String(part.id) === key;
    const part =
      browseStateFor(type).items?.find(matches) ||
      pinnedFor(type).find(matches) ||
      catalogFor(type).find(matches);
    // Match uniqueProducts' first stringified ID, then the original strict ID.
    return part?.id === id ? part : undefined;
  }

  const builderFilterDefs = (type) =>
    type === "gpu"
      ? graphicsFilters(browseProductsFor(type))
      : state.productFacets?.[type] || [];

  function productMatchesFilters(type, part) {
    if (type === "gpu" && !matchesGraphicsFilters(part, chosenFilters(type)))
      return false;
    // The server has already compared the products that carry specifications with the query.
    return type !== "gpu" && part.specs
      ? matchesSpecs(part.specs, chosenFilters(type))
      : matchesSearch(type, part, state.productQuery);
  }

  function filteredProducts(type = state.builderPart) {
    const products = browseProductsFor(type).filter((part) =>
      productMatchesFilters(type, part),
    );
    if (!SORTS[state.productSort]) return products;
    const [valueOf, compare] = SORTS[state.productSort];
    return products
      .map((part) => ({ part, value: valueOf(part) }))
      .sort(compare)
      .map(({ part }) => part);
  }

  return {
    allKnownProductsFor,
    browseProductsFor,
    browseStateFor,
    builderFilterDefs,
    builderSearchKey,
    filteredProducts,
    filterValues,
    findPartById,
    productMatchesFilters,
  };
}
