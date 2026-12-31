export class RequestError extends Error {
  constructor(kind, message) {
    super(message);
    this.name = "RequestError";
    this.kind = kind;
  }
}

export function errorMessage(error) {
  if (error?.kind === "cancelled") return "요청을 취소했습니다.";
  if (error?.kind === "timeout")
    return "요청 시간이 초과되었습니다. 다시 확인해주세요.";
  return error?.message || "판매처 연결에 실패했습니다. 다시 확인해주세요.";
}

/** How a request stands in the state of the app; `kind` tells the errors apart. */
export const settled = (outcome) => ({
  loading: false,
  error: "",
  kind: "",
  ...outcome,
});
export const unsuccessful = (error) =>
  settled({ error: errorMessage(error), kind: error.kind || "upstream" });

/** Publish a shared request once, ignoring completions invalidated by cancellation. */
export function runRequest(entry, { onStart, onSuccess, onError }) {
  if (entry.task) return entry.task;
  onStart?.();
  entry.task = entry.promise
    .then((data) => {
      if (entry.current()) return onSuccess?.(data);
    })
    .catch((error) => {
      if (entry.current()) return onError?.(error);
    });
  return entry.task;
}

/** One request per scope; identical work joins, replacement aborts and invalidates. */
export function createRequestManager() {
  const active = new Map();
  const versions = new Map();

  function cancel(scope) {
    versions.set(scope, (versions.get(scope) || 0) + 1);
    active
      .get(scope)
      ?.controller.abort(new RequestError("cancelled", "요청을 취소했습니다."));
    active.delete(scope);
  }

  function start(scope, key, executor, timeout = 30000) {
    const existing = active.get(scope);
    if (existing?.key === key) return existing;
    cancel(scope);
    const token = versions.get(scope);
    const controller = new AbortController();
    const entry = {
      key,
      controller,
      current: () => versions.get(scope) === token,
    };
    const { signal } = controller;
    const aborted = new Promise((_, reject) =>
      signal.addEventListener("abort", () => reject(signal.reason), {
        once: true,
      }),
    );
    const timer = setTimeout(
      () =>
        controller.abort(
          new RequestError("timeout", "요청 시간이 초과되었습니다."),
        ),
      timeout,
    );
    // An executor that throws at once fails like one that rejects later.
    const work = new Promise((resolve) => resolve(executor(signal)));
    entry.promise = Promise.race([work, aborted]).finally(() => {
      clearTimeout(timer);
      if (active.get(scope) === entry) active.delete(scope);
    });
    active.set(scope, entry);
    return entry;
  }

  return { start, cancel, cancelAll: () => [...active.keys()].forEach(cancel) };
}

export function createJsonClient(fetcher, base = "") {
  return async function json(url, signal, body) {
    const response = await fetcher(base + url, {
      signal,
      ...(body
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {}),
    });
    let data;
    try {
      data = await response.json();
      if (!data || typeof data !== "object" || Array.isArray(data))
        throw new Error("JSON object required");
    } catch {
      throw new RequestError(
        "upstream",
        "서버 응답 형식을 확인하지 못했습니다.",
      );
    }
    if (!response.ok || data?.ok === false)
      throw new RequestError(
        data?.error_kind === "timeout" ? "timeout" : "upstream",
        data?.error ||
          `판매처 연결에 실패했습니다 (HTTP ${response.status || "오류"}).`,
      );
    return data;
  };
}
