import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdtempSync, mkdirSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import type { PreviewResponse, QueryResponse, QueryResult, SectionPreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const syntheticSource = path.join(repoRoot, "tests/fixtures/synthetic");
const assetsDir = path.join(repoRoot, "docs", "validation", "v0.1.0", "assets");

function shotPath(stem: string, testInfo: TestInfo): string {
  const suffix =
    testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
  return path.join(assetsDir, `stage-5-${stem}-${suffix}.png`);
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

async function openSynthetic(
  page: Page,
  request: APIRequestContext,
  configName: string,
): Promise<{ dir: string; configPath: string; preview: PreviewResponse }> {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-stage5-"));
  cpSync(syntheticSource, dir, { recursive: true });
  const configPath = path.join(dir, configName);
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);
  const previewPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  const previewResponse = await previewPromise;
  expect(previewResponse.status(), await previewResponse.text()).toBe(200);
  const preview = (await previewResponse.json()) as PreviewResponse;
  await waitForImage(page, "preview-image");
  await expect(page.getByLabel("快速选择模型")).toBeVisible();
  return { dir, configPath, preview };
}

async function waitForApply(
  page: Page,
  action: () => Promise<void>,
  options: { section?: boolean } = {},
): Promise<{ preview: PreviewResponse; section: SectionPreviewResponse | null }> {
  const projectResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  const previewResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const sectionResponse = options.section
    ? page.waitForResponse(
        (response) =>
          response.url().endsWith("/api/render/section") &&
          response.request().method() === "POST",
      )
    : null;
  await action();
  const put = await projectResponse;
  expect(put.status(), await put.text()).toBe(200);
  const preview = await previewResponse;
  expect(preview.status(), await preview.text()).toBe(200);
  let section: SectionPreviewResponse | null = null;
  if (sectionResponse !== null) {
    const response = await sectionResponse;
    expect(response.status(), await response.text()).toBe(200);
    section = (await response.json()) as SectionPreviewResponse;
  }
  const previewBody = (await preview.json()) as PreviewResponse;
  await expect(page.getByTestId("render-status")).toContainText(`rev ${previewBody.revision}`);
  if (!options.section) {
    await waitForImage(page, "preview-image");
  } else {
    await waitForImage(page, "preview-image");
    await waitForImage(page, "section-image");
  }
  await expect(page.locator(".canvas-busy")).toHaveCount(0);
  return { preview: previewBody, section };
}

async function reloadSynthetic(
  page: Page,
  expectSection: boolean,
): Promise<{ preview: PreviewResponse; section: SectionPreviewResponse | null }> {
  const previewPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  const sectionPromise = expectSection
    ? page.waitForResponse(
        (response) =>
          response.url().endsWith("/api/render/section") &&
          response.request().method() === "POST",
      )
    : null;
  await page.reload();
  const previewResponse = await previewPromise;
  expect(previewResponse.status(), await previewResponse.text()).toBe(200);
  let section: SectionPreviewResponse | null = null;
  if (sectionPromise !== null) {
    const response = await sectionPromise;
    expect(response.status(), await response.text()).toBe(200);
    section = (await response.json()) as SectionPreviewResponse;
  }
  const preview = (await previewResponse.json()) as PreviewResponse;
  await waitForImage(page, "preview-image");
  if (expectSection) await waitForImage(page, "section-image");
  return { preview, section };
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

async function clickMapAtLonLat(
  page: Page,
  request: APIRequestContext,
  preview: PreviewResponse,
  longitude: number,
  latitude: number,
) {
  const pixel = await pixelForLonLat(request, preview, longitude, latitude);
  const queryPromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/query") && response.request().method() === "POST",
  );
  await clickNaturalPixel(page, preview, pixel);
  const response = await queryPromise;
  expect(response.status(), await response.text()).toBe(200);
  return ((await response.json()) as QueryResponse).results[0];
}

function expectAspectMatchesProjection(preview: PreviewResponse): void {
  const { projection, axes_bbox_px: bbox } = preview.metadata;
  const projected = (projection.x_max - projection.x_min) / (projection.y_max - projection.y_min);
  const drawn = (bbox.right - bbox.left) / (bbox.bottom - bbox.top);
  expect(Math.abs(projected / drawn - 1)).toBeLessThan(1e-5);
}

function expectMagic(payload: Buffer, format: string): void {
  if (format === "png") {
    expect(payload.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  } else if (format === "pdf") {
    expect(payload.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  } else {
    expect(payload.subarray(0, 400).toString("utf8")).toContain("<svg");
  }
}

test("all four synthetic projects render in real Chrome with expected metadata and layout", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(180_000);
  await expectNoPageScroll(page);

  const main = await openSynthetic(page, request, "seiscanvas.toml");
  expect(main.preview.metadata.scientific?.model_id).toBe("fft");
  expect(main.preview.metadata.scientific?.variable).toBe("vs");
  expect(main.preview.metadata.scientific?.mode).toBe("relative");
  expect(main.preview.metadata.scientific?.level).toBe(300);
  expect(main.preview.metadata.scientific?.mask_method_used).toBe("station_hull");
  expect(main.preview.metadata.basemap.status).toBe("terrain");
  expect(main.preview.metadata.layers.find((layer) => layer.id === "topography")?.status).toBe("available");
  expect(main.preview.metadata.layers.find((layer) => layer.id === "stations")?.status).toBe("available");
  expect(main.preview.metadata.layers.find((layer) => layer.id === "faults")?.status).toBe("available");
  expectAspectMatchesProjection(main.preview);
  await expectNoPageScroll(page);
  mkdirSync(assetsDir, { recursive: true });
  await page.screenshot({ path: shotPath("fft-main", testInfo), animations: "disabled" });

  const zoomFigure = page.getByTestId("map-figure");
  const zoomBefore = await zoomFigure.boundingBox();
  expect(zoomBefore).not.toBeNull();
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await expect(zoomFigure).toHaveAttribute("data-zoom", "1.5625");
  const zoomAfter = await zoomFigure.boundingBox();
  expect(zoomAfter!.width).toBeGreaterThan(zoomBefore!.width * 1.2);
  await page.getByRole("button", { name: "平移", exact: true }).click();
  await expect(page.getByRole("button", { name: "平移", exact: true })).toHaveAttribute("aria-pressed", "true");
  const styleBeforePan = (await zoomFigure.getAttribute("style")) ?? "";
  if (zoomAfter !== null) {
    await page.mouse.move(zoomAfter.x + zoomAfter.width / 2, zoomAfter.y + zoomAfter.height / 2);
    await page.mouse.down();
    await page.mouse.move(zoomAfter.x + zoomAfter.width / 2 + 25, zoomAfter.y + zoomAfter.height / 2 + 20, { steps: 3 });
    await page.mouse.up();
  }
  await expect.poll(async () => (await zoomFigure.getAttribute("style")) ?? "").not.toBe(styleBeforePan);
  await page.getByRole("button", { name: "适合区域", exact: true }).click();
  await expect(zoomFigure).toHaveAttribute("data-zoom", "1");

  const nc = await openSynthetic(page, request, "fft-netcdf.toml");
  expect(nc.preview.metadata.scientific?.model_id).toBe("fft");
  expect(nc.preview.metadata.scientific?.variable).toBe("vs");
  expect(nc.preview.metadata.scientific?.level).toBe(300);
  const csvReference = main.preview.metadata.scientific?.reference?.values ?? [];
  const ncReference = nc.preview.metadata.scientific?.reference?.values ?? [];
  expect(ncReference.length).toBe(9);
  expect(Math.max(...ncReference.map((value, index) => Math.abs(value - csvReference[index])))).toBeLessThan(1e-9);
  await expectNoPageScroll(page);
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: shotPath("fft-netcdf", testInfo), animations: "disabled" });
  }

  const tpwt = await openSynthetic(page, request, "tpwt.toml");
  expect(tpwt.preview.metadata.scientific?.model_id).toBe("rayleigh");
  expect(tpwt.preview.metadata.scientific?.variable).toBe("phase_velocity");
  expect(tpwt.preview.metadata.scientific?.level).toBe(40);
  expect(tpwt.preview.metadata.scientific?.level_interpolated).toBe(false);
  expect(tpwt.preview.metadata.map_bounds.west).toBe(169);
  expect(tpwt.preview.metadata.map_bounds.east).toBe(181);
  expect(tpwt.preview.metadata.scientific?.reference?.station_ids.length).toBe(7);
  expectAspectMatchesProjection(tpwt.preview);
  await expectNoPageScroll(page);
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: shotPath("tpwt", testInfo), animations: "disabled" });
  }

  const hole = await openSynthetic(page, request, "hole.toml");
  expect(hole.preview.metadata.scientific?.model_id).toBe("hole");
  expect(hole.preview.metadata.scientific?.variable).toBe("value");
  expect(hole.preview.metadata.scientific?.level).toBeNull();
  expect(hole.preview.metadata.scientific?.mask_method_used).toBe("full");
  expect(hole.preview.metadata.scientific?.units).toBe("km/s");
  expect(hole.preview.metadata.basemap.status).toBe("coordinate_frame_only");
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: shotPath("hole", testInfo), animations: "disabled" });
  }
});

test("FFT project: model switch, MCMC gates, CPT, layers, section picks, save/reload and all exports", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(300_000);
  const { dir, configPath, preview: initial } = await openSynthetic(page, request, "seiscanvas.toml");
  let preview = initial;
  let section: SectionPreviewResponse | null = null;
  const modelSelect = page.getByLabel("快速选择模型");
  const variableSelect = page.getByLabel("快速选择变量");

  // Model switch to the multi-variable MCMC synthetic field.
  ({ preview } = await waitForApply(page, async () => {
    await modelSelect.selectOption("mcmc");
  }));
  expect(preview.metadata.scientific?.model_id).toBe("mcmc");
  expect(preview.metadata.scientific?.variable).toBe("vsv");
  expect(preview.metadata.scientific?.representation).toBe("absolute");

  // Anisotropy is a direct % quantity, not a relative velocity anomaly.
  ({ preview } = await waitForApply(page, async () => {
    await variableSelect.selectOption("anisotropy");
  }));
  expect(preview.metadata.scientific?.representation).toBe("unknown");
  expect(preview.metadata.scientific?.mode).toBe("absolute");
  await expect(page.getByRole("button", { name: "相对值", exact: true })).toBeDisabled();
  const depthInput = page.getByLabel("深度 km", { exact: true });
  await depthInput.fill("100");
  ({ preview } = await waitForApply(page, async () => {
    await depthInput.press("Enter");
  }));
  expect(preview.metadata.scientific?.level).toBe(100);
  expect(preview.metadata.scientific?.variable).toBe("anisotropy");
  ({ preview } = await waitForApply(page, async () => {
    await variableSelect.selectOption("uncertainty");
  }));
  expect(preview.metadata.scientific?.representation).toBe("unknown");
  await expect(page.getByRole("button", { name: "相对值", exact: true })).toBeDisabled();

  // Switch back to the depth model, pick vs and a relative view with a real reference.
  ({ preview } = await waitForApply(page, async () => {
    await modelSelect.selectOption("fft");
  }));
  ({ preview } = await waitForApply(page, async () => {
    await variableSelect.selectOption("vs");
  }));
  ({ preview } = await waitForApply(page, async () => {
    await page.getByRole("button", { name: "相对值", exact: true }).click();
  }));
  expect(preview.metadata.scientific?.mode).toBe("relative");
  expect(preview.metadata.scientific?.units).toBe("%");
  await depthInput.fill("300");
  ({ preview } = await waitForApply(page, async () => {
    await depthInput.press("Enter");
  }));
  expect(preview.metadata.scientific?.level).toBe(300);

  // CPT upload and reverse from the actual colour panel.
  await page.getByRole("tab", { name: "色标" }).click();
  await expect(page.getByLabel("选择色标")).toContainText("RdBu");
  ({ preview } = await waitForApply(page, async () => {
    await page.getByLabel("导入 CPT 文件").setInputFiles(path.join(dir, "data", "synthetic_test.cpt"));
  }));
  expect(preview.metadata.scientific?.color_scale?.colormap).toBe("synthetic_test");
  expect(preview.metadata.scientific?.color_scale?.colormap_identifier).toContain("cpt:");
  await expect(page.getByLabel("选择色标")).toContainText("CPT · synthetic_test");
  const reverse = page.getByLabel("反转色带");
  ({ preview } = await waitForApply(page, async () => {
    await reverse.check();
  }));
  expect(preview.metadata.scientific?.color_scale?.reverse).toBe(true);
  const ticksInput = page.getByLabel("色条刻度");
  await ticksInput.fill("-4, -2, 0, 2, 4");
  ({ preview } = await waitForApply(page, async () => {
    await ticksInput.press("Tab");
  }));
  await expect(ticksInput).toHaveValue("-4, -2, 0, 2, 4");

  // Layer visibility changes the real basemap and is reversible.
  const topoCheckbox = page.getByLabel("切换图层 topography 可见性");
  await expect(topoCheckbox).toBeChecked();
  ({ preview } = await waitForApply(page, async () => {
    await topoCheckbox.uncheck();
  }));
  expect(preview.metadata.basemap.status).toBe("coordinate_frame_only");
  expect(preview.metadata.layers.find((layer) => layer.id === "topography")?.visible).toBe(false);
  ({ preview } = await waitForApply(page, async () => {
    await topoCheckbox.check();
  }));
  expect(preview.metadata.basemap.status).toBe("terrain");

  // Split maps and section share one config; pick A and A' with real map clicks.
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      await page.getByRole("button", { name: "分屏", exact: true }).click();
    },
    { section: true },
  ));
  expect(section?.metadata.section.model_id).toBe("fft");
  expect(section?.metadata.section.variable).toBe("vs");
  expect(section?.metadata.section.total_km).toBeCloseTo(704.6565973841055, 5);
  await expect(page.getByRole("button", { name: "分屏", exact: true })).toHaveAttribute("aria-pressed", "true");

  ({ preview } = await waitForApply(
    page,
    async () => {
      await page.getByRole("button", { name: "选 A", exact: true }).click();
    },
    { section: true },
  ));
  let pickedStart: QueryResult | undefined;
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      pickedStart = await clickMapAtLonLat(page, request, preview, 109.5, 32.5);
    },
    { section: true },
  ));
  await expect(page.getByRole("button", { name: "选 A′", exact: true })).toHaveAttribute("aria-pressed", "true");
  let pickedEnd: QueryResult | undefined;
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      pickedEnd = await clickMapAtLonLat(page, request, preview, 114.2, 37.3);
    },
    { section: true },
  ));
  expect(pickedStart?.in_map).toBe(true);
  expect(pickedEnd?.in_map).toBe(true);
  expect(section?.metadata.section.start[0]).toBeCloseTo(pickedStart!.longitude!, 8);
  expect(section?.metadata.section.start[1]).toBeCloseTo(pickedStart!.latitude!, 8);
  expect(section?.metadata.section.end[0]).toBeCloseTo(pickedEnd!.longitude!, 8);
  expect(section?.metadata.section.end[1]).toBeCloseTo(pickedEnd!.latitude!, 8);

  // Save through the keyboard and verify that reload reconstructs the state from disk.
  const saveResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project/save") && response.request().method() === "POST",
  );
  await page.keyboard.press("Control+s");
  const saved = await saveResponse;
  expect(saved.status(), await saved.text()).toBe(200);
  await expect(page.locator(".save-state")).toContainText("已保存");
  const savedProject = await saved.json();
  const savedText = readFileSync(configPath, "utf8");
  expect(savedText).toContain("type = \"split\"");
  expect(savedText).toContain("reverse = true");
  expect(savedText).toContain("cpt_path = \"uploads/synthetic_test.cpt\"");
  expect(savedText).toMatch(/cpt_id = "[0-9a-f]{64}"/);

  const reloaded = await reloadSynthetic(page, true);
  preview = reloaded.preview;
  section = reloaded.section;
  expect(preview.revision).toBe(savedProject.revision);
  expect(preview.metadata.scientific?.model_id).toBe("fft");
  expect(preview.metadata.scientific?.variable).toBe("vs");
  expect(preview.metadata.scientific?.level).toBe(300);
  expect(preview.metadata.scientific?.mode).toBe("relative");
  expect(preview.metadata.scientific?.color_scale?.colormap).toBe("synthetic_test");
  expect(preview.metadata.scientific?.color_scale?.reverse).toBe(true);
  expect(section?.metadata.section.start[0]).toBeCloseTo(pickedStart!.longitude!, 8);
  expect(section?.metadata.section.end[1]).toBeCloseTo(pickedEnd!.latitude!, 8);
  await expect(page.getByRole("button", { name: "分屏", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("选择色标")).toContainText("CPT · synthetic_test");

  // Export PNG, PDF and SVG through the actual export panel and download each one.
  await page.getByRole("tab", { name: "导出" }).click();
  const dpi = page.getByLabel("导出 DPI");
  await dpi.fill("120");
  await waitForApply(
    page,
    async () => {
      await dpi.press("Enter");
    },
    { section: true },
  );
  const exported: Record<string, { format: string; target: string; dpi: number; bytes: number }> = {};
  for (const [format, target] of [
    ["png", "map"],
    ["pdf", "map"],
    ["svg", "section"],
  ] as const) {
    await waitForApply(
      page,
      async () => {
        await page.getByLabel("导出格式").selectOption(format);
      },
      { section: true },
    );
    await page.getByLabel("导出目标").selectOption(target);
    const exportResponse = page.waitForResponse(
      (response) => response.url().endsWith("/api/export") && response.request().method() === "POST",
    );
    await page
      .getByRole("button", {
        name: new RegExp(`导出 ${target === "map" ? "地图" : "剖面"}（${format.toUpperCase()}）`),
      })
      .click();
    const response = await exportResponse;
    expect(response.status(), await response.text()).toBe(200);
    const body = await response.json();
    expect(body.format).toBe(format);
    expect(body.target).toBe(target);
    expect(body.dpi).toBe(120);
    expect(existsSync(body.path)).toBe(true);
    expect(existsSync(body.sidecar_path)).toBe(true);
    const localBytes = readFileSync(body.path);
    expect(localBytes.length).toBe(body.bytes);
    expectMagic(localBytes, format);
    expect(createHash("sha256").update(localBytes).digest("hex")).toBe(body.sha256);
    const download = await request.get(body.download_url);
    expect(download.status()).toBe(200);
    expect((await download.body()).length).toBe(body.bytes);
    const sidecar = JSON.parse(readFileSync(body.sidecar_path, "utf8"));
    expect(sidecar.software_version).toBe("0.1.0");
    expect(body.filename).toContain("fft");
    exported[format] = { format: body.format, target: body.target, dpi: body.dpi, bytes: body.bytes };
    await expect(page.getByTestId("export-result")).toContainText("已写入");
  }
  expect(exported.png.bytes).toBeGreaterThan(1000);
  expect(exported.pdf.bytes).toBeGreaterThan(1000);
  expect(exported.svg.bytes).toBeGreaterThan(1000);
  await page.screenshot({ path: shotPath("export", testInfo), animations: "disabled" });

  // Dark theme is a UI-only change: same map/science data, readable layout.
  const themeButton = page.getByRole("button", { name: /主题：/ });
  for (let index = 0; index < 4; index += 1) {
    if ((await page.locator("html").getAttribute("data-theme")) === "dark") break;
    await themeButton.click();
  }
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expectNoPageScroll(page);
  await waitForImage(page, "preview-image");
  await page.screenshot({ path: shotPath("fft-dark", testInfo), animations: "disabled" });
});

test("TPWT mixed-grid dateline project has period controls, projection/aspect checks and no false section mode", async ({
  page,
  request,
}) => {
  test.setTimeout(120_000);
  const { preview: initial } = await openSynthetic(page, request, "tpwt.toml");
  let preview = initial;
  expect(preview.metadata.scientific?.level).toBe(40);
  expect(preview.metadata.scientific?.level_interpolated).toBe(false);
  expect(preview.metadata.scientific?.reference?.weighting).toBe("area_weighted");
  expect(preview.metadata.scientific?.reference?.region_used).toBe("station_hull");
  expectAspectMatchesProjection(preview);
  await expect(page.getByRole("button", { name: "剖面", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "分屏", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "选 A", exact: true })).toBeDisabled();
  await expect(page.getByTestId("level-slider")).toHaveValue("3");
  await expect(page.getByLabel("周期 s", { exact: true })).toHaveValue("40");

  const periodInput = page.getByLabel("周期 s", { exact: true });
  await periodInput.fill("60");
  ({ preview } = await waitForApply(page, async () => {
    await periodInput.press("Enter");
  }));
  expect(preview.metadata.scientific?.level).toBe(60);
  expect(preview.metadata.scientific?.level_interpolated).toBe(false);
  expect(preview.metadata.scientific?.variable).toBe("phase_velocity");

  // The fixture has no section and is a period model; its primary view stays map.
  await expect(page.getByRole("button", { name: "地图", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("tab", { name: "地图" }).click();
  ({ preview } = await waitForApply(page, async () => {
    await page.getByLabel("地图投影").selectOption("plate_carree");
  }));
  expect(preview.metadata.projection.name).toBe("plate_carree");
  expect(preview.metadata.map_bounds.east).toBe(181);
  expectAspectMatchesProjection(preview);

  // Dateline-equivalent longitude inputs resolve to the same map/value.
  const queryResponse = await request.post("/api/query", {
    data: {
      render_id: preview.render_id,
      points: [
        { kind: "lonlat", longitude: 178.0, latitude: -38.0 },
        { kind: "lonlat", longitude: -182.0, latitude: -38.0 },
      ],
    },
  });
  expect(queryResponse.status()).toBe(200);
  const results = ((await queryResponse.json()) as QueryResponse).results;
  expect(results[0].in_map).toBe(true);
  expect(results[1].in_map).toBe(true);
  expect(results[0].value_status).toBe("ok");
  expect(results[1].value_status).toBe("ok");
  expect(results[0].value).toBeCloseTo(results[1].value!, 10);
  expect(results[0].longitude).toBeCloseTo(178.0, 8);
  expect(results[1].longitude).toBeCloseTo(178.0, 8);
});

test("hole project keeps missing values unavailable on the actual map and disables section mode", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(120_000);
  const { preview } = await openSynthetic(page, request, "hole.toml");
  await expect(page.getByRole("button", { name: "剖面", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "分屏", exact: true })).toBeDisabled();
  expect(preview.metadata.scientific?.level).toBeNull();
  expect(preview.metadata.scientific?.units).toBe("km/s");

  const holePixel = await pixelForLonLat(request, preview, 112, 35);
  const queryPromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/query") && response.request().method() === "POST",
  );
  await clickNaturalPixel(page, preview, holePixel);
  const query = await queryPromise;
  expect(query.status()).toBe(200);
  const result = ((await query.json()) as QueryResponse).results[0];
  expect(result.in_map).toBe(true);
  expect(result.value_status).toBe("unavailable");
  expect(result.value).toBeNull();
  await expect(page.getByTestId("value-readout")).toContainText("无有效值");
  await expect(page.getByTestId("selection-marker")).toBeVisible();
  if (testInfo.project.name === "desktop-1280x800") {
    await page.screenshot({ path: shotPath("hole-selected", testInfo), animations: "disabled" });
  }

  const adjacent = await clientQuery(request, preview.render_id, 112.75, 35.25);
  expect(adjacent.value_status).toBe("unavailable");
  const valid = await clientQuery(request, preview.render_id, 110.75, 35.25);
  expect(valid.value_status).toBe("ok");
  expect(valid.value!).toBeCloseTo(4.475, 10);
});

async function clientQuery(
  request: APIRequestContext,
  renderId: string,
  longitude: number,
  latitude: number,
) {
  const response = await request.post("/api/query", {
    data: {
      render_id: renderId,
      points: [{ kind: "lonlat", longitude, latitude }],
    },
  });
  expect(response.status()).toBe(200);
  const body = (await response.json()) as QueryResponse;
  return body.results[0];
}

test("zoom and pan keep query coordinates and section picks accurate; colorbar position is editable", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(300_000);
  let { preview } = await openSynthetic(page, request, "seiscanvas.toml");
  const before = await clickMapAtLonLat(page, request, preview, 112.0, 35.0);
  expect(before.in_map).toBe(true);
  expect(before.longitude).not.toBeNull();
  expect(before.latitude).not.toBeNull();

  const figure = page.getByTestId("map-figure");
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await expect(figure).toHaveAttribute("data-zoom", "1.5625");
  const zoomedBox = await figure.boundingBox();
  expect(zoomedBox).not.toBeNull();
  await page.getByRole("button", { name: "平移", exact: true }).click();
  const styleBeforePan = (await figure.getAttribute("style")) ?? "";
  if (zoomedBox !== null) {
    await page.mouse.move(zoomedBox.x + zoomedBox.width / 2, zoomedBox.y + zoomedBox.height / 2);
    await page.mouse.down();
    await page.mouse.move(zoomedBox.x + zoomedBox.width / 2 + 27, zoomedBox.y + zoomedBox.height / 2 + 19, { steps: 3 });
    await page.mouse.up();
  }
  await expect.poll(async () => (await figure.getAttribute("style")) ?? "").not.toBe(styleBeforePan);
  await page.getByRole("button", { name: "平移", exact: true }).click();
  await expect(page.getByRole("button", { name: "平移", exact: true })).toHaveAttribute("aria-pressed", "false");

  // The same natural pixel computed before zooming is clicked after zoom+pan.
  const after = await clickMapAtLonLat(page, request, preview, 112.0, 35.0);
  expect(after.in_map).toBe(true);
  expect(Math.abs((after.longitude ?? 0) - (before.longitude ?? 0))).toBeLessThan(0.02);
  expect(Math.abs((after.latitude ?? 0) - (before.latitude ?? 0))).toBeLessThan(0.02);
  const afterPixel = after.pixel;
  await expect(page.getByTestId("selection-marker")).toBeVisible();
  const zoomedBoxAfter = await figure.boundingBox();
  if (before.pixel !== null && afterPixel !== null && zoomedBoxAfter !== null) {
    // The glyph is drawn at the clicked natural pixel; verify the zoom transform
    // increased the displayed spacing while the reported pixel stayed stable.
    expect(Math.abs(afterPixel.x - before.pixel.x)).toBeLessThan(1);
    expect(Math.abs(afterPixel.y - before.pixel.y)).toBeLessThan(1);
    expect(zoomedBoxAfter.width).toBeGreaterThan(zoomedBox!.width * 0.98);
  }

  let section: SectionPreviewResponse | null = null;
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      await page.getByRole("button", { name: "分屏", exact: true }).click();
    },
    { section: true },
  ));
  expect(section?.metadata.section.mask_method_used).toBe("station_hull");
  expect(section?.metadata.section.valid_samples).toBe(1656);
  if ((await figure.getAttribute("data-zoom")) !== "1") {
    await page.getByRole("button", { name: "适合区域", exact: true }).click();
  }
  await expect(figure).toHaveAttribute("data-zoom", "1");
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await expect(figure).toHaveAttribute("data-zoom", "1.5625");
  const splitBox = await figure.boundingBox();
  expect(splitBox).not.toBeNull();
  await page.getByRole("button", { name: "平移", exact: true }).click();
  if (splitBox !== null) {
    await page.mouse.move(splitBox.x + splitBox.width / 2, splitBox.y + splitBox.height / 2);
    await page.mouse.down();
    await page.mouse.move(splitBox.x + splitBox.width / 2 - 22, splitBox.y + splitBox.height / 2 + 16, { steps: 3 });
    await page.mouse.up();
  }
  await page.getByRole("button", { name: "平移", exact: true }).click();

  ({ preview, section } = await waitForApply(
    page,
    async () => {
      await page.getByRole("button", { name: "选 A", exact: true }).click();
    },
    { section: true },
  ));
  let pickedStart: QueryResult | undefined;
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      pickedStart = await clickMapAtLonLat(page, request, preview, 110.5, 34.5);
    },
    { section: true },
  ));
  await expect(page.getByRole("button", { name: "选 A′", exact: true })).toHaveAttribute("aria-pressed", "true");
  let pickedEnd: QueryResult | undefined;
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      pickedEnd = await clickMapAtLonLat(page, request, preview, 113.5, 36.0);
    },
    { section: true },
  ));
  expect(pickedStart?.in_map).toBe(true);
  expect(pickedEnd?.in_map).toBe(true);
  expect(section?.metadata.section.start[0]).toBeCloseTo(pickedStart!.longitude!, 8);
  expect(section?.metadata.section.start[1]).toBeCloseTo(pickedStart!.latitude!, 8);
  expect(section?.metadata.section.end[0]).toBeCloseTo(pickedEnd!.longitude!, 8);
  expect(section?.metadata.section.end[1]).toBeCloseTo(pickedEnd!.latitude!, 8);

  const heightBefore = preview.metadata.image.height_px;
  const positionSelect = page.getByLabel("色条位置");
  await expect(positionSelect).toHaveValue("right");
  ({ preview, section } = await waitForApply(
    page,
    async () => {
      await positionSelect.selectOption("top");
    },
    { section: true },
  ));
  expect(preview.metadata.image.height_px).toBeGreaterThan(heightBefore);
  expect(section?.metadata.image.height_px ?? 0).toBeGreaterThan(0);
  await expect(positionSelect).toHaveValue("top");
  await expectNoPageScroll(page);
  await page.screenshot({ path: shotPath("final-colorbar-top", testInfo), animations: "disabled" });
});
