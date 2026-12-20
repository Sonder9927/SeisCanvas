import { cpSync, mkdtempSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import type { PreviewResponse } from "../src/types";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const synthetic = path.join(repoRoot, "tests/fixtures/synthetic");
const assetsDir = path.join(repoRoot, "docs", "validation", "v0.1.0", "assets", "release-candidate");

function shotPath(stem: string, testInfo: TestInfo): string {
  const suffix = testInfo.project.name === "desktop-1280x800" ? "1280x800" : "1440x900-dpr2";
  return path.join(assetsDir, `${stem}-${suffix}.png`);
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

async function openSyntheticCurated(
  page: Page,
  request: APIRequestContext,
  relative = "seiscanvas.toml",
): Promise<PreviewResponse> {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-rc-"));
  cpSync(synthetic, dir, { recursive: true });
  const configPath = path.join(dir, relative);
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
  await expect(page.getByLabel("快速选择模型")).toBeVisible();
  return preview;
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

test("RC layout uses the space for the scientific figure and keeps unified icon and theme feedback", async ({
  page,
  request,
}, testInfo) => {
  await openSyntheticCurated(page, request);
  const compact = testInfo.project.name === "desktop-1280x800";
  const metrics = await page.evaluate(() => {
    const box = (selector: string) => {
      const rect = document.querySelector(selector)?.getBoundingClientRect();
      return rect ? { width: rect.width, height: rect.height } : null;
    };
    return {
      titlebar: box(".titlebar"),
      quickbar: box(".quickbar"),
      statusbar: box(".statusbar"),
      canvas: box(".canvas-area"),
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      scrollHeight: document.documentElement.scrollHeight,
      clientHeight: document.documentElement.clientHeight,
    };
  });
  expect(metrics.titlebar?.height).toBeLessThanOrEqual(44);
  expect(metrics.quickbar?.height).toBeLessThanOrEqual(76);
  expect(metrics.statusbar?.height).toBeLessThanOrEqual(27);
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);
  expect(metrics.scrollHeight).toBeLessThanOrEqual(metrics.clientHeight);
  expect(metrics.canvas?.width).toBeGreaterThanOrEqual(compact ? 700 : 860);
  expect(metrics.canvas?.height).toBeGreaterThanOrEqual(compact ? 640 : 740);

  // Floating map controls use the same inline icon vocabulary and keep their
  // accessible names; no text glyphs leak into the toolbar.
  for (const name of ["放大", "缩小", "适合区域", "平移"]) {
    const button = page.getByRole("button", { name, exact: true });
    await expect(button).toBeVisible();
    await expect(button.locator("svg")).toHaveCount(1);
    await expect(button).toHaveText("");
  }

  await page.screenshot({ path: shotPath("rc2-density", testInfo), animations: "disabled" });

  // A fresh context starts in System. It must follow the OS colour scheme,
  // then cycle Light → Dark → System without mixing UI and figure colours.
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("button", { name: /主题：/ })).toHaveAttribute("aria-label", /跟随系统/);
  const themeButton = page.getByRole("button", { name: /主题：/ });
  await themeButton.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(themeButton).toHaveAttribute("aria-label", "主题：浅色");
  await themeButton.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(themeButton).toHaveAttribute("aria-label", "主题：深色");
  await themeButton.click();
  await expect(themeButton).toHaveAttribute("aria-label", "主题：跟随系统");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("RC publication-style controls are editable, physical and persist through reload", async ({
  page,
  request,
}, testInfo) => {
  await openSyntheticCurated(page, request, "hole.toml");
  await page.getByRole("tab", { name: "样式" }).click();
  await expect(page.getByTestId("inspector-style")).toBeVisible();
  await expect(page.getByLabel("字体族")).toHaveValue("Helvetica");
  await expect(page.getByLabel("坐标轴标签字号")).toHaveValue("9");
  await expect(page.getByLabel("坐标刻度字号")).toHaveValue("8");
  await expect(page.getByLabel("色条标签字号")).toHaveValue("9");
  await expect(page.getByLabel("色条刻度字号")).toHaveValue("8");
  await expect(page.getByLabel("地理注记字号")).toHaveValue("8");
  await expect(page.getByLabel("图内标题字号")).toHaveValue("10");
  await expect(page.getByLabel("坐标轴线宽")).toHaveValue("0.8");
  await expect(page.getByLabel("主刻度线宽")).toHaveValue("0.6");
  await expect(page.getByTestId("resolved-font")).not.toHaveText("等待预览");
  await expect(page.getByTestId("figure-size")).toContainText("18.0 ×");

  // Width is genuinely entered in inches, converted to the canonical cm
  // storage value, and the preview canvas changes accordingly.
  await waitForApply(page, async () => {
    await page.getByLabel("图件宽度单位").selectOption("inch");
  });
  await expect(page.getByLabel("图件宽度（inch）")).toHaveValue("7.086614173228346");
  const resized = await waitForApply(page, async () => {
    await page.getByLabel("图件宽度（inch）").fill("6");
    await page.getByLabel("图件宽度（inch）").blur();
  });
  expect(resized.metadata.image.width_px).toBe(900);
  await expect(page.getByTestId("figure-size")).toContainText("15.2 ×");
  const savedConfig = await page.evaluate(async () => {
    const response = await fetch("/api/project");
    return response.json();
  });
  expect(savedConfig.config.layout.width_cm).toBeCloseTo(15.24, 2);
  expect(savedConfig.config.layout.width_unit).toBe("inch");

  // Explicit custom font selection is supported; the Inspector confirms the
  // font actually used in the preview.
  const fontApplied = await waitForApply(page, async () => {
    await page.getByLabel("字体族").fill("DejaVu Sans");
    await page.getByLabel("字体族").blur();
  });
  expect(fontApplied.metadata.font.requested).toBe("DejaVu Sans");
  expect(fontApplied.metadata.font.resolved).toBe("DejaVu Sans");
  await expect(page.getByTestId("resolved-font")).toHaveText("DejaVu Sans");

  // Saving + reloading restores the publication style settings and unit choice.
  const saved = page.waitForResponse(
    (response) => response.url().endsWith("/api/project/save") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "保存" }).click();
  expect((await saved).status()).toBe(200);
  await page.reload();
  await waitForImage(page);
  await page.getByRole("tab", { name: "样式" }).click();
  await expect(page.getByLabel("图件宽度单位")).toHaveValue("inch");
  await expect(page.getByLabel("图件宽度（inch）")).toHaveValue("6");
  await expect(page.getByLabel("字体族")).toHaveValue("DejaVu Sans");

  await page.screenshot({ path: shotPath("rc3-publication-inspector", testInfo), animations: "disabled" });

  await page.getByRole("tab", { name: "导出" }).click();
  await expect(page.getByTestId("inspector-export")).toContainText("优先推荐 PDF");
  await page.getByRole("button", { name: "300 DPI · 默认" }).click();
  await expect(page.getByLabel("导出 DPI")).toHaveValue("300");
  await page.getByRole("button", { name: "600 DPI · 高质量" }).click();
  await expect(page.getByLabel("导出 DPI")).toHaveValue("600");
  await expect(page.getByLabel("导出格式")).toHaveValue("pdf");
});

