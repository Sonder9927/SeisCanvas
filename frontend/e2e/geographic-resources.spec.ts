import { mkdtempSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import type { PreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const assetsDir = path.join(repoRoot, "docs", "validation", "v0.1.0", "assets", "geographic-resources");

async function waitForImage(page: Page): Promise<void> {
  await expect(page.getByTestId("preview-image")).toBeVisible();
  await expect
    .poll(async () =>
      page.getByTestId("preview-image").evaluate((element) => {
        const image = element as HTMLImageElement;
        return image.complete && image.naturalWidth > 0 ? image.naturalWidth : 0;
      }),
    )
    .toBeGreaterThan(0);
}

async function applyAndPreview(page: Page, action: () => Promise<unknown>): Promise<PreviewResponse> {
  const projectResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  const previewResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await action();
  expect((await projectResponse).status()).toBe(200);
  const preview = await previewResponse;
  expect(preview.status(), await preview.text()).toBe(200);
  await waitForImage(page);
  return (await preview.json()) as PreviewResponse;
}

async function openFreshDefault(request: APIRequestContext): Promise<string> {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-geo-e2e-"));
  const configPath = path.join(dir, "seiscanvas.toml");
  writeFileSync(configPath, 'version = 1\n\n[project]\nname = "Geographic Resources E2E"\n', "utf8");
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);
  return dir;
}

test("Inspector map geography uses bundled 50m layers offline and offers optional downloads", async ({
  page,
  request,
}, testInfo) => {
  await openFreshDefault(request);
  const previewResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  const initial = (await (await previewResponse).json()) as PreviewResponse;
  expect(initial.metadata.basemap.status).toBe("basemap_and_coastline");
  expect(initial.metadata.layers.find((layer) => layer.id === "coastline")?.status).toBe("available");
  expect(initial.metadata.layers.find((layer) => layer.id === "topography")?.status).toBe("unavailable");
  await waitForImage(page);

  await page.getByRole("tab", { name: "地图" }).click();
  await expect(page.getByTestId("map-geography")).toBeVisible();
  await expect(page.locator(".geo-map-card")).toHaveCount(7);
  await expect(page.getByLabel("ocean 地理图层可见")).toBeChecked();
  await expect(page.getByLabel("land 地理图层可见")).toBeChecked();
  await expect(page.getByLabel("lake 地理图层可见")).toBeChecked();
  await expect(page.getByLabel("coastline 地理图层可见")).toBeChecked();
  await expect(page.getByLabel("boundary_country 地理图层可见")).not.toBeChecked();
  await expect(page.getByLabel("boundary_admin1 地理图层可见")).not.toBeChecked();
  await expect(page.getByLabel("topography 地理图层可见")).not.toBeChecked();
  const land = page.getByTestId("geo-layer-land");
  await expect(land).toContainText("内置 1:50m");
  await expect(page.getByLabel("land 分辨率")).toHaveValue("50m");
  await expect(page.getByLabel("land 数据来源")).toHaveValue("auto");
  await expect(page.getByLabel("coastline 线宽")).toHaveValue("0.5");

  const tenMeter = await applyAndPreview(page, () => page.getByLabel("land 分辨率").selectOption("10m"));
  expect(tenMeter.metadata.layers.find((layer) => layer.id === "land")?.status).toBe("unavailable");
  await expect(land.getByRole("button", { name: "下载 1:10m" })).toBeVisible();
  const backToBuiltin = await applyAndPreview(page, () => page.getByLabel("land 分辨率").selectOption("50m"));
  expect(backToBuiltin.metadata.basemap.status).toBe("basemap_and_coastline");
  await expect(land).toContainText("内置 1:50m");

  const boundaries = await applyAndPreview(page, () =>
    page.getByLabel("boundary_country 地理图层可见").check(),
  );
  const boundary = boundaries.metadata.layers.find((layer) => layer.id === "boundary_country");
  expect(boundary?.visible).toBe(true);
  expect(boundary?.status).toBe("available");
  await expect(page.getByLabel("boundary_country 地理图层可见")).toBeChecked();

  // Only display/style changed: the bundled layer remains active and no download request was needed.
  const coordinates = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.getByLabel("land 颜色").fill("#f0e7d5");
  await page.getByLabel("land 颜色").blur();
  expect((await coordinates).status()).toBe(200);
  await waitForImage(page);
  await expect(land).toContainText("内置 1:50m");

  const suffix = testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
  await page.screenshot({
    path: path.join(assetsDir, `map-geography-inspector-${suffix}.png`),
    animations: "disabled",
  });
});


test("Inspector fallbacks and the layer wizard use the canonical geographic line defaults", async ({
  page,
  request,
}, testInfo) => {
  const dir = await openFreshDefault(request);
  const initialPreview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  expect((await initialPreview).status()).toBe(200);
  await waitForImage(page);
  await page.getByRole("tab", { name: "地图" }).click();

  await expect(page.getByLabel("coastline 颜色")).toHaveValue("#454545");
  await expect(page.getByLabel("coastline 线宽")).toHaveValue("0.5");
  await expect(page.getByLabel("coastline 线型")).toHaveValue("solid");
  await expect(page.getByLabel("lake 颜色")).toHaveValue("#9ecae1");
  await expect(page.getByLabel("lake 湖岸线颜色")).toHaveValue("#808080");
  await expect(page.getByLabel("lake 湖岸线宽")).toHaveValue("0.3");
  await expect(page.getByLabel("lake 湖岸线型")).toHaveValue("solid");
  await expect(page.getByLabel("boundary_country 颜色")).toHaveValue("#777777");
  await expect(page.getByLabel("boundary_country 线宽")).toHaveValue("0.35");
  await expect(page.getByLabel("boundary_country 线型")).toHaveValue("dashed");
  await expect(page.getByLabel("boundary_admin1 颜色")).toHaveValue("#999999");
  await expect(page.getByLabel("boundary_admin1 线宽")).toHaveValue("0.25");
  await expect(page.getByLabel("boundary_admin1 线型")).toHaveValue("dashed");
  await expect(page.getByLabel("topography 地形色带")).toHaveValue("Greys");

  // Switching an untouched country default to admin-1 retargets the hierarchy;
  // switching back restores it. This also exercises user-editable line styles.
  await applyAndPreview(page, () => page.getByLabel("boundary_country 行政层级").selectOption("admin1"));
  await expect(page.getByLabel("boundary_country 颜色")).toHaveValue("#999999");
  await expect(page.getByLabel("boundary_country 线宽")).toHaveValue("0.25");
  await applyAndPreview(page, () => page.getByLabel("boundary_country 行政层级").selectOption("country"));
  await expect(page.getByLabel("boundary_country 颜色")).toHaveValue("#777777");
  await applyAndPreview(page, () => page.getByLabel("coastline 线型").selectOption("dotted"));
  await expect(page.getByLabel("coastline 线型")).toHaveValue("dotted");
  await applyAndPreview(page, () => page.getByLabel("coastline 线型").selectOption("solid"));

  writeFileSync(path.join(dir, "style-fault.geojson"), '{"type":"LineString","coordinates":[[108,32],[116,38]]}', "utf8");
  await page.getByRole("button", { name: "＋ 添加图层" }).click();
  let dialog = page.getByRole("dialog", { name: "添加图层" });
  await dialog.getByLabel("新图层类型").selectOption("fault");
  await dialog.getByLabel("图层 id").fill("style-fault");
  await dialog.getByLabel("图层 id").blur();
  await dialog.getByLabel("路径（本地/上传）").fill("style-fault.geojson");
  await dialog.getByLabel("路径（本地/上传）").blur();
  let nextPut = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  let nextPreview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "添加图层", exact: true }).click();
  expect((await nextPut).status()).toBe(200);
  expect((await nextPreview).status()).toBe(200);
  let config = (await (await request.get("/api/project")).json()).config;
  let fault = config.layers.find((layer: { id: string }) => layer.id === "style-fault");
  expect(fault).toMatchObject({ color: "#000000", linewidth: 0.85, linestyle: "solid", halo: false });

  await page.getByRole("button", { name: "＋ 添加图层" }).click();
  dialog = page.getByRole("dialog", { name: "添加图层" });
  await dialog.getByLabel("新图层类型").selectOption("boundary");
  await dialog.getByLabel("新边界行政层级").selectOption("admin1");
  await dialog.getByLabel("图层 id").fill("style-admin1");
  await dialog.getByLabel("图层 id").blur();
  nextPut = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  nextPreview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "添加图层", exact: true }).click();
  expect((await nextPut).status()).toBe(200);
  expect((await nextPreview).status()).toBe(200);
  config = (await (await request.get("/api/project")).json()).config;
  const admin1 = config.layers.find((layer: { id: string }) => layer.id === "style-admin1");
  expect(admin1).toMatchObject({ admin_level: "admin1", color: "#999999", linewidth: 0.25, linestyle: "dashed" });
  const suffix = testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
  await page.screenshot({
    path: path.join(assetsDir, `geo-styling-inspector-${suffix}.png`),
    animations: "disabled",
  });
});
