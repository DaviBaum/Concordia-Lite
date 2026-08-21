/**
 * Service-spine diorama: a framework-free three.js scene that draws the sealed
 * run's analytical domain (bay, shafts, lanes, beam) and replays stored route
 * geometry for the baseline and any candidate.
 *
 * The before→after transition is a clipping-plane sweep along the bay's long
 * axis: baseline routes exist ahead of the sweep line, candidate routes behind
 * it, so the change reads as a recompile pass moving through the building.
 * All geometry comes from stored run artifacts; nothing is invented here.
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { BayGeometry, FeaturedCandidate, RouteRecord, BaselineRecord } from "./types";

export const SYSTEM_COLORS: Record<RouteRecord["system"], number> = {
  ventilation: 0x6aa9ff,
  hydronic: 0x45d6a0,
  electrical: 0xf2c14e,
};

const ACCENT = 0xff6a3d;
const GHOST = 0x5c6a72;
const RADII: Record<RouteRecord["system"], number> = {
  ventilation: 0.17,
  hydronic: 0.08,
  electrical: 0.055,
};

export type SpineMode = "compare" | "delta";

class PolylineCurve extends THREE.Curve<THREE.Vector3> {
  private readonly points: THREE.Vector3[];
  private readonly lengths: number[];
  private readonly total: number;

  constructor(points: THREE.Vector3[]) {
    super();
    this.points = points;
    this.lengths = [0];
    let total = 0;
    for (let i = 1; i < points.length; i += 1) {
      total += points[i].distanceTo(points[i - 1]);
      this.lengths.push(total);
    }
    this.total = Math.max(total, 1e-9);
  }

  override getPoint(t: number, target = new THREE.Vector3()): THREE.Vector3 {
    const distance = t * this.total;
    let index = 1;
    while (index < this.lengths.length - 1 && this.lengths[index] < distance) index += 1;
    const t0 = this.lengths[index - 1];
    const t1 = this.lengths[index];
    const local = t1 > t0 ? (distance - t0) / (t1 - t0) : 0;
    return target.lerpVectors(this.points[index - 1], this.points[index], local);
  }
}

const edgeKey = (a: THREE.Vector3, b: THREE.Vector3): string => {
  const ka = `${a.x.toFixed(3)},${a.y.toFixed(3)},${a.z.toFixed(3)}`;
  const kb = `${b.x.toFixed(3)},${b.y.toFixed(3)},${b.z.toFixed(3)}`;
  return ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`;
};

export class SpineScene {
  private renderer!: THREE.WebGLRenderer;
  private scene!: THREE.Scene;
  private camera!: THREE.PerspectiveCamera;
  private controls!: OrbitControls;
  private bay!: BayGeometry;
  private baselineGroup = new THREE.Group();
  private candidateGroup = new THREE.Group();
  private deltaGroup = new THREE.Group();
  private shaftMeshes = new Map<string, { solid: THREE.Mesh; edges: THREE.LineSegments }>();
  private baselineClip = new THREE.Plane(new THREE.Vector3(1, 0, 0), 0);
  private candidateClip = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
  private sweepLine!: THREE.Mesh;
  private frame = 0;
  private disposed = false;
  private center = new THREE.Vector3();
  private t = 0;
  private playing = false;
  private playStart = 0;
  private playFrom = 0;
  private playTo = 1;
  private durationMs = 2600;
  private mode: SpineMode = "compare";
  private reducedMotion = false;
  private baselineShaftId = "";
  private candidateShaftId = "";
  onTick?: (t: number, playing: boolean) => void;

  /** Data z-up → three.js y-up, centered on the bay. */
  private toWorld([x, y, z]: [number, number, number]): THREE.Vector3 {
    return new THREE.Vector3(x - this.center.x, z, y - this.center.z);
  }

  init(canvas: HTMLCanvasElement, host: HTMLElement, bay: BayGeometry, baseline: BaselineRecord, reducedMotion: boolean): void {
    this.bay = bay;
    this.reducedMotion = reducedMotion;
    this.baselineShaftId = baseline.choice.shaft_id;
    this.center.set(bay.width_m / 2, 0, bay.depth_m / 2);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x0b0e10);
    this.scene.fog = new THREE.Fog(0x0b0e10, 26, 60);
    this.camera = new THREE.PerspectiveCamera(38, 1, 0.05, 200);
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.localClippingEnabled = true;
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.52;
    this.controls.minDistance = 4;
    this.controls.maxDistance = 46;
    this.resetCamera();

    this.scene.add(new THREE.HemisphereLight(0xdfe9ee, 0x1a2126, 1.9));
    const key = new THREE.DirectionalLight(0xffffff, 2.1);
    key.position.set(8, 12, 6);
    this.scene.add(key);
    const fill = new THREE.DirectionalLight(0x9ec4d9, 0.7);
    fill.position.set(-9, 4, -6);
    this.scene.add(fill);

    this.buildStaticWorld();
    this.baselineGroup.name = "baseline-routes";
    this.candidateGroup.name = "candidate-routes";
    this.deltaGroup.name = "delta-highlights";
    this.scene.add(this.baselineGroup, this.candidateGroup, this.deltaGroup);
    this.buildRoutes(this.baselineGroup, baseline.routes, "baseline");

    const sizeRenderer = () => {
      const w = Math.max(1, host.clientWidth);
      const h = Math.max(1, host.clientHeight);
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
    };
    sizeRenderer();
    const observer = new ResizeObserver(sizeRenderer);
    observer.observe(host);
    this.disposeResize = () => observer.disconnect();

    this.applyT(0);
    const animate = (time: number) => {
      if (this.disposed) return;
      if (this.playing) {
        const raw = Math.min(1, (time - this.playStart) / this.durationMs);
        const eased = raw < 0.5 ? 4 * raw ** 3 : 1 - (-2 * raw + 2) ** 3 / 2;
        this.applyT(this.playFrom + (this.playTo - this.playFrom) * eased);
        if (raw >= 1) this.playing = false;
        this.onTick?.(this.t, this.playing);
      }
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
      this.frame = window.requestAnimationFrame(animate);
    };
    this.frame = window.requestAnimationFrame(animate);
  }

  private disposeResize: () => void = () => undefined;

  resetCamera(): void {
    this.camera.position.set(11.5, 8.2, 12.5);
    this.controls.target.set(0, 1.4, 0);
    this.controls.update();
  }

  private buildStaticWorld(): void {
    const { width_m: w, depth_m: d, clear_height_m: h } = this.bay;
    const grid = new THREE.GridHelper(Math.max(w, d) + 8, Math.max(w, d) + 8, 0x27333a, 0x1a2329);
    grid.position.y = -0.01;
    this.scene.add(grid);

    const volume = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.BoxGeometry(w, h, d)),
      new THREE.LineBasicMaterial({ color: 0x39464e }),
    );
    volume.position.set(0, h / 2, 0);
    this.scene.add(volume);

    const slab = new THREE.Mesh(
      new THREE.BoxGeometry(w + 1.2, 0.12, d + 1.2),
      new THREE.MeshStandardMaterial({ color: 0x161c20, roughness: 0.95 }),
    );
    slab.position.y = -0.07;
    this.scene.add(slab);

    for (const lane of this.bay.lanes) {
      const line = new THREE.LineSegments(
        new THREE.EdgesGeometry(new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2)),
        new THREE.LineDashedMaterial({ color: 0x243038, dashSize: 0.22, gapSize: 0.3 }),
      );
      line.computeLineDistances();
      line.position.y = lane.elevation_m;
      this.scene.add(line);
    }

    for (const obstacle of this.bay.obstacles) {
      const min = this.toWorld(obstacle.min);
      const max = this.toWorld(obstacle.max);
      const box = new THREE.Box3(
        new THREE.Vector3(Math.min(min.x, max.x), Math.min(min.y, max.y), Math.min(min.z, max.z)),
        new THREE.Vector3(Math.max(min.x, max.x), Math.max(min.y, max.y), Math.max(min.z, max.z)),
      );
      const size = box.getSize(new THREE.Vector3());
      const beam = new THREE.Mesh(
        new THREE.BoxGeometry(size.x, size.y, size.z),
        new THREE.MeshStandardMaterial({ color: 0x8a6b4f, roughness: 0.8, transparent: true, opacity: 0.5 }),
      );
      box.getCenter(beam.position);
      this.scene.add(beam);
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(beam.geometry),
        new THREE.LineBasicMaterial({ color: 0xa98a68 }),
      );
      edges.position.copy(beam.position);
      this.scene.add(edges);
    }

    for (const shaft of this.bay.shafts) {
      const height = this.bay.clear_height_m + 0.5;
      const geometry = new THREE.BoxGeometry(shaft.width_m, height, shaft.depth_m);
      const solid = new THREE.Mesh(
        geometry,
        new THREE.MeshStandardMaterial({ color: ACCENT, transparent: true, opacity: 0.14, roughness: 0.6 }),
      );
      const position = this.toWorld([shaft.x, shaft.y, 0]);
      solid.position.set(position.x, height / 2, position.z);
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(geometry),
        new THREE.LineBasicMaterial({ color: ACCENT, transparent: true, opacity: 0.85 }),
      );
      edges.position.copy(solid.position);
      this.scene.add(solid, edges);
      this.shaftMeshes.set(shaft.id, { solid, edges });
    }

    const sweepGeometry = new THREE.PlaneGeometry(this.bay.depth_m + 1.6, this.bay.clear_height_m + 0.9);
    this.sweepLine = new THREE.Mesh(
      sweepGeometry,
      new THREE.MeshBasicMaterial({ color: ACCENT, transparent: true, opacity: 0.1, side: THREE.DoubleSide, depthWrite: false }),
    );
    this.sweepLine.rotation.y = Math.PI / 2;
    this.sweepLine.position.y = (this.bay.clear_height_m + 0.9) / 2 - 0.2;
    this.scene.add(this.sweepLine);
  }

  private buildRoutes(group: THREE.Group, routes: RouteRecord[], phase: "baseline" | "candidate" | "ghost", changedEdges?: Set<string>): void {
    for (const route of routes) {
      const points = route.points.map((p) => this.toWorld(p));
      if (points.length < 2) continue;
      const curve = new PolylineCurve(points);
      const segments = Math.max(12, Math.round(route.length_m * 10));
      const geometry = new THREE.TubeGeometry(curve, segments, RADII[route.system], 10, false);
      const ghost = phase === "ghost";
      const material = new THREE.MeshStandardMaterial({
        color: ghost ? GHOST : SYSTEM_COLORS[route.system],
        roughness: 0.42,
        metalness: 0.12,
        transparent: ghost,
        opacity: ghost ? 0.24 : 1,
        clippingPlanes: phase === "baseline" ? [this.baselineClip] : phase === "candidate" ? [this.candidateClip] : undefined,
      });
      const mesh = new THREE.Mesh(geometry, material);
      mesh.name = `${phase}-${route.system}`;
      group.add(mesh);

      const endMaterial = new THREE.MeshBasicMaterial({
        color: ghost ? GHOST : SYSTEM_COLORS[route.system],
        transparent: ghost,
        opacity: ghost ? 0.3 : 1,
        clippingPlanes: (material.clippingPlanes as THREE.Plane[] | null) ?? undefined,
      });
      for (const end of [points[0], points[points.length - 1]]) {
        const cap = new THREE.Mesh(new THREE.SphereGeometry(RADII[route.system] * 1.9, 14, 14), endMaterial);
        cap.position.copy(end);
        group.add(cap);
      }

      if (changedEdges && !ghost) {
        for (let i = 1; i < points.length; i += 1) {
          if (!changedEdges.has(edgeKey(points[i - 1], points[i]))) continue;
          const segCurve = new PolylineCurve([points[i - 1], points[i]]);
          const glow = new THREE.Mesh(
            new THREE.TubeGeometry(segCurve, 4, RADII[route.system] * 1.7, 10, false),
            new THREE.MeshBasicMaterial({ color: ACCENT, transparent: true, opacity: 0.32, depthWrite: false }),
          );
          this.deltaGroup.add(glow);
        }
      }
    }
  }

  setCandidate(candidate: FeaturedCandidate | null, baseline: BaselineRecord): void {
    for (const group of [this.candidateGroup, this.deltaGroup]) {
      for (const child of [...group.children]) {
        group.remove(child);
        if (child instanceof THREE.Mesh) {
          child.geometry.dispose();
          (Array.isArray(child.material) ? child.material : [child.material]).forEach((m) => m.dispose());
        }
      }
    }
    this.candidateShaftId = candidate?.choice.shaft_id ?? this.baselineShaftId;
    if (candidate) {
      const baselineEdges = new Set<string>();
      for (const route of baseline.routes) {
        const points = route.points.map((p) => this.toWorld(p));
        for (let i = 1; i < points.length; i += 1) baselineEdges.add(edgeKey(points[i - 1], points[i]));
      }
      const changed = new Set<string>();
      for (const route of candidate.routes) {
        const points = route.points.map((p) => this.toWorld(p));
        for (let i = 1; i < points.length; i += 1) {
          const key = edgeKey(points[i - 1], points[i]);
          if (!baselineEdges.has(key)) changed.add(key);
        }
      }
      this.buildRoutes(this.candidateGroup, candidate.routes, "candidate", changed);
    }
    this.applyT(this.t);
  }

  setMode(mode: SpineMode): void {
    this.mode = mode;
    this.applyT(this.t);
  }

  getMode(): SpineMode {
    return this.mode;
  }

  private applyT(t: number): void {
    this.t = Math.max(0, Math.min(1, t));
    const w = this.bay.width_m;
    const margin = 1.1;
    const sweepX = -w / 2 - margin + this.t * (w + 2 * margin);
    if (this.mode === "delta") {
      this.baselineClip.constant = 1e6;
      this.candidateClip.constant = 1e6;
      this.sweepLine.visible = false;
      this.baselineGroup.visible = true;
      this.deltaGroup.visible = true;
      this.baselineGroup.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          const material = object.material as THREE.MeshStandardMaterial | THREE.MeshBasicMaterial;
          material.transparent = true;
          material.opacity = 0.16;
          material.clippingPlanes = null;
        }
      });
    } else {
      this.baselineGroup.visible = true;
      this.deltaGroup.visible = false;
      this.baselineGroup.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          const material = object.material as THREE.MeshStandardMaterial | THREE.MeshBasicMaterial;
          material.transparent = false;
          material.opacity = 1;
          material.clippingPlanes = [this.baselineClip];
        }
      });
      this.baselineClip.set(new THREE.Vector3(1, 0, 0), -sweepX);
      this.candidateClip.set(new THREE.Vector3(-1, 0, 0), sweepX);
      this.sweepLine.visible = this.t > 0.005 && this.t < 0.995;
      this.sweepLine.position.x = sweepX;
    }
    const blend = this.mode === "delta" ? 1 : this.t;
    for (const [id, { solid, edges }] of this.shaftMeshes) {
      const isBaseline = id === this.baselineShaftId;
      const isCandidate = id === this.candidateShaftId;
      const weight = (isBaseline ? 1 - blend : 0) + (isCandidate ? blend : 0);
      (solid.material as THREE.MeshStandardMaterial).opacity = 0.05 + 0.13 * weight;
      (edges.material as THREE.LineBasicMaterial).opacity = 0.22 + 0.63 * weight;
    }
  }

  setT(t: number): void {
    this.playing = false;
    this.applyT(t);
    this.onTick?.(this.t, false);
  }

  getT(): number {
    return this.t;
  }

  playTo_(target: number): void {
    if (this.reducedMotion) {
      this.setT(target);
      return;
    }
    this.playing = true;
    this.playStart = performance.now();
    this.playFrom = this.t;
    this.playTo = target;
  }

  togglePlay(): void {
    if (this.playing) {
      this.playing = false;
      this.onTick?.(this.t, false);
      return;
    }
    this.playTo_(this.t > 0.98 ? 0 : 1);
  }

  isPlaying(): boolean {
    return this.playing;
  }

  dispose(): void {
    this.disposed = true;
    window.cancelAnimationFrame(this.frame);
    this.disposeResize();
    this.controls.dispose();
    this.scene.traverse((object) => {
      if (object instanceof THREE.Mesh || object instanceof THREE.LineSegments) {
        object.geometry.dispose();
        const materials = Array.isArray(object.material) ? object.material : [object.material];
        materials.forEach((m) => m.dispose());
      }
    });
    this.renderer.dispose();
  }
}
