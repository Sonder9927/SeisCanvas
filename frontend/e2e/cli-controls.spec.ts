import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");

test("explicit reload refreshes a dirty workbench while an ordinary resource revision does not", async ({ page, request }) => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "seiscanvas-cli-watch-"));
  const configPath = path.join(dir, "seiscanvas.toml");
  const original = readFileSync(path.join(repoRoot, "src", "seiscanvas", "project", "defaults.toml"), "utf8");
  writeFileSync(configPath, original.replace('name = "Untitled"', 'name = "Before CLI reload"'), "utf8");
  const opened = await request.post("/api/project/open", { data: { path: configPath } });
  expect(opened.status(), await opened.text()).toBe(200);

  const preview = page.waitForResponse(
    (response) => response.url().endsWith("/api/render/preview") && response.request().method() === "POST",
  );
  await page.goto("/");
  expect((await preview).status()).toBe(200);
  await expect(page.getByTestId("preview-image")).toBeVisible();
  await expect(page.getByLabel("顶栏工程名")).toHaveValue("Before CLI reload");

  // Even after an auto-applied UI edit (a dirty/unsaved draft), the explicit
  // external reload must not be hidden behind a dirty-state guard.
  const applied = page.waitForResponse(
    (response) => response.url().endsWith("/api/project") && response.request().method() === "PUT",
  );
  await page.getByLabel("顶栏工程名").fill("Draft before CLI reload");
  expect((await applied).status()).toBe(200);
  await expect(page.getByLabel("顶栏工程名")).toHaveValue("Draft before CLI reload");

  // Simulate a resource-only state change: revision climbs but the explicit
  // reload generation does not. The revision watcher must not call load() and
  // overwrite the unsaved draft.
  await page.route("**/api/project/revision", async (route) => {
    const response = await route.fetch();
    const payload = (await response.json()) as { revision: number; reload_generation: number };
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ...payload, revision: payload.revision + 999 }),
    });
  });
  await page.waitForTimeout(2600);
  await expect(page.getByLabel("顶栏工程名")).toHaveValue("Draft before CLI reload");
  await page.unroute("**/api/project/revision");

  writeFileSync(configPath, original.replace('name = "Untitled"', 'name = "After CLI reload"'), "utf8");
  const reloaded = await request.post("/api/project/open", { data: { path: configPath } });
  expect(reloaded.status(), await reloaded.text()).toBe(200);

  // An explicit reload bumps reload_generation; the 2 s watcher then reloads
  // the UI without a page refresh or user interaction, as after terminal `r`.
  await expect(page.getByLabel("顶栏工程名")).toHaveValue("After CLI reload", { timeout: 8_000 });
  await expect(page.getByTestId("preview-image")).toBeVisible();
});
