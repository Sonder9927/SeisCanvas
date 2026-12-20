import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import type { ExportResponse, PreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const examples = path.join(repoRoot, "docs", "ai", "minimal-configuration");
const evidence = path.join(repoRoot, "docs", "validation", "v0.1.0", "assets", "minimal-configuration");

function suffix(testInfo: TestInfo): string {
  return testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
}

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

async function imageSha256(
  request: APIRequestContext,
  page: Page,
  preview: PreviewResponse,
): Promise<string> {
  const imageUrl = new URL(preview.image_url, page.url()).toString();
  const response = await request.get(imageUrl);
  expect(response.status()).toBe(200);
  return createHash("sha256").update(await response.body()).digest("hex");
}

async function apiProject(page: Page): Promise<Record<string, any>> {
  return page.evaluate(async () => (await fetch("/api/project")).json());
}

test("minimal path opens, edits model/period in Web, Save As is reproducible and exports", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(300_000);
  const directory = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-minimal-e2e-"));
  cpSync(examples, directory, { recursive: true });
  const source = path.join(directory, "seiscanvas-multi.toml");
  const original = readFileSync(source, "utf8");
  const savedPath = path.join(directory, "minimal-saved.toml");

  const opened = await request.post("/api/project/open", { data: { path: source } });
  expect(opened.status(), await opened.text()).toBe(200);
  const initialResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  const initialHttp = await initialResponse;
  expect(initialHttp.status(), await initialHttp.text()).toBe(200);
  const initial = (await initialHttp.json()) as PreviewResponse;
  await waitForImage(page);
  expect(initial.metadata.scientific?.model_id).toBe("self-described-vs");
  expect(initial.metadata.scientific?.variable).toBe("vs");
  expect(initial.metadata.scientific?.level_axis).toBe("depth");
  expect(initial.metadata.scientific?.level).toBe(100);
  expect(initial.metadata.scientific?.mode).toBe("absolute");

  const initialProject = await apiProject(page);
  expect(initialProject.config.version).toBe(1);
  expect(initialProject.config.project.name).toBe("seiscanvas-multi");
  expect(initialProject.config.view).toMatchObject({
    model: "self-described-vs",
    parameter: "vs",
    depth: 100,
    period: null,
    mode: "absolute",
  });
  expect(initialProject.config.map.region).toEqual([109, 113, 29, 33]);
  expect(initialProject.config.models[0].id).toBe("self-described-vs");
  expect(initialProject.config.models[0].units.vs).toBe("km/s");
  expect(readFileSync(source, "utf8")).toBe(original);

  mkdirSync(evidence, { recursive: true });
  await page.screenshot({
    path: path.join(evidence, `minimal-open-${suffix(testInfo)}.png`),
    animations: "disabled",
  });

  // Change the model/variable and the native period without touching the TOML.
  const switched = await waitForApply(page, async () => {
    await page.getByLabel("快速选择模型").selectOption("phase-period");
  });
  expect(switched.metadata.scientific?.model_id).toBe("phase-period");
  expect(switched.metadata.scientific?.variable).toBe("phase_velocity");
  expect(switched.metadata.scientific?.level_axis).toBe("period");
  expect(switched.metadata.scientific?.level).toBe(10);
  await expect(page.getByLabel("周期 s", { exact: true })).toHaveValue("10");

  const period20 = await waitForApply(page, async () => {
    const input = page.getByLabel("周期 s", { exact: true });
    await input.fill("20");
    await input.press("Enter");
  });
  expect(period20.metadata.scientific?.level).toBe(20);
  expect(period20.metadata.scientific?.level_interpolated).toBe(false);
  await expect(page.getByLabel("快速选择模型")).toHaveValue("phase-period");
  const beforeSaveHash = await imageSha256(request, page, period20);
  const editedProject = await apiProject(page);
  expect(editedProject.config.map.region).toEqual([109, 113, 29, 33]);

  // Explicit Save As writes a complete, reproducible TOML; opening did not.
  await page.getByRole("button", { name: "另存为" }).click();
  const dialog = page.getByRole("dialog", { name: "另存为工程" });
  const pathInput = dialog.getByLabel("目标 TOML 路径");
  await pathInput.fill(savedPath);
  await pathInput.blur();
  await expect(dialog.getByRole("button", { name: "保存", exact: true })).toBeEnabled();
  const savedResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/project/save") && response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  const saved = await savedResponse;
  expect(saved.status(), await saved.text()).toBe(200);
  expect(existsSync(savedPath)).toBe(true);
  expect(readFileSync(source, "utf8")).toBe(original);
  const savedText = readFileSync(savedPath, "utf8");
  expect(savedText).toContain("version = 1");
  expect(savedText).toContain('model = "phase-period"');
  expect(savedText).toContain('parameter = "phase_velocity"');
  expect(savedText).toContain("period = 20.0");
  expect(savedText).not.toContain("resolution_errors");

  // Reload from the explicitly saved file: no auto-init is needed and the image is identical.
  const reloadResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.reload();
  const reloadHttp = await reloadResponse;
  expect(reloadHttp.status(), await reloadHttp.text()).toBe(200);
  const reloaded = (await reloadHttp.json()) as PreviewResponse;
  await waitForImage(page);
  expect(reloaded.metadata.scientific?.model_id).toBe("phase-period");
  expect(reloaded.metadata.scientific?.variable).toBe("phase_velocity");
  expect(reloaded.metadata.scientific?.level).toBe(20);
  expect(await imageSha256(request, page, reloaded)).toBe(beforeSaveHash);
  const reopenedProject = await apiProject(page);
  expect(reopenedProject.config.view).toMatchObject({
    model: "phase-period",
    parameter: "phase_velocity",
    period: 20,
    depth: null,
    mode: "absolute",
  });
  expect(reopenedProject.config.models).toHaveLength(2);
  expect(reopenedProject.config.models[0].id).toBe("self-described-vs");
  expect(reopenedProject.config.models[1].id).toBe("phase-period");
  await expect(page.getByLabel("快速选择模型")).toHaveValue("phase-period");
  await expect(page.locator(".save-state")).toContainText("已保存");

  await page.screenshot({
    path: path.join(evidence, `minimal-saved-period-${suffix(testInfo)}.png`),
    animations: "disabled",
  });

  // Export through the actual workbench after the restart to close the full loop.
  await page.getByRole("tab", { name: "导出" }).click();
  await page.getByLabel("导出格式").selectOption("png");
  const exportResponse = page.waitForResponse(
    (response) => response.url().endsWith("/api/export") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "导出 地图（PNG）" }).click();
  const exported = await exportResponse;
  expect(exported.status(), await exported.text()).toBe(200);
  const exportedBody = (await exported.json()) as ExportResponse;
  expect(exportedBody.format).toBe("png");
  expect(exportedBody.target).toBe("map");
  expect(existsSync(exportedBody.path)).toBe(true);
  expect(readFileSync(exportedBody.path).subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  expect(exportedBody.filename).toContain("phase-period");
});
