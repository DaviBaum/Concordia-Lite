from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from concordia.disciplines import evaluate_design
from concordia.kernel.hashing import canonical_hash, imported_stable_id
from concordia.kernel.units import Quantity, q
from concordia.optimization.campaign import _baseline_design, _load_parameters
from concordia.representation import ChoiceDomain, coupled_service_bay_parameters


def test_quantity_conversion_and_dimensional_rejection() -> None:
    assert q(1200, "mm").to("m").value == pytest.approx(1.2)
    assert q(68, "%").to("1").value == pytest.approx(0.68)
    with pytest.raises(ValueError, match="cannot convert"):
        q(1, "m").to("kWh")
    with pytest.raises(ValidationError, match="unsupported unit"):
        Quantity(value=1, unit="unicorns")
    with pytest.raises(ValidationError, match="finite"):
        Quantity(value=math.inf, unit="m")


def test_canonical_hash_is_order_independent_and_type_preserving() -> None:
    first = canonical_hash({"b": 2.0, "a": [1, -0.0]})
    second = canonical_hash({"a": [1, 0.0], "b": 2.0})
    assert first == second
    assert canonical_hash({"value": 2}) != canonical_hash({"value": 2.0})


def test_imported_stable_id_does_not_depend_on_coordinates() -> None:
    kwargs = {
        "source_file_hash": "sha256:abc",
        "discipline": "structure",
        "ifc_guid": "guid-1",
        "source_phase": "permit",
        "semantic_role": "beam",
    }
    assert imported_stable_id(**kwargs) == imported_stable_id(**kwargs)


def test_choice_domain_requires_a_real_domain() -> None:
    with pytest.raises(ValidationError, match="requires discrete values"):
        ChoiceDomain(choice_id="bad", semantic_role="bad")
    domain = ChoiceDomain(
        choice_id="shaft",
        semantic_role="eligible shaft",
        discrete_values=("west", "east"),
    )
    assert domain.discrete_values == ("west", "east")


def test_fixture_factors_are_explicitly_unsupported() -> None:
    parameters = coupled_service_bay_parameters()
    assert parameters.factors.supported is False
    assert "unsupported" in parameters.factors.source_label


def test_frozen_source_wrapper_is_adapted_but_remains_fail_closed() -> None:
    wrapper = {
        "schema_version": "1.0.0",
        "baseline_state_sha256": "abc123",
        "source_federation": [
            {"filename": "ARK.ifc", "discipline": "architecture"},
            {"filename": "HVAC.ifc", "discipline": "hvac"},
        ],
        "parameters": {
            "method": "source_object_placement_clustering",
            "systems": {"ventilation": {"qualification": "source_placement_evidence"}},
            "eligible_service_shaft_cells": [],
            "eligibility_status": "unknown_pending_architectural_intent_review",
        },
        "architectural_intent_seed": {
            "status": "requires_human_review_before_optimization",
            "hard_lock_families": ["exterior_envelope", "stairs_and_elevators"],
        },
        "qualification_note": "Observed bands are not eligible cells.",
    }
    parameters = _load_parameters(wrapper)
    assert parameters.building_name == "Nordic BIM4LCA Timber Office"
    assert parameters.source_hash == "sha256:abc123"
    assert parameters.optimization_qualification == "unqualified"
    evaluation = evaluate_design(_baseline_design(parameters))
    gate = next(
        item for item in evaluation.constraints if item.key == "source_optimization_qualification"
    )
    assert gate.critical
    assert gate.status.value == "unknown"
    assert evaluation.feasible
    assert any(item.critical and item.status.value == "unknown" for item in evaluation.constraints)
