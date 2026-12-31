// The rules live on the server. The interface asks once per selection and shows the answer.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./jsx-support.js";
import { builderSpecs } from "../src/domain/specs.js";
import { createAppStore } from "../src/state/store.js";
const { default: BuildChecks } =
  await import("../src/components/BuildChecks.jsx");
const { Compatibility } = await import("../src/components/Compatibility.jsx");

const cpu = { id: "cpu-1", name: "Ryzen 5 7600", socket: "AM5" };
const mb = { id: "mb-1", name: "ASUS B650M", socket: "AM5", image_url: "x" };
const gpu = { id: "gpu-1", name: "GeForce RTX 5070" };
const power = {
  required_watt: 1000,
  basis: "그래픽카드 제조사 권장 용량",
  checks: [
    { label: "파워 용량", status: "pass", message: "1000W" },
    { label: "그래픽카드 전원 케이블", status: "fail", message: "8핀 1개" },
  ],
};
const compatibility = {
  checks: [
    { label: "CPU 소켓", status: "pass", message: "AM5" },
    { label: "BIOS", status: "warning", message: "업데이트 <확인>" },
  ],
};

function storeWith(answer) {
  const requests = [];
  const store = createAppStore({
    fetch: async (url, options) => {
      requests.push({ url: String(url), body: JSON.parse(options.body) });
      return answer(requests.length);
    },
  });
  const select = (selected) =>
    store.update({ selected: { ...store.getState().selected, ...selected } });
  return { store, requests, select };
}
const answered = () => ({
  ok: true,
  json: async () => ({ compatibility, power }),
});

test("a selection is judged once and only when there is something to compare", async () => {
  const { store, requests, select } = storeWith(answered);
  select({ cpu });
  await store.checkParts();
  assert.equal(requests.length, 0);
  select({ mb });
  await store.checkParts();
  await store.checkParts();
  assert.equal(requests.length, 1);
  assert.match(requests[0].url, /\/api\/compatibility$/);
  assert.deepEqual(requests[0].body.parts, {
    cpu,
    mb: { id: mb.id, name: mb.name, socket: "AM5" },
  });
  assert.deepEqual(store.getState().partsCheck.data, { compatibility, power });
  select({ gpu });
  await store.checkParts();
  assert.equal(requests.length, 2);
  select({ mb: null, gpu: null });
  await store.checkParts();
  assert.equal(store.getState().partsCheck.data, null);
});

test("a failed check is reported and can be repeated", async () => {
  const { store, requests, select } = storeWith((count) => {
    if (count === 1) throw new TypeError("network");
    return answered();
  });
  select({ cpu, mb });
  await store.checkParts();
  assert.ok(store.getState().partsCheck.error);
  assert.equal(store.getState().partsCheck.data, null);
  await store.checkParts(true);
  assert.equal(requests.length, 2);
  assert.equal(store.getState().partsCheck.error, "");
  assert.deepEqual(store.getState().partsCheck.data.power, power);
});

test("the required output comes first and open points stay visible", () => {
  const html = render(BuildChecks, { compatibility, power });
  assert.match(html, /1,000W 이상/);
  const [open, passed] = html.split("<details>");
  assert.match(open, /그래픽카드 전원 케이블/);
  assert.match(open, /업데이트 &lt;확인&gt;/);
  assert.match(passed, /확인된 항목 2개/);
  assert.match(passed, /CPU 소켓/);
  assert.equal(render(BuildChecks, {}), "");
});

test("parts that cannot work together are named even when the sockets match", () => {
  const check = { data: { compatibility, power } };
  const html = render(Compatibility, { parts: { cpu, mb }, check });
  assert.match(html, /함께 쓸 수 없는 부품이 있습니다/);
  assert.match(html, /그래픽카드 전원 케이블: 8핀 1개/);
  assert.equal(render(Compatibility, { parts: { cpu, mb } }), "");
  assert.match(
    render(Compatibility, { parts: { cpu, mb: { ...mb, socket: "LGA1700" } } }),
    /소켓이 호환되지 않습니다/,
  );
});

test("a range of outputs in the shop's filters is not the output of a product", () => {
  const watt = (name, spec_text, given) =>
    builderSpecs({ name, spec_text, watt: given }, "psu").watt;
  assert.equal(watt("메가맥스", "ATX 파워 / 800~1199W", 700), 700);
  assert.equal(watt("메가맥스", "ATX 파워 / 700W / 700~799W", 0), 700);
  assert.equal(watt("Classic II 850W", "800~899W", 0), 850);
});
