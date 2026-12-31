import { BUILDER_PARTS, withPartType } from "../domain/parts.js";
import { gameCategoryFor, recommendationDefaults } from "./initialState.js";
import { RequestError, runRequest, settled, unsuccessful } from "./requests.js";

// A recommendation can only be edited when it names these parts.
const NEEDED_PARTS = ["gpu", "cpu", "ram", "mb", "storage", "psu"];

export function createRecommendations({
  getState,
  publish,
  update,
  requests,
  json,
  cancelFps,
  loadProducts,
  timeout = 30000,
}) {
  function criteria() {
    const state = getState();
    const unlimited = state.budgetMode === "unlimited";
    return {
      budget_mode: state.budgetMode,
      budget: unlimited ? null : state.budget,
      budget_min: unlimited ? 0 : state.budgetMin,
      budget_max: unlimited ? null : state.budgetMax,
      resolution: state.resolution,
      refresh: state.refresh,
      gpu_pref: state.gpu_pref,
      gpu_brands: state.gpu_brands,
      game:
        state.panelMode === "game" ? state.game : recommendationDefaults.game,
      mode: state.panelMode,
      work_profile: state.panelWork,
    };
  }

  function recommend() {
    const payload = criteria();
    const entry = requests.start(
      "recommendation",
      JSON.stringify(payload),
      (signal) => json("/api/recommend", signal, payload),
      timeout,
    );
    return runRequest(entry, {
      onStart: () =>
        publish({
          recommendation: settled({ loading: true, startedAt: Date.now() }),
        }),
      onSuccess: (data) => {
        if (!data.results)
          throw new RequestError("empty", "서버 응답에 추천 결과가 없습니다.");
        publish({
          lastRecommendation: { ...data, input: data.input || payload },
          recommendation: settled(),
        });
      },
      onError: (error) => publish({ recommendation: unsuccessful(error) }),
    });
  }

  function cancelRecommendation() {
    requests.cancel("recommendation");
    publish({
      recommendation: settled({
        error: "분석을 취소했습니다. 조건을 유지했으니 다시 분석할 수 있어요.",
        kind: "cancelled",
      }),
    });
  }

  function resetRecommendation() {
    requests.cancel("recommendation");
    requests.cancel("fps");
    publish({
      ...recommendationDefaults,
      lastRecommendation: null,
      recommendation: settled(),
      fps: { ...getState().fps, loading: false },
    });
  }

  /** Take over a recommended build into the manual builder, together with what it was made for. */
  function importRecommendation(tier) {
    const state = getState();
    if (state.recommendation.loading) return false;
    const { results, input = {} } = state.lastRecommendation || {};
    const parts = results?.[tier]?.parts;
    if (!NEEDED_PARTS.every((type) => parts?.[type]?.id)) {
      publish({
        recommendation: settled({
          error: "가져올 추천 사양을 찾지 못했습니다.",
          kind: "empty",
        }),
      });
      return false;
    }
    requests.cancel("prices");
    cancelFps();
    const selected = {};
    const pinned = { ...state.pinned };
    for (const { key } of BUILDER_PARTS) {
      if (!parts[key]?.id) continue;
      const [part] = withPartType([parts[key]], key);
      selected[key] = part;
      pinned[key] = { ...pinned[key], [part.id]: part };
    }
    const game = input.game || state.game;
    update({
      selected,
      pinned,
      csGpuMakers: [],
      builderFilters: { ...state.builderFilters, gpu: {} },
      productQuery: "",
      productDraft: "",
      csRes: input.resolution || state.resolution,
      refresh: Number(input.refresh) || state.refresh,
      csGame: game,
      csGameCategory: gameCategoryFor(game, state.games),
      csWork: input.work_profile || state.panelWork,
      csMode: input.mode || state.panelMode,
      builderPart: "gpu",
      activeView: "custom",
    });
    void loadProducts("gpu");
    return true;
  }

  return {
    recommend,
    cancelRecommendation,
    resetRecommendation,
    importRecommendation,
  };
}
