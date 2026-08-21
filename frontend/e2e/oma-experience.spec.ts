import { expect, test } from "@playwright/test";

test("Oma page leads with the category, proof, and correct results", async ({ page }) => {
  // This assertion path intentionally renders the real 11 MB federation model,
  // the live route-comparison scene, and all 39 Pareto points. Headless CI is
  // materially slower than a presentation laptop, so preserve the real 3D test
  // while giving it enough time rather than replacing the model with a mock.
  test.setTimeout(90_000);
  await page.goto("/");
  await expect(page.getByText("Architecture has no compiler.", { exact: true })).toBeVisible();
  await expect(page.getByText("Oma is building it.", { exact: true })).toBeVisible();
  await expect(page.getByText(/searched 704 configurations/)).toBeVisible();

  await expect(page.locator("canvas[data-oma-federation]")).toBeVisible();
  await expect(page.locator("canvas[data-oma-spine]")).toBeVisible();

  await expect(page.getByText("15.1%", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("8.9%", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("3.5%", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("50%", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("40%", { exact: true }).first()).toBeVisible();

  await page.getByRole("tab", { name: "Fabrication + space" }).click();
  await expect(page.getByText("Turn coordination complexity into a manufacturable system.")).toBeVisible();
  await expect(page.getByText("What got worse")).toHaveCount(0);

  await expect(page.locator(".oma-pareto__dot")).toHaveCount(39);
});

test("presenter mode follows the stronger twelve-step sequence", async ({ page }) => {
  await page.goto("/?presenter=1");
  await expect(page.getByRole("dialog", { name: "Presenter controls" })).toBeVisible();
  await expect(page.getByText("01/12")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("02/12")).toBeVisible();
  await expect(page.getByText("The real building")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Presenter controls" })).toHaveCount(0);
});

test("the full technical evidence instrument remains available", async ({ page }) => {
  await page.route("**/api/runs", (route) => route.fulfill({ json: { runs: [] } }));
  await page.goto("/#instrument");
  await expect(page.getByText("No completed run bundles exposed")).toBeVisible();
});
