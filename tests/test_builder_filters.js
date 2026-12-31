import { test } from "node:test";
import assert from "node:assert/strict";
import { setup } from "./frontend-harness.js";
const context = setup();
const specsOf = (type, part) => context.builderSpecs(part, type);

test("SSD speeds, interface and form are read from the description of the shop", () => {
  const specs = specsOf("storage", {
    name: "삼성전자 테스트 SSD 1TB",
    spec_text:
      "M.2 (2280) / PCIe4.0x4 / 순차읽기 : 7,450MB/s / 순차쓰기 : 6,900MB/s",
  });
  assert.equal(specs.readSpeed, 7450);
  assert.equal(specs.writeSpeed, 6900);
  assert.equal(specs.interface, "NVMe");
  assert.equal(specs.formFactor, "M.2");
  assert.equal(specs.pcie, "4");
  const unknown = specsOf("storage", { name: "unknown", tier: "low" });
  assert.equal(unknown.readSpeed, null);
  assert.equal(unknown.interface, "unknown");
});
test("M.2 SATA is not mistaken for NVMe and unspecified M.2 remains unknown", () => {
  const sata = specsOf("storage", { name: "SSD M.2 SATA 1TB" });
  assert.equal(sata.interface, "SATA");
  assert.equal(sata.formFactor, "M.2");
  assert.equal(
    specsOf("storage", { name: "SSD M.2 1TB" }).interface,
    "unknown",
  );
});
test("RAM color and LED are read without assuming unlisted LEDs are absent", () => {
  const white = specsOf("ram", {
    type: "ram",
    name: "CORSAIR DDR4 RGB WHITE (32GB)",
  });
  assert.deepEqual(white.memoryTypes, ["DDR4"]);
  assert.equal(white.color, "White");
  assert.equal(white.led, "yes");
  assert.equal(
    specsOf("ram", { name: "DDR5", spec_text: "LED : 미포함" }).led,
    "no",
  );
  assert.equal(specsOf("ram", { name: "DDR5" }).led, "unknown");
  assert.equal(specsOf("ram", { name: "DDR5 BLACK" }).color, "Black");
});
test("PSU certification includes Korean Silver/Titanium and does not use Cybenetics as 80 PLUS", () => {
  const silver = specsOf("psu", { name: "700W 80PLUS실버 ATX3.1", watt: 700 });
  assert.equal(silver.rating, "Silver");
  assert.equal(silver.watt, 700);
  assert.equal(
    specsOf("psu", { name: "PSU", spec_text: "80 PLUS 티타늄" }).rating,
    "Titanium",
  );
  assert.equal(
    specsOf("psu", {
      name: "PSU",
      spec_text: "ETA인증 : GOLD / LAMBDA인증 : STANDARD",
    }).rating,
    "unknown",
  );
  const modular = specsOf("psu", { name: "850W 풀모듈러 ATX3.1" });
  assert.equal(modular.modular, "Full");
  assert.equal(modular.atx, "3.1");
});
test("explicit sockets and DDR specs survive normalization for compatibility", () => {
  const [mb] = context.withPartType(
    [
      {
        name: "인텔 보드",
        spec_text: "인텔(소켓1700) / DDR4",
        socket: "AM5",
        ram_type: "DDR5",
      },
    ],
    "mb",
  );
  assert.equal(mb.socket, "LGA1700");
  assert.equal(mb.ram_type, "DDR4");
});
test("SSD badges show actual listed speeds instead of a tier", () => {
  const badges = context.productBadges(
    {
      name: "SSD M.2 NVMe",
      tier: "high",
      spec_text: "순차읽기: 7,000MB/s / 순차쓰기: 5,000MB/s",
    },
    "storage",
  );
  assert.ok(badges.some((b) => b.includes("7,000")));
  assert.ok(!badges.includes("HIGH"));
});
test("saved catalog cannot appear before a current provider query has completed", () => {
  const c = setup();
  c.st.catalogs.ram = [
    {
      id: "saved",
      name: "DDR4",
      type: "DDR4",
      url: "https://prod.danawa.com/info/?pcode=2",
    },
  ];
  c.st.builderFilters.ram = { memory_type: ["DDR4"] };
  c.st.productSource = "danawa";
  assert.deepEqual(c.browseProductsFor("ram"), []);
  const ddr = (type) => ({ id: type, specs: { memory_type: [type] } });
  c.st.browse.ram = {
    loaded: true,
    status: "live",
    requestKey: c.builderSearchKey("ram"),
    items: [ddr("DDR4"), ddr("DDR5")],
  };
  assert.deepEqual(
    c.filteredProducts("ram").map((p) => p.id),
    ["DDR4"],
  );
});
test("ATX version cannot be inferred from an unrelated decimal specification", () => {
  assert.equal(
    specsOf("psu", { name: "ATX 파워", spec_text: "깊이 : 13.0cm" }).atx,
    "unknown",
  );
  assert.equal(
    specsOf("psu", { name: "ATX 파워", atx_version: "3.1" }).atx,
    "3.1",
  );
});
test("retailer SATA3 and PCIeGen4 labels are recognized", () => {
  assert.equal(specsOf("storage", { name: "SSD 2.5 SATA3" }).interface, "SATA");
  assert.equal(specsOf("storage", { name: "SSD SATA6Gb/s" }).interface, "SATA");
  assert.equal(
    specsOf("storage", { name: "SSD", spec_text: "M.2 / PCIeGen4 x4" }).pcie,
    "4",
  );
});
test("explicit PSU rated wattage wins over stale inferred metadata", () => {
  assert.equal(
    specsOf("psu", { name: "darkFlash 850W", watt: 1199 }).watt,
    850,
  );
});
test("AMD plus socket suffix stays distinct from AM3", () => {
  assert.equal(
    specsOf("cpu", { name: "AMD CPU", spec_text: "AMD(소켓AM3+)" }).socket,
    "AM3+",
  );
});
