"""Machine-readable and human-readable baseline source audit."""

from __future__ import annotations

import hashlib
import html
import json
from collections import Counter
from pathlib import Path
from typing import Any

from concordia.ingest.acquisition import manifest_payload, verify_file, write_json_atomic
from concordia.ingest.alignment import screen_federation_alignment
from concordia.ingest.contracts import HERO_IFC_FILES, ExtractedFileSpec
from concordia.ingest.ifc_reader import IfcAudit, read_ifc_audit
from concordia.ingest.level_reconciliation import reconcile_levels
from concordia.ingest.source_parameters import derive_service_spine_parameters

SOURCE_LIMITATIONS = (
    "The building was not intended to be constructed.",
    "The models are not flawless and were not thoroughly technically examined.",
    "The structural solution was not calculated or dimensioned in full detail.",
    "Some material and product data is external to IFC.",
    "Finnish classification/property conventions supplement IFC4 coverage.",
    "Proprietary native models may depend on unavailable libraries and Finnish software tools.",
    (
        "No calibrated energy model, contractor-verified cost estimate, or validated schedule "
        "is supplied."
    ),
    "The source is not evidence of code compliance, permit readiness, or stamped engineering.",
)

SANITY_CHECKS: dict[str, dict[str, int]] = {
    "architecture": {
        "IfcBuildingStorey": 10,
        "IfcSpace": 306,
        "IfcWall": 586,
        "IfcColumn": 340,
        "IfcBeam": 71,
        "IfcSlab": 59,
    },
    "structure": {
        "IfcBeam": 85,
        "IfcColumn": 257,
        "IfcSlab": 162,
        "IfcWall": 422,
        "IfcElementAssembly": 995,
    },
    "hvac_plumbing_sprinkler": {
        "IfcBuildingStorey": 8,
        "IfcDistributionSystem": 146,
        "IfcDuctSegment": 4_323,
        "IfcPipeSegment": 17_667,
        "IfcSanitaryTerminal": 141,
        "IfcFireSuppressionTerminal": 1_090,
    },
    "electrical": {
        "IfcBuildingStorey": 7,
        "IfcLightFixture": 1_411,
        "IfcCableCarrierSegment": 1_190,
    },
}


def discover_hero_sources(source_root: Path) -> dict[str, Path]:
    result: dict[str, Path] = {}
    for spec in HERO_IFC_FILES:
        path = source_root / Path(*spec.member.split("/"))
        if not path.exists():
            raise FileNotFoundError(f"missing required hero source: {path}")
        verification = verify_file(
            path,
            expected_size=spec.size,
            expected_sha256=spec.sha256,
        )
        if not verification["verified"]:
            raise ValueError(f"hero source failed hash contract: {path}")
        result[spec.discipline] = path
    return result


def _spec_for_discipline(discipline: str) -> ExtractedFileSpec:
    return next(item for item in HERO_IFC_FILES if item.discipline == discipline)


def _sanity_result(audit: IfcAudit) -> list[dict[str, Any]]:
    checks = []
    for ifc_class, approximate in SANITY_CHECKS.get(audit.discipline, {}).items():
        actual = audit.entity_counts.get(ifc_class, 0)
        delta_fraction = abs(actual - approximate) / max(approximate, 1)
        checks.append(
            {
                "ifc_class": ifc_class,
                "approximate_contract_value": approximate,
                "actual": actual,
                "status": "within_sanity_band" if delta_fraction <= 0.25 else "investigate",
                "note": "Approximate publisher-prompt sanity value; subtype counting may differ.",
            }
        )
    return checks


def build_audit_payload(audits: list[IfcAudit]) -> dict[str, Any]:
    aggregate: Counter[str] = Counter()
    for audit in audits:
        aggregate.update(audit.entity_counts)
    level_reconciliation = reconcile_levels(audits)
    source_parameters = derive_service_spine_parameters(audits)
    alignment = screen_federation_alignment(audits)
    records = []
    for audit in audits:
        record = audit.to_dict()
        record["path"] = _spec_for_discipline(audit.discipline).member
        record["sanity_checks"] = _sanity_result(audit)
        records.append(record)
    parse_gate = all(item.parse_status == "pass" for item in audits)
    payload = manifest_payload("bim4lca_baseline_audit", records)
    payload.update(
        {
            "source_status": "professionally authored multidisciplinary research design",
            "parse_gate": "pass" if parse_gate else "fail",
            "aggregate_entity_counts": dict(sorted(aggregate.items())),
            "level_reconciliation": level_reconciliation,
            "service_spine_source_parameters": source_parameters,
            "federation_alignment": alignment,
            "source_limitations": list(SOURCE_LIMITATIONS),
        }
    )
    refresh_audit_hash(payload)
    return payload


def refresh_audit_hash(payload: dict[str, Any]) -> None:
    payload_without_hash = {
        key: value for key, value in payload.items() if key != "manifest_sha256"
    }
    canonical = json.dumps(
        payload_without_hash,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    payload["manifest_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()


def render_audit_html(payload: dict[str, Any]) -> str:
    rows = []
    for record in payload["records"]:
        rows.append(
            "<tr>"
            f"<td>{html.escape(record['discipline'])}</td>"
            f"<td>{html.escape(record['filename'])}</td>"
            f"<td>{html.escape(record['schema'] or 'unknown')}</td>"
            f"<td>{record['entity_count']:,}</td>"
            f"<td>{len(record['storeys'])}</td>"
            f"<td>{record['length_unit_scale_to_m']!s}</td>"
            f"<td>{sum(record['property_set_counts'].values()):,}</td>"
            f"<td><code>{html.escape(record['sha256'])}</code></td>"
            "</tr>"
        )
    limitations = "".join(f"<li>{html.escape(item)}</li>" for item in payload["source_limitations"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Concordia-Lite baseline audit</title>
<style>body{{font:15px system-ui;max-width:1200px;margin:2rem auto;padding:0 1rem;color:#18202a}}
table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #ccd4dd;padding:.5rem;text-align:left}}
code{{font-size:11px;word-break:break-all}}.status{{font-weight:700}}</style></head>
<body><h1>Nordic BIM4LCA Timber Office - source audit</h1>
<p class="status">Parse gate: {html.escape(payload["parse_gate"])}</p>
<p>This is a professionally authored multidisciplinary research design, not a constructed,
stamped, permit-ready, or fully engineered building.</p>
<table><thead><tr><th>Discipline</th><th>File</th><th>Schema</th><th>Entities</th>
<th>Storeys</th><th>Length scale to m</th><th>Property sets</th><th>SHA-256</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<h2>Required limitations</h2><ul>{limitations}</ul>
<p>Placement alignment: {html.escape(payload["federation_alignment"]["status"])}.
Placement bounds are not a substitute for a triangulated geometry audit.</p>
</body></html>"""


def audit_sources(
    source_root: Path,
    *,
    validate_ifcopenshell: bool = True,
) -> tuple[dict[str, Any], list[IfcAudit]]:
    source_paths = discover_hero_sources(source_root)
    audits = [
        read_ifc_audit(
            path,
            discipline,
            validate_ifcopenshell=validate_ifcopenshell,
        )
        for discipline, path in sorted(source_paths.items())
    ]
    return build_audit_payload(audits), audits


def write_audit_outputs(payload: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(output_dir / "baseline_audit.json", payload)
    (output_dir / "baseline_audit.html").write_text(render_audit_html(payload), encoding="utf-8")
