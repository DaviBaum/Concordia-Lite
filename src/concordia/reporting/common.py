"""Stored-data-only helpers shared by the HTML and PDF renderers."""

# ruff: noqa: E501 - Stored technical-evidence prose remains literal for auditability.

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from hashlib import sha256
from html import escape
from typing import Any

from concordia.kernel.hashing import canonical_hash as identity_hash

_CLAIM_PRESENTATION_REL_TOLERANCE = 1e-9
_CLAIM_PRESENTATION_ABS_TOLERANCE = 1e-9
_PORTABLE_HASHED_SECTIONS = (
    "manifest",
    "source",
    "layers",
    "candidates",
    "events",
    "failures",
    "counterfactual_effects",
    "causal_chains",
    "evidence",
    "claims",
    "verification_reports",
    "adversarial_scenarios",
    "benchmark_validation",
    "reproduction",
)
_SUPPORTED_EVENT_TYPES = {
    "cache_hit",
    "cache_miss",
    "candidate_dominated",
    "candidate_duplicate",
    "candidate_promoted",
    "candidate_proposed",
    "candidate_repaired",
    "candidate_screened_infeasible",
    "counterfactual_completed",
    "counterfactual_started",
    "fidelity_evaluation_completed",
    "fidelity_evaluation_started",
    "live_challenge_applied",
    "pareto_archive_changed",
    "run_checkpointed",
    "run_completed",
    "run_initialized",
    "verification_failed",
    "verification_not_modeled",
    "verification_passed",
    "verification_started",
    "verification_unknown",
}
_SUPPORTED_CAMPAIGN_MECHANISMS = {
    "coupled",
    "fixed_topology",
    "mep_only",
    "no_semantic_repair",
    "restricted_sequential_proxy",
    "structural_only",
}
_CANDIDATE_EVENT_TYPES = {
    event_type
    for event_type in _SUPPORTED_EVENT_TYPES
    if event_type.startswith(("candidate_", "verification_", "counterfactual_", "fidelity_"))
} | {"pareto_archive_changed"}


class ReportDataError(ValueError):
    """Raised when a portable bundle cannot support an evidence report."""


def as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def as_sequence(value: Any) -> Sequence[Any]:
    return value if isinstance(value, list) else []


def text(value: Any, fallback: str = "Unavailable") -> str:
    return value if isinstance(value, str) and value.strip() else fallback


def ascii_text(value: Any) -> str:
    """Return PDF-safe ASCII text with every dash normalized to ASCII '-'."""

    raw = str(value)
    replacements = {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00ad": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2192": "->",
        "\u2193": "v",
        "\u00d7": "x",
        "\u00b2": "2",
        "\u00b3": "3",
        "\u00b1": "+/-",
        "\u2022": "*",
        "\u2026": "...",
        "\u00a0": " ",
    }
    for source, target in replacements.items():
        raw = raw.replace(source, target)
    normalized = unicodedata.normalize("NFKD", raw)
    return normalized.encode("ascii", "ignore").decode("ascii")


def canonical_hash(bundle: Mapping[str, Any]) -> str:
    payload = json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(payload.encode("utf-8")).hexdigest()


def _finite_stored_number(value: Any) -> float | None:
    if isinstance(value, Mapping):
        value = value.get("value")
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(float(value))
    ):
        return None
    return float(value)


def _constraint_violation_identity(value: Mapping[str, Any]) -> tuple[Any, ...]:
    margin = value.get("margin")
    margin_identity: tuple[Any, Any] | None = None
    if margin is not None:
        margin_row = as_mapping(margin)
        margin_identity = (margin_row.get("value"), margin_row.get("unit"))
    return (
        value.get("key"),
        value.get("status"),
        margin_identity,
        value.get("message"),
        value.get("evaluator"),
        value.get("evidence_id"),
    )


def _uncertainty_contract(value: Any) -> tuple[str, tuple[str, ...]]:
    if value is None:
        return ("absent", ())
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return ("scalar", ())
    row = as_mapping(value)
    if not row:
        return ("invalid", ())
    interval_keys = ("p10", "p50", "p90")
    if all(as_mapping(row.get(key)) for key in interval_keys):
        units = tuple(
            sorted(
                {
                    str(as_mapping(row.get(key)).get("unit"))
                    for key in interval_keys
                    if isinstance(as_mapping(row.get(key)).get("unit"), str)
                    and as_mapping(row.get(key)).get("unit")
                }
            )
        )
        return ("interval", units)
    if (
        _finite_stored_number(row.get("lower")) is not None
        and _finite_stored_number(row.get("upper")) is not None
    ):
        unit = row.get("unit")
        return ("bounds", (str(unit),) if isinstance(unit, str) and unit else ())
    return ("invalid", ())


def _unsafe_portable_string(value: str) -> bool:
    # Stop before common prose delimiters so an adjacent local token is still inspected.
    without_http_urls = re.sub(r"https?://[^\s<>\"',;]+", "", value, flags=re.IGNORECASE)
    lowered = without_http_urls.lower()
    normalized = without_http_urls.replace("\\", "/")
    posix_path = bool(
        re.search(
            r"(?<![A-Za-z0-9:])/(?:[A-Za-z0-9._~-]+/)+[A-Za-z0-9._~-]+",
            normalized,
        )
        or re.search(
            r"(?<![A-Za-z0-9:])/(?:home|users|private|tmp|var|etc|opt|srv|mnt|root|usr|data|workspace|app)(?:/|\b)",
            normalized,
            flags=re.IGNORECASE,
        )
    )
    return (
        "file://" in lowered
        or bool(re.search(r"[A-Za-z]:/", normalized))
        or bool(re.search(r"//[^/\s]+/", normalized))
        or posix_path
        or bool(re.search(r"(?:^|[/\s\"'=:(])\.\.(?:[/\s\"'),;:]|$)", normalized))
    )


def _validate_portable_strings(value: Any, path: str, issues: list[str]) -> None:
    if isinstance(value, str):
        if _unsafe_portable_string(value):
            issues.append(f"{path} contains a non-portable or unsafe path string")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _validate_portable_strings(str(key), f"{path}.<key>", issues)
            _validate_portable_strings(item, f"{path}.{key}", issues)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _validate_portable_strings(item, f"{path}[{index}]", issues)


def stored_evidence_bindings(item: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Return explicit evidence ownership rows without guessing from metric references.

    Current bundles carry ``bindings``. The single-row fallback accepts the earlier
    projection only when it declared every ownership field itself; it never assigns
    an evidence payload to the first candidate that happens to reference it.
    """

    declared = [as_mapping(value) for value in as_sequence(item.get("bindings"))]
    if declared:
        return declared
    legacy = {
        "candidate_id": item.get("candidate_id"),
        "kind": "metric",
        "key": item.get("metric_key"),
        "unit": item.get("unit"),
        "status": item.get("status"),
    }
    if all(isinstance(value, str) and value for value in legacy.values()):
        return [legacy]
    return []


def evidence_binding_index(
    bundle: Mapping[str, Any],
) -> dict[str, list[Mapping[str, Any]]]:
    """Index every stored ownership binding for report rendering."""

    return {
        text(item.get("evidence_id"), ""): stored_evidence_bindings(item)
        for item in (as_mapping(raw) for raw in as_sequence(bundle.get("evidence")))
        if text(item.get("evidence_id"), "")
    }


def source_contract_copy(source: Mapping[str, Any]) -> tuple[str, str]:
    """Return qualification-aware cover and scope copy from stored source metadata."""

    descriptor = (f"{text(source.get('source_kind'), '')} {text(source.get('status'), '')}").lower()
    qualification = text(
        source.get("optimization_qualification"), text(source.get("status"), "")
    ).lower()
    if "synthetic" in descriptor or "fixture" in descriptor:
        return (
            "Synthetic validation fixture. This report demonstrates stored software "
            "behavior only; it is not evidence of engineering authorization or "
            "source-project performance.",
            "Synthetic fixture replay only. Apparent redesign demonstrates software "
            "behavior, not engineering authorization or an investor claim.",
        )
    if "unqualified" in qualification or "pending" in qualification:
        return (
            "Unqualified BIM-derived analytical proxy. Source-choice eligibility is "
            "pending architectural-intent review; this report does not authorize "
            "redesign of the source building.",
            "Analytical proxy exploration only. Source-choice eligibility remains "
            "pending architectural-intent review; the visible source architecture is "
            "not authorized for redesign.",
        )
    return (
        "Stored campaign evidence limited to the declared source contract, "
        "modeled disciplines, and verification scope. It does not claim permit "
        "readiness.",
        "The stored run is limited to the disciplines and model scope declared below. "
        "It does not authorize source-architecture changes or imply permit-ready design.",
    )


def campaign_mechanism_label(manifest: Mapping[str, Any]) -> str:
    """Return a human-readable cover label while retaining the canonical stored value."""

    mechanism = text(manifest.get("mechanism"), "unknown")
    labels = {
        "coupled": "Coupled multidisciplinary search",
        "fixed_topology": "Fixed-topology ablation",
        "mep_only": "MEP-only ablation",
        "no_semantic_repair": "No-semantic-repair ablation",
        "restricted_sequential_proxy": "Restricted sequential proxy",
        "structural_only": "Structural-only ablation",
    }
    return (
        f"{labels.get(mechanism, 'Unknown campaign mechanism')} evidence (mechanism: {mechanism})"
    )


def alternative_section_labels(bundle: Mapping[str, Any]) -> tuple[str, str, str]:
    """Return headings and comparison-column text consistent with finalist selection."""

    if bundle.get("selected_candidate_id") is None:
        return (
            "Pareto universe; no selected finalist",
            "Baseline values; no selected comparison",
            "No selected comparison",
        )
    return (
        "Pareto universe and selected alternative",
        "Baseline versus selected stored values",
        "Selected",
    )


def normalized_bundle(value: Mapping[str, Any]) -> dict[str, Any]:
    root = dict(value)
    nested = as_mapping(root.get("bundle")) or root
    return dict(nested)


def validate_bundle(value: Mapping[str, Any]) -> dict[str, Any]:
    bundle = normalized_bundle(value)
    manifest = as_mapping(bundle.get("manifest") or bundle.get("run_manifest"))
    source = as_mapping(bundle.get("source") or bundle.get("source_manifest"))
    candidates = as_sequence(bundle.get("candidates"))
    evidence = as_sequence(bundle.get("evidence"))
    issues: list[str] = []
    _validate_portable_strings(bundle, "bundle", issues)
    portable_section_hashes = as_mapping(bundle.get("portable_section_hashes"))
    if set(portable_section_hashes) != set(_PORTABLE_HASHED_SECTIONS):
        issues.append("portable_section_hashes must contain the exact required section set")
    for section in _PORTABLE_HASHED_SECTIONS:
        expected_section_hash = identity_hash(bundle.get(section), prefix="portable-section")
        if portable_section_hashes.get(section) != expected_section_hash:
            issues.append(f"portable_section_hashes.{section} does not match stored content")
    raw_actual_counts = manifest.get("actual_counts")
    actual_counts = as_mapping(raw_actual_counts)
    if not isinstance(raw_actual_counts, Mapping):
        issues.append("manifest.actual_counts must be an object")
    for count_key, count_value in actual_counts.items():
        if not isinstance(count_value, int) or isinstance(count_value, bool) or count_value < 0:
            issues.append(f"manifest.actual_counts.{count_key} must be a nonnegative integer")
    run_id = manifest.get("run_id") or bundle.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        issues.append("manifest.run_id is required")
    if manifest.get("state") != "completed":
        issues.append("manifest.state must be completed for a report projection")
    if not isinstance(manifest.get("completed_at"), str) or not manifest.get("completed_at"):
        issues.append("manifest.completed_at is required for a completed report projection")
    mechanism = manifest.get("mechanism")
    if mechanism not in _SUPPORTED_CAMPAIGN_MECHANISMS:
        issues.append(
            "manifest.mechanism must be one of " + ", ".join(sorted(_SUPPORTED_CAMPAIGN_MECHANISMS))
        )
    for field in (
        "building_name",
        "attribution",
        "source_hash",
        "source_kind",
        "status",
        "optimization_qualification",
    ):
        if not isinstance(source.get(field), str) or not source.get(field):
            issues.append(f"source.{field} is required")
    if manifest.get("source_hash") != source.get("source_hash"):
        issues.append("manifest.source_hash must equal source.source_hash")
    if source.get("optimization_qualification") not in {"qualified", "unqualified"}:
        issues.append("source.optimization_qualification must be qualified or unqualified")
    if not isinstance(source.get("limitations"), list):
        issues.append("source.limitations must be an array")
    source_kind = text(source.get("source_kind"), "").lower()
    if "bim4lca" in source_kind:
        source_license = as_mapping(source.get("license"))
        if source_license.get("spdx") != "CC-BY-SA-4.0":
            issues.append("BIM4LCA source.license.spdx must be CC-BY-SA-4.0")
        source_urls = as_mapping(source.get("source_urls"))
        if not source_urls or not all(isinstance(url, str) and url for url in source_urls.values()):
            issues.append("BIM4LCA source.source_urls is required")
        modifications = source.get("modifications")
        if not isinstance(modifications, list) or not any(
            isinstance(item, str) and item for item in modifications
        ):
            issues.append("BIM4LCA source.modifications is required")
    if not candidates:
        issues.append("at least one candidate is required")
    evidence_by_id: dict[str, Mapping[str, Any]] = {}
    for index, raw_evidence in enumerate(evidence):
        item = as_mapping(raw_evidence)
        evidence_id = item.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            issues.append(f"evidence[{index}].evidence_id is required")
            continue
        if evidence_id in evidence_by_id:
            issues.append(f"duplicate evidence_id {evidence_id}")
        else:
            evidence_by_id[evidence_id] = item
        for field in ("artifact_hash", "formula", "fidelity", "evaluator"):
            if not isinstance(item.get(field), str) or not item.get(field):
                issues.append(f"evidence[{index}].{field} is required")
        version = item.get("solver_version") or item.get("evaluator_version")
        if not isinstance(version, str) or not version:
            issues.append(f"evidence[{index}].evaluator version is required")
        if not isinstance(item.get("inputs", item.get("input_values")), Mapping):
            issues.append(f"evidence[{index}].inputs must be an object")
        validity = item.get("validity_domain")
        if not (
            (isinstance(validity, str) and validity)
            or (isinstance(validity, list) and any(isinstance(value, str) for value in validity))
        ):
            issues.append(f"evidence[{index}].validity_domain is required")
    evidence_ids = set(evidence_by_id)
    candidate_ids: set[str] = set()
    candidate_by_identifier: dict[str, Mapping[str, Any]] = {}
    candidate_constraints: dict[str, list[Mapping[str, Any]]] = {}
    candidate_failure_reasons: dict[str, list[str]] = {}
    metric_units: dict[str, str] = {}
    for index, raw_candidate in enumerate(candidates):
        candidate = as_mapping(raw_candidate)
        candidate_id = candidate.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            issues.append(f"candidates[{index}].candidate_id is required")
            continue
        if candidate_id in candidate_ids:
            issues.append(f"duplicate candidate_id {candidate_id}")
        candidate_ids.add(candidate_id)
        candidate_by_identifier[candidate_id] = candidate
        if not isinstance(candidate.get("engineering_feasible"), bool):
            issues.append(f"candidate {candidate_id}.engineering_feasible must be boolean")
        if not isinstance(candidate.get("pareto_member"), bool):
            issues.append(f"candidate {candidate_id}.pareto_member must be boolean")
        raw_failure_reasons = candidate.get("failure_reasons")
        if not isinstance(raw_failure_reasons, list) or not all(
            isinstance(reason, str) and reason for reason in as_sequence(raw_failure_reasons)
        ):
            issues.append(f"candidate {candidate_id}.failure_reasons must be a string array")
            candidate_failure_reasons[candidate_id] = []
        else:
            candidate_failure_reasons[candidate_id] = list(raw_failure_reasons)
        raw_constraints = candidate.get("constraints")
        if not isinstance(raw_constraints, list):
            issues.append(f"candidate {candidate_id}.constraints must be an array")
            constraints: list[Mapping[str, Any]] = []
        else:
            constraints = [as_mapping(raw_constraint) for raw_constraint in raw_constraints]
        candidate_constraints[candidate_id] = constraints
        for constraint_index, constraint in enumerate(constraints):
            constraint_path = f"candidate {candidate_id}.constraints[{constraint_index}]"
            for field in ("key", "message", "evaluator", "evidence_id"):
                if not isinstance(constraint.get(field), str) or not constraint.get(field):
                    issues.append(f"{constraint_path}.{field} is required")
            if constraint.get("status") not in {"pass", "fail", "unknown", "not_modeled"}:
                issues.append(f"{constraint_path}.status is invalid")
            if not isinstance(constraint.get("critical"), bool):
                issues.append(f"{constraint_path}.critical must be boolean")
            margin = constraint.get("margin")
            if margin is not None and (
                _finite_stored_number(margin) is None
                or not isinstance(as_mapping(margin).get("unit"), str)
                or not as_mapping(margin).get("unit")
            ):
                issues.append(f"{constraint_path}.margin must be a finite quantity or null")
            constraint_evidence_id = constraint.get("evidence_id")
            if (
                isinstance(constraint_evidence_id, str)
                and constraint_evidence_id
                and constraint_evidence_id not in evidence_ids
            ):
                issues.append(
                    f"{constraint_path} references missing evidence {constraint_evidence_id}"
                )
        derived_engineering_feasible = not any(
            constraint.get("critical") is True and constraint.get("status") == "fail"
            for constraint in constraints
        )
        if (
            isinstance(candidate.get("engineering_feasible"), bool)
            and candidate.get("engineering_feasible") is not derived_engineering_feasible
        ):
            issues.append(
                f"candidate {candidate_id}.engineering_feasible contradicts critical constraints"
            )
        metrics = as_mapping(candidate.get("metrics"))
        if not metrics:
            issues.append(f"candidate {candidate_id} has no stored metrics")
        for metric_key, raw_metric in metrics.items():
            metric = as_mapping(raw_metric)
            value_number = metric.get("value")
            valid_number = (
                isinstance(value_number, (int, float))
                and not isinstance(value_number, bool)
                and math.isfinite(float(value_number))
            )
            if not valid_number:
                issues.append(
                    f"candidate {candidate_id} metric {metric_key} has no finite stored value"
                )
            for field in ("unit", "fidelity", "evidence_id", "model_scope"):
                if not isinstance(metric.get(field), str) or not metric.get(field):
                    issues.append(
                        f"candidate {candidate_id} metric {metric_key} is missing {field}"
                    )
            metric_unit = metric.get("unit")
            if isinstance(metric_unit, str) and metric_unit:
                established_unit = metric_units.setdefault(str(metric_key), metric_unit)
                if established_unit != metric_unit:
                    issues.append(
                        f"metric {metric_key} uses inconsistent units across candidate rows"
                    )
            evidence_id = metric.get("evidence_id")
            if isinstance(evidence_id, str) and evidence_id not in evidence_ids:
                issues.append(
                    f"candidate {candidate_id} metric {metric_key} references missing evidence "
                    f"{evidence_id}"
                )
        verifier_hash = candidate.get("verification_artifact_hash")
        if verifier_hash is not None and (not isinstance(verifier_hash, str) or not verifier_hash):
            issues.append(
                f"candidate {candidate_id}.verification_artifact_hash must be a non-empty string"
            )
        verification_status = candidate.get("verification_status")
        if verification_status in {"pass", "fail"} and not (
            isinstance(verifier_hash, str) and verifier_hash
        ):
            issues.append(
                f"candidate {candidate_id} with {verification_status} verification must have a "
                "verification_artifact_hash"
            )
        if candidate.get("status") == "verified_finalist" and verification_status != "pass":
            issues.append(
                f"candidate {candidate_id} with status verified_finalist must have "
                "pass verification"
            )

    binding_index: dict[str, list[Mapping[str, Any]]] = {}
    valid_binding_statuses = {"pass", "fail", "unknown", "not_modeled"}
    for evidence_id, item in evidence_by_id.items():
        bindings = stored_evidence_bindings(item)
        binding_index[evidence_id] = bindings
        if not bindings:
            issues.append(f"evidence {evidence_id} has no explicit ownership bindings")
            continue
        identities: set[tuple[str, str, str, str]] = set()
        for binding_index_value, binding in enumerate(bindings):
            values = {
                field: binding.get(field)
                for field in ("candidate_id", "kind", "key", "unit", "status")
            }
            for field, field_value in values.items():
                if not isinstance(field_value, str) or not field_value:
                    issues.append(
                        f"evidence {evidence_id} binding[{binding_index_value}].{field} is required"
                    )
            if not all(
                isinstance(field_value, str) and field_value for field_value in values.values()
            ):
                continue
            candidate_id = str(values["candidate_id"])
            kind = str(values["kind"])
            key = str(values["key"])
            unit = str(values["unit"])
            status = str(values["status"])
            identity = (candidate_id, kind, key, unit)
            if identity in identities:
                issues.append(
                    f"evidence {evidence_id} contains duplicate binding {candidate_id}/{kind}/{key}"
                )
            identities.add(identity)
            bound_candidate = candidate_by_identifier.get(candidate_id)
            if bound_candidate is None:
                issues.append(
                    f"evidence {evidence_id} binding candidate {candidate_id} does not resolve"
                )
            if status not in valid_binding_statuses:
                issues.append(
                    f"evidence {evidence_id} binding {candidate_id}/{kind}/{key} "
                    f"has invalid status {status}"
                )
            if kind == "metric" and bound_candidate is not None:
                metric = as_mapping(as_mapping(bound_candidate.get("metrics")).get(key))
                if not metric:
                    issues.append(
                        f"evidence {evidence_id} metric binding "
                        f"{candidate_id}/{key} does not resolve"
                    )
                else:
                    if metric.get("unit") != unit:
                        issues.append(
                            f"evidence {evidence_id} metric binding {candidate_id}/{key} "
                            "unit contradicts the metric row"
                        )
                    if metric.get("evidence_id") != evidence_id:
                        issues.append(
                            f"evidence {evidence_id} metric binding {candidate_id}/{key} "
                            "contradicts the metric evidence reference"
                        )

    for candidate_id, candidate in candidate_by_identifier.items():
        for metric_key, raw_metric in as_mapping(candidate.get("metrics")).items():
            metric = as_mapping(raw_metric)
            evidence_id = metric.get("evidence_id")
            if not isinstance(evidence_id, str):
                continue
            exact = any(
                binding.get("candidate_id") == candidate_id
                and binding.get("kind") == "metric"
                and binding.get("key") == metric_key
                and binding.get("unit") == metric.get("unit")
                for binding in binding_index.get(evidence_id, [])
            )
            if not exact:
                issues.append(
                    f"candidate {candidate_id} metric {metric_key} has no exact "
                    "explicit evidence binding"
                )
        for constraint in candidate_constraints.get(candidate_id, []):
            evidence_id = constraint.get("evidence_id")
            constraint_key = constraint.get("key")
            if not isinstance(evidence_id, str) or not isinstance(constraint_key, str):
                continue
            margin = as_mapping(constraint.get("margin"))
            constraint_unit = margin.get("unit") if margin else "not_applicable"
            exact = any(
                binding.get("candidate_id") == candidate_id
                and binding.get("kind") == "constraint"
                and binding.get("key") == constraint_key
                and binding.get("unit") == constraint_unit
                and binding.get("status") == constraint.get("status")
                for binding in binding_index.get(evidence_id, [])
            )
            if not exact:
                issues.append(
                    f"candidate {candidate_id} constraint {constraint_key} has no exact "
                    "explicit evidence binding"
                )

    baseline_id = bundle.get("baseline_candidate_id")
    if not isinstance(baseline_id, str) or baseline_id not in candidate_ids:
        issues.append("baseline_candidate_id does not resolve")
    for candidate_id, candidate in candidate_by_identifier.items():
        if (
            candidate_id != baseline_id
            and candidate.get("verification_status") == "pass"
            and candidate.get("status") != "verified_finalist"
        ):
            issues.append(
                f"non-baseline candidate {candidate_id} with pass verification must have "
                "status verified_finalist"
            )
    selected_id = bundle.get("selected_candidate_id")
    if selected_id is not None and (
        not isinstance(selected_id, str) or selected_id not in candidate_ids
    ):
        issues.append("selected_candidate_id does not resolve")
    selected_projection = candidate_by_identifier.get(str(selected_id))
    if selected_projection is not None:
        if selected_id == baseline_id:
            issues.append("selected_candidate_id must differ from baseline_candidate_id")
        if selected_projection.get("status") != "verified_finalist":
            issues.append("selected candidate must have status verified_finalist")
        if selected_projection.get("verification_status") != "pass":
            issues.append("selected verified finalist must have pass verification")

    raw_pareto_candidate_ids = bundle.get("pareto_candidate_ids")
    pareto_candidate_ids: set[str] = set()
    if not isinstance(raw_pareto_candidate_ids, list):
        issues.append("pareto_candidate_ids must be an array")
    else:
        for index, pareto_candidate_id in enumerate(raw_pareto_candidate_ids):
            if not isinstance(pareto_candidate_id, str) or not pareto_candidate_id:
                issues.append(f"pareto_candidate_ids[{index}] must be a non-empty string")
                continue
            if pareto_candidate_id in pareto_candidate_ids:
                issues.append(f"duplicate pareto_candidate_id {pareto_candidate_id}")
            pareto_candidate_ids.add(pareto_candidate_id)
            if pareto_candidate_id not in candidate_ids:
                issues.append(
                    f"pareto_candidate_ids[{index}] candidate {pareto_candidate_id} "
                    "does not resolve"
                )
    for candidate_id, candidate in candidate_by_identifier.items():
        if isinstance(candidate.get("pareto_member"), bool) and (
            candidate.get("pareto_member") is not (candidate_id in pareto_candidate_ids)
        ):
            issues.append(
                f"candidate {candidate_id}.pareto_member contradicts pareto_candidate_ids"
            )
    if selected_projection is not None:
        if selected_id not in pareto_candidate_ids:
            issues.append("selected_candidate_id must belong to pareto_candidate_ids")
        if selected_projection.get("pareto_member") is not True:
            issues.append("selected candidate must have pareto_member true")

    raw_events = bundle.get("events")
    events = [as_mapping(raw_event) for raw_event in as_sequence(raw_events)]
    if not isinstance(raw_events, list):
        issues.append("events must be an array")
    event_ids: set[str] = set()
    event_sequences: list[int] = []
    event_timestamps: list[datetime] = []
    event_transformation_ids: set[str] = set()
    for index, event in enumerate(events):
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            issues.append(f"events[{index}].event_id is required")
        elif event_id in event_ids:
            issues.append(f"duplicate event_id {event_id}")
        else:
            event_ids.add(event_id)
        sequence = event.get("sequence")
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
            issues.append(f"events[{index}].sequence must be a nonnegative integer")
        else:
            event_sequences.append(sequence)
        event_type = event.get("type")
        if not isinstance(event_type, str) or not event_type:
            issues.append(f"events[{index}].type is required")
        elif event_type not in _SUPPORTED_EVENT_TYPES:
            issues.append(f"events[{index}].type {event_type} is unsupported")
        timestamp = event.get("timestamp")
        parsed_timestamp: datetime | None = None
        if not isinstance(timestamp, str) or not timestamp:
            issues.append(f"events[{index}].timestamp is required")
        else:
            try:
                parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            except ValueError:
                issues.append(f"events[{index}].timestamp must be parseable")
            else:
                if parsed_timestamp.tzinfo is None:
                    issues.append(f"events[{index}].timestamp must include a timezone")
                    parsed_timestamp = None
                else:
                    event_timestamps.append(parsed_timestamp)
        event_candidate_id = event.get("candidate_id")
        if event_candidate_id is not None and (
            not isinstance(event_candidate_id, str) or event_candidate_id not in candidate_ids
        ):
            issues.append(f"events[{index}].candidate_id does not resolve")
        if event_type in _CANDIDATE_EVENT_TYPES and not (
            isinstance(event_candidate_id, str) and event_candidate_id in candidate_ids
        ):
            issues.append(f"events[{index}].candidate_id is required for {event_type}")
        payload = event.get("payload")
        if not isinstance(payload, Mapping):
            issues.append(f"events[{index}].payload must be an object")
        else:
            repair_transformation_id = payload.get("repair_transformation_id")
            if isinstance(repair_transformation_id, str) and repair_transformation_id:
                event_transformation_ids.add(repair_transformation_id)
        if (
            isinstance(event_id, str)
            and event_id
            and isinstance(sequence, int)
            and not isinstance(sequence, bool)
            and isinstance(event_type, str)
            and event_type
            and parsed_timestamp is not None
            and isinstance(payload, Mapping)
            and (event_candidate_id is None or isinstance(event_candidate_id, str))
        ):
            expected_event_id = identity_hash(
                {
                    "sequence": sequence,
                    "type": event_type,
                    "timestamp": parsed_timestamp,
                    "candidate_id": event_candidate_id,
                    "payload": dict(payload),
                },
                prefix="event",
            )
            if event_id != expected_event_id:
                issues.append(f"events[{index}].event_id does not match canonical content")
    if event_sequences != list(range(len(events))):
        issues.append("event sequences must be unique, contiguous, and stored in order")
    if len(event_timestamps) == len(events) and any(
        later < earlier
        for earlier, later in zip(event_timestamps, event_timestamps[1:], strict=False)
    ):
        issues.append("event timestamps must be ordered by sequence")
    if manifest.get("state") == "completed":
        lifecycle = [event.get("type") for event in events]
        if (
            lifecycle.count("run_initialized") != 1
            or not lifecycle
            or lifecycle[0] != "run_initialized"
        ):
            issues.append("completed event ledger must begin with exactly one run_initialized")
        if (
            lifecycle.count("run_completed") != 1
            or not lifecycle
            or lifecycle[-1] != "run_completed"
        ):
            issues.append("completed event ledger must end with exactly one run_completed")

    candidate_transformations: dict[str, dict[str, Mapping[str, Any]]] = {}
    for candidate_id, candidate in candidate_by_identifier.items():
        indexed: dict[str, Mapping[str, Any]] = {}
        for raw_transformation in as_sequence(candidate.get("transformations")):
            transformation = as_mapping(raw_transformation)
            transformation_id = transformation.get("transformation_id")
            if isinstance(transformation_id, str) and transformation_id:
                indexed[transformation_id] = transformation
            elif isinstance(raw_transformation, str) and raw_transformation:
                indexed[raw_transformation] = {}
        candidate_transformations[candidate_id] = indexed
    known_transformation_ids = event_transformation_ids | {
        transformation_id
        for transformations in candidate_transformations.values()
        for transformation_id in transformations
    }

    raw_failures = bundle.get("failures")
    failures = [as_mapping(raw_failure) for raw_failure in as_sequence(raw_failures)]
    if not isinstance(raw_failures, list):
        issues.append("failures must be an array")
    failed_candidate_ids: set[str] = set()
    valid_repair_outcomes = {
        "engineering_feasible_child",
        "infeasible_child",
        "duplicate_existing_candidate",
    }
    for failure_index, failure in enumerate(failures):
        failed_candidate_id = failure.get("candidate_id")
        failed_candidate = candidate_by_identifier.get(str(failed_candidate_id))
        if failed_candidate is None:
            issues.append(f"failures[{failure_index}].candidate_id does not resolve")
            continue
        if failed_candidate_id in failed_candidate_ids:
            issues.append(f"duplicate failure candidate_id {failed_candidate_id}")
        failed_candidate_ids.add(str(failed_candidate_id))
        if failed_candidate.get("engineering_feasible") is not False:
            issues.append(f"failures[{failure_index}] candidate must be engineering infeasible")
        parent_id = failure.get("parent_id")
        if parent_id is not None and (
            not isinstance(parent_id, str) or parent_id not in candidate_ids
        ):
            issues.append(f"failures[{failure_index}].parent_id does not resolve")
        if parent_id != failed_candidate.get("parent_id"):
            issues.append(f"failures[{failure_index}].parent_id contradicts candidate row")
        if failure.get("status") != failed_candidate.get("status"):
            issues.append(f"failures[{failure_index}].status contradicts candidate row")
        reasons = failure.get("reasons")
        if not isinstance(reasons, list) or not all(
            isinstance(reason, str) and reason for reason in reasons
        ):
            issues.append(f"failures[{failure_index}].reasons must be a string array")
        elif reasons != candidate_failure_reasons.get(str(failed_candidate_id), []):
            issues.append(
                f"failures[{failure_index}].reasons must exactly match candidate failure_reasons"
            )
        transformation_ids = failure.get("transformation_ids")
        if not isinstance(transformation_ids, list) or not all(
            isinstance(item, str) and item for item in transformation_ids
        ):
            issues.append(f"failures[{failure_index}].transformation_ids must be a string array")
        else:
            candidate_transformation_ids = set(
                candidate_transformations.get(str(failed_candidate_id), {})
            )
            for transformation_id in transformation_ids:
                if transformation_id not in candidate_transformation_ids:
                    issues.append(
                        f"failures[{failure_index}] transformation {transformation_id} "
                        "does not resolve on the failed candidate"
                    )
        failure_evidence_ids = failure.get("evidence_ids")
        if not isinstance(failure_evidence_ids, list) or not all(
            isinstance(item, str) and item for item in failure_evidence_ids
        ):
            issues.append(f"failures[{failure_index}].evidence_ids must be a string array")
            resolved_failure_evidence_ids: set[str] = set()
        else:
            resolved_failure_evidence_ids = set(failure_evidence_ids)
            for evidence_id in failure_evidence_ids:
                if evidence_id not in evidence_ids:
                    issues.append(
                        f"failures[{failure_index}] evidence {evidence_id} does not resolve"
                    )
                elif not any(
                    binding.get("candidate_id") == failed_candidate_id
                    for binding in binding_index.get(evidence_id, [])
                ):
                    issues.append(
                        f"failures[{failure_index}] evidence {evidence_id} has no explicit "
                        "binding to the failed candidate"
                    )
        violations = failure.get("violations")
        if not isinstance(violations, list) or not violations:
            issues.append(f"failures[{failure_index}].violations must be a non-empty array")
        else:
            for violation_index, raw_violation in enumerate(violations):
                violation = as_mapping(raw_violation)
                for field in ("key", "message", "evaluator", "evidence_id"):
                    if not isinstance(violation.get(field), str) or not violation.get(field):
                        issues.append(
                            f"failures[{failure_index}].violations[{violation_index}]."
                            f"{field} is required"
                        )
                if violation.get("status") != "fail":
                    issues.append(
                        f"failures[{failure_index}].violations[{violation_index}].status "
                        "must be fail"
                    )
                violation_evidence_id = violation.get("evidence_id")
                if violation_evidence_id not in evidence_ids:
                    issues.append(
                        f"failures[{failure_index}].violations[{violation_index}] evidence "
                        "does not resolve"
                    )
                elif violation_evidence_id not in resolved_failure_evidence_ids:
                    issues.append(
                        f"failures[{failure_index}].violations[{violation_index}] evidence "
                        "is absent from failure.evidence_ids"
                    )
                elif not any(
                    binding.get("candidate_id") == failed_candidate_id
                    for binding in binding_index.get(str(violation_evidence_id), [])
                ):
                    issues.append(
                        f"failures[{failure_index}].violations[{violation_index}] evidence "
                        "has no explicit binding to the failed candidate"
                    )
                margin = violation.get("margin")
                if margin is not None and (
                    _finite_stored_number(margin) is None
                    or not isinstance(as_mapping(margin).get("unit"), str)
                    or not as_mapping(margin).get("unit")
                ):
                    issues.append(
                        f"failures[{failure_index}].violations[{violation_index}].margin "
                        "must be a finite stored quantity or null"
                    )
            expected_violations = [
                constraint
                for constraint in candidate_constraints.get(str(failed_candidate_id), [])
                if constraint.get("critical") is True and constraint.get("status") == "fail"
            ]
            if Counter(
                _constraint_violation_identity(as_mapping(violation)) for violation in violations
            ) != Counter(
                _constraint_violation_identity(constraint) for constraint in expected_violations
            ):
                issues.append(
                    f"failures[{failure_index}].violations must exactly match the failed "
                    "candidate critical fail constraints"
                )
        repair_attempts = failure.get("repair_attempts")
        if not isinstance(repair_attempts, list):
            issues.append(f"failures[{failure_index}].repair_attempts must be an array")
            continue
        for attempt_index, raw_attempt in enumerate(repair_attempts):
            attempt = as_mapping(raw_attempt)
            attempt_path = f"failures[{failure_index}].repair_attempts[{attempt_index}]"
            if attempt.get("failed_parent_id") != failed_candidate_id:
                issues.append(f"{attempt_path}.failed_parent_id must equal failure candidate_id")
            child_id = attempt.get("repaired_child_id")
            child = candidate_by_identifier.get(str(child_id))
            if child is None:
                issues.append(f"{attempt_path}.repaired_child_id does not resolve")
            transformation_id = attempt.get("repair_transformation_id")
            if not isinstance(transformation_id, str) or not transformation_id:
                issues.append(f"{attempt_path}.repair_transformation_id is required")
            elif transformation_id not in known_transformation_ids:
                issues.append(f"{attempt_path} transformation does not resolve")
            if not isinstance(attempt.get("repair_operator"), str) or not attempt.get(
                "repair_operator"
            ):
                issues.append(f"{attempt_path}.repair_operator is required")
            outcome = attempt.get("outcome")
            if outcome not in valid_repair_outcomes:
                issues.append(f"{attempt_path}.outcome is invalid")
            remaining = attempt.get("remaining_failure_reasons")
            if not isinstance(remaining, list) or not all(
                isinstance(reason, str) and reason for reason in remaining
            ):
                issues.append(f"{attempt_path}.remaining_failure_reasons must be a string array")
            metric_deltas = attempt.get("metric_deltas")
            if not isinstance(metric_deltas, Mapping):
                issues.append(f"{attempt_path}.metric_deltas must be an object")
                continue
            if outcome == "duplicate_existing_candidate":
                if metric_deltas:
                    issues.append(f"{attempt_path}.metric_deltas must be empty for a duplicate")
                matching_duplicate_event = any(
                    event.get("type") == "candidate_duplicate"
                    and event.get("candidate_id") == child_id
                    and as_mapping(event.get("payload")).get("repair_of") == failed_candidate_id
                    and as_mapping(event.get("payload")).get("repair_transformation_id")
                    == transformation_id
                    and as_mapping(event.get("payload")).get("repair_operator")
                    == attempt.get("repair_operator")
                    for event in events
                )
                if child is None or not matching_duplicate_event:
                    issues.append(
                        f"{attempt_path} must have a matching candidate_duplicate event "
                        "with coherent child identity and repair payload"
                    )
                continue
            if child is None:
                continue
            if child.get("parent_id") != failed_candidate_id:
                issues.append(f"{attempt_path} repaired child parent_id is incoherent")
            child_transformation = candidate_transformations.get(str(child_id), {}).get(
                str(transformation_id)
            )
            if child_transformation is None:
                issues.append(f"{attempt_path} transformation is absent from repaired child")
            else:
                if attempt.get("repair_operator") != child_transformation.get("name"):
                    issues.append(
                        f"{attempt_path}.repair_operator must equal the repaired child "
                        "transformation name"
                    )
                if child_transformation.get("repair_of") != failed_candidate_id:
                    issues.append(f"{attempt_path} transformation repair_of is incoherent")
            expected_feasible = outcome == "engineering_feasible_child"
            if child.get("engineering_feasible") is not expected_feasible:
                issues.append(f"{attempt_path}.outcome contradicts repaired child")
            failed_metrics = as_mapping(failed_candidate.get("metrics"))
            child_metrics = as_mapping(child.get("metrics"))
            expected_delta_keys: set[str] = set()
            for metric_key in failed_metrics.keys() & child_metrics.keys():
                before = as_mapping(failed_metrics.get(metric_key))
                after = as_mapping(child_metrics.get(metric_key))
                before_number = _finite_stored_number(before.get("value"))
                after_number = _finite_stored_number(after.get("value"))
                if (
                    before_number is None
                    or after_number is None
                    or before.get("unit") != after.get("unit")
                ):
                    continue
                expected_delta = after_number - before_number
                if abs(expected_delta) > 1e-12:
                    expected_delta_keys.add(str(metric_key))
                stored_delta = as_mapping(metric_deltas.get(metric_key))
                if metric_key not in metric_deltas:
                    continue
                if (
                    _finite_stored_number(stored_delta) is None
                    or stored_delta.get("unit") != before.get("unit")
                    or not math.isclose(
                        float(_finite_stored_number(stored_delta) or 0.0),
                        expected_delta,
                        rel_tol=_CLAIM_PRESENTATION_REL_TOLERANCE,
                        abs_tol=_CLAIM_PRESENTATION_ABS_TOLERANCE,
                    )
                ):
                    issues.append(f"{attempt_path}.metric_deltas.{metric_key} is incoherent")
            if set(metric_deltas) != expected_delta_keys:
                issues.append(f"{attempt_path}.metric_deltas keys are incomplete or extraneous")

    expected_failure_candidate_ids = {
        candidate_id for candidate_id, reasons in candidate_failure_reasons.items() if reasons
    }
    for missing_failure_id in sorted(expected_failure_candidate_ids - failed_candidate_ids):
        issues.append(
            f"candidate {missing_failure_id} has failure_reasons but no canonical failure record"
        )

    verification_hashes: set[str] = set()
    verification_by_candidate: dict[str, list[Mapping[str, Any]]] = {}
    verification_reports = [
        as_mapping(raw_report) for raw_report in as_sequence(bundle.get("verification_reports"))
    ]
    for index, report in enumerate(verification_reports):
        report_candidate_id = report.get("candidate_id")
        report_status = report.get("status")
        artifact_hash = report.get("artifact_hash")
        path = report.get("path")
        for field, field_value in (
            ("candidate_id", report_candidate_id),
            ("status", report_status),
            ("artifact_hash", artifact_hash),
            ("path", path),
        ):
            if not isinstance(field_value, str) or not field_value:
                issues.append(f"verification_reports[{index}].{field} is required")
        if isinstance(report_candidate_id, str) and report_candidate_id:
            report_candidate = candidate_by_identifier.get(report_candidate_id)
            if report_candidate is None:
                issues.append(
                    f"verification_reports[{index}] candidate "
                    f"{report_candidate_id} does not resolve"
                )
            else:
                projected_hash = report_candidate.get("verification_artifact_hash")
                if projected_hash and projected_hash != artifact_hash:
                    issues.append(
                        f"verification_reports[{index}] hash contradicts candidate "
                        f"{report_candidate_id}"
                    )
                projected_status = report_candidate.get("verification_status")
                if projected_status and projected_status != report_status:
                    issues.append(
                        f"verification_reports[{index}] status contradicts candidate "
                        f"{report_candidate_id}"
                    )
            verification_by_candidate.setdefault(report_candidate_id, []).append(report)
        if isinstance(report_status, str) and report_status not in valid_binding_statuses:
            issues.append(f"verification_reports[{index}].status is invalid")
        if isinstance(artifact_hash, str) and artifact_hash:
            verification_hashes.add(artifact_hash)
        if isinstance(path, str) and path:
            normalized_path = path.replace("\\", "/")
            if normalized_path.startswith("/") or ".." in normalized_path.split("/"):
                issues.append(f"verification_reports[{index}].path must be archive-relative")

    for candidate_id, candidate in candidate_by_identifier.items():
        candidate_reports = verification_by_candidate.get(candidate_id, [])
        projected_status = candidate.get("verification_status")
        projected_hash = candidate.get("verification_artifact_hash")
        if projected_status in {"pass", "fail"} and len(candidate_reports) != 1:
            issues.append(
                f"candidate {candidate_id} with {projected_status} verification must have exactly "
                "one verification report"
            )
        if (
            isinstance(projected_hash, str)
            and projected_hash
            and candidate_reports
            and not any(
                report.get("artifact_hash") == projected_hash for report in candidate_reports
            )
        ):
            issues.append(
                f"candidate {candidate_id} verification artifact does not "
                "resolve to a stored report"
            )

    eligible_finalist_ids = {
        candidate_id
        for candidate_id, candidate in candidate_by_identifier.items()
        if candidate_id != baseline_id
        and candidate.get("status") == "verified_finalist"
        and candidate.get("verification_status") == "pass"
        and isinstance(candidate.get("verification_artifact_hash"), str)
        and len(verification_by_candidate.get(candidate_id, [])) == 1
        and verification_by_candidate[candidate_id][0].get("status") == "pass"
        and verification_by_candidate[candidate_id][0].get("artifact_hash")
        == candidate.get("verification_artifact_hash")
    }
    if selected_id is None and eligible_finalist_ids:
        issues.append("selected_candidate_id is required when an eligible verified finalist exists")

    event_type_counts = Counter(event.get("type") for event in events)
    report_status_counts = Counter(report.get("status") for report in verification_reports)
    reported_candidate_ids = {
        report_candidate_id
        for report in verification_reports
        if isinstance((report_candidate_id := report.get("candidate_id")), str)
        and report_candidate_id in candidate_ids
    }
    engineering_feasible = sum(
        candidate.get("engineering_feasible") is True
        for candidate in candidate_by_identifier.values()
    )
    engineering_infeasible = sum(
        candidate.get("engineering_feasible") is False
        for candidate in candidate_by_identifier.values()
    )
    repaired_candidates = sum(
        any(
            as_mapping(transformation).get("repair_of") is not None
            for transformation in as_sequence(candidate.get("transformations"))
        )
        for candidate in candidate_by_identifier.values()
    )
    expected_actual_counts = {
        "feasible_candidates": engineering_feasible,
        "engineering_feasible_candidates": engineering_feasible,
        "infeasible_candidates": engineering_infeasible,
        "engineering_infeasible_candidates": engineering_infeasible,
        "explicit_proposals": event_type_counts["candidate_proposed"],
        "fidelity_1_evaluations": event_type_counts["fidelity_evaluation_completed"],
        "verification_attempts": len(verification_reports),
        "release_pass_candidates": report_status_counts["pass"],
        "release_fail_candidates": report_status_counts["fail"],
        "release_unknown_candidates": report_status_counts["unknown"],
        "release_not_modeled_candidates": report_status_counts["not_modeled"],
        "release_not_evaluated_candidates": len(candidate_ids - reported_candidate_ids),
        "verified_finalists": sum(
            candidate_id != baseline_id and candidate.get("verification_status") == "pass"
            for candidate_id, candidate in candidate_by_identifier.items()
        ),
        "pareto_candidates": len(pareto_candidate_ids),
        "repaired_candidates": repaired_candidates,
    }
    for count_key, expected_count in expected_actual_counts.items():
        if count_key not in actual_counts:
            issues.append(f"manifest.actual_counts.{count_key} is required")
            continue
        count_value = actual_counts[count_key]
        if (
            isinstance(count_value, int)
            and not isinstance(count_value, bool)
            and count_value >= 0
            and count_value != expected_count
        ):
            issues.append(
                f"manifest.actual_counts.{count_key} must equal {expected_count} from stored rows"
            )

    raw_counterfactual_effects = bundle.get("counterfactual_effects")
    raw_causal_chains = bundle.get("causal_chains")
    if not isinstance(raw_counterfactual_effects, list):
        issues.append("counterfactual_effects must be an array")
    if not isinstance(raw_causal_chains, list):
        issues.append("causal_chains must be an array")
    expected_causal_payload_hash = identity_hash(
        {
            "counterfactual_effects": list(as_sequence(raw_counterfactual_effects)),
            "causal_chains": list(as_sequence(raw_causal_chains)),
        },
        prefix="causal-payload",
    )
    if bundle.get("causal_payload_hash") != expected_causal_payload_hash:
        issues.append("causal_payload_hash does not match counterfactual effects and chains")

    counterfactual_by_id: dict[str, Mapping[str, Any]] = {}
    for index, raw_effect in enumerate(as_sequence(raw_counterfactual_effects)):
        effect = as_mapping(raw_effect)
        effect_id = effect.get("effect_id")
        if not isinstance(effect_id, str) or not effect_id:
            issues.append(f"counterfactual_effects[{index}].effect_id is required")
            continue
        if effect_id in counterfactual_by_id:
            issues.append(f"duplicate counterfactual effect_id {effect_id}")
        counterfactual_by_id[effect_id] = effect
        for field in (
            "transformation_group",
            "compared_candidate_id",
            "counterfactual_design_hash",
            "counterfactual_evaluation_hash",
            "benefit_value_semantics",
            "evidence_hash",
        ):
            if not isinstance(effect.get(field), str) or not effect.get(field):
                issues.append(f"counterfactual effect {effect_id}.{field} is required")
        if effect.get("evidence_hash") != effect_id:
            issues.append(f"counterfactual effect {effect_id}.evidence_hash must equal effect_id")
        compared_candidate_id = effect.get("compared_candidate_id")
        if compared_candidate_id not in candidate_ids:
            issues.append(f"counterfactual effect {effect_id} compared candidate does not resolve")
        for field in ("counterfactual_feasible", "reproducible"):
            if not isinstance(effect.get(field), bool):
                issues.append(f"counterfactual effect {effect_id}.{field} must be boolean")
        for field in ("affected_domains", "tradeoffs"):
            if not isinstance(effect.get(field), list) or not all(
                isinstance(item, str) for item in as_sequence(effect.get(field))
            ):
                issues.append(f"counterfactual effect {effect_id}.{field} must be an array")
        for metric_key, raw_delta in as_mapping(effect.get("metric_deltas")).items():
            delta = as_mapping(raw_delta)
            delta_value = delta.get("value")
            if not (
                isinstance(delta_value, (int, float))
                and not isinstance(delta_value, bool)
                and math.isfinite(float(delta_value))
                and isinstance(delta.get("unit"), str)
                and delta.get("unit")
            ):
                issues.append(
                    f"counterfactual effect {effect_id} metric delta {metric_key} is invalid"
                )
        for benefit_key, benefit_value in as_mapping(effect.get("benefit_values")).items():
            if not (
                isinstance(benefit_value, (int, float))
                and not isinstance(benefit_value, bool)
                and math.isfinite(float(benefit_value))
            ):
                issues.append(
                    f"counterfactual effect {effect_id} benefit {benefit_key} is not finite"
                )

    hero_rule_config = as_mapping(manifest.get("hero_selection_rule"))
    expected_hero_rule_hash = (
        identity_hash(hero_rule_config, prefix="hero-rule") if hero_rule_config else None
    )
    discovery_ids: set[str] = set()
    for index, raw_chain in enumerate(as_sequence(raw_causal_chains)):
        chain = as_mapping(raw_chain)
        discovery_id = chain.get("discovery_id")
        if not isinstance(discovery_id, str) or not discovery_id:
            issues.append(f"causal_chains[{index}].discovery_id is required")
            discovery_id = f"index-{index}"
        elif discovery_id in discovery_ids:
            issues.append(f"duplicate causal discovery_id {discovery_id}")
        discovery_ids.add(discovery_id)
        chain_baseline_id = chain.get("baseline_candidate_id", baseline_id)
        chain_candidate_id = chain.get("candidate_id")
        if chain_baseline_id not in candidate_ids:
            issues.append(f"causal chain {discovery_id} baseline candidate does not resolve")
        if chain_candidate_id not in candidate_ids:
            issues.append(f"causal chain {discovery_id} candidate does not resolve")
        score = chain.get("score")
        if not (
            isinstance(score, (int, float))
            and not isinstance(score, bool)
            and math.isfinite(float(score))
        ):
            issues.append(f"causal chain {discovery_id}.score must be finite")
        if not isinstance(chain.get("rule_hash"), str) or not chain.get("rule_hash"):
            issues.append(f"causal chain {discovery_id}.rule_hash is required")
        if not as_mapping(chain.get("rule_config")):
            issues.append(f"causal chain {discovery_id}.rule_config is required")
        if expected_hero_rule_hash is not None:
            if chain.get("rule_config") != hero_rule_config:
                issues.append(
                    f"causal chain {discovery_id}.rule_config contradicts manifest.hero_selection_rule"
                )
            if chain.get("rule_hash") != expected_hero_rule_hash:
                issues.append(
                    f"causal chain {discovery_id}.rule_hash contradicts manifest.hero_selection_rule"
                )
            expected_discovery_id = identity_hash(
                {"candidate": chain_candidate_id, "rule": expected_hero_rule_hash},
                prefix="discovery",
            )
            if discovery_id != expected_discovery_id:
                issues.append(
                    f"causal chain {discovery_id}.discovery_id contradicts candidate and rule"
                )
        for component, component_value in as_mapping(chain.get("score_components")).items():
            if not (
                isinstance(component_value, (int, float))
                and not isinstance(component_value, bool)
                and math.isfinite(float(component_value))
            ):
                issues.append(
                    f"causal chain {discovery_id} score component {component} is not finite"
                )
        node_ids: set[str] = set()
        node_hashes: list[str] = []
        for node_index, raw_node in enumerate(as_sequence(chain.get("nodes"))):
            node = as_mapping(raw_node)
            node_id = node.get("id")
            if not isinstance(node_id, str) or not node_id:
                issues.append(f"causal chain {discovery_id} node[{node_index}].id is required")
                continue
            if node_id in node_ids:
                issues.append(f"causal chain {discovery_id} contains duplicate node {node_id}")
            node_ids.add(node_id)
            evidence_hash = node.get("evidence_hash")
            if not isinstance(evidence_hash, str) or not evidence_hash:
                issues.append(
                    f"causal chain {discovery_id} node {node_id}.evidence_hash is required"
                )
            else:
                node_hashes.append(evidence_hash)
        edge_hashes: list[str] = []
        for edge_index, raw_edge in enumerate(as_sequence(chain.get("edges"))):
            edge = as_mapping(raw_edge)
            source_id = edge.get("source")
            target_id = edge.get("target")
            if source_id not in node_ids or target_id not in node_ids:
                issues.append(
                    f"causal chain {discovery_id} edge[{edge_index}] "
                    "does not resolve to stored nodes"
                )
            if not isinstance(edge.get("type"), str) or not edge.get("type"):
                issues.append(f"causal chain {discovery_id} edge[{edge_index}].type is required")
            evidence_hash = edge.get("evidence_hash")
            if not isinstance(evidence_hash, str) or not evidence_hash:
                issues.append(
                    f"causal chain {discovery_id} edge[{edge_index}].evidence_hash is required"
                )
            else:
                edge_hashes.append(evidence_hash)
        effect_id = chain.get("counterfactual_effect_id")
        if not isinstance(chain.get("qualifies"), bool) and not isinstance(
            chain.get("qualified"), bool
        ):
            issues.append(f"causal chain {discovery_id}.qualifies must be boolean")
        qualifies = chain.get("qualified") is True or chain.get("qualifies") is True
        if qualifies and (not isinstance(effect_id, str) or not effect_id):
            issues.append(
                f"causal chain {discovery_id} qualifying discovery requires a counterfactual effect"
            )
        if effect_id is not None:
            linked_effect = counterfactual_by_id.get(str(effect_id))
            if linked_effect is None:
                issues.append(
                    f"causal chain {discovery_id} counterfactual effect "
                    f"{effect_id} does not resolve"
                )
            else:
                if linked_effect.get("compared_candidate_id") != chain_candidate_id:
                    issues.append(
                        f"causal chain {discovery_id} candidate contradicts effect {effect_id}"
                    )
                effect_hash = linked_effect.get("evidence_hash")
                if any(value != effect_hash for value in [*node_hashes, *edge_hashes]):
                    issues.append(
                        f"causal chain {discovery_id} evidence hashes contradict effect {effect_id}"
                    )
        geometry_hash = chain.get("candidate_geometry_artifact_hash")
        if qualifies:
            chain_candidate = candidate_by_identifier.get(str(chain_candidate_id))
            geometry = as_mapping(chain_candidate.get("geometry")) if chain_candidate else {}
            declared_geometry_hashes = {
                value
                for value in (
                    geometry.get("sha256"),
                    geometry.get("artifact_hash"),
                    as_mapping(geometry.get("browser_asset")).get("sha256"),
                )
                if isinstance(value, str) and value
            }
            if chain_candidate_id != selected_id:
                issues.append(f"causal chain {discovery_id} qualifying candidate must be selected")
            if chain_candidate is None or chain_candidate.get("verification_status") != "pass":
                issues.append(
                    f"causal chain {discovery_id} qualifying candidate must be pass verified"
                )
            if not isinstance(geometry_hash, str) or geometry_hash not in declared_geometry_hashes:
                issues.append(
                    f"causal chain {discovery_id} qualifying discovery requires a resolving "
                    "candidate geometry artifact hash"
                )
        elif (
            score != 0
            or effect_id is not None
            or geometry_hash is not None
            or bool(node_ids)
            or bool(as_sequence(chain.get("edges")))
            or bool(as_mapping(chain.get("score_components")))
        ):
            issues.append(
                f"causal chain {discovery_id} unqualified result must not expose hero evidence"
            )

    known_claim_artifacts = evidence_ids | {
        artifact_hash
        for item in evidence_by_id.values()
        if isinstance((artifact_hash := item.get("artifact_hash")), str) and artifact_hash
    }
    known_claim_artifacts |= verification_hashes
    known_claim_artifacts |= {
        verifier_hash
        for candidate in candidate_by_identifier.values()
        if isinstance((verifier_hash := candidate.get("verification_artifact_hash")), str)
        and verifier_hash
    }

    claim_ids: set[str] = set()
    for index, raw_claim in enumerate(as_sequence(bundle.get("claims"))):
        claim = as_mapping(raw_claim)
        claim_id = claim.get("claim_id")
        if not isinstance(claim_id, str) or not claim_id:
            issues.append(f"claims[{index}].claim_id is required")
        elif claim_id in claim_ids:
            issues.append(f"duplicate claim_id {claim_id}")
        else:
            claim_ids.add(claim_id)
        for field in (
            "statement",
            "metric",
            "model_scope",
            "fidelity",
            "evaluator",
            "verification_status",
        ):
            if not isinstance(claim.get(field), str) or not claim.get(field):
                issues.append(f"claims[{index}].{field} is required")
        baseline_claim_id = claim.get("baseline_candidate")
        comparison_claim_id = claim.get("comparison_candidate")
        baseline_claim = candidate_by_identifier.get(str(baseline_claim_id))
        comparison_claim = candidate_by_identifier.get(str(comparison_claim_id))
        if baseline_claim is None:
            issues.append(f"claims[{index}].baseline_candidate does not resolve")
        if comparison_claim is None:
            issues.append(f"claims[{index}].comparison_candidate does not resolve")
        if claim.get("verification_status") != "pass":
            issues.append(f"claims[{index}].verification_status must be pass")
        if baseline_claim is not None and baseline_claim.get("verification_status") != "pass":
            issues.append(f"claims[{index}] baseline candidate must have pass verification")
        if comparison_claim is not None and comparison_claim.get("verification_status") != "pass":
            issues.append(f"claims[{index}] comparison candidate must have pass verification")
        artifacts = claim.get("artifacts")
        source_inputs = claim.get("source_inputs")
        claim_metric_key = claim.get("metric")
        for role, claim_candidate in (
            ("baseline", baseline_claim),
            ("comparison", comparison_claim),
        ):
            if claim_candidate is None:
                continue
            verifier_hash = claim_candidate.get("verification_artifact_hash")
            if not isinstance(verifier_hash, str) or not verifier_hash:
                issues.append(
                    f"claims[{index}] {role} candidate verification artifact hash is required"
                )
            elif not isinstance(artifacts, list) or verifier_hash not in artifacts:
                issues.append(
                    f"claims[{index}] artifacts must include the {role} candidate "
                    "verification artifact hash"
                )
            if isinstance(claim_metric_key, str):
                metric_evidence_id = as_mapping(
                    as_mapping(claim_candidate.get("metrics")).get(claim_metric_key)
                ).get("evidence_id")
                if (
                    isinstance(metric_evidence_id, str)
                    and metric_evidence_id
                    and (not isinstance(artifacts, list) or metric_evidence_id not in artifacts)
                ):
                    issues.append(
                        f"claims[{index}] artifacts must include the {role} metric evidence_id"
                    )
            design_hash = claim_candidate.get("design_hash")
            if not isinstance(design_hash, str) or not design_hash:
                issues.append(f"claims[{index}] {role} candidate design_hash is required")
            elif not isinstance(source_inputs, list) or design_hash not in source_inputs:
                issues.append(
                    f"claims[{index}] source_inputs must include the {role} candidate design_hash"
                )
        source_hash = source.get("source_hash")
        if not isinstance(source_inputs, list) or source_hash not in source_inputs:
            issues.append(f"claims[{index}] source_inputs must include source.source_hash")
        absolute = claim.get("absolute_value")
        claim_unit = claim.get("unit") or as_mapping(absolute).get("unit")
        absolute_unit = as_mapping(absolute).get("unit")
        if isinstance(absolute, Mapping) and absolute_unit != claim_unit:
            issues.append(f"claims[{index}].absolute_value unit must equal the claim unit")
        claim_metrics: dict[str, Mapping[str, Any]] = {}
        for role, claim_candidate in (
            ("baseline", baseline_claim),
            ("comparison", comparison_claim),
        ):
            if (
                claim_candidate is not None
                and isinstance(claim_metric_key, str)
                and claim_metric_key not in as_mapping(claim_candidate.get("metrics"))
            ):
                issues.append(f"claims[{index}] metric {claim_metric_key} is absent from {role}")
            elif claim_candidate is not None and isinstance(claim_metric_key, str):
                metric = as_mapping(
                    as_mapping(claim_candidate.get("metrics")).get(claim_metric_key)
                )
                claim_metrics[role] = metric
                if isinstance(claim_unit, str) and metric.get("unit") != claim_unit:
                    issues.append(f"claims[{index}] unit contradicts the {role} metric row")
        baseline_metric = claim_metrics.get("baseline")
        comparison_metric = claim_metrics.get("comparison")
        if baseline_metric is not None and comparison_metric is not None:
            if baseline_metric.get("model_scope") != comparison_metric.get("model_scope"):
                issues.append(
                    f"claims[{index}] baseline and comparison metric model_scope values "
                    "are incompatible"
                )
            if claim.get("model_scope") != comparison_metric.get("model_scope"):
                issues.append(
                    f"claims[{index}].model_scope must equal the comparison metric model_scope"
                )
            if claim.get("fidelity") != comparison_metric.get("fidelity"):
                issues.append(f"claims[{index}].fidelity must equal the comparison metric fidelity")
            if claim.get("uncertainty") != comparison_metric.get("uncertainty"):
                issues.append(
                    f"claims[{index}].uncertainty must equal the comparison metric uncertainty"
                )
            baseline_uncertainty = _uncertainty_contract(baseline_metric.get("uncertainty"))
            comparison_uncertainty = _uncertainty_contract(comparison_metric.get("uncertainty"))
            if (
                baseline_uncertainty[0] != "absent"
                and comparison_uncertainty[0] != "absent"
                and baseline_uncertainty != comparison_uncertainty
            ):
                issues.append(
                    f"claims[{index}] baseline and comparison metric uncertainty values "
                    "are incompatible"
                )
            comparison_evidence_id = comparison_metric.get("evidence_id")
            comparison_evidence = evidence_by_id.get(str(comparison_evidence_id))
            if comparison_evidence is None or claim.get("evaluator") != comparison_evidence.get(
                "evaluator"
            ):
                issues.append(
                    f"claims[{index}].evaluator must equal the comparison metric bound "
                    "evidence evaluator"
                )
        absolute_number = _finite_stored_number(absolute)
        if absolute_number is None:
            issues.append(f"claims[{index}].absolute_value must be finite")
        if not isinstance(claim_unit, str) or not claim_unit:
            issues.append(f"claims[{index}].unit is required")
        if claim.get("verification_status") == "pass":
            baseline_number = _finite_stored_number(claim_metrics.get("baseline", {}).get("value"))
            comparison_number = _finite_stored_number(
                claim_metrics.get("comparison", {}).get("value")
            )
            if (
                absolute_number is not None
                and baseline_number is not None
                and comparison_number is not None
            ):
                expected_delta = comparison_number - baseline_number
                if not math.isclose(
                    absolute_number,
                    expected_delta,
                    rel_tol=_CLAIM_PRESENTATION_REL_TOLERANCE,
                    abs_tol=_CLAIM_PRESENTATION_ABS_TOLERANCE,
                ):
                    issues.append(
                        f"claims[{index}].absolute_value must equal the comparison metric "
                        "minus the baseline metric"
                    )
                relative = claim.get("relative_value")
                if baseline_number == 0.0:
                    if relative is not None:
                        issues.append(
                            f"claims[{index}].relative_value must be absent when the "
                            "baseline metric is zero"
                        )
                else:
                    relative_number = _finite_stored_number(relative)
                    if relative_number is None:
                        issues.append(
                            f"claims[{index}].relative_value must be finite for a "
                            "non-zero baseline metric"
                        )
                    else:
                        relative_unit = as_mapping(relative).get("unit")
                        if isinstance(relative, Mapping) and relative_unit != "1":
                            issues.append(f"claims[{index}].relative_value unit must be 1")
                        expected_relative = expected_delta / baseline_number
                        if not math.isclose(
                            relative_number,
                            expected_relative,
                            rel_tol=_CLAIM_PRESENTATION_REL_TOLERANCE,
                            abs_tol=_CLAIM_PRESENTATION_ABS_TOLERANCE,
                        ):
                            issues.append(
                                f"claims[{index}].relative_value must equal the absolute "
                                "delta divided by the baseline metric"
                            )
        for field in ("source_inputs", "artifacts", "limitations"):
            claim_list_value = claim.get(field)
            if not isinstance(claim_list_value, list) or not any(
                isinstance(item, str) and item for item in claim_list_value
            ):
                issues.append(f"claims[{index}].{field} is required")
        if isinstance(artifacts, list):
            for artifact in artifacts:
                if isinstance(artifact, str) and artifact not in known_claim_artifacts:
                    issues.append(
                        f"claims[{index}] artifact {artifact} does not resolve to a stored artifact"
                    )
        locations = (
            claim.get("report_locations")
            or claim.get("ui_locations")
            or claim.get("report_ui_locations")
        )
        if not isinstance(locations, list) or not any(
            isinstance(item, str) and item for item in locations
        ):
            issues.append(f"claims[{index}].report/UI locations are required")
    if issues:
        raise ReportDataError("Portable report bundle rejected: " + "; ".join(issues))
    bundle["manifest"] = dict(manifest)
    bundle["source"] = dict(source)
    return bundle


def candidates(bundle: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [as_mapping(item) for item in as_sequence(bundle.get("candidates"))]


def candidate_by_id(bundle: Mapping[str, Any], candidate_id: Any) -> Mapping[str, Any] | None:
    if not isinstance(candidate_id, str):
        return None
    return next(
        (item for item in candidates(bundle) if item.get("candidate_id") == candidate_id),
        None,
    )


def selected_candidate(bundle: Mapping[str, Any]) -> Mapping[str, Any] | None:
    return candidate_by_id(bundle, bundle.get("selected_candidate_id"))


def baseline_candidate(bundle: Mapping[str, Any]) -> Mapping[str, Any] | None:
    return candidate_by_id(bundle, bundle.get("baseline_candidate_id"))


def metric_entries(candidate: Mapping[str, Any] | None) -> list[tuple[str, Mapping[str, Any]]]:
    if candidate is None:
        return []
    return [(key, as_mapping(value)) for key, value in as_mapping(candidate.get("metrics")).items()]


def format_number(value: Any) -> str:
    if isinstance(value, Mapping):
        value = value.get("value")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return "Unavailable"
    number = float(value)
    if number != 0 and (abs(number) >= 1_000_000 or abs(number) < 0.001):
        return f"{number:.3e}"
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,.3f}".rstrip("0").rstrip(".")


def format_metric(metric: Mapping[str, Any]) -> str:
    return f"{format_number(metric.get('value'))} {text(metric.get('unit'), '')}".strip()


def format_quantity(value: Any, fallback_unit: str = "") -> str:
    if isinstance(value, Mapping):
        unit = text(value.get("unit"), fallback_unit)
        return f"{format_number(value)} {unit}".strip()
    return f"{format_number(value)} {fallback_unit}".strip()


def claim_display_statement(bundle: Mapping[str, Any], claim: Mapping[str, Any]) -> str:
    """Build authoritative claim prose from the validated stored metric rows."""

    metric_key = claim.get("metric")
    baseline = candidate_by_id(bundle, claim.get("baseline_candidate"))
    comparison = candidate_by_id(bundle, claim.get("comparison_candidate"))
    if not isinstance(metric_key, str) or baseline is None or comparison is None:
        return "Validated metric comparison unavailable - not stored in this run."
    before = as_mapping(as_mapping(baseline.get("metrics")).get(metric_key))
    after = as_mapping(as_mapping(comparison.get("metrics")).get(metric_key))
    before_number = _finite_stored_number(before.get("value"))
    after_number = _finite_stored_number(after.get("value"))
    if before_number is None or after_number is None or before.get("unit") != after.get("unit"):
        return "Validated metric comparison unavailable - not stored in this run."
    delta = after_number - before_number
    unit = text(before.get("unit"), "")
    relative = (
        f"; relative delta {format_number(delta / before_number)}"
        if before_number != 0.0
        else "; relative delta unavailable for zero baseline"
    )
    label = text(after.get("label"), text(before.get("label"), metric_key.replace("_", " ")))
    scope = text(after.get("model_scope"), "Model scope unavailable")
    return (
        f"{label}: baseline {format_number(before.get('value'))} {unit}; comparison "
        f"{format_number(after.get('value'))} {unit}; absolute delta {format_number(delta)} "
        f"{unit}{relative}. Model scope: {scope}."
    )


def _stored_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def _labeled_stored_lines(label: str, value: Any) -> list[str]:
    unavailable = f"{label}: Unavailable - not stored in this run."
    if value is None or value == {} or value == [] or value == () or value == "":
        return [unavailable]
    if isinstance(value, Mapping):
        return [f"{label}.{key}: {_stored_json(item)}" for key, item in sorted(value.items())]
    if isinstance(value, (list, tuple)):
        return [f"{label}[{index}]: {_stored_json(item)}" for index, item in enumerate(value)]
    return [f"{label}: {_stored_json(value)}"]


def technical_evidence_sections(
    bundle: Mapping[str, Any],
) -> list[tuple[str, list[str]]]:
    """Return appendix sections derived only from stored portable-bundle fields."""

    manifest = as_mapping(bundle.get("manifest"))
    source = as_mapping(bundle.get("source"))
    observations = as_mapping(source.get("observations"))
    candidate_rows = candidates(bundle)
    evidence_rows = [as_mapping(item) for item in as_sequence(bundle.get("evidence"))]
    reports = [as_mapping(item) for item in as_sequence(bundle.get("verification_reports"))]

    source_lines = [
        "Source manifest: "
        f"schema={text(source.get('schema_version'))}; hash={text(source.get('source_hash'))}; "
        f"kind={text(source.get('source_kind'))}; status={text(source.get('status'))}; "
        f"qualification={text(source.get('optimization_qualification'))}.",
        "Provenance: "
        f"attribution={text(source.get('attribution'))}; boundary={text(source.get('source_boundary'))}; "
        f"publisher={text(source.get('publisher'))}; access_date={text(source.get('access_date'))}.",
    ]
    source_lines.extend(
        _labeled_stored_lines("Import/source federation", source.get("source_federation"))
    )
    source_lines.extend(
        _labeled_stored_lines("Detailed source evidence", source.get("detailed_evidence"))
    )
    source_lines.extend(
        _labeled_stored_lines("Packaged provenance artifact", source.get("packaged_artifacts"))
    )
    source_lines.extend(
        _labeled_stored_lines("Semantic reconstruction/source observation", observations)
    )

    intent_values = {
        key: value
        for key, value in observations.items()
        if any(token in str(key).lower() for token in ("intent", "eligib", "lock", "system"))
    }
    intent_lines = _labeled_stored_lines("Architectural intent observation", intent_values)
    intent_lines.extend(
        _labeled_stored_lines("Protected architecture", source.get("protected_architecture"))
    )
    design_variables = (
        bundle.get("design_variables")
        or source.get("design_variables")
        or observations.get("design_variables")
    )
    intent_lines.extend(_labeled_stored_lines("Design variables", design_variables))

    transformation_lines: list[str] = []
    for candidate in candidate_rows:
        candidate_id = text(candidate.get("candidate_id"))
        transformations = as_sequence(candidate.get("transformations"))
        if not transformations:
            transformation_lines.append(
                f"Candidate {candidate_id} transformations: none stored for this row."
            )
        for transformation in transformations:
            transformation_lines.append(
                f"Candidate {candidate_id} transformation: {_stored_json(transformation)}"
            )
    if not transformation_lines:
        transformation_lines.append("Transformation grammar: Unavailable - not stored in this run.")
    constraint_lines: list[str] = []
    for evidence in evidence_rows:
        for binding in stored_evidence_bindings(evidence):
            if binding.get("kind") == "constraint":
                constraint_lines.append(
                    f"Constraint {text(binding.get('key'))} on {text(binding.get('candidate_id'))}: "
                    f"status={text(binding.get('status'))}; unit={text(binding.get('unit'))}; "
                    f"evidence={text(evidence.get('evidence_id'))}."
                )
    transformation_lines.extend(
        constraint_lines or ["Constraint records: Unavailable - not stored in this run."]
    )

    evaluator_lines: list[str] = []
    for evidence in evidence_rows:
        evaluator_lines.append(
            f"Evidence {text(evidence.get('evidence_id'))}: evaluator={text(evidence.get('evaluator'))}; "
            f"version={text(evidence.get('solver_version'), text(evidence.get('evaluator_version')))}; "
            f"fidelity={text(evidence.get('fidelity'))}; equation/formula={text(evidence.get('formula'))}; "
            f"inputs/settings={_stored_json(evidence.get('inputs', evidence.get('input_values')))}; "
            f"assumptions={_stored_json(evidence.get('assumptions'))}; "
            f"validity_domain={_stored_json(evidence.get('validity_domain'))}; "
            f"reference/source={text(evidence.get('source'))}; residuals={_stored_json(evidence.get('residuals'))}."
        )
    if not evaluator_lines:
        evaluator_lines.append(
            "Evaluator equations, references, and settings: Unavailable - not stored in this run."
        )

    fidelity_lines = [
        f"Run profile: {text(manifest.get('profile'))}.",
        f"Candidate fidelities: {_stored_json({text(row.get('candidate_id')): row.get('fidelity') for row in candidate_rows})}.",
    ]
    fidelity_lines.extend(_labeled_stored_lines("Fidelity budget", manifest.get("fidelity_budget")))
    fidelity_lines.extend(
        _labeled_stored_lines("Search capability definition", manifest.get("search_capabilities"))
    )
    fidelity_lines.extend(
        _labeled_stored_lines("Promotion/selection rule", manifest.get("selection_rule"))
    )
    fidelity_lines.extend(
        _labeled_stored_lines("Hero selection rule", manifest.get("hero_selection_rule"))
    )
    promotion_events = [
        event
        for event in (as_mapping(item) for item in as_sequence(bundle.get("events")))
        if event.get("type") == "candidate_promoted"
    ]
    fidelity_lines.extend(_labeled_stored_lines("Promotion event", promotion_events))
    fidelity_lines.extend(
        _labeled_stored_lines("Pareto candidate ID", bundle.get("pareto_candidate_ids"))
    )

    verification_lines: list[str] = []
    obligation_rows: list[Mapping[str, Any]] = []
    for report in reports:
        verification_lines.append(
            f"Verification report {text(report.get('candidate_id'))}: status={text(report.get('status'))}; "
            f"class={text(report.get('verification_class'))}; verifier={text(report.get('verifier_version'))}; "
            f"candidate_hash={text(report.get('candidate_hash'))}; exchange_hash={text(report.get('exchange_hash'))}; "
            f"artifact_hash={text(report.get('artifact_hash'))}; recomputed_metrics={_stored_json(report.get('recomputed_metrics'))}; "
            f"relative_differences={_stored_json(report.get('relative_differences'))}."
        )
        obligation_rows.extend(as_mapping(item) for item in as_sequence(report.get("obligations")))
    categories = {
        "Structural obligations/residuals": ("structur", "equilibrium", "deflection"),
        "Network conservation obligations/residuals": ("conservation", "continuity", "network"),
        "Collision/clearance obligations/residuals": ("collision", "clearance", "geometry"),
        "Quantity reconciliation obligations/residuals": (
            "metric_reconciliation",
            "quantity",
            "factor_coverage",
        ),
    }
    for category, tokens in categories.items():
        matches = [
            obligation
            for obligation in obligation_rows
            if any(token in text(obligation.get("key"), "").lower() for token in tokens)
        ]
        if matches:
            verification_lines.extend(
                f"{category}: {_stored_json(obligation)}" for obligation in matches
            )
        else:
            verification_lines.append(f"{category}: Unavailable - not stored in this run.")
    if not reports:
        verification_lines.insert(0, "Verification reports: Unavailable - not stored in this run.")

    cost_carbon_lines: list[str] = []
    for candidate in candidate_rows:
        for metric_key, metric in as_mapping(candidate.get("metrics")).items():
            if any(token in str(metric_key).lower() for token in ("cost", "carbon", "coverage")):
                cost_carbon_lines.append(
                    f"Candidate {text(candidate.get('candidate_id'))} metric {metric_key}: "
                    f"{format_quantity(as_mapping(metric))}; evidence={text(as_mapping(metric).get('evidence_id'))}."
                )
    for evidence in evidence_rows:
        searchable = _stored_json(evidence).lower()
        if "cost" in searchable or "carbon" in searchable or "factor" in searchable:
            cost_carbon_lines.append(
                f"Cost/carbon source evidence {text(evidence.get('evidence_id'))}: "
                f"source={text(evidence.get('source'))}; formula={text(evidence.get('formula'))}; "
                f"inputs={_stored_json(evidence.get('inputs', evidence.get('input_values')))}; "
                f"assumptions={_stored_json(evidence.get('assumptions'))}."
            )
    if not cost_carbon_lines:
        cost_carbon_lines.append(
            "Cost/carbon coverage and sources: Unavailable - not stored in this run."
        )

    adversarial = bundle.get("adversarial_scenarios")
    adversarial_lines = _labeled_stored_lines("Adversarial scenario result", adversarial)
    adversarial_text = _stored_json(adversarial).lower()
    if not any(
        token in adversarial_text for token in ("bound", "seed", "distribution", "assumption")
    ):
        adversarial_lines.insert(
            0,
            "Adversarial uncertainty assumptions (bounds/seed/distribution): "
            "Unavailable - not stored in this run.",
        )

    counterfactual_lines: list[str] = []
    effects_by_id = {
        text(effect.get("effect_id"), ""): effect
        for effect in (
            as_mapping(item) for item in as_sequence(bundle.get("counterfactual_effects"))
        )
    }
    for chain in (as_mapping(item) for item in as_sequence(bundle.get("causal_chains"))):
        effect_id = text(chain.get("counterfactual_effect_id"), "")
        effect = effects_by_id.get(effect_id, {})
        counterfactual_lines.append(
            f"Counterfactual effect {effect_id or 'Unavailable'}: design_hash={text(effect.get('counterfactual_design_hash'))}; "
            f"evaluation_hash={text(effect.get('counterfactual_evaluation_hash'))}; evidence_hash={text(effect.get('evidence_hash'))}; "
            f"rule_hash={text(chain.get('rule_hash'))}; rule={_stored_json(chain.get('rule_config'))}; "
            f"score={_stored_json(chain.get('score'))}; score_components={_stored_json(chain.get('score_components'))}; "
            f"metric_deltas={_stored_json(effect.get('metric_deltas'))}; tradeoffs={_stored_json(effect.get('tradeoffs'))}."
        )
    if not counterfactual_lines:
        counterfactual_lines.append("Counterfactual effects: Unavailable - not stored in this run.")

    validation_lines = _labeled_stored_lines(
        "Benchmark validation", bundle.get("benchmark_validation")
    )
    ablation = (
        bundle.get("ablation_results") or bundle.get("ablation_summary") or bundle.get("ablations")
    )
    validation_lines.extend(_labeled_stored_lines("Ablation results", ablation))
    if ablation is None:
        validation_lines.append(
            "Ablation capability declarations are not ablation results for this run."
        )

    reproduction_lines = _labeled_stored_lines(
        "Reproduction command/identity", bundle.get("reproduction")
    )
    reproduction_lines.extend(
        _labeled_stored_lines("Artifact inventory", bundle.get("artifact_inventory"))
    )
    reproduction_lines.extend(
        _labeled_stored_lines("Packaged source artifact", source.get("packaged_artifacts"))
    )
    reproduction_lines.extend(
        f"Evidence artifact {text(item.get('evidence_id'))}: hash={text(item.get('artifact_hash'))}."
        for item in evidence_rows
    )
    reproduction_lines.extend(
        f"Verification artifact {text(item.get('candidate_id'))}: path={text(item.get('path'))}; "
        f"hash={text(item.get('artifact_hash'))}."
        for item in reports
    )

    limitation_lines = [
        f"Source limitation: {item}" for item in string_list(source.get("limitations"))
    ]
    limitation_lines.extend(
        f"Unmodeled discipline: {item}" for item in string_list(source.get("unmodeled_disciplines"))
    )
    for report in reports:
        limitation_lines.extend(
            f"Verification limitation ({text(report.get('candidate_id'))}): {item}"
            for item in string_list(report.get("limitations"))
        )
    for claim in (as_mapping(item) for item in as_sequence(bundle.get("claims"))):
        limitation_lines.extend(
            f"Claim limitation ({text(claim.get('claim_id'))}): {item}"
            for item in string_list(claim.get("limitations"))
        )
    for capability, raw_definition in as_mapping(manifest.get("search_capabilities")).items():
        definition = as_mapping(raw_definition)
        if definition.get("supported") is False:
            limitation_lines.append(
                f"Unsupported capability {capability}: {text(definition.get('description'))}"
            )
    if not limitation_lines:
        limitation_lines.append(
            "Structured unresolved limitations: Unavailable - not stored in this run."
        )

    return [
        ("Source manifest, import, provenance, and semantic reconstruction", source_lines),
        ("Architectural intent and design variables", intent_lines),
        ("Transformation grammar and constraint records", transformation_lines),
        ("Evaluator equations, references, and settings", evaluator_lines),
        ("Fidelity, search capabilities, promotion, and Pareto method", fidelity_lines),
        ("Verification obligations and residuals", verification_lines),
        ("Cost/carbon coverage and sources", cost_carbon_lines),
        ("Adversarial uncertainty assumptions and results", adversarial_lines),
        ("Counterfactual identity, rules, scores, deltas, and tradeoffs", counterfactual_lines),
        ("Benchmark and ablation evidence", validation_lines),
        ("Reproduction commands and artifact index", reproduction_lines),
        ("Structured unresolved limitations", limitation_lines),
    ]


def format_uncertainty(value: Any) -> str:
    if isinstance(value, str) and value:
        return value
    if not isinstance(value, Mapping):
        return "Not quantified"
    p10 = as_mapping(value.get("p10"))
    p90 = as_mapping(value.get("p90"))
    if p10 and p90:
        return f"P10 {format_quantity(p10)} to P90 {format_quantity(p90)}"
    lower = value.get("lower")
    upper = value.get("upper")
    if isinstance(lower, (int, float)) and isinstance(upper, (int, float)):
        return f"{format_number(lower)} to {format_number(upper)}"
    return "Not quantified"


def status_counts(bundle: Mapping[str, Any]) -> Counter[str]:
    return Counter(text(item.get("status"), "unknown") for item in candidates(bundle))


def event_counts(bundle: Mapping[str, Any]) -> Counter[str]:
    return Counter(
        text(as_mapping(item).get("type"), "unknown_event")
        for item in as_sequence(bundle.get("events"))
    )


def verification_failure_count(bundle: Mapping[str, Any]) -> int:
    """Count unique failed candidates without adding their status row and event twice."""

    failed_ids = {
        text(item.get("candidate_id"))
        for item in candidates(bundle)
        if text(item.get("status"), "unknown") == "verification_failed"
    }
    unidentified_events = 0
    for raw in as_sequence(bundle.get("events")):
        event = as_mapping(raw)
        if text(event.get("type"), "unknown_event") != "verification_failed":
            continue
        candidate_id = event.get("candidate_id")
        if isinstance(candidate_id, str) and candidate_id:
            failed_ids.add(candidate_id)
        else:
            unidentified_events += 1
    return len(failed_ids) + unidentified_events


def html_text(value: Any) -> str:
    return escape(str(value), quote=True)


def string_list(value: Any) -> list[str]:
    return [item for item in as_sequence(value) if isinstance(item, str)]


def first_metric_keys(bundle: Mapping[str, Any], limit: int = 2) -> list[str]:
    seen: dict[str, int] = {}
    unsupported: set[str] = set()
    for candidate in candidates(bundle):
        for key, raw_metric in as_mapping(candidate.get("metrics")).items():
            seen[key] = seen.get(key, 0) + 1
            metric = as_mapping(raw_metric)
            disclosure = (
                text(metric.get("model_scope"), "") + " " + text(metric.get("label"), key)
            ).lower()
            if "unsupported" in disclosure:
                unsupported.add(key)
    preferred = [
        key
        for key in (
            "annual_distribution_energy",
            "distribution_energy",
            "usable_area",
            "ventilation_route_length",
            "penetration_count",
            "pump_energy",
            "fan_energy",
            "feeder_loss_energy",
        )
        if key in seen and key not in unsupported
    ]
    supported_remaining = [key for key in seen if key not in preferred and key not in unsupported]
    unsupported_remaining = [key for key in seen if key in unsupported]
    return (preferred + supported_remaining + unsupported_remaining)[:limit]


def plot_points(
    bundle: Mapping[str, Any],
    x_key: str,
    y_key: str,
    width: float,
    height: float,
) -> list[dict[str, Any]]:
    margin_left, margin_right, margin_top, margin_bottom = 54.0, 20.0, 20.0, 42.0
    eligible: list[tuple[Mapping[str, Any], float, float]] = []
    for candidate in candidates(bundle):
        metrics = as_mapping(candidate.get("metrics"))
        x_metric = as_mapping(metrics.get(x_key))
        y_metric = as_mapping(metrics.get(y_key))
        x_value, y_value = x_metric.get("value"), y_metric.get("value")
        if isinstance(x_value, (int, float)) and isinstance(y_value, (int, float)):
            eligible.append((candidate, float(x_value), float(y_value)))
    if not eligible:
        return []
    xs, ys = [item[1] for item in eligible], [item[2] for item in eligible]
    x_min, x_max, y_min, y_max = min(xs), max(xs), min(ys), max(ys)
    x_span, y_span = x_max - x_min or 1.0, y_max - y_min or 1.0
    return [
        {
            "candidate": candidate,
            "x": x_value,
            "y": y_value,
            "px": margin_left + ((x_value - x_min) / x_span) * (width - margin_left - margin_right),
            "py": height
            - margin_bottom
            - ((y_value - y_min) / y_span) * (height - margin_top - margin_bottom),
        }
        for candidate, x_value, y_value in eligible
    ]
