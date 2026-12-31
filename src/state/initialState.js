import { referenceCatalogs } from "../domain/referenceCatalog.js";
import {
  GAME_CATEGORIES,
  GAME_OPTIONS,
  WORK_PROFILES,
} from "../domain/options.js";
import { withPartType } from "../domain/parts.js";
import { seedCatalogItems } from "../domain/prices.js";
import { initialFpsCalculator } from "./fpsCalculator.js";
import { noFps } from "./manualFps.js";
import { noPartsCheck } from "./partsCheck.js";
import { settled } from "./requests.js";

export const recommendationDefaults = {
  budgetMode: "soft",
  budget: 2000000,
  budgetMin: 1000000,
  budgetMax: 2000000,
  resolution: "1080",
  refresh: 60,
  gpu_pref: "nopref",
  gpu_brands: [],
  game: "cyberpunk2077",
  gameCategory: "aaa",
  panelMode: "game",
  panelWork: "video_4k",
};

export const catalogItems = (items, type) =>
  seedCatalogItems(withPartType(items, type));

export function initialState(catalogs = referenceCatalogs) {
  return {
    activeView: "ai",
    ...recommendationDefaults,
    // The choices of the manual builder start with "cs".
    csMode: "game",
    csRes: "1080",
    csGame: "cyberpunk2077",
    csGameCategory: "aaa",
    csWork: "video_4k",
    csGpuMakers: [],
    builderPart: "cpu",
    builderFilters: {},
    productQuery: "",
    productDraft: "",
    productQueries: {},
    productDrafts: {},
    productSource: "all",
    productSort: "popular",
    selected: {},
    pinned: {},
    browse: {},
    productFacets: {},
    catalogs: Object.fromEntries(
      Object.entries(catalogs).map(([type, items]) => [
        type,
        catalogItems(structuredClone(items), type),
      ]),
    ),
    games: structuredClone(GAME_OPTIONS),
    workProfiles: structuredClone(WORK_PROFILES),
    lastRecommendation: null,
    recommendation: settled(),
    fps: noFps(),
    fpsCalculator: initialFpsCalculator(),
    partsCheck: noPartsCheck(),
    priceHistory: {}, // By part id: {points, loading, error}.
    catalogError: "",
  };
}

const CATEGORY_WORDS = [
  ["fps", /fps|경쟁/],
  ["subculture", /서브컬쳐/],
  ["openworld", /오픈월드/],
  ["aaa", /aaa|goty/],
];

/** The category of a game: its own one if it is known, else the one that its group suggests. */
export function gameCategoryFor(gameId, games = GAME_OPTIONS) {
  const game = games.find(({ id }) => id === gameId);
  if (GAME_CATEGORIES.some(({ id }) => id === game?.category))
    return game.category;
  const group = String(game?.group || "").toLowerCase();
  return CATEGORY_WORDS.find(([, words]) => words.test(group))?.[0] || "game";
}
