/**
 * Stored-GLB federation viewer: the real BIM4LCA office model from the sealed
 * run, with exterior / x-ray / systems modes and an optional section cut.
 */

import { useEffect, useRef, useState } from "react";
import { viewer as viewerCopy } from "./copy";

export type FederationMode = "exterior" | "xray" | "systems";

const SHELL_MATERIALS = new Set(["architecture", "structure", "site"]);

interface SceneHandles {
  setMode: (mode: FederationMode) => void;
  setSection: (enabled: boolean, position: number) => void;
  resetCamera: () => void;
  dispose: () => void;
}

export function FederationViewer({
  mode,
  onModeChange,
  glbSha,
}: {
  mode: FederationMode;
  onModeChange: (mode: FederationMode) => void;
  glbSha: string;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const handlesRef = useRef<SceneHandles>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [detail, setDetail] = useState("Loading the stored federation model…");
  const [section, setSection] = useState(false);
  const [sectionPos, setSectionPos] = useState(50);

  useEffect(() => {
    const canvas = canvasRef.current;
    const host = hostRef.current;
    if (!canvas || !host) return;
    let cancelled = false;
    let frame = 0;

    void Promise.all([
      import("three"),
      import("three/addons/loaders/GLTFLoader.js"),
      import("three/addons/controls/OrbitControls.js"),
    ]).then(([THREE, { GLTFLoader }, { OrbitControls }]) => {
      if (cancelled) return;
      const scene = new THREE.Scene();
      scene.background = new THREE.Color(0x0b0e10);
      const camera = new THREE.PerspectiveCamera(35, 1, 0.05, 8000);
      const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.localClippingEnabled = true;
      const controls = new OrbitControls(camera, canvas);
      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      scene.add(new THREE.HemisphereLight(0xe6eef2, 0x232b30, 2.1));
      const key = new THREE.DirectionalLight(0xffffff, 2.4);
      key.position.set(6, 9, 7);
      scene.add(key);

      const clipPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
      let modelExtent = 10;
      let currentMode: FederationMode = "exterior";
      let sectionOn = false;

      const applyMode = (model: import("three").Object3D) => {
        model.traverse((object) => {
          if (!(object as import("three").Mesh).isMesh) return;
          const mesh = object as import("three").Mesh;
          const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
          for (const material of materials) {
            const name = material.name;
            const isShell = SHELL_MATERIALS.has(name);
            material.clippingPlanes = sectionOn ? [clipPlane] : null;
            if (currentMode === "exterior") {
              mesh.visible = true;
              material.transparent = false;
              material.opacity = 1;
              material.depthWrite = true;
            } else if (currentMode === "xray") {
              mesh.visible = true;
              material.transparent = isShell;
              material.opacity = isShell ? 0.09 : 1;
              material.depthWrite = !isShell;
            } else {
              mesh.visible = !isShell || name === "structure";
              material.transparent = name === "structure";
              material.opacity = name === "structure" ? 0.05 : 1;
              material.depthWrite = name !== "structure";
            }
            material.needsUpdate = true;
          }
        });
      };

      const sizeRenderer = () => {
        const w = Math.max(1, host.clientWidth);
        const h = Math.max(1, host.clientHeight);
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
      };
      sizeRenderer();
      const observer = new ResizeObserver(sizeRenderer);
      observer.observe(host);

      const animate = () => {
        if (cancelled) return;
        controls.update();
        renderer.render(scene, camera);
        frame = window.requestAnimationFrame(animate);
      };
      animate();

      const loader = new GLTFLoader();
      loader.load(
        "/oma/baseline-federation.glb",
        (gltf) => {
          if (cancelled) return;
          const model = gltf.scene;
          scene.add(model);
          const bounds = new THREE.Box3().setFromObject(model);
          const center = bounds.getCenter(new THREE.Vector3());
          const size = bounds.getSize(new THREE.Vector3());
          model.position.sub(center);
          modelExtent = Math.max(size.x, size.y, size.z, 0.01);
          camera.near = modelExtent / 5000;
          camera.far = modelExtent * 40;
          camera.position.set(modelExtent * 0.95, modelExtent * 0.6, modelExtent * 1.05);
          camera.updateProjectionMatrix();
          controls.target.set(0, 0, 0);
          controls.minDistance = modelExtent * 0.05;
          controls.maxDistance = modelExtent * 8;
          applyMode(model);
          setStatus("ready");
          setDetail("Stored federation GLB rendered.");
          handlesRef.current = {
            setMode: (next) => {
              currentMode = next;
              applyMode(model);
            },
            setSection: (enabled, position) => {
              sectionOn = enabled;
              clipPlane.constant = (position / 100 - 0.5) * size.x;
              applyMode(model);
            },
            resetCamera: () => {
              camera.position.set(modelExtent * 0.95, modelExtent * 0.6, modelExtent * 1.05);
              controls.target.set(0, 0, 0);
              controls.update();
            },
            dispose: () => undefined,
          };
        },
        (event) => {
          if (!cancelled && event.total) {
            setDetail(`Loading stored federation model… ${Math.round((event.loaded / event.total) * 100)}%`);
          }
        },
        () => {
          if (cancelled) return;
          setStatus("error");
          setDetail("The stored GLB could not be loaded. Run scripts/export_oma_demo_data.py to stage it.");
        },
      );

      handlesRef.current = {
        setMode: () => undefined,
        setSection: () => undefined,
        resetCamera: () => undefined,
        dispose: () => {
          observer.disconnect();
          controls.dispose();
          renderer.dispose();
        },
      };
    });

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(frame);
      handlesRef.current?.dispose();
    };
  }, []);

  useEffect(() => {
    handlesRef.current?.setMode(mode);
  }, [mode, status]);

  useEffect(() => {
    handlesRef.current?.setSection(section, sectionPos);
  }, [section, sectionPos, status]);

  return (
    <div className="oma-stage">
      <div className="oma-stage__bar">
        <div className="oma-stage__modes" role="tablist" aria-label="Federation view mode">
          {(["exterior", "xray", "systems"] as FederationMode[]).map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={mode === item}
              className={mode === item ? "is-active" : ""}
              onClick={() => onModeChange(item)}
            >
              {item === "xray" ? "X-Ray" : item[0].toUpperCase() + item.slice(1)}
            </button>
          ))}
          <button type="button" className={section ? "is-active" : ""} onClick={() => setSection((v) => !v)} aria-pressed={section}>
            Section
          </button>
          <button type="button" onClick={() => handlesRef.current?.resetCamera()}>Reset view</button>
        </div>
        {section && (
          <input
            type="range"
            min={2}
            max={98}
            value={sectionPos}
            onChange={(event) => setSectionPos(Number(event.target.value))}
            aria-label="Section cut position"
          />
        )}
      </div>
      <div className="oma-stage__canvas" ref={hostRef}>
        <canvas ref={canvasRef} aria-label="Stored BIM4LCA federation model" data-oma-federation="true" data-render-state={status} />
        {status !== "ready" && (
          <div className={`oma-stage__status oma-stage__status--${status}`} role="status">{detail}</div>
        )}
      </div>
      <p className="oma-stage__provenance">
        {viewerCopy.federationNote} <code>sha256 {glbSha.slice(0, 14)}…</code>
      </p>
    </div>
  );
}
