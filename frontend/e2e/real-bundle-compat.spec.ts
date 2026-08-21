import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const configuredBundlePath = process.env.CONCORDIA_BUNDLE_PATH;
const bundlePath = path.resolve(configuredBundlePath ?? path.join(import.meta.dirname, "__real_bundle_path_not_configured__.json"));
const requireRealGlb = process.env.CONCORDIA_REQUIRE_REAL_GLB === "1";

type JsonRecord = Record<string, any>;

const readBundle = (): JsonRecord => JSON.parse(fs.readFileSync(bundlePath, "utf8")) as JsonRecord;

const baselineGeometry = (bundle: JsonRecord): JsonRecord => {
  const baseline = bundle.candidates?.find((candidate: JsonRecord) => candidate.candidate_id === bundle.baseline_candidate_id);
  return (bundle.baseline_geometry ?? baseline?.geometry ?? {}) as JsonRecord;
};

const declaredPath = (value: unknown): string | undefined => {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object") return undefined;
  const item = value as JsonRecord;
  return declaredPath(item.artifact_path ?? item.path ?? item.filename ?? item.artifact_url ?? item.url);
};

const resolveArtifact = (bundle: JsonRecord, relative: string | undefined): string | undefined => {
  if (!relative) return undefined;
  const portable = relative.replaceAll("\\", "/").replace(/^.*\/artifacts\//, "").replace(/^\//, "");
  const candidates = [
    path.resolve(path.dirname(bundlePath), portable),
    path.resolve(path.dirname(bundlePath), bundle.manifest.run_id, portable),
    path.resolve(import.meta.dirname, "..", "..", "artifacts", "runs", bundle.manifest.run_id, portable),
  ];
  return candidates.find((candidate) => fs.existsSync(candidate));
};

const contentType = (file: string): string => file.endsWith(".glb") ? "model/gltf-binary" : "application/json";

async function routeRun(page: Page, bundle: JsonRecord) {
  const requests: Array<{ url: string; bytes: number }> = [];
  await page.route("**/api/runs", (route) => route.fulfill({
    json: { runs: [{ run_id: bundle.manifest.run_id, state: bundle.manifest.state, bundle }] },
  }));
  await page.route("**/api/runs/**/artifacts/**", (route) => {
    const url = new URL(route.request().url());
    const relative = decodeURIComponent(url.pathname.split("/artifacts/")[1] ?? "");
    const file = resolveArtifact(bundle, relative);
    if (!file) return route.fulfill({ status: 404, body: "artifact not found" });
    const body = fs.readFileSync(file);
    requests.push({ url: route.request().url(), bytes: body.byteLength });
    return route.fulfill({ status: 200, contentType: contentType(file), body });
  });
  return requests;
}

test("current engineering bundle replays without schema drift", async ({ page }) => {
  test.skip(!configuredBundlePath, "Set CONCORDIA_BUNDLE_PATH to opt into a generated engineering bundle replay.");
  test.skip(!fs.existsSync(bundlePath), "No generated engineering bundle is available in this clean environment.");
  const bundle = readBundle();
  await routeRun(page, bundle);
  await page.goto("/#instrument");
  await page.getByRole("button", { name: new RegExp(bundle.manifest.run_id) }).click();
  await expect(page.getByRole("heading", { name: bundle.source.building_name })).toBeVisible();
  await expect(page.getByText(
    /No stored geometry payload was supplied|No source-derived GLB was supplied|No candidate GLB compiler was supplied|no selectable optimization-diff elements were stored/,
  )).toBeVisible();
  const enabledLayers = await page.getByRole("checkbox").evaluateAll((items) => items.filter((item) => (item as HTMLInputElement).checked).length);
  expect(enabledLayers).toBeGreaterThan(0);
  await page.getByRole("button", { name: /Pareto universe/ }).click();
  await expect(page.getByRole("img", { name: new RegExp(`${bundle.candidates.length} stored candidates visible`) })).toBeVisible();
  await page.getByRole("button", { name: /Search timeline/ }).click();
  await expect(page.locator(".timeline-mode")).toContainText(/Sealed recorded ledger|Run mode unavailable/);
  await page.getByRole("button", { name: /Building X-ray/ }).click();
  await page.getByTitle("Open calculation evidence").first().click();
  await expect(page.getByRole("dialog")).toContainText(/Formula \/ model/);
});

test("packaged source federation GLB requests real bytes and renders WebGL", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  if (!configuredBundlePath) {
    if (requireRealGlb) throw new Error("CONCORDIA_REQUIRE_REAL_GLB=1 requires an explicit CONCORDIA_BUNDLE_PATH.");
    test.skip(true, "Set CONCORDIA_BUNDLE_PATH to opt into a generated engineering bundle replay.");
  }
  if (!fs.existsSync(bundlePath)) {
    if (requireRealGlb) throw new Error(`Required source bundle does not exist: ${bundlePath}`);
    test.skip(true, "No generated engineering bundle is available in this clean environment.");
  }
  const bundle = readBundle();
  const geometry = baselineGeometry(bundle);
  const glbPath = resolveArtifact(bundle, declaredPath(geometry));
  if (!glbPath) {
    if (requireRealGlb) throw new Error("The required source bundle does not resolve a packaged baseline GLB.");
    test.skip(true, "This run honestly has no packaged baseline GLB.");
  }
  const expectedBytes = fs.statSync(glbPath as string).size;
  expect(expectedBytes).toBeGreaterThan(1_000_000);
  const requests = await routeRun(page, bundle);
  const navigationStartedAt = Date.now();
  await page.goto("/#instrument");
  await page.getByRole("button", { name: new RegExp(bundle.manifest.run_id) }).click();
  await expect(page.getByRole("heading", { name: bundle.source.building_name })).toBeVisible();
  const bundleVisibleMs = Date.now() - navigationStartedAt;

  const canvas = page.locator("canvas[data-glb-viewport='true']");
  await expect(canvas).toBeVisible();
  await expect(canvas).toHaveAttribute("data-render-state", "rendered", { timeout: 90_000 });
  const glbRenderedMs = Date.now() - navigationStartedAt;
  const glbRequest = requests.find((request) => request.url.toLowerCase().includes(".glb"));
  expect(glbRequest, "The Three.js loader must request the stored GLB URL").toBeDefined();
  expect(glbRequest?.bytes).toBe(expectedBytes);

  const probe = await canvas.evaluate((element, requestedBytes) => {
    const target = element as HTMLCanvasElement;
    const gl = target.getContext("webgl2") ?? target.getContext("webgl");
    if (!gl) return { available: false };
    const debug = gl.getExtension("WEBGL_debug_renderer_info") as { UNMASKED_VENDOR_WEBGL: number; UNMASKED_RENDERER_WEBGL: number } | null;
    return {
      available: true,
      context: typeof WebGL2RenderingContext !== "undefined" && gl instanceof WebGL2RenderingContext ? "webgl2" : "webgl",
      version: String(gl.getParameter(gl.VERSION)),
      shadingLanguageVersion: String(gl.getParameter(gl.SHADING_LANGUAGE_VERSION)),
      vendor: String(gl.getParameter(debug?.UNMASKED_VENDOR_WEBGL ?? gl.VENDOR)),
      renderer: String(gl.getParameter(debug?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER)),
      contextLost: gl.isContextLost(),
      drawingBuffer: [gl.drawingBufferWidth, gl.drawingBufferHeight],
      meshes: Number(target.dataset.meshCount ?? 0),
      triangles: Number(target.dataset.triangleCount ?? 0),
      requestedBytes,
    };
  }, expectedBytes);
  console.log(`WEBGL_PROBE ${JSON.stringify(probe)}`);
  expect(probe.available).toBe(true);
  expect(probe.contextLost).toBe(false);
  expect(probe.drawingBuffer?.[0]).toBeGreaterThan(0);
  expect(probe.drawingBuffer?.[1]).toBeGreaterThan(0);
  expect(probe.meshes).toBeGreaterThan(0);
  expect(probe.triangles).toBeGreaterThan(0);
  await expect(page.getByText("Baseline only - not candidate geometry")).toBeVisible();
  await expect(page.getByText(/Stored GLB loaded and rendered/)).toBeVisible();
  const evidenceStartedAt = Date.now();
  await page.getByTitle("Open calculation evidence").first().click();
  await expect(page.getByRole("dialog")).toContainText(/Formula \/ model/);
  const evidenceDrawerOpenMs = Date.now() - evidenceStartedAt;
  console.log(`REAL_BUNDLE_TIMINGS ${JSON.stringify({
    navigation_to_bundle_visible_ms: bundleVisibleMs,
    navigation_to_glb_rendered_ms: glbRenderedMs,
    evidence_drawer_open_ms: evidenceDrawerOpenMs,
  })}`);
  await page.screenshot({ path: testInfo.outputPath("real-glb-viewport.png"), fullPage: true });
});
