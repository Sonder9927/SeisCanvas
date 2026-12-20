import { cpSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import type { ExportResponse, PreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const synthetic = path.join(repoRoot, "tests/fixtures/synthetic");
function shotPath(stem: string, testInfo: TestInfo): string {
  // Intermediate process screenshots are not persistent acceptance evidence;
  // Playwright keeps them with the test output artifact only.
  const suffix = testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
  return testInfo.outputPath(`${stem}-${suffix}.png`);
}

async function waitForImage(page: Page, testId = "preview-image"): Promise<void> {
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

async function openConfig(
  page: Page,
  request: APIRequestContext,
  configPath: string,
): Promise<PreviewResponse> {
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);
  const previewPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  const response = await previewPromise;
  expect(response.status(), await response.text()).toBe(200);
  const preview = (await response.json()) as PreviewResponse;
  await waitForImage(page);
  return preview;
}

async function openSyntheticCopy(
  page: Page,
  request: APIRequestContext,
): Promise<{ dir: string; configPath: string; preview: PreviewResponse }> {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-ui-refinement-"));
  cpSync(synthetic, dir, { recursive: true });
  const configPath = path.join(dir, "seiscanvas.toml");
  const preview = await openConfig(page, request, configPath);
  return { dir, configPath, preview };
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

async function waitForApply(page: Page, action: () => Promise<void>): Promise<PreviewResponse> {
  const projectResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  const previewResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await action();
  const put = await projectResponse;
  expect(put.status(), await put.text()).toBe(200);
  const preview = await previewResponse;
  expect(preview.status(), await preview.text()).toBe(200);
  const body = (await preview.json()) as PreviewResponse;
  await expect(page.getByTestId("render-status")).toContainText(`rev ${body.revision}`);
  await waitForImage(page);
  await expect(page.locator(".canvas-busy")).toHaveCount(0);
  return body;
}

test("generic model management accepts arbitrary ANT period, depth, 2-D names and same-type twins", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(300_000);
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-ui1-"));
  const configPath = path.join(dir, "seiscanvas.toml");
  writeFileSync(configPath, 'version = 1\n\n[project]\nname = "UI-1 generic models"\n', "utf8");
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);
  const firstPreview = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  expect((await firstPreview).status()).toBe(200);
  await waitForImage(page);
  await expect(page.getByLabel("快速选择模型")).toBeVisible();

  const antFile = path.join(dir, "ant_phase.csv");
  const antLines = readFileSync(path.join(synthetic, "data", "tpwt", "combined.csv"), "utf8").split("\n");
  antLines[0] = "lon,lat,period,c";
  writeFileSync(antFile, antLines.join("\n"), "utf8");
  const antTwinFile = path.join(dir, "ant_phase_twin.csv");
  writeFileSync(antTwinFile, antLines.join("\n"), "utf8");
  const depthFile = path.join(dir, "generic_depth.csv");
  const depthLines = readFileSync(path.join(synthetic, "data", "fft.csv"), "utf8").split("\n");
  depthLines[0] = "lon,lat,z,p,s";
  writeFileSync(depthFile, depthLines.join("\n"), "utf8");
  const planarFile = path.join(dir, "generic_2d.csv");
  const planarLines = readFileSync(path.join(synthetic, "data", "controls", "hole.csv"), "utf8").split("\n");
  planarLines[0] = "lon,lat,field";
  writeFileSync(planarFile, planarLines.join("\n"), "utf8");

  async function addModel(options: {
    file: string;
    id: string;
    name: string;
    columns?: string;
    units: string;
  }): Promise<PreviewResponse> {
    await page.getByRole("button", { name: "＋ 添加模型" }).click();
    const dialog = page.getByRole("dialog", { name: "添加模型" });
    await expect(dialog).toBeVisible();
    const idField = page.getByLabel("模型 id");
    await idField.fill(options.id);
    await idField.press("Tab");
    const nameField = page.getByLabel("显示名称");
    await nameField.fill(options.name);
    await nameField.press("Tab");
    await page.getByLabel("上传模型数据文件").setInputFiles(options.file);
    const pathField = page.getByLabel("本地路径（相对工程目录）");
    await expect(pathField).toHaveValue(/uploads\//);
    await page.getByRole("button", { name: "检查文件" }).click();
    await expect(page.getByText(/检测：有表头 · comma/)).toBeVisible();
    if (options.columns !== undefined) {
      const columnsField = page.getByLabel("列映射（顺序，逗号分隔；可用 ignore）");
      await columnsField.fill(options.columns);
      await columnsField.press("Tab");
    }
    const unitsField = page.getByLabel("单位（key=value，逗号/换行）");
    await unitsField.fill(options.units);
    await unitsField.press("Tab");
    const preview = await waitForApply(page, async () => {
      await page.getByRole("button", { name: "添加模型", exact: true }).click();
    });
    await expect(dialog).toHaveCount(0);
    return preview;
  }

  await addModel({
    file: antFile,
    id: "ant-rayleigh",
    name: "ANT Rayleigh synthetic",
    units: "period=s, c=km/s",
  });
  const antButton = page.getByRole("button", { name: "选择模型 ant-rayleigh" });
  await expect(antButton).toContainText("周期模型");
  await expect(antButton).toContainText("ANT Rayleigh synthetic");
  let preview = await waitForApply(page, async () => {
    await antButton.click();
  });
  expect(preview.metadata.scientific?.model_id).toBe("ant-rayleigh");
  expect(preview.metadata.scientific?.variable).toBe("c");
  expect(preview.metadata.scientific?.level_axis).toBe("period");
  expect(preview.metadata.scientific?.level).toBe(10);

  const antPeriodInput = page.getByLabel("周期 s", { exact: true });
  await antPeriodInput.fill("60");
  preview = await waitForApply(page, async () => {
    await antPeriodInput.press("Enter");
  });
  expect(preview.metadata.scientific?.level).toBe(60);
  expect(preview.metadata.scientific?.level_interpolated).toBe(false);
  await antPeriodInput.fill("40");
  preview = await waitForApply(page, async () => {
    await antPeriodInput.press("Enter");
  });
  expect(preview.metadata.scientific?.level).toBe(40);

  await page.getByRole("tab", { name: "导出" }).click();
  const format = page.getByLabel("导出格式");
  preview = await waitForApply(page, async () => {
    await format.selectOption("png");
  });
  await page.getByLabel("导出目标").selectOption("map");
  const exportResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/export") && response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: /导出 地图（PNG）/ })
    .click();
  const exported = await exportResponse;
  expect(exported.status(), await exported.text()).toBe(200);
  const exportedBody = (await exported.json()) as ExportResponse;
  expect(exportedBody.format).toBe("png");
  expect(exportedBody.target).toBe("map");
  expect(exportedBody.dpi).toBe(300);
  expect(existsSync(exportedBody.path)).toBe(true);
  expect(readFileSync(exportedBody.path).subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  expect(exportedBody.filename).toContain("ant-rayleigh");

  const saveResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project/save") && response.request().method() === "POST",
  );
  await page.keyboard.press("Control+s");
  expect((await saveResponse).status()).toBe(200);
  await expect(page.locator(".save-state")).toContainText("已保存");
  const reloaded = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.reload();
  preview = (await (await reloaded).json()) as PreviewResponse;
  await waitForImage(page);
  await expect(page.getByLabel("快速选择模型")).toHaveValue("ant-rayleigh");
  expect(preview.metadata.scientific?.model_id).toBe("ant-rayleigh");
  expect(preview.metadata.scientific?.level).toBe(40);

  // Add a second same-type model, then arbitrary-name depth and 2-D models.
  await addModel({
    file: antTwinFile,
    id: "ant-rayleigh-b",
    name: "Second ANT model (synthetic)",
    units: "period=s, c=km/s",
  });
  await addModel({
    file: depthFile,
    id: "my-depth-model",
    name: "My arbitrary depth model",
    columns: "longitude, latitude, depth, vp, wave_speed",
    units: "depth=km, vp=km/s, wave_speed=km/s",
  });
  await addModel({
    file: planarFile,
    id: "plain-2d",
    name: "My plain 2-D model",
    units: "field=km/s",
  });
  await page.getByLabel("快速选择模型").selectOption("ant-rayleigh-b");
  preview = await waitForApply(page, async () => {
    await page.getByLabel("快速选择模型").selectOption("ant-rayleigh-b");
  });
  expect(preview.metadata.scientific?.model_id).toBe("ant-rayleigh-b");
  expect(preview.metadata.scientific?.level_axis).toBe("period");
  await page.getByLabel("快速选择模型").selectOption("my-depth-model");
  preview = await waitForApply(page, async () => {
    await page.getByLabel("快速选择模型").selectOption("my-depth-model");
  });
  expect(preview.metadata.scientific?.level_axis).toBe("depth");
  await page.getByLabel("快速选择变量").selectOption("wave_speed");
  preview = await waitForApply(page, async () => {
    await page.getByLabel("快速选择变量").selectOption("wave_speed");
  });
  expect(preview.metadata.scientific?.variable).toBe("wave_speed");
  expect(preview.metadata.scientific?.level).toBe(100);
  await page.getByLabel("快速选择模型").selectOption("plain-2d");
  preview = await waitForApply(page, async () => {
    await page.getByLabel("快速选择模型").selectOption("plain-2d");
  });
  expect(preview.metadata.scientific?.level_axis).toBeNull();
  expect(preview.metadata.scientific?.variable).toBe("field");
  await expect(page.getByText("二维模型 · 无层级")).toBeVisible();
  await expect(page.getByRole("button", { name: "剖面", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "分屏", exact: true })).toBeDisabled();

  await page.screenshot({ path: shotPath("step1-generic-2d-model", testInfo), animations: "disabled" });
});


test("sidebars collapse independently, restore width and tab state, and keep the figure fitted", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(180_000);
  const { dir, preview } = await openSyntheticCopy(page, request);
  const renderId = await page.getByTestId("map-figure").getAttribute("data-render-id");
  const leftBefore = await page.locator(".left-panel").boundingBox();
  const rightBefore = await page.locator(".right-panel").boundingBox();
  const paneBefore = await page.getByTestId("map-pane").boundingBox();
  expect(leftBefore).not.toBeNull();
  expect(rightBefore).not.toBeNull();
  expect(paneBefore).not.toBeNull();

  await page.getByRole("tab", { name: "数据" }).click();
  await page.getByRole("button", { name: "折叠模型面板" }).click();
  await expect(page.locator(".left-panel")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "展开模型面板" })).toBeVisible();
  await expect
    .poll(async () => (await page.getByTestId("map-pane").boundingBox())?.width ?? 0)
    .toBeGreaterThan(paneBefore!.width + 20);
  await expect(page.getByTestId("map-figure")).toHaveAttribute("data-render-id", renderId!);
  await page.getByRole("button", { name: "展开模型面板" }).click();
  await expect(page.locator(".left-panel")).toBeVisible();
  expect((await page.locator(".left-panel").boundingBox())!.width).toBeCloseTo(leftBefore!.width, 0);

  await page.getByRole("button", { name: "折叠属性面板" }).click();
  await expect(page.locator(".right-panel")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "展开属性面板" })).toBeVisible();
  await page.getByRole("button", { name: "展开属性面板" }).click();
  await expect(page.locator(".right-panel")).toBeVisible();
  await expect(page.getByRole("tab", { name: "数据" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("inspector-data")).toBeVisible();
  expect((await page.locator(".right-panel").boundingBox())!.width).toBeCloseTo(rightBefore!.width, 0);

  const rightHandle = page.getByRole("separator", { name: "调整属性面板宽度" });
  const handle = await rightHandle.boundingBox();
  expect(handle).not.toBeNull();
  await page.mouse.move(handle!.x + 3, handle!.y + 120);
  await page.mouse.down();
  await page.mouse.move(handle!.x - 30, handle!.y + 120, { steps: 4 });
  await page.mouse.up();
  await expect
    .poll(async () => (await page.locator(".right-panel").boundingBox())?.width ?? 0)
    .toBeGreaterThan(rightBefore!.width + 15);
  const widened = (await page.locator(".right-panel").boundingBox())!.width;

  await page.getByRole("button", { name: "折叠属性面板" }).click();
  await page.getByRole("button", { name: "折叠模型面板" }).click();
  await expect(page.locator(".left-panel")).toHaveCount(0);
  await expect(page.locator(".right-panel")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "展开模型面板" })).toBeVisible();
  await expect(page.getByRole("button", { name: "展开属性面板" })).toBeVisible();
  await expectNoPageScroll(page);
  await expect
    .poll(async () => (await page.getByTestId("map-pane").boundingBox())?.width ?? 0)
    .toBeGreaterThan(paneBefore!.width + 30);
  const imageBox = await page.getByTestId("preview-image").boundingBox();
  const paneBox = await page.getByTestId("map-pane").boundingBox();
  expect(imageBox).not.toBeNull();
  expect(paneBox).not.toBeNull();
  expect(imageBox!.x).toBeGreaterThanOrEqual(paneBox!.x - 1);
  expect(imageBox!.y).toBeGreaterThanOrEqual(paneBox!.y - 1);
  expect(imageBox!.x + imageBox!.width).toBeLessThanOrEqual(paneBox!.x + paneBox!.width + 1);
  expect(imageBox!.y + imageBox!.height).toBeLessThanOrEqual(paneBox!.y + paneBox!.height + 1);
  await expect(page.getByTestId("map-figure")).toHaveAttribute("data-render-id", preview.render_id);

  await page.screenshot({ path: shotPath("step2-both-sidebars-collapsed", testInfo), animations: "disabled" });

  // Collapse state and widths are local layout preferences; a reload keeps both.
  const reloaded = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.reload();
  await waitForImage(page);
  await (await reloaded).finished();
  await expect(page.locator(".left-panel")).toHaveCount(0);
  await expect(page.locator(".right-panel")).toHaveCount(0);
  await page.getByRole("button", { name: "展开属性面板" }).click();
  await expect(page.locator(".right-panel")).toBeVisible();
  expect((await page.locator(".right-panel").boundingBox())!.width).toBeCloseTo(widened, 0);
  await page.getByRole("button", { name: "展开模型面板" }).click();
  await page.screenshot({ path: shotPath("step2-restored-sidebars", testInfo), animations: "disabled" });
  await expectNoPageScroll(page);
  // The copied synthetic project is the evidence source only; no source data was edited.
  expect(existsSync(path.join(dir, "seiscanvas.toml"))).toBe(true);
});


test("depth and period sliders use native-index steps, accept interpolated values and reject out-of-range input", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(240_000);
  const { dir, preview: initial } = await openSyntheticCopy(page, request);
  let preview = initial;
  const fftLevels = [100, 150, 200, 250, 300, 350, 400, 450, 500];
  const slider = page.getByTestId("level-slider");
  await expect(page.getByTestId("level-control")).toBeVisible();
  await expect(slider).toHaveValue("4");
  await expect(page.getByTestId("level-kind")).toHaveText("原生层");
  await expect(page.locator(".level-bounds")).toContainText("100");
  await expect(page.locator(".level-bounds")).toContainText("500");
  await expect(page.locator(".canvas-busy")).toHaveCount(0);

  const box = await slider.boundingBox();
  expect(box).not.toBeNull();
  let projectPuts = 0;
  let previewPosts = 0;
  const onRequest = (req: { method: () => string; url: () => string }) => {
    if (req.method() === "PUT" && req.url().endsWith("/api/project")) projectPuts += 1;
    if (req.method() === "POST" && req.url().endsWith("/api/render/preview")) previewPosts += 1;
  };
  page.on("request", onRequest);
  const dragResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  // Pointer drag on the real range element, not a store/API shortcut. The
  // debounce must collapse the intermediate input events into one final apply.
  await page.mouse.move(box!.x + box!.width * 0.5, box!.y + box!.height / 2);
  await page.mouse.down();
  await page.mouse.move(box!.x + box!.width * 0.82, box!.y + box!.height / 2, { steps: 10 });
  await page.mouse.up();
  preview = (await (await dragResponse).json()) as PreviewResponse;
  page.off("request", onRequest);
  expect(projectPuts).toBe(1);
  expect(previewPosts).toBe(1);
  await expect(page.locator(".canvas-busy")).toHaveCount(0);
  const draggedLevel = preview.metadata.scientific?.level ?? -1;
  const draggedIndex = fftLevels.indexOf(draggedLevel);
  expect(draggedIndex).toBeGreaterThan(4);
  expect(preview.metadata.scientific?.level_interpolated).toBe(false);

  preview = await waitForApply(page, async () => {
    await slider.focus();
    await page.keyboard.press("ArrowRight");
  });
  expect(preview.metadata.scientific?.level).toBe(fftLevels[draggedIndex + 1]);

  const levelInput = page.getByLabel("深度 km", { exact: true });
  const renderBefore = await page.getByTestId("map-figure").getAttribute("data-render-id");
  await levelInput.fill("50");
  await levelInput.press("Enter");
  await expect(page.getByTestId("level-error")).toBeVisible();
  await expect(page.getByTestId("level-error")).toContainText("100–500");
  await page.waitForTimeout(700);
  await expect(page.getByTestId("map-figure")).toHaveAttribute("data-render-id", renderBefore!);

  await levelInput.fill("125");
  preview = await waitForApply(page, async () => {
    await levelInput.press("Enter");
  });
  expect(preview.metadata.scientific?.level).toBe(125);
  expect(preview.metadata.scientific?.requested_level).toBe(125);
  expect(preview.metadata.scientific?.level_interpolated).toBe(true);
  await expect(page.getByTestId("level-kind")).toHaveText("插值层");
  await expect(page.getByTestId("level-error")).toHaveCount(0);

  preview = await waitForApply(page, async () => {
    await page.getByRole("button", { name: "后一深度层", exact: true }).click();
  });
  expect(preview.metadata.scientific?.level).toBe(150);
  expect(preview.metadata.scientific?.level_interpolated).toBe(false);
  preview = await waitForApply(page, async () => {
    await page.getByRole("button", { name: "前一深度层", exact: true }).click();
  });
  expect(preview.metadata.scientific?.level).toBe(100);

  // MCMC has native depths [0, 10, 20, 40, 70, 100, 150, 200]; the index
  // slider must step by real level, not fabricate a uniform physical step.
  preview = await waitForApply(page, async () => {
    await page.getByLabel("快速选择模型").selectOption("mcmc");
  });
  expect(preview.metadata.scientific?.level_axis).toBe("depth");
  expect(preview.metadata.scientific?.level).toBe(0);
  await expect(slider).toHaveValue("0");
  await expect(page.locator(".level-bounds")).toContainText("200");
  preview = await waitForApply(page, async () => {
    await slider.focus();
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
  });
  expect(preview.metadata.scientific?.level).toBe(20);
  preview = await waitForApply(page, async () => {
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
  });
  expect(preview.metadata.scientific?.level).toBe(70);
  await expect(slider).toHaveValue("4");
  await page.screenshot({ path: shotPath("step3-nonuniform-depth-slider", testInfo), animations: "disabled" });

  // A period project uses the same control with its own axis/unit.
  preview = await openConfig(page, request, path.join(dir, "tpwt.toml"));
  expect(preview.metadata.scientific?.level_axis).toBe("period");
  expect(preview.metadata.scientific?.level).toBe(40);
  const periodSlider = page.getByTestId("level-slider");
  await expect(periodSlider).toHaveValue("3");
  const periodInput = page.getByLabel("周期 s", { exact: true });
  await expect(periodInput).toHaveValue("40");
  await periodInput.fill("60");
  preview = await waitForApply(page, async () => {
    await periodInput.press("Enter");
  });
  expect(preview.metadata.scientific?.level).toBe(60);
  expect(preview.metadata.scientific?.level_interpolated).toBe(false);
  await expect(page.getByRole("button", { name: "剖面", exact: true })).toBeDisabled();

  // 2-D models hide the level control and have no synthetic slider.
  preview = await openConfig(page, request, path.join(dir, "hole.toml"));
  expect(preview.metadata.scientific?.level_axis).toBeNull();
  await expect(page.getByTestId("level-control")).toHaveCount(0);
  await expect(page.getByLabel("深度 km", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("周期 s", { exact: true })).toHaveCount(0);
  await expect(page.getByText("二维模型 · 无层级")).toBeVisible();
});

test("manual apply mode queues edits without rendering until the apply action", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  const { preview: initial } = await openSyntheticCopy(page, request);
  expect(initial.metadata.scientific?.level).toBe(300);
  const autoButton = page.getByRole("button", { name: "实时预览", exact: true });
  const manualButton = page.getByRole("button", { name: "手动应用", exact: true });
  await expect(autoButton).toHaveAttribute("aria-pressed", "true");
  await manualButton.click();
  await expect(manualButton).toHaveAttribute("aria-pressed", "true");

  let requests = 0;
  const counter = (req: { method: () => string; url: () => string }) => {
    if (
      (req.method() === "PUT" && req.url().endsWith("/api/project")) ||
      (req.method() === "POST" && req.url().endsWith("/api/render/preview"))
    ) {
      requests += 1;
    }
  };
  page.on("request", counter);
  const renderId = await page.getByTestId("map-figure").getAttribute("data-render-id");
  const levelInput = page.getByLabel("深度 km", { exact: true });
  await levelInput.fill("350");
  await levelInput.press("Enter");
  await page.waitForTimeout(800);
  expect(requests).toBe(0);
  await expect(page.getByTestId("map-figure")).toHaveAttribute("data-render-id", renderId!);
  await expect(page.getByTestId("apply-state")).toContainText("待应用");
  page.off("request", counter);

  const applied = await waitForApply(page, async () => {
    await page.getByRole("button", { name: "应用", exact: true }).click();
  });
  expect(applied.metadata.scientific?.level).toBe(350);
  await expect(page.getByTestId("apply-state")).toHaveCount(0);
  await autoButton.click();
  await expect(autoButton).toHaveAttribute("aria-pressed", "true");
});


test("Inspector is task-focused, state-driven and free of registry/code copy", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(180_000);
  const { dir } = await openSyntheticCopy(page, request);
  await expect(page.getByTestId("inspector-color")).toBeVisible();
  const visibleText = await page.locator("body").innerText();
  for (const term of ["白名单来自", "白名单未核实", "registry", "colorbrewer:", "current_slice", "Figure builder"]) {
    expect(visibleText, term).not.toContain(term);
  }
  await expect(page.getByTestId("current-range")).toContainText("-5 – 5");
  await expect(page.getByLabel("反转色带")).toBeVisible();
  await expect(page.getByLabel("显示色条")).toBeVisible();
  // The fixture has a fixed manual range, so symmetric/center controls are intentionally absent.
  await expect(page.getByLabel("对称范围")).toHaveCount(0);
  await expect(page.getByLabel("中心值")).toHaveCount(0);

  // Tick values survive hiding and showing colorbar secondary controls.
  const ticks = page.getByLabel("色条刻度");
  await ticks.fill("-4, -2, 0, 2, 4");
  await waitForApply(page, async () => { await ticks.press("Tab"); });
  const colorbarSwitch = page.getByLabel("显示色条");
  await waitForApply(page, async () => { await colorbarSwitch.uncheck(); });
  await expect(page.getByLabel("色条位置")).toHaveCount(0);
  await expect(page.getByLabel("标签")).toHaveCount(0);
  await expect(page.getByLabel("色条刻度")).toHaveCount(0);
  await waitForApply(page, async () => { await colorbarSwitch.check(); });
  await expect(page.getByLabel("色条位置")).toHaveValue("right");
  await expect(page.getByLabel("色条刻度")).toHaveValue("-4, -2, 0, 2, 4");

  await waitForApply(page, async () => {
    await page.getByLabel("色标范围模式").selectOption("auto");
  });
  await expect(page.getByLabel("对称范围")).toBeVisible();
  await expect(page.getByLabel("中心值")).toBeVisible();
  await expect(page.getByLabel("最小值")).toHaveCount(0);
  await expect(page.getByLabel("最大值")).toHaveCount(0);

  for (const [tab, testId] of [
    ["地图", "inspector-map"],
    ["数据", "inspector-data"],
    ["样式", "inspector-style"],
    ["导出", "inspector-export"],
  ] as const) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(page.getByTestId(testId)).toBeVisible();
    const overflow = await page.locator(".inspector-scroll").evaluate((element) => ({
      scrollHeight: element.scrollHeight,
      clientHeight: element.clientHeight,
      scrollWidth: element.scrollWidth,
      clientWidth: element.clientWidth,
    }));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.clientWidth + 1);
    await expect(page.getByRole("tab", { name: tab })).toHaveAttribute("aria-selected", "true");
  }
  await page.getByRole("tab", { name: "数据" }).click();
  const dataText = await page.locator(".inspector-scroll").innerText();
  expect(dataText).not.toContain("current_slice");
  expect(dataText).not.toContain("station_hull");
  expect(dataText).toContain("当前数据");

  await page.getByRole("tab", { name: "色标" }).click();
  await page.getByLabel("选择色标").click();
  await expect(page.getByRole("option", { name: "RdBu", exact: true })).toBeVisible();
  await expect(page.getByRole("option", { name: "seis", exact: true })).toHaveCount(0);
  await page.getByLabel("选择色标").click();

  const cptFile = path.join(dir, "data", "synthetic_test.cpt");
  await waitForApply(page, async () => {
    await page.getByLabel("导入 CPT 文件").setInputFiles(cptFile);
  });
  await expect(page.getByLabel("选择色标")).toContainText("CPT · synthetic_test");
  await page.getByLabel("选择色标").click();
  await expect(page.getByRole("option", { name: "synthetic_test", exact: true })).toBeVisible();
  await expect(page.locator(".cmap-option").filter({ hasText: "已导入 CPT" })).toHaveCount(0);
  await waitForApply(page, async () => {
    await page.getByRole("option", { name: "synthetic_test", exact: true }).click();
  });
  await expect(page.getByLabel("选择色标")).toContainText("CPT · synthetic_test");
  await page.screenshot({ path: shotPath("step4-inspector-color-light", testInfo), animations: "disabled" });

  // Theme is a completely separate UI preference; the scientific image config must not change.
  const themeButton = page.getByRole("button", { name: /主题：/ });
  for (let index = 0; index < 4; index += 1) {
    if ((await page.locator("html").getAttribute("data-theme")) === "dark") break;
    await themeButton.click();
  }
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expectNoPageScroll(page);
  await page.getByRole("tab", { name: "色标" }).click();
  await page.locator(".inspector-scroll").evaluate((element) => { element.scrollTop = 0; });
  await page.screenshot({ path: shotPath("step4-inspector-color-dark", testInfo), animations: "disabled" });
});
