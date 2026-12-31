import { catalogItems, gameCategoryFor } from "./initialState.js";

const CATALOG_FIELDS = {
  gpu: "gpus",
  cpu: "cpus",
  ram: "rams",
  mb: "mbs",
  storage: "storages",
  hdd: "hdds",
  psu: "psus",
  case: "cases",
  software: "software",
};

const listedGame = (game, known) => ({
  id: game.id,
  label: game.label || game.name || game.id,
  group: game.group || "기타",
  category: game.category || gameCategoryFor(game.id, known),
  english_title: game.english_title || "",
  aliases: Array.isArray(game.aliases) ? game.aliases : [],
});

/** What the catalog of the server changes in the state of the app. */
export function catalogPatch(data, state) {
  const catalogs = { ...state.catalogs };
  for (const [type, field] of Object.entries(CATALOG_FIELDS))
    if (data[field]) catalogs[type] = catalogItems(data[field], type);
  const workProfiles = { ...state.workProfiles };
  for (const { id, label, group } of data.work_profiles || []) {
    const profile = workProfiles[id];
    if (profile)
      workProfiles[id] = {
        ...profile,
        name: label || profile.name,
        group: group || profile.group,
      };
  }
  return {
    catalogs,
    games: data.games?.length
      ? data.games.map((game) => listedGame(game, state.games))
      : state.games,
    workProfiles,
    productFacets: { ...state.productFacets, ...data.filter_facets },
    catalogError: "",
  };
}
