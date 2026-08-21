"""Deterministic offline checks for the site-to-massing prototype."""

from __future__ import annotations

import math

import pytest

from concordia.site.massing import generate_massings
from concordia.site.parcel import ParcelModel
from concordia.site.services import evaluate_building, pareto_front, select_hero
from concordia.site.zoning import ZoningRules, buildable_envelope


@pytest.fixture()
def parcel() -> ParcelModel:
    return ParcelModel(
        provenance="assumed_rectangle",
        exterior=((-20.0, 0.0), (20.0, 0.0), (20.0, 32.0), (-20.0, 32.0)),
        frontage_bearing_deg=0.0,
        front_road_name="Test Street",
    )


@pytest.fixture()
def rules() -> ZoningRules:
    return ZoningRules(
        front_setback_m=5.0,
        side_setback_m=3.0,
        rear_setback_m=5.0,
        max_height_m=24.0,
        max_far=3.0,
        max_coverage=0.6,
    )


def test_envelope_respects_setbacks(parcel: ParcelModel, rules: ZoningRules) -> None:
    envelope = buildable_envelope(parcel, rules)
    assert envelope.parcel_area_m2 == pytest.approx(40.0 * 32.0)
    polygon = envelope.polygon()
    min_x, min_y, max_x, max_y = polygon.bounds
    assert min_x >= -20.0 + rules.side_setback_m - 1e-6
    assert max_x <= 20.0 - rules.side_setback_m + 1e-6
    assert min_y >= rules.front_setback_m - 1e-6
    assert max_y <= 32.0 - rules.rear_setback_m + 1e-6


def test_massings_respect_declared_limits(parcel: ParcelModel, rules: ZoningRules) -> None:
    envelope = buildable_envelope(parcel, rules)
    massings = generate_massings(parcel, envelope, rules)
    assert massings, "the reference lot must admit at least one massing"
    envelope_polygon = envelope.polygon().buffer(0.1)
    for massing in massings:
        assert massing.height_m <= rules.max_height_m + 1e-6
        assert massing.footprint_area_m2 <= envelope.max_footprint_m2 + 1e-6
        assert massing.gfa_m2 <= envelope.max_gfa_m2 + 1e-6
        assert envelope_polygon.contains(massing.footprint_polygon())


def test_generation_is_deterministic(parcel: ParcelModel, rules: ZoningRules) -> None:
    envelope = buildable_envelope(parcel, rules)
    first = generate_massings(parcel, envelope, rules)
    second = generate_massings(parcel, envelope, rules)
    assert [m.model_dump(mode="json") for m in first] == [m.model_dump(mode="json") for m in second]


@pytest.mark.slow
def test_evaluation_and_selection(parcel: ParcelModel, rules: ZoningRules) -> None:
    envelope = buildable_envelope(parcel, rules)
    massings = generate_massings(parcel, envelope, rules)[:2]
    buildings = tuple(
        evaluate_building(massing, parcel, rules, seed=20260816, topology_budget=8)
        for massing in massings
    )
    assert any(item.feasible for item in buildings)
    front = pareto_front(buildings)
    assert front
    hero = select_hero(buildings, front)
    assert hero is not None
    assert hero.candidate_id in front
    for item in buildings:
        if item.feasible:
            assert math.isclose(
                item.totals.annual_distribution_energy_kwh,
                item.per_bay_energy_kwh * item.totals.scale_factor,
                rel_tol=1e-3,
            )
            assert len(item.headline_evidence_ids) == 4
