import type { RunManifest } from "../types";
import { eventCounts, timelineModeLabel } from "./SearchTimeline";

const baseManifest: RunManifest = {
  run_id: "run-1",
  state: "completed",
  presentation_mode: "recorded",
  recorded_wall_time_s: 120,
  replay_speed: 4,
  hero_selection_rule: {},
  summary: {},
};

describe("timeline provenance", () => {
  it("labels recorded replay with stored wall time and replay speed", () => {
    expect(timelineModeLabel(baseManifest, [])).toContain("original wall time 2m 0s");
    expect(timelineModeLabel(baseManifest, [])).toContain("4×");
  });

  it("refuses to label an eventless execution live", () => {
    expect(timelineModeLabel({ ...baseManifest, presentation_mode: "live" }, [])).toBe(
      "Background recomputation mode recorded in recorded event projection (integrity unverified) — no evaluation events stored; not presented as live progress",
    );
  });

  it("reserves sealed-ledger language for an integrity-validated API run", () => {
    expect(timelineModeLabel(baseManifest, [], true)).toContain("Sealed recorded ledger");
    expect(timelineModeLabel(baseManifest, [])).toContain("integrity unverified");
  });

  it("counts only recorded event rows", () => {
    expect(eventCounts([
      { event_id: "1", sequence: 0, type: "candidate_proposed", timestamp: "", payload: {} },
      { event_id: "2", sequence: 1, type: "candidate_proposed", timestamp: "", payload: {} },
      { event_id: "3", sequence: 2, type: "cache_hit", timestamp: "", payload: {} },
    ])).toEqual({ candidate_proposed: 2, cache_hit: 1 });
  });
});
