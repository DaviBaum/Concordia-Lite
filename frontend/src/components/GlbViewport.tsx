import { useEffect, useRef, useState } from "react";
import type { Material } from "three";
import type { BrowserGeometryAsset } from "../types";
import { CapabilityBadge } from "./StatusPill";

type ViewportState = "loading" | "rendered" | "unsupported" | "error";

interface RenderStats {
  meshes: number;
  triangles: number;
}

const formatBytes = (value?: number): string => {
  if (value === undefined) return "size not recorded";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KiB`;
  return `${(value / (1024 * 1024)).toFixed(2)} MiB`;
};

const disposeMaterial = (material: Material): void => {
  for (const value of Object.values(material)) {
    if (value && typeof value === "object" && "isTexture" in value && "dispose" in value) {
      (value as { dispose: () => void }).dispose();
    }
  }
  material.dispose();
};

export function GlbViewport({ asset, identity }: { asset: BrowserGeometryAsset; identity: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [state, setState] = useState<ViewportState>("loading");
  const [detail, setDetail] = useState("Requesting the stored GLB artifact...");
  const [stats, setStats] = useState<RenderStats>();

  useEffect(() => {
    const canvas = canvasRef.current;
    const host = hostRef.current;
    if (!canvas || !host) return;
    setState("loading");
    setStats(undefined);
    setDetail("Requesting the stored GLB artifact...");
    canvas.dataset.renderState = "loading";
    canvas.dataset.glbUrl = asset.artifact_url;

    const probeCanvas = document.createElement("canvas");
    const webgl2 = probeCanvas.getContext("webgl2");
    const webgl1 = webgl2 ? null : probeCanvas.getContext("webgl");
    if (!webgl2) {
      setState("unsupported");
      const message = webgl1
        ? "This browser exposes WebGL 1, but the deterministic GLB viewport requires WebGL 2."
        : "This browser does not expose a WebGL rendering context.";
      setDetail(message);
      canvas.dataset.renderState = "unsupported";
      canvas.dataset.webglCapability = webgl1 ? "webgl1_only" : "none";
      return;
    }
    canvas.dataset.webglCapability = "webgl2";

    let cancelled = false;
    let frame = 0;
    let resizeObserver: ResizeObserver | undefined;
    let cleanupScene: (() => void) | undefined;

    void Promise.all([
      import("three"),
      import("three/addons/loaders/GLTFLoader.js"),
      import("three/addons/controls/OrbitControls.js"),
    ]).then(([THREE, { GLTFLoader }, { OrbitControls }]) => {
      if (cancelled) return;
      const scene = new THREE.Scene();
      scene.background = new THREE.Color(0x0b1013);
      const camera = new THREE.PerspectiveCamera(36, 1, 0.01, 10_000);
      const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "high-performance" });
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      const controls = new OrbitControls(camera, canvas);
      controls.enableDamping = true;
      controls.dampingFactor = 0.075;
      controls.screenSpacePanning = true;

      scene.add(new THREE.HemisphereLight(0xe8f2f1, 0x263139, 2.3));
      const keyLight = new THREE.DirectionalLight(0xffffff, 2.8);
      keyLight.position.set(5, 8, 7);
      scene.add(keyLight);
      const fillLight = new THREE.DirectionalLight(0x7fc3c1, 1.2);
      fillLight.position.set(-6, 2, -4);
      scene.add(fillLight);

      const sizeRenderer = () => {
        const width = Math.max(1, host.clientWidth);
        const height = Math.max(1, host.clientHeight);
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
      };
      sizeRenderer();
      resizeObserver = new ResizeObserver(sizeRenderer);
      resizeObserver.observe(host);

      const animate = () => {
        if (cancelled) return;
        controls.update();
        renderer.render(scene, camera);
        frame = window.requestAnimationFrame(animate);
      };
      animate();

      let disposeModel = () => undefined;
      cleanupScene = () => {
        disposeModel();
        controls.dispose();
        renderer.dispose();
      };
      const loader = new GLTFLoader();
      loader.load(
        asset.artifact_url,
        (gltf) => {
          if (cancelled) return;
          const model = gltf.scene;
          scene.add(model);
          const bounds = new THREE.Box3().setFromObject(model);
          if (bounds.isEmpty()) {
            scene.remove(model);
            setState("error");
            setDetail("The GLB loaded, but it contains no renderable model bounds.");
            canvas.dataset.renderState = "error";
            return;
          }
          const center = bounds.getCenter(new THREE.Vector3());
          const size = bounds.getSize(new THREE.Vector3());
          model.position.sub(center);
          const extent = Math.max(size.x, size.y, size.z, 0.01);
          camera.near = Math.max(extent / 10_000, 0.001);
          camera.far = Math.max(extent * 40, 100);
          camera.position.set(extent * 1.12, extent * 0.78, extent * 1.26);
          camera.updateProjectionMatrix();
          controls.target.set(0, 0, 0);
          controls.minDistance = extent * 0.04;
          controls.maxDistance = extent * 12;
          controls.update();

          let meshes = 0;
          let triangles = 0;
          model.traverse((object) => {
            if (!(object instanceof THREE.Mesh)) return;
            meshes += 1;
            const geometry = object.geometry;
            triangles += geometry.index
              ? Math.floor(geometry.index.count / 3)
              : Math.floor((geometry.getAttribute("position")?.count ?? 0) / 3);
          });
          renderer.render(scene, camera);
          setStats({ meshes, triangles });
          setState("rendered");
          setDetail("Stored GLB loaded and rendered in this browser.");
          canvas.dataset.renderState = "rendered";
          canvas.dataset.meshCount = String(meshes);
          canvas.dataset.triangleCount = String(triangles);

          disposeModel = () => {
            model.traverse((object) => {
              if (!(object instanceof THREE.Mesh)) return;
              object.geometry.dispose();
              if (Array.isArray(object.material)) object.material.forEach(disposeMaterial);
              else disposeMaterial(object.material);
            });
          };
        },
        (event) => {
          if (cancelled || !event.total) return;
          const progress = Math.min(100, Math.round((event.loaded / event.total) * 100));
          setDetail(`Loading stored GLB... ${progress}%`);
        },
        (error) => {
          if (cancelled) return;
          setState("error");
          setDetail(error instanceof Error ? `GLB load failed: ${error.message}` : "GLB load failed. The artifact could not be decoded.");
          canvas.dataset.renderState = "error";
        },
      );
    }).catch((error: unknown) => {
      if (cancelled) return;
      setState("error");
      setDetail(error instanceof Error ? `Viewport initialization failed: ${error.message}` : "Viewport initialization failed.");
      canvas.dataset.renderState = "error";
    });

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(frame);
      resizeObserver?.disconnect();
      cleanupScene?.();
    };
  }, [asset.artifact_url]);

  return (
    <section className="glb-viewport" aria-label="Stored federation GLB viewport">
      <div className="glb-viewport__truth">
        <div>
          <span className="eyebrow">Source federation geometry</span>
          <strong>{identity}</strong>
        </div>
        <div className="glb-viewport__labels">
          <CapabilityBadge capability={asset.capability} />
          <span className="geometry-scope">Baseline only - not candidate geometry</span>
        </div>
      </div>
      <div className="glb-viewport__canvas" ref={hostRef}>
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={`Interactive stored GLB for ${identity}`}
          data-glb-viewport="true"
        />
        <div className={`glb-viewport__state glb-viewport__state--${state}`} role="status" aria-live="polite">
          <i aria-hidden="true" />
          <span>{detail}</span>
        </div>
        {state === "rendered" && <div className="glb-viewport__hint">Drag to orbit - scroll to zoom - right-drag to pan</div>}
      </div>
      <dl className="glb-viewport__provenance">
        <div><dt>Coverage</dt><dd>{asset.coverage ?? "Coverage label not stored"}</dd></div>
        <div><dt>Artifact</dt><dd>{formatBytes(asset.byte_size)}{asset.sha256 ? ` - SHA-256 ${asset.sha256.slice(0, 14)}...` : " - hash not stored"}</dd></div>
        <div><dt>Render</dt><dd>{stats ? `${stats.meshes.toLocaleString()} meshes - ${stats.triangles.toLocaleString()} triangles` : state}</dd></div>
        <div><dt>Semantics</dt><dd>{asset.semantic_sidecar_url ? <><a href={asset.semantic_sidecar_url} target="_blank" rel="noreferrer">Open stored sidecar</a>{asset.semantic_sidecar_sha256 ? ` - SHA-256 ${asset.semantic_sidecar_sha256.slice(0, 14)}...` : " - hash not stored"}</> : "No semantic sidecar URL stored"}</dd></div>
      </dl>
      <p className="glb-viewport__disclosure">This viewport displays the packaged source-federation GLB. It does not imply that the selected optimization candidate has compiled 3D geometry.</p>
    </section>
  );
}
