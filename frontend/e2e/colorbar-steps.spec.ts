import { cpSync, mkdtempSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import type { SectionPreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const synthetic = path.join(repoRoot, "tests/fixtures/synthetic");

async function waitForImage(page: Page, testId: string): Promise<void> {
  await expect(page.getByTestId(testId)).toBeVisible();
  await expect
    .poll(async () =>
      page.getByTestId(testId).evaluate((element) => {
        const image = element as HTMLImageElement;
        return image.complete && image.naturalWidth > 0 ? image.naturalWidth : 0;
      }),
    )
    .toBeGreaterThan(0);
}

async function waitForApply(page: Page, action: () => Promise<unknown>): Promise<void> {
  const put = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  const preview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await action();
  expect((await put).status()).toBe(200);
  expect((await preview).status()).toBe(200);
  await waitForImage(page, "preview-image");
}

async function waitForSectionApply(page: Page, action: () => Promise<unknown>): Promise<SectionPreviewResponse> {
  const put = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  const preview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const section = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/section") && response.request().method() === "POST",
  );
  await action();
  expect((await put).status()).toBe(200);
  expect((await preview).status()).toBe(200);
  const response = await section;
  expect(response.status()).toBe(200);
  await waitForImage(page, "section-image");
  return (await response.json()) as SectionPreviewResponse;
}

async function fillAndBlur(locator: import("@playwright/test").Locator, value: string): Promise<void> {
  await locator.fill(value);
  await locator.blur();
}

test("colorbar step hints follow quantity/unit across map, section and dual scale without rounding input", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-colorbar-steps-"));
  cpSync(synthetic, dir, { recursive: true });
  const configPath = path.join(dir, "seiscanvas.toml");
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);

  const preview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  expect((await preview).status()).toBe(200);
  await waitForImage(page, "preview-image");
  await page.getByRole("tab", { name: "色标" }).click();

  // Initial synthetic view: relative velocity anomaly in percentage points.
  await waitForApply(page, () => page.getByLabel("色标范围模式").selectOption("fixed"));
  const min = page.getByLabel("最小值");
  const max = page.getByLabel("最大值");
  await expect(min).toHaveAttribute("step", "0.1");
  await expect(max).toHaveAttribute("step", "0.1");
  await waitForApply(page, () => page.getByLabel("色标范围模式").selectOption("auto"));
  await expect(page.getByLabel("中心值")).toHaveAttribute("step", "0.1");
  await waitForApply(page, () => page.getByLabel("色标范围模式").selectOption("fixed"));

  // Typed off-grid precision is committed exactly; ticks are independent.
  await waitForApply(page, () => fillAndBlur(page.getByLabel("最大值"), "100.123456"));
  await waitForApply(page, () => fillAndBlur(page.getByLabel("最小值"), "4.123456"));
  await waitForApply(page, () =>
    fillAndBlur(page.getByLabel("色条刻度"), "4.123456, 50.654321, 100.123456"),
  );
  const saved = (await (await request.get("/api/project")).json()).config as {
    colormap: { range: number[]; ticks: number[] };
  };
  expect(saved.colormap.range).toEqual([4.123456, 100.123456]);
  expect(saved.colormap.ticks).toEqual([4.123456, 50.654321, 100.123456]);

  // Absolute velocity (0.1 km/s) and velocity uncertainty (0.01 km/s).
  await waitForApply(page, () => page.getByLabel("快速选择模型").selectOption("mcmc"));
  await waitForApply(page, () => page.getByLabel("快速选择变量").selectOption("vsv"));
  await expect(min).toHaveAttribute("step", "0.1");
  await waitForApply(page, () => page.getByLabel("快速选择变量").selectOption("uncertainty"));
  await expect(min).toHaveAttribute("step", "0.01");
  await expect(page.getByLabel("最大值")).toHaveAttribute("step", "0.01");
  // A percentage field that is not a velocity anomaly still gets the same 0.1 pp hint.
  await waitForApply(page, () => page.getByLabel("快速选择变量").selectOption("anisotropy"));
  await expect(min).toHaveAttribute("step", "0.1");

  // The uniform section uses section metadata and the same helper.
  await waitForApply(page, () => page.getByLabel("快速选择变量").selectOption("uncertainty"));
  await waitForSectionApply(page, () => page.getByRole("button", { name: "剖面", exact: true }).click());
  await expect(page.getByTestId("section-color-scale")).toBeVisible();
  await expect(min).toHaveAttribute("step", "0.01");

  // Both split bands inherit the same quantity/unit-aware hint independently.
  await waitForSectionApply(page, () => page.getByLabel("剖面色标模式").selectOption("split_depth"));
  await waitForSectionApply(page, () => page.getByLabel("上区范围模式").selectOption("fixed"));
  await waitForSectionApply(page, () => page.getByLabel("下区范围模式").selectOption("fixed"));
  await expect(page.getByLabel("上区最小值")).toHaveAttribute("step", "0.01");
  await expect(page.getByLabel("上区最大值")).toHaveAttribute("step", "0.01");
  await expect(page.getByLabel("下区最小值")).toHaveAttribute("step", "0.01");
  await expect(page.getByLabel("下区最大值")).toHaveAttribute("step", "0.01");
});
