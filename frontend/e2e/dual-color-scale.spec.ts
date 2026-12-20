import { cpSync, mkdtempSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import type { ProjectConfig, SectionPreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const synthetic = path.join(repoRoot, "tests/fixtures/synthetic");
const mohoFixture = path.join(repoRoot, "tests", "fixtures", "dual_color_scale", "moho_grid.csv");
const assetsDir = path.join(repoRoot, "docs", "validation", "v0.1.0", "assets", "release-candidate", "dual-color-scale");

function shotPath(stem: string, testInfo: TestInfo): string {
  const suffix = testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
  return path.join(assetsDir, `${stem}-${suffix}.png`);
}

async function expectNoPageScroll(page: Page): Promise<void> {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
    scrollHeight: document.documentElement.scrollHeight,
    clientHeight: document.documentElement.clientHeight,
  }));
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);
  expect(metrics.scrollHeight).toBeLessThanOrEqual(metrics.clientHeight);
}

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

async function openShallowSection(page: Page, request: APIRequestContext): Promise<{ dir: string; configPath: string }> {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-dual-scale-"));
  cpSync(synthetic, dir, { recursive: true });
  cpSync(mohoFixture, path.join(dir, "moho_source.csv"));
  const configPath = path.join(dir, "seiscanvas.toml");
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);
  const response = await request.get("/api/project");
  expect(response.status(), await response.text()).toBe(200);
  const config = (await response.json()).config as ProjectConfig;
  config.view.type = "section";
  config.view.model = "mcmc";
  config.view.parameter = "vs";
  config.view.depth = 100;
  config.view.period = null;
  config.view.mode = "absolute";
  if (config.section === null) throw new Error("synthetic project has no section");
  config.section.depth_range = [0, 200];
  config.section.samples = 201;
  const put = await request.put("/api/project", { data: config });
  expect(put.status(), await put.text()).toBe(200);

  const previewPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/render/preview") && res.request().method() === "POST",
  );
  const sectionPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/render/section") && res.request().method() === "POST",
  );
  await page.goto("/");
  expect((await previewPromise).status()).toBe(200);
  expect((await sectionPromise).status()).toBe(200);
  await waitForImage(page, "section-image");
  await page.getByRole("tab", { name: "色标" }).click();
  await expect(page.getByTestId("section-color-scale")).toBeVisible();
  return { dir, configPath };
}

async function waitForSectionApply(
  page: Page,
  action: () => Promise<void>,
): Promise<SectionPreviewResponse> {
  const putPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/project") && res.request().method() === "PUT",
  );
  const mapPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/render/preview") && res.request().method() === "POST",
  );
  const sectionPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/render/section") && res.request().method() === "POST",
  );
  await action();
  const put = await putPromise;
  expect(put.status(), await put.text()).toBe(200);
  const map = await mapPromise;
  expect(map.status(), await map.text()).toBe(200);
  const section = await sectionPromise;
  expect(section.status(), await section.text()).toBe(200);
  const body = (await section.json()) as SectionPreviewResponse;
  await waitForImage(page, "section-image");
  await expect(page.locator(".canvas-busy")).toHaveCount(0);
  return body;
}

async function fillAndBlur(locator: import("@playwright/test").Locator, value: string): Promise<void> {
  await locator.fill(value);
  await locator.blur();
}

test("DS split-depth Inspector edits independent bands, persists, then imports Moho and renders dynamic partition", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(300_000);
  const { dir } = await openShallowSection(page, request);
  const mode = page.getByLabel("剖面色标模式");
  await expect(mode).toHaveValue("uniform");
  await expectNoPageScroll(page);
  await expect(page.getByLabel("分界深度（km）")).toHaveCount(0);
  await expect(page.getByTestId("section-band-upper")).toHaveCount(0);

  // Dynamic forms: only split mode reveals the boundary and two band editors.
  const initial = await waitForSectionApply(page, async () => {
    await mode.selectOption("split_depth");
  });
  expect(initial.metadata.section_color_scale?.mode).toBe("split_depth");
  expect(initial.metadata.color_scale).toBeNull();
  await expect(page.getByLabel("分界深度（km）")).toHaveValue("100");
  await expect(page.getByTestId("split-depth-range")).toContainText("0–200 km");
  await expect(page.getByTestId("section-band-upper")).toBeVisible();
  await expect(page.getByTestId("section-band-lower")).toBeVisible();

  // Fixed boundary validates and both palettes/ranges are independent in the UI.
  const fixed = await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("分界深度（km）"), "60");
  });
  expect(fixed.metadata.section_color_scale?.boundary_depth_km).toBe(60);

  const warm = await waitForSectionApply(page, async () => {
    await page.getByLabel("上区色标").selectOption("coolwarm");
  });
  expect(warm.metadata.section_color_scale?.upper.colormap).toBe("coolwarm");
  expect(warm.metadata.section_color_scale?.lower.colormap).toBe("RdBu");

  const percentile = await waitForSectionApply(page, async () => {
    await page.getByLabel("上区范围模式").selectOption("percentile");
  });
  expect(percentile.metadata.section_color_scale?.upper.range_mode).toBe("percentile");
  await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("上区百分位下限"), "10");
  });
  await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("上区百分位上限"), "90");
  });
  const manual = await waitForSectionApply(page, async () => {
    await page.getByLabel("下区范围模式").selectOption("fixed");
  });
  expect(manual.metadata.section_color_scale?.lower.range_mode).toBe("fixed");
  await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("下区最小值"), "4");
  });
  await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("下区最大值"), "4.5");
  });
  const labeled = await waitForSectionApply(page, async () => {
    await page.getByLabel("上区反转色带").check();
    await fillAndBlur(page.getByLabel("上区色条标签"), "Upper Picked");
  });
  expect(labeled.metadata.section_color_scale?.upper.reverse).toBe(true);
  expect(labeled.metadata.section_color_scale?.upper.label).toBe("Upper Picked");
  expect(labeled.metadata.section_color_scale?.lower.label).toBe("Lower (>=60 km) · vs (km/s)");
  const hiddenBand = await waitForSectionApply(page, async () => {
    await page.getByLabel("下区显示色条").uncheck();
  });
  expect(hiddenBand.metadata.section_color_scale?.lower.show_colorbar).toBe(false);
  await expect(page.getByLabel("下区色条标签")).toHaveCount(0);
  await waitForSectionApply(page, async () => {
    await page.getByLabel("下区显示色条").check();
  });

  // Boundary line is dynamic too: hide it, then show with a custom style.
  const hiddenLine = await waitForSectionApply(page, async () => {
    await page.getByLabel("显示分界线").uncheck();
  });
  expect(hiddenLine.metadata.section_color_scale?.boundary_visible).toBe(false);
  const styledLine = await waitForSectionApply(page, async () => {
    await page.getByLabel("显示分界线").check();
    await fillAndBlur(page.getByLabel("分界线颜色"), "#c0392b");
    await fillAndBlur(page.getByLabel("分界线宽（pt）"), "1.3");
    await page.getByLabel("分界线线型").selectOption("dotted");
  });
  expect(styledLine.metadata.section_color_scale?.boundary_color).toBe("#c0392b");
  expect(styledLine.metadata.section_color_scale?.boundary_linewidth).toBe(1.3);
  expect(styledLine.metadata.section_color_scale?.boundary_linestyle).toBe("dotted");

  await page.screenshot({ path: shotPath("ds-fixed-depth-inspector", testInfo), animations: "disabled" });

  // Save and reload restores the split config, boundary line and bands.
  const saved = page.waitForResponse(
    (res) => res.url().endsWith("/api/project/save") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: "保存", exact: true }).click();
  expect((await saved).status()).toBe(200);
  await page.reload();
  await waitForImage(page, "section-image");
  await page.getByRole("tab", { name: "色标" }).click();
  await expect(page.getByLabel("剖面色标模式")).toHaveValue("split_depth");
  await expect(page.getByLabel("分界深度（km）")).toHaveValue("60");
  await expect(page.getByLabel("上区色标")).toHaveValue("coolwarm");
  await expect(page.getByLabel("上区范围模式")).toHaveValue("percentile");
  await expect(page.getByLabel("上区百分位下限")).toHaveValue("10");
  await expect(page.getByLabel("上区色条标签")).toHaveValue("Upper Picked");
  await expect(page.getByLabel("下区范围模式")).toHaveValue("fixed");
  await expect(page.getByLabel("下区最小值")).toHaveValue("4");
  await expect(page.getByLabel("分界线颜色")).toHaveValue("#c0392b");
  await expect(page.getByLabel("分界线线型")).toHaveValue("dotted");

  // Moho is imported through the existing generic model wizard: lon/lat/depth
  // table, explicit columns, moho_depth=km. It is a 2-D scalar model.
  await page.getByRole("button", { name: "添加二维模型（Moho）" }).click();
  const dialog = page.getByRole("dialog", { name: "添加模型" });
  await expect(dialog).toBeVisible();
  await fillAndBlur(dialog.getByLabel("模型 id"), "moho");
  await fillAndBlur(dialog.getByLabel("显示名称"), "Synthetic undulating Moho");
  await fillAndBlur(dialog.getByLabel("本地路径（相对工程目录）"), "moho_source.csv");
  await dialog.getByRole("button", { name: "检查文件" }).click();
  await expect(dialog.getByLabel("列映射（顺序，逗号分隔；可用 ignore）")).toBeVisible();
  await fillAndBlur(dialog.getByLabel("列映射（顺序，逗号分隔；可用 ignore）"), "longitude, latitude, moho_depth");
  await fillAndBlur(dialog.getByLabel("单位（key=value，逗号/换行）"), "moho_depth=km");
  expect(await dialog.getByLabel("有表头").isChecked()).toBe(true);
  await waitForSectionApply(page, async () => {
    await dialog.getByRole("button", { name: "添加模型", exact: true }).click();
  });
  await expect(page.getByLabel("剖面色标模式").locator('option[value="split_moho"]')).toBeEnabled();
  await expect(page.getByLabel("剖面色标模式")).toHaveValue("split_depth");

  // Selecting Moho reveals model/variable/datum controls. With the newly added
  // model's default unspecified datum, the section must fail explicitly — not
  // fall back to the previous fixed boundary.
  const putPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/project") && res.request().method() === "PUT",
  );
  const mapPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/render/preview") && res.request().method() === "POST",
  );
  const sectionPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/render/section") && res.request().method() === "POST",
  );
  await page.getByLabel("剖面色标模式").selectOption("split_moho");
  expect((await putPromise).status()).toBe(200);
  expect((await mapPromise).status()).toBe(200);
  const failedSection = await sectionPromise;
  expect(failedSection.status()).toBe(422);
  expect((await failedSection.json()).error.code).toBe("section_moho_depth_datum_required");
  await expect(page.getByLabel("Moho 模型")).toHaveValue("moho");
  await expect(page.getByLabel("Moho 深度变量")).toHaveValue("moho_depth");
  await expect(page.getByLabel("Moho 深度基准")).toHaveValue("unspecified");

  // Explicitly align the Moho datum with the velocity model (both sea_level).
  const moho = await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("Moho 深度基准"), "sea_level");
  });
  const split = moho.metadata.section_color_scale;
  expect(split?.mode).toBe("split_moho");
  expect(split?.moho_model).toBe("moho");
  expect(split?.moho_variable).toBe("moho_depth");
  expect(split?.moho_depth_datum).toBe("sea_level");
  expect(split?.boundary_valid_samples).toBe(201);
  expect((split?.boundary_depths_km ?? []).length).toBe(201);
  expect((split?.boundary_depths_km ?? []).filter((value) => value !== null).length).toBe(201);
  expect(Math.max(...(split?.boundary_depths_km ?? []).filter((value): value is number => value !== null))).toBeGreaterThan(60);
  expect(Math.min(...(split?.boundary_depths_km ?? []).filter((value): value is number => value !== null))).toBeLessThan(30);
  await expect(page.getByTestId("split-partition-status")).toContainText("Moho 有效 201/201");
  await expect(page.getByTestId("upper-range")).toBeVisible();
  await expectNoPageScroll(page);
  const defaultLabels = await waitForSectionApply(page, async () => {
    await fillAndBlur(page.getByLabel("上区色条标签"), "");
  });
  expect(defaultLabels.metadata.section_color_scale?.upper.label).toBe("Crust · vs (km/s)");
  expect(defaultLabels.metadata.section_color_scale?.lower.label).toBe("Mantle · vs (km/s)");
  await page.locator(".inspector-scroll").evaluate((element) => { element.scrollTop = 0; });
  await page.screenshot({ path: shotPath("ds-moho-split-inspector", testInfo), animations: "disabled" });

  const savedMoho = page.waitForResponse(
    (res) => res.url().endsWith("/api/project/save") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: "保存", exact: true }).click();
  expect((await savedMoho).status()).toBe(200);
  await page.reload();
  await waitForImage(page, "section-image");
  await page.getByRole("tab", { name: "色标" }).click();
  await expect(page.getByLabel("剖面色标模式")).toHaveValue("split_moho");
  await expect(page.getByLabel("Moho 模型")).toHaveValue("moho");
  await expect(page.getByLabel("Moho 深度变量")).toHaveValue("moho_depth");
  await expect(page.getByLabel("Moho 深度基准")).toHaveValue("sea_level");
  await expect(page.getByLabel("上区范围模式")).toHaveValue("percentile");
  await expect(page.getByLabel("下区范围模式")).toHaveValue("fixed");
  await expect(page.getByLabel("上区色标")).toHaveValue("coolwarm");
  const afterReload = await request.get("/api/project");
  const finalConfig = (await afterReload.json()).config as ProjectConfig;
  expect(finalConfig.section_color_scale.mode).toBe("split_moho");
  expect(finalConfig.section_color_scale.moho_model).toBe("moho");
  expect(finalConfig.models.find((model) => model.id === "moho")?.depth_datum).toBe("sea_level");
  expect(finalConfig.models.find((model) => model.id === "moho")?.units.moho_depth).toBe("km");
  expect(dir.length).toBeGreaterThan(0);
});


test("DS split colorbar pair can be placed in one row below the section", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(120_000);
  await openShallowSection(page, request);
  const dualPosition = page.getByLabel("双色条位置");
  // Discoverable before choosing a split mode, but disabled for the single uniform bar.
  await expect(dualPosition).toBeVisible();
  await expect(dualPosition).toBeDisabled();
  await expect(page.getByRole("heading", { name: "色标方案" })).toBeVisible();
  await waitForSectionApply(page, async () => {
    await page.getByLabel("剖面色标模式").selectOption("split_depth");
  });
  await expect(dualPosition).toBeEnabled();
  await expect(dualPosition).toHaveValue("right");
  // In the dedicated section view, map-only top-level colorbar controls are hidden.
  await expect(page.getByRole("heading", { name: "色标方案" })).toHaveCount(0);
  await expect(page.getByLabel("选择色标", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("色标范围模式")).toHaveCount(0);
  await expect(page.getByLabel("色条位置", { exact: true })).toHaveCount(0);
  const bottom = await waitForSectionApply(page, async () => {
    await dualPosition.selectOption("bottom");
  });
  expect(bottom.metadata.section_color_scale?.mode).toBe("split_depth");
  await expect(dualPosition).toHaveValue("bottom");
  const project = await request.get("/api/project");
  const config = (await project.json()).config as ProjectConfig;
  expect(config.section_color_scale.upper.colorbar_position).toBe("bottom");
  expect(config.section_color_scale.lower.colorbar_position).toBe("bottom");
  await expectNoPageScroll(page);
  await page.screenshot({
    path: testInfo.outputPath("ds-bottom-split-colorbar.png"),
    animations: "disabled",
  });
  // Split view shows the map as well, so the map colorbar controls return.
  await waitForSectionApply(page, async () => {
    await page.getByRole("button", { name: "分屏", exact: true }).click();
  });
  await expect(dualPosition).toBeVisible();
  await expect(page.getByRole("heading", { name: "色标方案" })).toBeVisible();
});
