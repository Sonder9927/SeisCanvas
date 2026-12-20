import { existsSync, mkdtempSync, mkdirSync, realpathSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { formatCoordinates } from "../src/format";
import type { PreviewResponse, QueryResponse } from "../src/types";

const assetsDir = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "docs",
  "validation",
  "v0.1.0",
  "assets",
);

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

async function openFreshProject(
  page: Page,
  request: APIRequestContext,
  name = "Stage 3 E2E",
): Promise<{ dir: string; configPath: string; preview: PreviewResponse }> {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-stage3-"));
  const configPath = path.join(dir, "seiscanvas.toml");
  writeFileSync(configPath, `version = 1\n\n[project]\nname = "${name}"\n`, "utf8");
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status()).toBe(200);
  const previewPromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const projectPromise = page.waitForResponse((response) => response.url().endsWith("/api/project"));
  await page.goto("/");
  const [previewResponse] = await Promise.all([previewPromise, projectPromise]);
  expect(previewResponse.status()).toBe(200);
  const preview = (await previewResponse.json()) as PreviewResponse;
  await waitForImage(page, "preview-image");
  await expect(page.getByText("v0.1.0 · 工作台")).toBeVisible();
  return { dir, configPath, preview };
}

async function waitForApply(
  page: Page,
  action: () => Promise<void>,
  options: { section?: boolean } = {},
): Promise<PreviewResponse> {
  const projectResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  const previewResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const sectionResponse = options.section
    ? page.waitForResponse(
        (response) => response.url().endsWith("/api/render/section") && response.request().method() === "POST",
      )
    : null;
  await action();
  const put = await projectResponse;
  expect(put.status(), await put.text()).toBe(200);
  const preview = await previewResponse;
  expect(preview.status(), await preview.text()).toBe(200);
  if (sectionResponse !== null) {
    const section = await sectionResponse;
    expect(section.status(), await section.text()).toBe(200);
  }
  const previewBody = (await preview.json()) as PreviewResponse;
  await expect(page.getByTestId("render-status")).toContainText(`rev ${previewBody.revision}`);
  await waitForImage(page, "preview-image");
  await expect(page.locator(".canvas-busy")).toHaveCount(0);
  if (options.section) {
    await waitForImage(page, "section-image");
  }
  return previewBody;
}

async function pixelForLonLat(
  request: APIRequestContext,
  preview: PreviewResponse,
  longitude: number,
  latitude: number,
): Promise<{ x: number; y: number }> {
  const response = await request.post("/api/query", {
    data: {
      render_id: preview.render_id,
      points: [{ kind: "lonlat", longitude, latitude }],
    },
  });
  expect(response.ok()).toBeTruthy();
  const body = (await response.json()) as QueryResponse;
  const result = body.results[0];
  expect(result?.in_map).toBe(true);
  expect(result?.pixel).not.toBeNull();
  return result!.pixel!;
}

async function clickNaturalPixel(
  page: Page,
  preview: PreviewResponse,
  pixel: { x: number; y: number },
): Promise<void> {
  const box = await page.getByTestId("map-figure").boundingBox();
  if (box === null) throw new Error("map figure is not visible");
  await page.mouse.click(
    box.x + (pixel.x / preview.metadata.image.width_px) * box.width,
    box.y + (pixel.y / preview.metadata.image.height_px) * box.height,
  );
}

function writeSyntheticModel(dir: string): string {
  const lines = ["lon,lat,depth,vs"];
  for (const depth of [0, 10, 20]) {
    for (let lat = 30; lat <= 40; lat += 1) {
      for (let lon = 107; lon <= 117; lon += 1) {
        const value = 2 + 0.1 * (lon - 107) + 0.2 * (lat - 30) + 0.05 * depth;
        lines.push(`${lon},${lat},${depth},${value}`);
      }
    }
  }
  const file = path.join(dir, "e2e-model.csv");
  writeFileSync(file, lines.join("\n") + "\n", "utf8");
  return file;
}

test("empty project is a fixed, readable three-column workbench", async ({ page, request }, testInfo) => {
  await openFreshProject(page, request);
  await expect(page.getByText("v0.1.0 · 工作台")).toBeVisible();
  await expect(page.getByLabel("快速选择模型")).toBeVisible();
  await expect(page.getByLabel("选择色标")).toBeVisible();
  await expect(page.locator(".titlebar")).toBeVisible();
  await expect(page.getByTestId("preview-image")).toBeVisible();
  await expect(page.getByTestId("section-pane")).toHaveCount(0);
  await expect(page.getByText(/区域：/)).toBeVisible();
  await expect(page.getByText(/尚无模型|当前没有选中模型/)).toBeVisible();

  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
    scrollHeight: document.documentElement.scrollHeight,
    clientHeight: document.documentElement.clientHeight,
    rootHeight: document.getElementById("root")?.getBoundingClientRect().height ?? 0,
    canvas: document.querySelector(".canvas-area")?.getBoundingClientRect() ?? null,
  }));
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);
  expect(metrics.scrollHeight).toBeLessThanOrEqual(metrics.clientHeight);
  expect(metrics.rootHeight).toBeGreaterThan(700);
  expect(metrics.canvas).not.toBeNull();
  expect(metrics.canvas!.height).toBeGreaterThan(320);
  expect(metrics.canvas!.width).toBeGreaterThan(380);

  const imageBox = await page.getByTestId("preview-image").boundingBox();
  expect(imageBox).not.toBeNull();
  expect(imageBox!.x).toBeGreaterThan(0);
  expect(imageBox!.y).toBeGreaterThan(0);
  const viewport = page.viewportSize();
  expect(viewport).not.toBeNull();
  expect(imageBox!.x + imageBox!.width).toBeLessThanOrEqual(viewport!.width);
  expect(imageBox!.y + imageBox!.height).toBeLessThanOrEqual(viewport!.height);

  mkdirSync(assetsDir, { recursive: true });
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: path.join(assetsDir, "stage-3-workbench-1280x800.png"), animations: "disabled" });
  } else {
    await page.screenshot({ path: path.join(assetsDir, "stage-3-workbench-1440x900-dpr2.png"), animations: "disabled" });
  }

  // Panel collapse / restore and the resizer affordances are real UI state.
  await page.getByRole("button", { name: "折叠属性面板" }).click();
  await expect(page.locator(".right-panel")).toBeHidden();
  await page.getByRole("button", { name: "展开属性面板" }).click();
  await expect(page.locator(".right-panel")).toBeVisible();
  await expect(page.getByRole("separator", { name: "调整模型面板宽度" })).toBeVisible();
  await expect(page.getByRole("separator", { name: "调整属性面板宽度" })).toBeVisible();
  const leftBefore = await page.locator(".left-panel").boundingBox();
  const handleBox = await page.getByRole("separator", { name: "调整模型面板宽度" }).boundingBox();
  expect(leftBefore).not.toBeNull();
  expect(handleBox).not.toBeNull();
  await page.mouse.move(handleBox!.x + 3, handleBox!.y + 120);
  await page.mouse.down();
  await page.mouse.move(handleBox!.x + 35, handleBox!.y + 120, { steps: 4 });
  await page.mouse.up();
  await expect
    .poll(async () => (await page.locator(".left-panel").boundingBox())?.width ?? 0)
    .toBeGreaterThan(leftBefore!.width + 10);

  // Theme switch changes actual CSS variables and is screenshot-checked.
  const themeButton = page.getByRole("button", { name: /主题：/ });
  for (let index = 0; index < 4; index += 1) {
    if ((await page.locator("html").getAttribute("data-theme")) === "dark") break;
    await themeButton.click();
    await page.waitForTimeout(30);
  }
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  const darkBackground = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--bg").trim());
  expect(darkBackground).not.toBe("");
  await waitForImage(page, "preview-image");
  if (testInfo.project.name === "desktop-1440x900-hidpi") {
    await page.screenshot({ path: path.join(assetsDir, "stage-3-dark-1440x900-dpr2.png"), animations: "disabled" });
  } else {
    await page.screenshot({ path: path.join(assetsDir, "stage-3-dark-1280x800.png"), animations: "disabled" });
  }
});

test("map clicks round-trip longitude/latitude and query has an honest no-model state", async ({
  page,
  request,
}) => {
  const { preview } = await openFreshProject(page, request);
  const pixel = await pixelForLonLat(request, preview, 112, 35);
  const queryPromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/query") && response.request().method() === "POST",
  );
  await clickNaturalPixel(page, preview, pixel);
  const queryResponse = await queryPromise;
  expect(queryResponse.status()).toBe(200);
  const result = ((await queryResponse.json()) as QueryResponse).results[0];
  expect(result.in_map).toBe(true);
  await expect(page.getByTestId("coordinate-readout")).toHaveText(
    formatCoordinates(result.longitude!, result.latitude!),
  );
  await expect(page.getByTestId("selection-marker")).toBeVisible();
  await expect(page.getByTestId("value-readout")).toContainText("未选择模型");
  // A real pointer is delivered as integer device pixels, so the queried
  // longitude can differ by a sub-micropixel round-trip (~4e-7° at 10° span).
  expect(result.longitude).toBeCloseTo(112, 5);
  expect(result.latitude).toBeCloseTo(35, 5);
});

test("map point query stays revision-synchronized after save and an ordinary revision", async ({
  page,
  request,
}) => {
  const { configPath, preview: initial } = await openFreshProject(page, request);
  const pixel = await pixelForLonLat(request, initial, 112, 35);

  // A normal Save keeps the same picture but bumps the state revision and
  // creates a new render record. save() must await that refresh before the
  // workbench becomes interactive again.
  const savedResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project/save") && response.request().method() === "POST",
  );
  const savedPreview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.keyboard.press("Control+s");
  const saved = await savedResponse;
  expect(saved.status(), await saved.text()).toBe(200);
  const savedBody = (await saved.json()) as { revision: number };
  const afterSavePreview = (await (await savedPreview).json()) as PreviewResponse;
  expect(afterSavePreview.revision).toBe(savedBody.revision);
  await expect.poll(async () => page.getByTestId("map-figure").getAttribute("data-render-id")).not.toBe(initial.render_id);

  let queryResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/query") && response.request().method() === "POST",
  );
  await clickNaturalPixel(page, initial, pixel);
  let queryResponse = await queryResponsePromise;
  expect(queryResponse.status(), await queryResponse.text()).toBe(200);
  let queryBody = (await queryResponse.json()) as QueryResponse;
  expect(queryBody.revision).toBe(savedBody.revision);
  expect(queryBody.results[0].in_map).toBe(true);
  await expect(page.getByTestId("selection-marker")).toBeVisible();

  // An ordinary server-side revision bump (no reload_generation) also changes
  // the valid render record. The 2 s watcher must refresh previews only, not
  // replace the loaded config, so the next point query still matches state.
  const currentProject = (await (await request.get("/api/project")).json()) as { config: unknown };
  const watcherPreview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const bumped = await request.put("/api/project", { data: currentProject.config });
  expect(bumped.status(), await bumped.text()).toBe(200);
  const bumpedBody = (await bumped.json()) as { revision: number };
  const refreshedPreview = (await (await watcherPreview).json()) as PreviewResponse;
  expect(refreshedPreview.revision).toBe(bumpedBody.revision);
  await expect.poll(async () => page.getByTestId("map-figure").getAttribute("data-render-id")).not.toBe(afterSavePreview.render_id);

  queryResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/query") && response.request().method() === "POST",
  );
  await clickNaturalPixel(page, refreshedPreview, pixel);
  queryResponse = await queryResponsePromise;
  expect(queryResponse.status(), await queryResponse.text()).toBe(200);
  queryBody = (await queryResponse.json()) as QueryResponse;
  expect(queryBody.revision).toBe(bumpedBody.revision);
  await expect(page.getByTestId("selection-marker")).toBeVisible();
  // The source path remains attached; the ordinary refresh did not reload or
  // discard it. (configPath is intentionally asserted as the project's source.)
  await expect.poll(async () => (await (await request.get("/api/project")).json()).source.path).toBe(realpathSync(configPath));
});

test("full workflow: import model, edit live, pick section, save/reload, export", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(180_000);
  const { dir, preview: initialPreview } = await openFreshProject(page, request);
  expect(initialPreview.metadata.scientific).toBeNull();
  const modelFile = writeSyntheticModel(dir);

  await page.getByRole("button", { name: "＋ 添加模型" }).click();
  await expect(page.getByRole("dialog", { name: "添加模型" })).toBeVisible();
  await page.getByLabel("上传模型数据文件").setInputFiles(modelFile);
  const pathField = page.getByLabel("本地路径（相对工程目录）");
  await expect(pathField).toHaveValue(/uploads\/e2e-model\.csv/);
  await page.getByRole("button", { name: "检查文件" }).click();
  await expect(page.getByText("检测：有表头 · comma · 4 列")).toBeVisible();
  await page.getByLabel("单位（key=value，逗号/换行）").fill("depth=km, vs=km/s");
  await page.getByLabel("单位（key=value，逗号/换行）").press("Tab");
  await waitForApply(page, async () => {
    await page.getByRole("button", { name: "添加模型", exact: true }).click();
  });

  const modelButton = page.getByRole("button", { name: "选择模型 model-1" });
  await expect(modelButton).toBeVisible();
  const selectedPreview = await waitForApply(page, async () => {
    await modelButton.click();
  });
  expect(selectedPreview.metadata.scientific?.variable).toBe("vs");
  expect(selectedPreview.metadata.scientific?.level).toBe(0);
  let currentPreview = selectedPreview;
  await expect(page.getByLabel("快速选择模型")).toHaveValue("model-1");

  // High-frequency depth control: native level 0 -> native level 10.
  const depthInput = page.getByLabel("深度 km", { exact: true });
  await depthInput.fill("10");
  currentPreview = await waitForApply(page, async () => {
    await depthInput.press("Enter");
  });
  await expect(page.getByTestId("level-slider")).toHaveValue("1");
  await expect(page.getByTestId("quick-level-input")).toHaveValue("10");

  // Colour scale from the preloaded, real cmap registry.
  await page.getByRole("tab", { name: "色标" }).click();
  await page.getByLabel("选择色标").click();
  await expect(page.getByRole("option", { name: "coolwarm" })).toBeVisible();
  currentPreview = await waitForApply(page, async () => {
    await page.getByRole("option", { name: "coolwarm" }).click();
  });
  await expect(page.getByLabel("选择色标")).toContainText("coolwarm");
  currentPreview = await waitForApply(page, async () => {
    await page.getByLabel("色标范围模式").selectOption("fixed");
  });
  await expect(page.getByLabel("色标范围模式")).toHaveValue("fixed");
  const reversed = page.getByLabel("反转色带");
  currentPreview = await waitForApply(page, async () => {
    await reversed.check();
  });
  await expect(reversed).toBeChecked();

  // Interpolation is an explicit data-panel choice.
  await page.getByRole("tab", { name: "数据" }).click();
  currentPreview = await waitForApply(page, async () => {
    await page.getByLabel("插值方法").selectOption("nearest");
  });
  await expect(page.getByLabel("插值方法")).toHaveValue("nearest");
  currentPreview = await waitForApply(page, async () => {
    await page.getByTitle("撤销").click();
  });
  await expect(page.getByLabel("插值方法")).toHaveValue("linear");
  currentPreview = await waitForApply(page, async () => {
    await page.getByTitle("重做").click();
  });
  await expect(page.getByLabel("插值方法")).toHaveValue("nearest");

  // Split view creates a default section, then we pick two map points.
  currentPreview = await waitForApply(
    page,
    async () => {
      await page.getByRole("button", { name: "分屏", exact: true }).click();
    },
    { section: true },
  );
  await expect(page.getByTestId("section-image")).toBeVisible();
  currentPreview = await waitForApply(
    page,
    async () => {
      await page.getByRole("button", { name: "选 A", exact: true }).click();
    },
    { section: true },
  );
  for (const point of [
    { lon: 110, lat: 33.5 },
    { lon: 114, lat: 36.5 },
  ]) {
    const pixel = await pixelForLonLat(request, currentPreview, point.lon, point.lat);
    const nextPreview = waitForApply(
      page,
      async () => {
        await clickNaturalPixel(page, currentPreview, pixel);
      },
      { section: true },
    );
    currentPreview = await nextPreview;
  }
  await expect(page.getByTestId("section-image")).toBeVisible();
  const sectionBox = await page.getByTestId("section-image").boundingBox();
  expect(sectionBox).not.toBeNull();
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: path.join(assetsDir, "stage-3-split-1280x800.png"), animations: "disabled" });
  }

  // Save through the visible titlebar button, reload the real browser page
  // and verify the state came from the saved TOML on disk.
  const saveResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project/save") && response.request().method() === "POST",
  );
  await page.keyboard.press("Control+s");
  const saved = await saveResponse;
  expect(saved.status(), await saved.text()).toBe(200);
  await expect(page.locator(".save-state")).toContainText("已保存");
  const savedProject = await saved.json();
  expect(savedProject.config.section.start[0]).toBeCloseTo(110, 3);
  expect(savedProject.config.section.start[1]).toBeCloseTo(33.5, 3);
  expect(savedProject.config.section.end[0]).toBeCloseTo(114, 3);
  expect(savedProject.config.section.end[1]).toBeCloseTo(36.5, 3);

  const previewAfterReload = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const sectionAfterReload = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/section") && response.request().method() === "POST",
  );
  await page.reload();
  const [reloadedPreviewResponse, reloadedSectionResponse] = await Promise.all([
    previewAfterReload,
    sectionAfterReload,
  ]);
  const reloadedPreview = (await reloadedPreviewResponse.json()) as PreviewResponse;
  const reloadedSection = (await reloadedSectionResponse.json()) as {
    metadata: { section: { start: number[]; end: number[] } };
  };
  expect(reloadedPreview.revision).toBe(savedProject.revision);
  expect(reloadedPreview.metadata.scientific?.level).toBe(10);
  expect(reloadedPreview.metadata.scientific?.color_scale?.colormap).toBe("coolwarm");
  expect(reloadedSection.metadata.section.start[0]).toBeCloseTo(110, 3);
  expect(reloadedSection.metadata.section.end[1]).toBeCloseTo(36.5, 3);
  await waitForImage(page, "preview-image");
  await waitForImage(page, "section-image");
  await expect(page.getByLabel("快速选择模型")).toHaveValue("model-1");
  await expect(page.getByRole("button", { name: "分屏", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "选择模型 model-1" })).toContainText("e2e-model");

  // CPT management is exercised through the real upload control. The custom
  // colour table is then serialised by path and survives the next preview.
  const cptFile = path.join(dir, "stage3-demo.cpt");
  writeFileSync(
    cptFile,
    "# COLOR_MODEL = RGB\n0 255 0 0 10 0 0 255\nB 255 255 255\nF 0 0 0\nN 128 128 128\n",
    "utf8",
  );
  await page.getByRole("tab", { name: "色标" }).click();
  await waitForApply(page, async () => {
    await page.getByLabel("导入 CPT 文件").setInputFiles(cptFile);
  });
  await expect(page.getByLabel("选择色标")).toContainText("CPT · stage3-demo");
  const cptPreview = (await (
    await request.post("/api/render/preview")
  ).json()) as PreviewResponse;
  expect(cptPreview.metadata.scientific?.color_scale?.colormap).toBe("stage3-demo");

  // Export uses the same renderer; verify a real downloadable file and sidecar.
  await page.getByRole("tab", { name: "导出" }).click();
  await waitForApply(page, async () => {
    await page.getByLabel("导出格式").selectOption("png");
  });
  const exportResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/export") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: /导出 地图（PNG）/ }).click();
  const exported = await exportResponse;
  expect(exported.status(), await exported.text()).toBe(200);
  const exportBody = await exported.json();
  expect(exportBody.format).toBe("png");
  expect(existsSync(exportBody.path)).toBe(true);
  expect(existsSync(exportBody.sidecar_path)).toBe(true);
  const download = await request.get(exportBody.download_url);
  expect(download.status()).toBe(200);
  const bytes = await download.body();
  expect(bytes.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  expect(bytes.length).toBe(exportBody.bytes);
  await expect(page.getByTestId("export-result")).toContainText("已写入");
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: path.join(assetsDir, "stage-3-export-panel-1280x800.png"), animations: "disabled" });
  }
});

test("a missing input file fails honestly and undo restores the previous valid project", async ({
  page,
  request,
}) => {
  await openFreshProject(page, request);
  await page.getByRole("button", { name: "＋ 添加模型" }).click();
  await page.getByLabel("显示名称").fill("missing input");
  await page.getByLabel("显示名称").press("Tab");
  await page.getByLabel("本地路径（相对工程目录）").fill("does-not-exist.csv");
  await page.getByLabel("本地路径（相对工程目录）").press("Tab");
  const rejected = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: "添加模型", exact: true }).click();
  const rejectedResponse = await rejected;
  expect(rejectedResponse.status()).toBe(422);
  await expect(page.getByText(/更新被拒绝/)).toBeVisible();
  await expect(page.getByText("missing input", { exact: true })).toHaveCount(0);

  const recovered = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  await page.getByTitle("撤销").click();
  expect((await recovered).status()).toBe(200);
  await expect(page.getByText(/更新被拒绝/)).toHaveCount(0);
  await expect(page.getByText("尚无模型。上传数据文件或用本地路径添加模型。")).toBeVisible();
});

test("stale preview responses cannot overwrite a newer edit", async ({ page, request }) => {
  await openFreshProject(page, request);
  await page.getByRole("tab", { name: "地图" }).click();
  let previewRequests = 0;
  await page.route("**/api/render/preview", async (route) => {
    previewRequests += 1;
    if (previewRequests === 1) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
    }
    await route.continue();
  });
  const previewBodies: PreviewResponse[] = [];
  page.on("response", (response) => {
    if (response.url().endsWith("/api/render/preview") && response.request().method() === "POST") {
      void response.json().then((body: PreviewResponse) => previewBodies.push(body));
    }
  });

  const west = page.getByLabel("西经度");
  const east = page.getByLabel("东经度");
  const firstPreviewRequest = page.waitForRequest(
    (item) => item.url().endsWith("/api/render/preview") && item.method() === "POST",
  );
  await west.fill("108");
  await west.press("Tab");
  await firstPreviewRequest;

  // The first preview response is still held by the route. Edit again so a
  // second, newer PUT+preview completes first; the delayed old response must
  // not replace it when it finally arrives.
  await east.fill("119");
  await east.press("Tab");
  await expect.poll(() => previewBodies.length, { timeout: 20_000 }).toBeGreaterThanOrEqual(2);
  const newer = [...previewBodies].sort((left, right) => right.revision - left.revision)[0];
  expect(newer.metadata.map_bounds.east).toBeCloseTo(119, 6);
  await expect(page.getByTestId("map-figure")).toHaveAttribute("data-render-id", newer.render_id);
  await expect(page.getByText(/区域：108°E – 119°E/)).toBeVisible();
});
