// Playwright opens the price trends of a part and of a whole build. Shops and prices are fixtures.
import { expect } from "@playwright/test";
import { launchBrowser, screenshotPath } from "./browser-support.mjs";

const origin = process.env.FRONTEND_URL || "http://127.0.0.1:4000";
const NOW = new Date("2026-12-31T03:00:00Z");
const productPage = (code) => `https://prod.danawa.com/info/?pcode=${code}`;
const product = (code, name, price, extra) => ({
  id: `danawa_part_${code}`,
  name,
  price,
  price_status: "verified",
  price_source: "danawa_live",
  price_checked_at: NOW.toISOString(),
  url: productPage(code),
  ...extra,
});
const cpus = [
  product(1, "AMD Ryzen 7 9800X3D", 540000),
  product(2, "AMD Ryzen 5 7600", 300000),
];
const parts = {
  gpu: product(3, "GeForce RTX 5070 12GB", 900000),
  cpu: cpus[0],
  ram: product(4, "Samsung DDR5 32GB 6000", 400000),
};
// The first processor got cheaper, the graphics card is new and continued with estimates.
const history = {
  1: [
    { date: "2026-09-14", price: 650000 },
    { date: "2026-11-02", price: 640000 },
    { date: "2026-12-24", price: 530000 },
  ],
  2: [{ date: "2026-12-30", price: 300000 }],
  3: [
    { date: "2026-09-14", price: 950000, estimated: true },
    { date: "2026-11-02", price: 940000, estimated: true },
    { date: "2026-12-24", price: 900000 },
  ],
  4: [
    { date: "2026-09-14", price: 400000 },
    { date: "2026-11-02", price: 400000 },
  ],
};
const total = 1840000;

const browser = await launchBrowser();
const errors = [];
/** Open the site in a window of its own: `asked` lists the parts of each request, `answering` may turn it off. */
async function open(options) {
  const api = { asked: [], answering: true };
  const context = await browser.newContext({ locale: "ko-KR", ...options });
  await context.route("**/prod.danawa.com/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "shop" }),
  );
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.clock.setFixedTime(NOW);
  const answers = {
    "/api/products": () => ({ ok: true, items: cpus, has_more: false }),
    "/api/price-lookup": () => ({ results: [] }),
    "/api/price-history": ({ items }) => {
      api.asked.push(items.map(({ url }) => url));
      return api.answering
        ? {
            results: items.map(({ id }) => ({
              id,
              points: history[id.split("_").at(-1)],
            })),
          }
        : { ok: false, error: "오류" };
    },
    "/api/recommend": (input) => ({
      input,
      results: Object.fromEntries(
        ["low", "mid", "high"].map((tier) => [
          tier,
          { parts, total_price: total },
        ]),
      ),
    }),
  };
  await page.route("**/api/**", (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === "/api/part-image")
      return route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
      });
    const answer = answers[pathname];
    return answer
      ? route.fulfill({
          json: answer(
            route.request().method() === "POST" &&
              route.request().postDataJSON(),
          ),
        })
      : route.continue();
  });
  await page.goto(origin);
  return { api, context, page, dialog: page.locator("dialog.ui-dialog") };
}
const capture = (page, name) =>
  page.screenshot({ path: screenshotPath(name), animations: "disabled" });
const isTooWide = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth > innerWidth);

async function partsOnDesktop() {
  const { api, context, page, dialog } = await open({
    viewport: { width: 1440, height: 1000 },
  });
  await page.locator("#viewCustomBtn").click();
  const name = page.getByRole("button", { name: cpus[0].name, exact: true });
  await name.focus();
  await page.keyboard.press("Enter");
  await expect(dialog).toContainText("지금 사기 좋은 가격");
  await expect(dialog).toContainText("9월 14일 이후 평균");
  await expect(dialog).not.toContainText("추정");
  expect(api.asked).toContainEqual([cpus[0].url]);

  // The days are read with the arrow keys.
  const reader = dialog.getByRole("slider");
  await expect(reader).toHaveAttribute("aria-valuetext", /^12월 31일 ₩540,000/);
  await reader.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(dialog.locator(".price-chart-tooltip")).toContainText(
    "₩530,00012월 24일평균보다",
  );
  await page.keyboard.press("Home");
  await expect(reader).toHaveAttribute("aria-valuetext", /^9월 14일 ₩650,000/);
  // A shorter period begins between two prices, so its change is not exact.
  await expect(dialog.locator(".price-change")).toHaveText(
    "9월 14일보다 ▼ ₩110,000 (16.9%)",
  );
  await dialog.getByText("1개월", { exact: true }).click();
  await expect(dialog.locator(".price-change")).toContainText(
    "12월 1일보다 ▼ 약",
  );
  await dialog.getByText("날짜별 가격을 표로 보기").click();
  await expect(dialog.locator(".price-table tbody tr")).toHaveCount(4);
  await capture(page, "price-trend-part");

  await dialog.getByRole("button", { name: "담기" }).click();
  await expect(dialog.getByRole("button", { name: "선택됨" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(name).toBeFocused();

  // The chosen part opens from the estimate too; a press beside the window closes it.
  await page.getByRole("button", { name: "CPU 상세 보기와 가격 추이" }).click();
  await expect(dialog).toContainText(cpus[0].name);
  await page.mouse.click(10, 500);
  await expect(dialog).toHaveCount(0);

  // The link to the shop and the button of a row do not open the details.
  const row = page.locator(".pc-product-row").nth(1);
  const [shop] = await Promise.all([
    context.waitForEvent("page"),
    row.getByRole("link", { name: "다나와" }).click(),
  ]);
  expect(shop.url()).toBe(cpus[1].url);
  await shop.close();
  await row.getByRole("button", { name: "담기" }).click();
  await expect(dialog).toHaveCount(0);

  // Without its record the details offer another try.
  api.answering = false;
  await row.click({ position: { x: 400, y: 6 } });
  await expect(dialog).toContainText("가격 기록을 불러오지 못했어요");
  api.answering = true;
  await dialog.getByRole("button", { name: "다시 시도" }).click();
  await expect(dialog).toContainText("아직 판단하기 일러요");
  await dialog.getByRole("button", { name: "닫기" }).click();
  await expect(dialog).toHaveCount(0);
  await context.close();
}

async function recommendedBuilds() {
  const { api, context, page, dialog } = await open({
    viewport: { width: 1440, height: 1000 },
  });
  await page.locator("#submitBtn").click();
  const trends = page.getByRole("region", { name: "전체 가격 추이" });
  await expect(trends).toHaveCount(3);
  await expect(trends.first()).toContainText("지금 사기 좋은 가격");
  await expect(trends.first().getByRole("slider")).toHaveAttribute(
    "aria-valuetext",
    /^12월 31일 ₩1,840,000, 평균보다/,
  );
  // The three builds share their parts, whose prices are asked for once.
  expect(api.asked).toContainEqual(Object.values(parts).map(({ url }) => url));
  await trends.first().getByRole("button", { name: "자세히" }).click();
  await expect(dialog.locator(".build-trend-total")).toContainText(
    "₩1,840,000",
  );
  await expect(dialog).toContainText("같은 모델의 가격 변화로 추정했어요");
  const rows = dialog.locator(".build-prices tbody tr");
  await expect(rows).toHaveCount(3);
  await expect(rows.filter({ hasText: "RAM" })).toContainText("비슷");
  await expect(rows.filter({ hasText: "9800X3D" })).toContainText("▼");
  await expect(dialog.locator(".build-prices tfoot")).toContainText(
    "₩1,840,000",
  );
  await capture(page, "price-trend-build");
  await context.close();
}

async function partsOnPhone() {
  const { context, page, dialog } = await open({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    // The dates are those at the shops, wherever the visitor is.
    timezoneId: "America/Los_Angeles",
  });
  await page.locator("#viewCustomBtn").tap();
  await page.getByRole("button", { name: cpus[0].name, exact: true }).tap();
  const reader = dialog.getByRole("slider");
  await reader.scrollIntoViewIfNeeded();
  const { x, y, height } = await reader.boundingBox();
  await page.touchscreen.tap(x + 12, y + height / 2);
  await expect(dialog.locator(".price-chart-tooltip")).toContainText(
    "₩650,0009월 14일",
  );
  expect(await isTooWide(page)).toBe(false);
  await capture(page, "price-trend-mobile");
  await context.close();
}

try {
  await Promise.all([partsOnDesktop(), partsOnPhone(), recommendedBuilds()]);
  expect(errors).toEqual([]);
  console.log(
    JSON.stringify({
      ok: true,
      checks: ["part details", "arrow keys", "retry", "build", "phone"],
    }),
  );
} finally {
  await browser.close();
}
