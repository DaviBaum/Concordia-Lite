import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const fixture = path.join(import.meta.dirname, "fixtures", "recorded-run.json");
const invalidFixture = path.join(import.meta.dirname, "fixtures", "missing-metrics.json");

async function openPortableRun(page: Page) {
  await page.route("**/api/runs", (route) => route.fulfill({ json: { runs: [] } }));
  await page.goto("/#instrument");
  await page.getByRole("button", { name: "Open portable JSON" }).click();
  await page.locator('input[type="file"]').setInputFiles(fixture);
  await expect(page.getByText("Nordic Test Office", { exact: true })).toBeVisible();
}

test("portable run drives layers, Pareto selection, and evidence", async ({ page }) => {
  await openPortableRun(page);
  await expect(page.getByText("Portable projection · read-only · integrity unverified")).toBeVisible();
  await expect(page.getByRole("region", { name: "API run actions" })).toHaveCount(0);

  const ventilation = page.getByRole("checkbox", { name: /Ventilation/ });
  await expect(ventilation).toBeChecked();
  await ventilation.uncheck();
  await expect(ventilation).not.toBeChecked();

  await page.getByRole("button", { name: /Pareto universe/ }).click();
  await page.getByLabel("Focus Pareto candidate").fill("candidate-baseline");
  await page.getByLabel("Focus Pareto candidate").press("Enter");
  await expect(page.getByText("candidate-baseline", { exact: true }).first()).toBeVisible();

  await page.getByRole("button", { name: /Building X-ray/ }).click();
  await page.getByTitle("Open calculation evidence").first().click();
  await expect(page.getByRole("dialog", { name: /modeled cost/i })).toBeVisible();
  await expect(page.getByText("Stored quantity × stored unit cost")).toBeVisible();
});

test("empty API and invalid metric bundle remain honest", async ({ page }) => {
  await page.route("**/api/runs", (route) => route.fulfill({ json: { runs: [] } }));
  await page.goto("/#instrument");
  await expect(page.getByText("No completed run bundles exposed")).toBeVisible();
  await expect(page.getByText("The application will not load a sample campaign as though it were real.")).toBeVisible();
  await page.getByRole("button", { name: "Open portable JSON" }).click();
  await page.locator('input[type="file"]').setInputFiles(invalidFixture);
  await expect(page.getByRole("alert")).toContainText("metrics is required and cannot be empty");
  await expect(page.getByText("Nordic Test Office", { exact: true })).not.toBeVisible();
});

test("API mode runs one cache-disconnected challenge and exposes stored reports", async ({ page }) => {
  const initial = JSON.parse(fs.readFileSync(fixture, "utf8")) as Record<string, any>;
  const completed = structuredClone(initial) as Record<string, any>;
  completed.manifest.run_id = "live-output-run";
  completed.manifest.presentation_mode = "live";
  completed.manifest.recorded_wall_time_s = 12.5;
  let statusReads = 0;
  let liveRequest: Record<string, unknown> | undefined;
  let reportRequested = false;
  let randomRecomputeRequested = false;

  await page.route("**/api/runs", (route) => route.fulfill({
    json: { runs: [{ run_id: initial.manifest.run_id, state: "completed", bundle: initial }] },
  }));
  await page.route("**/api/live-runs", async (route) => {
    liveRequest = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({
      status: 202,
      json: { job_id: "live-job-1", state: "queued", challenge: "lock_original_shaft", seed: 20260816, cache_use: "none", disconnect_cache: true },
    });
  });
  await page.route("**/api/live-runs/live-job-1", (route) => {
    statusReads += 1;
    return route.fulfill({
      json: statusReads < 2
        ? { job_id: "live-job-1", state: "running", challenge: "lock_original_shaft", seed: 20260816, cache_use: "none", disconnect_cache: true }
        : { job_id: "live-job-1", state: "completed", challenge: "lock_original_shaft", seed: 20260816, cache_use: "none", disconnect_cache: true, run_id: "live-output-run", bundle_url: "/api/runs/live-output-run", recorded_wall_time_s: 12.5, actual_counts: { evaluated: 24 } },
    });
  });
  await page.route("**/api/runs/live-output-run", (route) => route.fulfill({ json: completed }));
  await page.route("**/api/runs/live-output-run/reports", (route) => {
    reportRequested = route.request().method() === "POST";
    return route.fulfill({
      status: 201,
      json: {
        status: "created",
        report_hash: "report-hash-1234567890",
        artifacts: {
          html: "/api/runs/live-output-run/artifacts/reports/investor_report.html",
          pdf: "/api/runs/live-output-run/artifacts/reports/technical_evidence.pdf",
          claim_ledger: "/api/runs/live-output-run/artifacts/reports/claim_ledger.json",
          report_artifacts: "/api/runs/live-output-run/artifacts/reports/report_artifacts.json",
        },
      },
    });
  });
  await page.route("**/api/runs/live-output-run/recompute-random", (route) => {
    randomRecomputeRequested = route.request().method() === "POST";
    return route.fulfill({
      json: {
        run_id: "live-output-run",
        candidate_id: "candidate-verified",
        selection_policy: "uniform_os_random_over_stored_candidate_ids",
        recomputation_class: "fresh_isolated_duplicate_recomputation",
        fidelity_3: false,
        cache_use: "none",
        persisted: false,
        status: "pass",
        report: { candidate_id: "candidate-verified", status: "pass" },
      },
    });
  });

  await page.goto("/#instrument");
  await page.getByRole("button", { name: new RegExp(initial.manifest.run_id) }).click();
  await expect(page.getByRole("region", { name: "API run actions" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Projection JSON" })).toHaveAttribute("href", new RegExp(`/api/runs/${initial.manifest.run_id}/bundle$`));
  await expect(page.getByRole("link", { name: "Full snapshot" })).toHaveAttribute("href", new RegExp(`/api/runs/${initial.manifest.run_id}/archive$`));
  await page.getByLabel("Bounded challenge").selectOption("additional_clearance");
  await page.getByRole("button", { name: "Start background recomputation" }).click();
  await expect.poll(() => liveRequest).toEqual({ challenge: "additional_clearance", seed: 20260816, disconnect_cache: true });
  await expect(page.getByText("Cache use: none")).toBeVisible();
  await expect(page.getByText("Cache connection: disconnected")).toBeVisible();
  await expect(page.getByText("Local API · post-completion replay")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText("Measured wall time: 12.50 s")).toBeVisible();

  await page.getByRole("button", { name: "Recompute random stored candidate" }).click();
  await expect(page.getByText("Chosen candidate:")).toContainText("candidate-verified");
  await expect(page.getByText("Recomputed status: pass")).toBeVisible();
  await expect(page.getByText("F3: no")).toBeVisible();
  await expect(page.getByText("Persisted: no")).toBeVisible();
  expect(randomRecomputeRequested).toBe(true);
  await expect(page.getByText(/This diagnostic is not F3 verification and is not persisted/)).toBeVisible();

  await page.getByRole("button", { name: "Generate reports" }).click();
  await expect(page.getByText(/Report set created/)).toBeVisible();
  expect(reportRequested).toBe(true);
  await expect(page.getByRole("link", { name: "HTML report" })).toHaveAttribute("href", /investor_report\.html$/);
  await expect(page.getByRole("link", { name: "PDF evidence" })).toHaveAttribute("href", /technical_evidence\.pdf$/);
  await expect(page.getByRole("link", { name: "Claim ledger" })).toHaveAttribute("href", /claim_ledger\.json$/);
  await expect(page.getByRole("link", { name: "Integrity manifest" })).toHaveAttribute("href", /report_artifacts\.json$/);
});
