import { RequestError, runRequest, settled, unsuccessful } from "./requests.js";

const CACHE_LIMIT = 64;

export const noFps = () => ({ key: "", data: null, ...settled() });

/** Describe a part to the server, which knows those of its own catalog by their id. */
function requestPart(part) {
  if (!part.performance_ref_id) return part.id || "";
  return {
    id: part.id,
    performance_ref_id: part.performance_ref_id,
    name: part.name,
    // The server only reads these fields for RAM, where the retail kit's
    // capacity/speed is relevant to the estimate.
    gb: part.gb,
    type: part.type,
    speed: part.speed,
  };
}

/** The frame rate of the parts that the visitor has selected. */
export function createManualFps({
  getState,
  publish,
  requests,
  json,
  timeout = 20000,
}) {
  const cache = new Map();
  const show = (fps) => publish({ fps: { ...noFps(), ...fps } });

  /** Keep the estimate as the newest one, and forget the one that was not used for the longest time. */
  function remember(key, data) {
    cache.delete(key);
    cache.set(key, data);
    if (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value);
  }

  function cancelFps() {
    requests.cancel("fps");
    const { fps } = getState();
    if (fps.loading) publish({ fps: { ...fps, loading: false } });
  }

  function estimateFps(force = false) {
    const { selected, csMode, csGame, csRes, refresh } = getState();
    const { gpu, cpu, ram } = selected;
    if (csMode !== "game" || !gpu || !cpu || !ram) {
      cancelFps();
      show({});
      return Promise.resolve();
    }
    const key = [gpu.id, cpu.id, ram.id, csGame, csRes, refresh].join("|");
    if (!force && cache.has(key)) {
      const data = cache.get(key);
      remember(key, data);
      show({ key, data });
      return Promise.resolve();
    }
    const payload = {
      gpu: requestPart(gpu),
      cpu: requestPart(cpu),
      ram: requestPart(ram),
      game: csGame,
      resolution: csRes,
      refresh,
      tier: "mid",
    };
    const entry = requests.start(
      "fps",
      key,
      (signal) => json("/api/estimate-fps", signal, payload),
      timeout,
    );
    return runRequest(entry, {
      onStart: () => show({ key, loading: true }),
      onSuccess: ({ fps }) => {
        if (!fps)
          throw new RequestError("empty", "해당 구성의 FPS 자료가 없습니다.");
        remember(key, fps);
        show({ key, data: fps });
      },
      onError: (error) => show({ key, ...unsuccessful(error) }),
    });
  }

  return { estimateFps, cancelFps };
}
