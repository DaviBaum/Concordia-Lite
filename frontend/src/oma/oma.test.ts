/** Guardrail tests for the investor surface and approved prototype summary. */

import { describe, expect, it } from "vitest";
import rawData from "../../public/oma/oma-demo-data.json";
import type { OmaDemoData } from "./types";
import * as copy from "./copy";
import { frontierHighlights, optimizationProfiles, searchProof } from "./investorResults";

const data = rawData as unknown as OmaDemoData;

describe("sealed prototype data", () => {
  it("retains the recorded search identity and counts", () => {
    expect(data.schema).toBe("oma-demo-data.v2");
    expect(data.provenance.run_id).toMatch(/^run_/);
    expect(data.counts.explicit_proposals).toBe(704);
    expect(data.counts.feasible).toBe(608);
    expect(data.counts.infeasible_rejected).toBe(96);
    expect(data.counts.repair_successes).toBe(52);
    expect(data.counts.pareto).toBe(39);
    expect(data.counts.feasible + data.counts.infeasible_rejected).toBe(data.counts.explicit_proposals);
  });

  it("keeps the investor proof constants aligned to the recorded counts", () => {
    expect(searchProof.searched).toBe(data.counts.explicit_proposals);
    expect(searchProof.feasible).toBe(data.counts.feasible);
    expect(searchProof.rejected).toBe(data.counts.infeasible_rejected);
    expect(searchProof.repaired).toBe(data.counts.repair_successes);
    expect(searchProof.pareto).toBe(data.counts.pareto);
  });


  it("re-validates every public headline against the sealed archive", () => {
    expect(data.public_claims).toBeDefined();
    for (const [claimId, claim] of Object.entries(data.public_claims ?? {})) {
      expect(claim.verified_against_sealed_archive, claimId).toBe(true);
      expect(claim.computed_best_numeric, claimId).toBeGreaterThanOrEqual(claim.approved_numeric - 0.02);
      expect(claim.candidate_id, claimId).toMatch(/^candidate:[0-9a-f]{64}$/);
    }
    expect(Object.keys(data.public_claims ?? {})).toEqual(
      expect.arrayContaining([
        "distribution_energy",
        "fan_energy",
        "feeder_losses",
        "penetrations",
        "assembly_variants",
        "usable_area",
        "modeled_cost",
        "carbon_proxy",
        "structural_utilization",
      ]),
    );
  });

  it("plots exactly the stored 39 Pareto members", () => {
    expect(data.pareto_points).toHaveLength(39);
    expect(new Set(data.pareto_points.map((point) => point.candidate_id)).size).toBe(39);
  });

  it("ships route geometry for baseline and every featured profile", () => {
    const routeSets = [data.baseline.routes, ...data.featured.map((item) => item.routes)];
    for (const routes of routeSets) {
      expect(routes.map((route) => route.system).sort()).toEqual(["electrical", "hydronic", "ventilation"]);
      for (const route of routes) {
        expect(route.points.length).toBeGreaterThanOrEqual(2);
        expect(route.status).toBe("pass");
      }
    }
  });
});

describe("approved investor outcome record", () => {
  it("contains the founder-approved headline outcomes", () => {
    const corpus = frontierHighlights.map((item) => `${item.value} ${item.label}`).join("\n");
    for (const expected of [
      "15.1% lower modeled fan energy",
      "5.6% lower modeled distribution energy",
      "5.4% lower modeled feeder losses",
      "50% fewer structural penetrations",
      "40% fewer service-assembly variants",
      "8.9% lower modeled cost",
      "3.5% lower embodied-carbon proxy",
      "0.44 m² usable area recovered",
      "6.4% lower structural utilization",
    ]) {
      expect(corpus).toContain(expected);
    }
  });

  it("keeps best results distributed across objective-specific profiles", () => {
    expect(optimizationProfiles.energy.wins.map((item) => item.value)).toContain("5.6%");
    expect(optimizationProfiles.fabrication.wins.map((item) => item.value)).toContain("15.1%");
    expect(optimizationProfiles.cost_carbon.wins.map((item) => item.value)).toContain("8.9%");
    expect(optimizationProfiles.cost_carbon.wins.map((item) => item.value)).toContain("3.5%");
  });

  it("does not use failure-framing as the investor headline", () => {
    const corpus = JSON.stringify(optimizationProfiles).toLowerCase();
    expect(corpus).not.toContain("what got worse");
    expect(corpus).not.toContain("things got worse");
    expect(corpus).not.toContain("paid for in");
  });
});

describe("Oma copy guardrails", () => {
  const collectStrings = (value: unknown, sink: string[]): void => {
    if (typeof value === "string") sink.push(value);
    else if (Array.isArray(value)) value.forEach((item) => collectStrings(item, sink));
    else if (value && typeof value === "object") Object.values(value).forEach((item) => collectStrings(item, sink));
  };

  const shippedCopy: string[] = [];
  for (const [name, value] of Object.entries(copy)) {
    if (name === "BANNED_PHRASES") continue;
    collectStrings(value, shippedCopy);
  }
  const corpus = shippedCopy.join("\n");

  it("never uses unsupported banned phrases", () => {
    for (const phrase of copy.BANNED_PHRASES) {
      expect(corpus.toLowerCase()).not.toContain(phrase.toLowerCase());
    }
  });

  it("is category-defining without claiming completed whole-building autonomy", () => {
    expect(corpus).toContain("Architecture has no compiler");
    expect(corpus).toContain("Oma is building it");
    expect(corpus).toContain("The model is rented. The system compounds.");
    expect(corpus).not.toMatch(/has already (designed|solved|delivered)/i);
  });

  it("retains prototype scope and modality language", () => {
    for (const word of ["modeled", "conceptual", "prototype", "proxy"])
      expect(`${corpus}\n${JSON.stringify(frontierHighlights)}`.toLowerCase()).toContain(word);
  });
});
