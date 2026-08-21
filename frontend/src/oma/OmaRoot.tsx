/** Loads the static sealed data pack and mounts the investor experience. */

import { useEffect, useState } from "react";
import type { OmaDemoData } from "./types";
import { OmaPage } from "./OmaPage";
import "./oma.css";

type LoadState =
  | { state: "loading" }
  | { state: "ready"; data: OmaDemoData }
  | { state: "error"; message: string };

export function OmaRoot() {
  const [load, setLoad] = useState<LoadState>({ state: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetch("/oma/oma-demo-data.json", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = (await response.json()) as OmaDemoData;
        if (data.schema !== "oma-demo-data.v1" && data.schema !== "oma-demo-data.v2") {
          throw new Error(`unexpected schema: ${String(data.schema)}`);
        }
        setLoad({ state: "ready", data });
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setLoad({
          state: "error",
          message: error instanceof Error ? error.message : "unknown error",
        });
      });
    return () => controller.abort();
  }, []);

  if (load.state === "loading") {
    return <div className="oma oma-boot" role="status">Loading sealed prototype evidence…</div>;
  }
  if (load.state === "error") {
    return (
      <div className="oma oma-boot" role="alert">
        <strong>Investor data pack unavailable ({load.message}).</strong>
        <p>
          Stage it with <code>uv run python scripts/export_oma_demo_data.py</code>, then reload. The page renders only
          repository evidence and will not substitute invented engineering values.
        </p>
      </div>
    );
  }
  return <OmaPage data={load.data} />;
}
