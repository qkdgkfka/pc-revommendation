import { errorMessage, runRequest } from "./requests.js";

const CHECKED_TYPES = ["cpu", "mb", "ram", "gpu", "psu"];
// The server knows most listings itself; these fields describe the others.
const SENT_FIELDS = [
  ...["id", "url", "performance_ref_id", "name", "product_name", "spec_text"],
  ...["vendor", "socket", "ram_type", "type", "rating", "tdp", "gb", "watt"],
];
const MAX_TEXT_LENGTH = 2000;
const sentPart = (part) =>
  Object.fromEntries(
    SENT_FIELDS.filter((field) =>
      ["string", "number"].includes(typeof part[field]),
    ).map((field) => [
      field,
      typeof part[field] === "string"
        ? part[field].slice(0, MAX_TEXT_LENGTH)
        : part[field],
    ]),
  );
export const noPartsCheck = () => ({
  key: "",
  data: null,
  loading: false,
  error: "",
});
/** Ask the server whether the selected parts fit together and which power supply they need. */
export function createPartsCheck({
  getState,
  publish,
  requests,
  json,
  timeout,
}) {
  function checkParts(force = false) {
    const { selected, partsCheck } = getState();
    if (!selected.cpu || !(selected.mb || selected.gpu)) {
      requests.cancel("partsCheck");
      if (partsCheck.key) publish({ partsCheck: noPartsCheck() });
      return Promise.resolve();
    }
    const key = CHECKED_TYPES.map((type) => selected[type]?.id || "").join("|");
    if (!force && partsCheck.key === key && !partsCheck.error)
      return Promise.resolve();
    const parts = Object.fromEntries(
      CHECKED_TYPES.filter((type) => selected[type]).map((type) => [
        type,
        sentPart(selected[type]),
      ]),
    );
    const entry = requests.start(
      "partsCheck",
      key,
      (signal) => json("/api/compatibility", signal, { parts }),
      timeout ?? 10000,
    );
    const settle = (result) =>
      publish({ partsCheck: { ...noPartsCheck(), key, ...result } });
    return runRequest(entry, {
      onStart: () => settle({ loading: true }),
      onSuccess: ({ compatibility, power }) =>
        settle({ data: { compatibility, power } }),
      onError: (error) => settle({ error: errorMessage(error) }),
    });
  }
  return { checkParts };
}
