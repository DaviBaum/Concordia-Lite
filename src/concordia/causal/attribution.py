"""Recomputed legal counterfactual attribution and preregistered hero selection."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import Field, model_validator

from concordia.disciplines import IntegratedEvaluation, evaluate_design
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import CandidateRecord, FrozenModel, VerificationStatus
from concordia.kernel.units import Quantity, q
from concordia.optimization.pareto import MINIMIZE, PRIMARY_OBJECTIVES
from concordia.representation.service_bay import ServiceSpineDesign, TopologyChoice

_CHOICE_DOMAIN = {
    "shaft_id": "spatial",
    "ventilation_lane_id": "ventilation",
    "hydronic_lane_id": "hydronic",
    "electrical_lane_id": "electrical",
    "structural_catalog_id": "structure",
    "equipment_option_id": "equipment",
    "shared_rack": "construction",
}


class CounterfactualEffect(FrozenModel):
    effect_id: str
    transformation_group: str
    compared_candidate_id: str
    counterfactual_design_hash: str
    counterfactual_evaluation_hash: str
    counterfactual_feasible: bool
    reproducible: bool
    affected_domains: tuple[str, ...]
    metric_deltas: dict[str, Quantity]
    benefit_values: dict[str, float]
    benefit_value_semantics: Literal["dimensionless_relative_endpoint_change"] = (
        "dimensionless_relative_endpoint_change"
    )
    tradeoffs: tuple[str, ...]
    evidence_hash: str


class HeroSelectionRule(FrozenModel):
    version: str = "1.1.0"
    formula: str = (
        "max(0,(impact_weight*normalized_impact + "
        "breadth_weight*cross_domain_breadth + "
        "interaction_weight*interaction_strength + evidence_weight*evidence_grade + "
        "visual_weight*visual_comprehensibility - "
        "uncertainty_penalty*normalized_uncertainty)/positive_weight_sum)"
    )
    benefit_normalization: Literal["larger_absolute_endpoint"] = "larger_absolute_endpoint"
    interaction_method: Literal["not_modeled"] = "not_modeled"
    minimum_domains: int = Field(default=3, ge=3)
    impact_weight: float = 0.40
    breadth_weight: float = 0.25
    interaction_weight: float = 0.0
    evidence_weight: float = 0.20
    visual_weight: float = 0.15
    uncertainty_penalty: float = 0.20

    @model_validator(mode="after")
    def _nonnegative_weights(self) -> HeroSelectionRule:
        weights = (
            self.impact_weight,
            self.breadth_weight,
            self.interaction_weight,
            self.evidence_weight,
            self.visual_weight,
            self.uncertainty_penalty,
        )
        if any(not math.isfinite(weight) or weight < 0.0 for weight in weights):
            raise ValueError("hero selection weights must be finite and nonnegative")
        if sum(weights[:-1]) <= 0.0:
            raise ValueError("hero selection weights require a positive benefit weight")
        if self.interaction_method == "not_modeled" and self.interaction_weight != 0.0:
            raise ValueError("interaction weight must be zero when interaction is not modeled")
        return self


class CausalChain(FrozenModel):
    discovery_id: str
    candidate_id: str
    qualifies: bool
    score: float
    rule_hash: str
    rule_config: dict[str, Any]
    nodes: tuple[dict[str, Any], ...]
    edges: tuple[dict[str, Any], ...]
    counterfactual_effect_id: str | None
    message: str
    candidate_geometry_artifact_hash: str | None = None
    score_components: dict[str, float] = Field(default_factory=dict)


def _metric_map(
    candidate_or_evaluation: CandidateRecord | IntegratedEvaluation,
) -> dict[str, Quantity]:
    return {metric.key: metric.value for metric in candidate_or_evaluation.metrics}


def build_counterfactuals(
    baseline: ServiceSpineDesign,
    finalist: ServiceSpineDesign,
    finalist_candidate: CandidateRecord,
) -> tuple[CounterfactualEffect, ...]:
    base_choice = baseline.choice.model_dump(mode="python")
    final_choice = finalist.choice.model_dump(mode="python")
    finalist_metrics = _metric_map(finalist_candidate)
    effects: list[CounterfactualEffect] = []
    for field in sorted(final_choice):
        if final_choice[field] == base_choice[field]:
            continue
        reverted = {**final_choice, field: base_choice[field]}
        counterfactual = finalist.model_copy(
            update={"choice": TopologyChoice.model_validate(reverted)}
        )
        evaluation = evaluate_design(counterfactual)
        repeated_evaluation = evaluate_design(counterfactual)
        evaluation_hash = canonical_hash(evaluation, prefix="counterfactual-evaluation")
        reproducible = evaluation_hash == canonical_hash(
            repeated_evaluation, prefix="counterfactual-evaluation"
        )
        cf_metrics = _metric_map(evaluation)
        metric_deltas: dict[str, Quantity] = {}
        benefits: dict[str, float] = {}
        domains = {_CHOICE_DOMAIN[field]}
        tradeoffs = []
        for key, minimize in zip(PRIMARY_OBJECTIVES, MINIMIZE, strict=True):
            final_value = finalist_metrics[key]
            cf_value = cf_metrics[key].to(final_value.unit)
            delta = final_value.value - cf_value.value
            metric_deltas[key] = q(delta, final_value.unit)
            raw_benefit = -delta if minimize else delta
            scale = max(abs(final_value.value), abs(cf_value.value), 1e-12)
            benefit = raw_benefit / scale
            if key in {"modeled_cost", "modeled_carbon_a1_a3"} and not (
                finalist.parameters.factors.supported
            ):
                continue
            benefits[key] = benefit
            if abs(delta) > 1e-12:
                if key == "unique_assembly_families" or (
                    key in {"modeled_cost", "modeled_carbon_a1_a3"}
                    and finalist.parameters.factors.supported
                ):
                    domains.add("construction")
                elif key == "annual_distribution_energy":
                    domains.add("distribution_energy")
                elif key == "usable_area":
                    domains.add("spatial")
                if benefit < 0:
                    tradeoffs.append(key)
        # Physical secondary outputs add causal breadth when directly recomputed.
        for key, domain in (
            ("ventilation_route_length", "routing"),
            ("penetration_count", "structure"),
            ("fan_energy", "ventilation"),
            ("pump_energy", "hydronic"),
            ("feeder_loss_energy", "electrical"),
        ):
            if key in finalist_metrics and key in cf_metrics:
                final_value = finalist_metrics[key]
                cf_value = cf_metrics[key].to(final_value.unit)
                delta = final_value.value - cf_value.value
                metric_deltas[key] = q(delta, final_value.unit)
                if abs(delta) > 1e-12:
                    domains.add(domain)
                    if delta > 0.0:
                        tradeoffs.append(key)
        payload = {
            "field": field,
            "candidate": finalist_candidate.candidate_id,
            "counterfactual": counterfactual.design_hash,
            "counterfactual_evaluation": evaluation_hash,
            "reproducible": reproducible,
            "metrics": metric_deltas,
            "feasible": evaluation.feasible,
        }
        evidence_hash = canonical_hash(payload, prefix="counterfactual")
        effects.append(
            CounterfactualEffect(
                effect_id=evidence_hash,
                transformation_group=field,
                compared_candidate_id=finalist_candidate.candidate_id,
                counterfactual_design_hash=counterfactual.design_hash,
                counterfactual_evaluation_hash=evaluation_hash,
                counterfactual_feasible=evaluation.feasible,
                reproducible=reproducible,
                affected_domains=tuple(sorted(domains)),
                metric_deltas=metric_deltas,
                benefit_values=benefits,
                tradeoffs=tuple(sorted(tradeoffs)),
                evidence_hash=evidence_hash,
            )
        )
    return tuple(effects)


def select_hero_discovery(
    candidate: CandidateRecord,
    effects: tuple[CounterfactualEffect, ...],
    *,
    rule: HeroSelectionRule | None = None,
    candidate_geometry_artifact_hash: str | None = None,
) -> CausalChain:
    selected_rule = rule or HeroSelectionRule()
    rule_hash = canonical_hash(selected_rule, prefix="hero-rule")
    rule_config = selected_rule.model_dump(mode="json")
    if candidate.verification_status != VerificationStatus.PASS:
        return CausalChain(
            discovery_id=canonical_hash(
                {"candidate": candidate.candidate_id, "rule": rule_hash}, prefix="discovery"
            ),
            candidate_id=candidate.candidate_id,
            qualifies=False,
            score=0.0,
            rule_hash=rule_hash,
            rule_config=rule_config,
            nodes=(),
            edges=(),
            counterfactual_effect_id=None,
            message="No qualifying verified cross-domain discovery was found in this run.",
        )
    metric_records = {metric.key: metric for metric in candidate.metrics}
    scored: list[tuple[float, str, CounterfactualEffect, dict[str, float]]] = []
    for effect in effects:
        breadth = len(effect.affected_domains)
        positive = [max(0.0, value) for value in effect.benefit_values.values()]
        normalized_impact = sum(math.log1p(value) for value in positive) / max(1, len(positive))
        exceeds_uncertainty = False
        uncertainty_ratio = 0.0
        for key, benefit in effect.benefit_values.items():
            interval = metric_records[key].uncertainty
            width = 0.0
            if interval is not None:
                p10 = interval.p10.to(metric_records[key].value.unit).value
                p90 = interval.p90.to(metric_records[key].value.unit).value
                final_value = metric_records[key].value.value
                delta = effect.metric_deltas[key].to(metric_records[key].value.unit).value
                counterfactual_value = final_value - delta
                scale = max(abs(final_value), abs(counterfactual_value), 1e-12)
                width = (p90 - p10) / (2.0 * scale)
            if benefit > width + 1e-12:
                exceeds_uncertainty = True
            if width > 0:
                uncertainty_ratio += min(1.0, width / max(abs(benefit), 1e-12))
        geometry_hash_valid = (
            isinstance(candidate_geometry_artifact_hash, str)
            and candidate_geometry_artifact_hash.startswith("sha256:")
            and len(candidate_geometry_artifact_hash) == 71
            and all(
                character in "0123456789abcdef"
                for character in candidate_geometry_artifact_hash.removeprefix("sha256:")
            )
        )
        # A changeable field is not itself a visible manifestation. Qualification requires a
        # hash-bound compiled candidate geometry artifact; the current campaign has none.
        visible = effect.transformation_group in _CHOICE_DOMAIN and geometry_hash_valid
        qualifies = (
            breadth >= selected_rule.minimum_domains
            and exceeds_uncertainty
            and visible
            and effect.counterfactual_feasible
            and effect.reproducible
        )
        breadth_score = min(1.0, breadth / 6.0)
        # Coalition/Shapley interactions are not implemented in this vertical slice.
        # Breadth is not a substitute for interaction strength.
        interaction_score = 0.0
        uncertainty_score = uncertainty_ratio / max(1, len(effect.benefit_values))
        positive_weight_sum = (
            selected_rule.impact_weight
            + selected_rule.breadth_weight
            + selected_rule.interaction_weight
            + selected_rule.evidence_weight
            + selected_rule.visual_weight
        )
        score = max(
            0.0,
            (
                selected_rule.impact_weight * normalized_impact
                + selected_rule.breadth_weight * breadth_score
                + selected_rule.interaction_weight * interaction_score
                + selected_rule.evidence_weight
                + selected_rule.visual_weight * float(visible)
                - selected_rule.uncertainty_penalty * uncertainty_score
            )
            / positive_weight_sum,
        )
        components = {
            "normalized_impact": normalized_impact,
            "cross_domain_breadth": breadth_score,
            "interaction_strength": interaction_score,
            "evidence_grade": 1.0,
            "visual_comprehensibility": float(visible),
            "normalized_uncertainty": uncertainty_score,
            "positive_weight_sum": positive_weight_sum,
            "affected_domain_count": float(breadth),
            "dimensionless_score": score,
        }
        if qualifies:
            scored.append((score, effect.effect_id, effect, components))
    discovery_id = canonical_hash(
        {"candidate": candidate.candidate_id, "rule": rule_hash}, prefix="discovery"
    )
    if not scored:
        return CausalChain(
            discovery_id=discovery_id,
            candidate_id=candidate.candidate_id,
            qualifies=False,
            score=0.0,
            rule_hash=rule_hash,
            rule_config=rule_config,
            nodes=(),
            edges=(),
            counterfactual_effect_id=None,
            message="No qualifying verified cross-domain discovery was found in this run.",
        )
    score, _, effect, score_components = max(scored, key=lambda item: (item[0], item[1]))
    nodes: list[dict[str, Any]] = [
        {
            "id": "transformation",
            "label": f"Recomputed transformation group: {effect.transformation_group}",
            "dependency_type": "counterfactual_attribution",
            "evidence_hash": effect.evidence_hash,
        }
    ]
    for index, domain in enumerate(effect.affected_domains):
        node_id = f"domain_{index}"
        nodes.append(
            {
                "id": node_id,
                "label": f"Affected modeled domain: {domain}",
                "dependency_type": "deterministic_dependency",
                "evidence_hash": effect.evidence_hash,
            }
        )
    metric_node = "integrated_metrics"
    nodes.append(
        {
            "id": metric_node,
            "label": "Integrated metrics directly recomputed; benefits and tradeoffs retained",
            "dependency_type": "physical_dependency",
            "metric_deltas": {
                key: value.model_dump(mode="json") for key, value in effect.metric_deltas.items()
            },
            "evidence_hash": effect.evidence_hash,
        }
    )
    domain_nodes = [node for node in nodes if str(node["id"]).startswith("domain_")]
    edges = tuple(
        [
            {
                "source": "transformation",
                "target": node["id"],
                "type": "deterministic_dependency",
                "evidence_hash": effect.evidence_hash,
            }
            for node in domain_nodes
        ]
        + [
            {
                "source": node["id"],
                "target": metric_node,
                "type": "physical_dependency",
                "evidence_hash": effect.evidence_hash,
            }
            for node in domain_nodes
        ]
    )
    return CausalChain(
        discovery_id=discovery_id,
        candidate_id=candidate.candidate_id,
        qualifies=True,
        score=score,
        rule_hash=rule_hash,
        rule_config=rule_config,
        nodes=tuple(nodes),
        edges=edges,
        counterfactual_effect_id=effect.effect_id,
        candidate_geometry_artifact_hash=candidate_geometry_artifact_hash,
        message=(
            "A qualifying verified cross-domain discovery was selected by the preregistered rule."
        ),
        score_components=score_components,
    )
