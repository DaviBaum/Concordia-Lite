import { canonicalEventId } from "./eventIdentity";

describe("canonicalEventId", () => {
  it("matches backend EventRecord identities for integer and float payloads", () => {
    expect(canonicalEventId({
      sequence: 0,
      type: "run_initialized",
      timestamp: "2026-08-16T23:41:06.730718Z",
      payload: {
        cache_use: "none",
        configuration_hash: "configuration:c7c9a912268088e66bfe235041b4923acdd5e096b37b2da66d09aebff6f8e4f8",
        mechanism: "coupled",
        profile: "ci",
        run_id: "run_43490dd106072748",
        seed: 20260814,
      },
    })).toBe("event:53f1109abd04757fdc05d08c7920d72c5a06fb533747fd9fe463be4bc15e7b84");

    expect(canonicalEventId({
      sequence: 233,
      type: "run_completed",
      timestamp: "2026-08-16T23:41:06.730951Z",
      payload: {
        actual_counts: {
          engineering_feasible_candidates: 49,
          engineering_infeasible_candidates: 6,
          explicit_proposals: 48,
          feasible_candidates: 49,
          fidelity_1_evaluations: 55,
          fidelity_2_calls: 0,
          fidelity_3_calls: 3,
          implicit_pruning: 320,
          infeasible_candidates: 6,
          pareto_candidates: 3,
          release_fail_candidates: 0,
          release_not_evaluated_candidates: 52,
          release_not_modeled_candidates: 0,
          release_pass_candidates: 3,
          release_unknown_candidates: 0,
          verification_attempts: 3,
          verified_finalists: 2,
        },
        recorded_wall_time_s: 8.966116399999919,
      },
    })).toBe("event:9fe9885b7466341e6c1b253e04197f752ac2597bd15421f63c5950c8d8a402c8");

    expect(canonicalEventId({
      sequence: 17,
      type: "candidate_promoted",
      timestamp: "2026-08-16T12:34:56.123456Z",
      candidate_id: "candidate:test",
      payload: {
        promotion_rank: 1,
        reason: "preregistered_pbi_reference_direction",
        selection_rule: {
          method: "pbi_reference_direction_v1",
          preference_factors: [1, 1, 1, 1, 1],
          perpendicular_penalty: 5,
        },
      },
    })).toBe("event:7facea8b0e07cd1a3f2a323a2c015076b3b8ba3d18e81bb6aff01868468cba2d");
  });
});
