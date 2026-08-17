from __future__ import annotations

from pathlib import Path

import yaml

from concordia.optimization.pareto import PRIMARY_OBJECTIVES, BalancedSelectionRule
from concordia.optimization.profiles import PROFILES
from concordia.verification.independent import VerificationTolerance

ROOT = Path(__file__).resolve().parents[2]


def _yaml(name: str) -> dict[str, object]:
    loaded = yaml.safe_load((ROOT / "configs" / name).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_compute_profile_reference_cannot_drift_from_runtime_contract() -> None:
    reference = _yaml("compute_profiles.yaml")["profiles"]
    assert isinstance(reference, dict)
    assert set(reference) == set(PROFILES)
    for name, runtime in PROFILES.items():
        row = reference[name]
        assert isinstance(row, dict)
        assert row["max_explicit_proposals"] == runtime.max_explicit_proposals
        assert row["max_fidelity_1"] == runtime.max_fidelity_1
        assert row["max_fidelity_2"] == 0
        assert row["max_verification_candidates"] == runtime.max_verification_candidates
        assert row["checkpoint_interval"] == runtime.checkpoint_interval
        assert row["target_wall_time_s"] == runtime.target_wall_time_s
        assert row["workers"] == 1


def test_objective_selection_reference_cannot_drift_from_runtime_rule() -> None:
    reference = _yaml("objectives.yaml")
    factors = reference["preference_factors"]
    selection = reference["selection"]
    assert isinstance(factors, dict)
    assert isinstance(selection, dict)
    runtime = BalancedSelectionRule()
    assert tuple(factors[key] for key in PRIMARY_OBJECTIVES) == runtime.preference_factors
    assert selection["method"] == runtime.method
    assert selection["perpendicular_penalty"] == runtime.perpendicular_penalty


def test_verification_reference_cannot_drift_from_runtime_tolerances() -> None:
    reference = _yaml("verification.yaml")
    tolerances = reference["tolerances"]
    assert isinstance(tolerances, dict)
    runtime = VerificationTolerance()
    assert tolerances["relative_metric"] == runtime.relative_metric
    assert tolerances["absolute_metric"] == runtime.absolute_metric
    assert tolerances["conservation"] == runtime.conservation
    assert tolerances["geometry"] == runtime.geometry
    assert reference["verification_class"] == "isolated_duplicate_recomputation"
    assert reference["fidelity3_supported"] is False
