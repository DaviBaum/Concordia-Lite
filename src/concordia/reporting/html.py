"""Self-contained HTML report renderer."""

# ruff: noqa: E501 - Inline self-contained HTML/CSS intentionally remains literal.

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from .common import (
    alternative_section_labels,
    as_mapping,
    as_sequence,
    baseline_candidate,
    campaign_mechanism_label,
    candidates,
    claim_display_statement,
    event_counts,
    evidence_binding_index,
    first_metric_keys,
    format_metric,
    format_number,
    format_quantity,
    format_uncertainty,
    html_text,
    metric_entries,
    plot_points,
    selected_candidate,
    source_contract_copy,
    status_counts,
    string_list,
    technical_evidence_sections,
    text,
    verification_failure_count,
)


def _list(values: list[str], empty: str = "Not recorded in the portable bundle.") -> str:
    if not values:
        return f'<p class="unavailable">{html_text(empty)}</p>'
    return "<ul>" + "".join(f"<li>{html_text(value)}</li>" for value in values) + "</ul>"


def _capability_table(bundle: Mapping[str, Any]) -> str:
    rows = []
    for raw in as_sequence(bundle.get("layers")):
        layer = as_mapping(raw)
        rows.append(
            f"<tr><td>{html_text(text(layer.get('label'), text(layer.get('id'))))}</td>"
            f'<td><span class="badge badge--{html_text(text(layer.get("capability"), "not_modeled"))}">'
            f"{html_text(text(layer.get('capability'), 'not_modeled').replace('_', ' '))}</span></td></tr>"
        )
    return (
        "".join(rows)
        or '<tr><td colspan="2" class="unavailable">No capability manifest stored.</td></tr>'
    )


def _source_provenance(source: Mapping[str, Any]) -> str:
    source_license = as_mapping(source.get("license"))
    source_urls = as_mapping(source.get("source_urls"))
    modifications = string_list(source.get("modifications"))
    url_rows = [
        f"{key.replace('_', ' ')}: {value}"
        for key, value in source_urls.items()
        if isinstance(value, str) and value
    ]
    return (
        f"<h3>License</h3><p>{html_text(text(source_license.get('spdx')))} - {html_text(text(source_license.get('name')))}</p>"
        f"<h3>Stored source URLs</h3>{_list(url_rows, 'No source URLs stored.')}"
        f"<h3>Declared modifications</h3>{_list(modifications, 'No source modifications declared.')}"
    )


def _metric_table(bundle: Mapping[str, Any]) -> str:
    baseline, selected = baseline_candidate(bundle), selected_candidate(bundle)
    baseline_metrics = dict(metric_entries(baseline))
    selected_metrics = dict(metric_entries(selected))
    keys = list(dict.fromkeys([*baseline_metrics, *selected_metrics]))
    rows = []
    for key in keys:
        before, after = baseline_metrics.get(key), selected_metrics.get(key)
        representative = after or before or {}
        rows.append(
            "<tr>"
            f"<td>{html_text(text(representative.get('label'), key.replace('_', ' ')))}</td>"
            f"<td>{html_text(format_metric(before)) if before else 'Unavailable'}</td>"
            f"<td>{html_text(format_metric(after)) if after else 'No selected finalist'}</td>"
            f"<td>{html_text(text(representative.get('fidelity'), 'unknown'))}</td>"
            f"<td><code>{html_text(text(representative.get('evidence_id'), 'missing'))}</code></td>"
            "</tr>"
        )
    return (
        "".join(rows) or '<tr><td colspan="5" class="unavailable">No metric rows stored.</td></tr>'
    )


def _claim_table(bundle: Mapping[str, Any]) -> str:
    rows = []
    for raw in as_sequence(bundle.get("claims")):
        claim = as_mapping(raw)
        rows.append(
            "<tr>"
            f"<td><code>{html_text(text(claim.get('claim_id')))}</code></td>"
            f"<td>{html_text(claim_display_statement(bundle, claim))}</td>"
            f"<td>{html_text(format_number(claim.get('absolute_value')))} {html_text(text(claim.get('unit'), ''))}</td>"
            f"<td>{html_text(format_uncertainty(claim.get('uncertainty')))}</td>"
            f"<td>{html_text(text(claim.get('verification_status'), 'unknown'))}</td>"
            "</tr>"
        )
    return (
        "".join(rows)
        or '<tr><td colspan="5" class="unavailable">No numerical claims were stored.</td></tr>'
    )


def _technical_evidence_html(bundle: Mapping[str, Any]) -> str:
    return "".join(
        f"<h3>{html_text(title)}</h3>{_list(lines, 'Unavailable - not stored in this run.')}"
        for title, lines in technical_evidence_sections(bundle)
    )


def _status_label(value: Any) -> str:
    status = text(value, "unknown")
    return "analytical Pareto" if status == "pareto" else status.replace("_", " ")


def _evidence_table(bundle: Mapping[str, Any]) -> str:
    bindings_by_evidence = evidence_binding_index(bundle)
    rows: list[str] = []
    for raw in as_sequence(bundle.get("evidence")):
        item = as_mapping(raw)
        evidence_id = text(item.get("evidence_id"))
        bindings = bindings_by_evidence.get(evidence_id, [])
        if not bindings:
            bindings = [
                {
                    "candidate_id": "Unavailable",
                    "kind": "unbound",
                    "key": "No explicit ownership binding",
                    "unit": "Unavailable",
                    "status": "unknown",
                }
            ]
        for binding in bindings:
            rows.append(
                "<tr>"
                f"<td><code>{html_text(evidence_id)}</code></td>"
                f"<td>{html_text(text(binding.get('candidate_id')))}</td>"
                f"<td>{html_text(text(binding.get('kind')))} / {html_text(text(binding.get('key')))}</td>"
                f"<td>{html_text(text(binding.get('unit')))}</td>"
                f"<td>{html_text(text(item.get('evaluator')))} / {html_text(text(item.get('solver_version'), text(item.get('evaluator_version'), 'unknown')))}</td>"
                f"<td>{html_text(text(item.get('fidelity'), 'unknown'))}</td>"
                f"<td>{html_text(text(binding.get('status'), 'unknown'))}</td>"
                f"<td><code>{html_text(text(item.get('artifact_hash')))}</code></td>"
                "</tr>"
            )
    return "".join(rows) or (
        '<tr><td colspan="8" class="unavailable">No evidence records stored.</td></tr>'
    )


def _failure_html(failure: Mapping[str, Any] | None) -> str:
    if failure is None:
        return '<p class="unavailable">No failure-and-repair artifact was stored. No presentation failure was scripted.</p>'
    violations = [as_mapping(item) for item in as_sequence(failure.get("violations"))]
    violation_rows = []
    for violation in violations:
        margin = as_mapping(violation.get("margin"))
        violation_rows.append(
            "<tr>"
            f"<td>{html_text(text(violation.get('key')))}</td>"
            f"<td>{html_text(text(violation.get('status'), 'unknown'))}</td>"
            f"<td>{html_text(format_quantity(margin) if margin else 'Not stored')}</td>"
            f"<td>{html_text(text(violation.get('message'), 'Not stored'))}</td>"
            f"<td>{html_text(text(violation.get('evaluator'), 'Not stored'))}</td>"
            f"<td><code>{html_text(text(violation.get('evidence_id'), 'Not stored'))}</code></td>"
            "</tr>"
        )
    if not violation_rows and isinstance(failure.get("violation"), str):
        violation_rows.append(
            "<tr>"
            f"<td>{html_text(text(failure.get('violation')))}</td><td>fail</td><td>Not stored</td>"
            f"<td>{html_text(text(failure.get('calculation'), 'Not stored'))}</td><td>Not stored</td><td>Not stored</td>"
            "</tr>"
        )
    attempts = [as_mapping(item) for item in as_sequence(failure.get("repair_attempts"))]
    repair_rows = []
    for attempt in attempts:
        deltas = "; ".join(
            f"{key}: {format_quantity(as_mapping(value))}"
            for key, value in as_mapping(attempt.get("metric_deltas")).items()
        )
        repair_rows.append(
            "<tr>"
            f"<td><code>{html_text(text(attempt.get('repaired_child_id')))}</code></td>"
            f"<td>{html_text(text(attempt.get('repair_operator'), 'Not stored'))}</td>"
            f"<td><code>{html_text(text(attempt.get('repair_transformation_id'), 'Not stored'))}</code></td>"
            f"<td>{html_text(text(attempt.get('outcome'), 'Not stored'))}</td>"
            f"<td>{html_text(deltas or 'No metric deltas stored')}</td>"
            f"<td>{html_text('; '.join(string_list(attempt.get('remaining_failure_reasons'))) or 'None stored')}</td>"
            "</tr>"
        )
    if not repair_rows and isinstance(failure.get("repair_child_id"), str):
        repair_rows.append(
            "<tr>"
            f"<td><code>{html_text(text(failure.get('repair_child_id')))}</code></td><td>Not stored</td><td>Not stored</td><td>Not stored</td><td>{html_text(text(failure.get('tradeoff'), 'No metric deltas stored'))}</td><td>None stored</td>"
            "</tr>"
        )
    reasons = string_list(failure.get("reasons"))
    return (
        f"<p><strong>Failed candidate:</strong> <code>{html_text(text(failure.get('candidate_id')))}</code></p>"
        + (
            f"<p><strong>Stored reasons:</strong> {html_text('; '.join(reasons))}</p>"
            if reasons
            else ""
        )
        + "<h4>Constraint violations</h4><table><thead><tr><th>Key</th><th>Status</th><th>Margin</th><th>Message</th><th>Evaluator</th><th>Evidence</th></tr></thead><tbody>"
        + (
            "".join(violation_rows)
            or '<tr><td colspan="6" class="unavailable">No structured violation rows stored.</td></tr>'
        )
        + "</tbody></table><h4>Repair attempts</h4><table><thead><tr><th>Child</th><th>Operator</th><th>Transformation</th><th>Outcome</th><th>Metric deltas</th><th>Remaining failures</th></tr></thead><tbody>"
        + (
            "".join(repair_rows)
            or '<tr><td colspan="6" class="unavailable">No repair attempt stored.</td></tr>'
        )
        + "</tbody></table>"
    )


def _pareto_svg(bundle: Mapping[str, Any]) -> str:
    keys = first_metric_keys(bundle, 2)
    if len(keys) < 2:
        return '<div class="unavailable chart-unavailable">Two stored numerical metrics are required for a Pareto chart.</div>'
    width, height = 760.0, 330.0
    points = plot_points(bundle, keys[0], keys[1], width, height)
    if not points:
        return '<div class="unavailable chart-unavailable">No candidates share the selected metric pair.</div>'
    baseline_id, selected_id = (
        bundle.get("baseline_candidate_id"),
        bundle.get("selected_candidate_id"),
    )
    circles = []
    for point in points:
        candidate = as_mapping(point["candidate"])
        candidate_id = text(candidate.get("candidate_id"))
        status = text(candidate.get("status"), "unknown")
        color = {
            "verified_finalist": "#d9ff76",
            "pareto": "#8b7cf6",
            "verification_failed": "#ff6978",
            "screened_infeasible": "#ff6978",
            "dominated": "#5b686e",
        }.get(status, "#69b9ff")
        radius = 6 if candidate_id == selected_id else 4
        stroke = "#ffffff" if candidate_id == baseline_id else "#071012"
        circles.append(
            f'<circle cx="{point["px"]:.2f}" cy="{point["py"]:.2f}" r="{radius}" fill="{color}" stroke="{stroke}" stroke-width="2">'
            f"<title>{html_text(candidate_id)}: {point['x']}, {point['y']}</title></circle>"
        )
    return (
        f'<svg viewBox="0 0 {width:g} {height:g}" role="img" aria-label="Stored candidates by {html_text(keys[0])} and {html_text(keys[1])}">'
        '<rect width="100%" height="100%" fill="#0b1114"/>'
        '<g stroke="#27343a" stroke-width="1">'
        + "".join(
            f'<line x1="54" x2="740" y1="{20 + index * 53.6:.1f}" y2="{20 + index * 53.6:.1f}"/>'
            for index in range(6)
        )
        + "</g>"
        + "".join(circles)
        + f'<text x="380" y="318" text-anchor="middle">{html_text(keys[0].replace("_", " "))}</text>'
        + f'<text x="15" y="165" transform="rotate(-90 15 165)" text-anchor="middle">{html_text(keys[1].replace("_", " "))}</text>'
        + "</svg>"
    )


def _summary_cards(bundle: Mapping[str, Any]) -> str:
    statuses: Counter[str] = status_counts(bundle)
    events: Counter[str] = event_counts(bundle)
    actual_counts = as_mapping(as_mapping(bundle.get("manifest")).get("actual_counts"))
    engineering_feasible = actual_counts.get("engineering_feasible_candidates")
    if not isinstance(engineering_feasible, (int, float)) or isinstance(engineering_feasible, bool):
        engineering_feasible = None
    values = [
        ("Candidate rows", len(candidates(bundle))),
        ("Proposals", events.get("candidate_proposed", 0)),
        ("F1 engineering-feasible rows", engineering_feasible),
        ("Verified finalists", statuses.get("verified_finalist", 0)),
        (
            "Verification failures",
            verification_failure_count(bundle),
        ),
    ]
    return "".join(
        f'<div class="stat"><span>{html_text(label)}</span><strong>{"Unavailable" if value is None else format_number(value)}</strong></div>'
        for label, value in values
    )


def render_html(
    bundle: Mapping[str, Any],
    report_hash: str,
    generated_at: str,
    *,
    report_set_hash: str | None = None,
    renderer_config_hash: str | None = None,
) -> str:
    manifest = as_mapping(bundle.get("manifest"))
    source = as_mapping(bundle.get("source"))
    selected = selected_candidate(bundle)
    selected_id = (
        text(selected.get("candidate_id"), "No selected finalist")
        if selected
        else "No selected finalist"
    )
    failures = [as_mapping(item) for item in as_sequence(bundle.get("failures"))]
    qualified_chains = [
        as_mapping(item)
        for item in as_sequence(bundle.get("causal_chains"))
        if as_mapping(item).get("qualified") is True or as_mapping(item).get("qualifies") is True
    ]
    claims = as_sequence(bundle.get("claims"))
    evidence = [as_mapping(item) for item in as_sequence(bundle.get("evidence"))]
    cover_copy, contract_copy = source_contract_copy(source)
    mechanism_label = campaign_mechanism_label(manifest)
    alternatives_heading, comparison_heading, comparison_column = alternative_section_labels(bundle)
    evaluators = sorted(
        {
            text(item.get("evaluator"))
            + " / "
            + text(item.get("solver_version"), text(item.get("evaluator_version"), "unknown"))
            for item in evidence
        }
    )
    failure = failures[0] if failures else None
    hero = qualified_chains[0] if qualified_chains else None
    limitations = string_list(source.get("limitations"))
    run_id = text(manifest.get("run_id"))
    commit = text(manifest.get("code_commit"))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Concordia-Lite evidence report - {html_text(run_id)}</title>
<style>
:root{{--ink:#121719;--muted:#657176;--line:#d8dfe1;--paper:#f7f8f6;--green:#187b65;--acid:#b8dc4a;--dark:#0c1214;--red:#b13e4b}}*{{box-sizing:border-box}}body{{margin:0;color:var(--ink);background:#e5e9e7;font:14px/1.55 Arial,sans-serif}}main{{width:min(1100px,calc(100% - 32px));margin:24px auto;background:white;box-shadow:0 24px 80px #1d282633}}section{{padding:56px 64px;border-bottom:1px solid var(--line);page-break-inside:avoid}}.cover{{min-height:760px;display:grid;align-content:space-between;color:white;background:var(--dark)}}.brand{{font-size:13px;font-weight:800;letter-spacing:.14em}}.brand b{{color:var(--acid)}}.cover h1{{max-width:800px;margin:80px 0 24px;font-size:56px;line-height:.95;font-weight:500;letter-spacing:-.04em}}.cover h1 em{{color:var(--acid);font-style:normal}}.kicker,.eyebrow{{color:var(--green);font:700 10px/1.3 monospace;letter-spacing:.14em;text-transform:uppercase}}.cover .kicker{{color:#9ec8bb}}.lead{{max-width:760px;color:#aebcba;font-size:18px}}.stamp{{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid #304044}}.stamp div{{padding:14px;border-right:1px solid #304044}}.stamp div:last-child{{border-right:0}}.stamp span,.stat span{{display:block;color:#879696;font-size:9px;text-transform:uppercase}}.stamp strong{{display:block;margin-top:5px;font:11px monospace;overflow-wrap:anywhere}}h2{{margin:7px 0 20px;font-size:30px;letter-spacing:-.03em}}h3{{margin:20px 0 8px;font-size:15px}}p{{color:#435055}}blockquote{{margin:28px 0;padding:18px 24px;border-left:4px solid var(--acid);background:#f3f6ed;font:italic 19px/1.5 Georgia,serif}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}.grid-3{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}ul{{padding-left:18px}}li{{margin:4px 0;color:#455157}}table{{width:100%;border-collapse:collapse;font-size:11px}}th{{padding:9px;text-align:left;color:#5d696e;background:#edf1ef;text-transform:uppercase}}td{{padding:9px;border-bottom:1px solid var(--line);vertical-align:top}}code{{font:10px monospace;overflow-wrap:anywhere}}.badge{{display:inline-block;padding:3px 6px;border:1px solid #aab4b5;border-radius:2px;font:9px monospace;text-transform:uppercase}}.badge--optimized,.badge--checked{{color:var(--green);border-color:#69a899}}.badge--not_modeled{{color:#777}}.stats{{display:grid;grid-template-columns:repeat(5,1fr);margin:24px 0;border:1px solid var(--line)}}.stat{{padding:14px;border-right:1px solid var(--line)}}.stat:last-child{{border:0}}.stat strong{{display:block;margin-top:4px;font:24px monospace}}svg{{width:100%;height:auto;border:1px solid var(--line)}}svg text{{fill:#8b999e;font:10px monospace}}.unavailable{{color:var(--red);font-style:italic}}.chart-unavailable{{display:grid;min-height:240px;place-items:center;border:1px solid var(--line)}}.callout{{padding:16px;border-left:3px solid var(--green);background:#eef5f1}}.danger{{border-left-color:var(--red);background:#fbf0f1}}.footer-note{{color:#768186;font:10px monospace;overflow-wrap:anywhere}}@media print{{body{{background:white}}main{{width:100%;margin:0;box-shadow:none}}section{{page-break-after:always;min-height:94vh}}section:last-child{{page-break-after:auto}}}}@media(max-width:720px){{section{{padding:32px 24px}}.cover h1{{font-size:40px}}.grid,.grid-3,.stats,.stamp{{grid-template-columns:1fr}}.stamp div,.stat{{border-right:0;border-bottom:1px solid var(--line)}}}}
</style></head><body><main>
<section class="cover"><div><div class="brand">CONCORDIA<b>/LITE</b></div><div class="kicker">Investor executive report + technical evidence appendix</div><h1>{html_text(text(source.get("building_name"), text(source.get("project_name"))))}<br><em>{html_text(mechanism_label)}</em></h1><p class="lead">{html_text(cover_copy)}</p></div><div class="stamp"><div><span>Run ID</span><strong>{html_text(run_id)}</strong></div><div><span>Candidate</span><strong>{html_text(selected_id)}</strong></div><div><span>Code commit</span><strong>{html_text(commit)}</strong></div><div><span>Generated</span><strong>{html_text(generated_at)}</strong></div></div></section>
<section><span class="eyebrow">01 / Source and contract</span><h2>Declared optimization scope</h2><blockquote>{html_text(contract_copy)}</blockquote><div class="grid"><div><h3>Source and attribution</h3><p>{html_text(text(source.get("attribution")))}</p><p><strong>Source hash:</strong> <code>{html_text(text(source.get("source_hash")))}</code></p><p><strong>Source kind:</strong> {html_text(text(source.get("source_kind")))}</p><p><strong>Source status:</strong> {html_text(text(source.get("status")))}</p><p><strong>Optimization qualification:</strong> {html_text(text(source.get("optimization_qualification")))}</p><h3>Protected architecture</h3>{_list(string_list(source.get("protected_architecture")))}</div><div><h3>Modeled disciplines</h3>{_list(string_list(source.get("modeled_disciplines")))}<h3>Unmodeled disciplines</h3>{_list(string_list(source.get("unmodeled_disciplines")))}</div></div>{_source_provenance(source)}</section>
<section><span class="eyebrow">02 / Search campaign</span><h2>Stored campaign summary</h2><div class="stats">{_summary_cards(bundle)}</div><p>Candidate and proposal counts come from stored rows and the completed recorded event ledger. The F1 engineering-feasible count comes only from manifest.actual_counts.engineering_feasible_candidates; it is shown as unavailable when that field is absent. Counts are not campaign targets and exclude implicitly pruned branches unless recorded separately.</p><div class="grid"><div><h3>Candidate status inventory</h3><table><thead><tr><th>Status</th><th>Rows</th></tr></thead><tbody>{"".join(f"<tr><td>{html_text(_status_label(key))}</td><td>{value:,}</td></tr>" for key, value in status_counts(bundle).items())}</tbody></table></div><div><h3>Capability inventory</h3><table><thead><tr><th>Layer</th><th>Capability</th></tr></thead><tbody>{_capability_table(bundle)}</tbody></table></div></div></section>
<section><span class="eyebrow">03 / Alternatives</span><h2>{html_text(alternatives_heading)}</h2>{_pareto_svg(bundle)}<p class="footer-note">Every marker corresponds to one stored candidate row. Axes are selected from recorded candidate metrics; no decorative points are added.</p><h3>{html_text(comparison_heading)}</h3><table><thead><tr><th>Metric</th><th>Baseline</th><th>{html_text(comparison_column)}</th><th>Fidelity</th><th>Evidence</th></tr></thead><tbody>{_metric_table(bundle)}</tbody></table></section>
<section><span class="eyebrow">04 / Claims</span><h2>Verified metric ledger</h2><table><thead><tr><th>ID</th><th>Statement</th><th>Stored absolute value</th><th>Uncertainty</th><th>Status</th></tr></thead><tbody>{_claim_table(bundle)}</tbody></table><p>{len(claims)} claim record(s) are included in the synchronized machine-readable claim ledger. A numerical statement not present in that ledger is not an authoritative report claim.</p></section>
<section><span class="eyebrow">05 / Coupling and failure</span><h2>Discovery and repair evidence</h2><h3>Automatically qualified discovery</h3>{f'<div class="callout"><strong>{html_text(text(hero.get("discovery_id")))}</strong><p>{html_text(text(hero.get("baseline_candidate_id"), text(bundle.get("baseline_candidate_id"))))} to {html_text(text(hero.get("candidate_id")))}</p>{_list([text(as_mapping(node).get("label")) for node in as_sequence(hero.get("nodes"))])}</div>' if hero else '<div class="callout danger"><strong>No qualifying verified cross-domain discovery was found in this run.</strong></div>'}<h3>Recorded failure and repair</h3>{_failure_html(failure)}</section>
<section><span class="eyebrow">06 / Verification and limitations</span><h2>What the evidence supports</h2><div class="grid"><div><h3>Selected candidate release status</h3><div class="callout {"danger" if not selected or selected.get("verification_status") != "pass" else ""}"><strong>{html_text(text(selected.get("verification_status"), "No selected finalist") if selected else "No selected finalist")}</strong><p>{"The stored selected candidate has a passing release status. Individual obligations remain traceable in the evidence ledger." if selected and selected.get("verification_status") == "pass" else "This report does not describe a verified finalist."}</p></div><h3>Evaluator inventory</h3>{_list(evaluators)}</div><div><h3>Known limitations</h3>{_list(limitations, "No limitations were stored; this is itself an evidence gap.")}</div></div></section>
<section><span class="eyebrow">07 / Technical appendix</span><h2>Stored technical evidence completeness</h2>{_technical_evidence_html(bundle)}<h3>Evidence artifact and binding index</h3><table><thead><tr><th>Evidence ID</th><th>Candidate</th><th>Binding kind / key</th><th>Unit</th><th>Evaluator / solver</th><th>Fidelity</th><th>Status</th><th>Hash</th></tr></thead><tbody>{_evidence_table(bundle)}</tbody></table><h3>Reproduction identity</h3><p class="footer-note">Run: {html_text(run_id)} | Candidate: {html_text(selected_id)} | Commit: {html_text(commit)} | Generation: {html_text(generated_at)} | Canonical report input SHA-256: {html_text(report_hash)}{f" | Report set SHA-256: {html_text(report_set_hash)}" if report_set_hash else ""}{f" | Renderer/config SHA-256: {html_text(renderer_config_hash)}" if renderer_config_hash else ""}</p><p>The canonical-input hash binds the schema-validated report projection. It does not independently authenticate the original source file or full run archive. The versioned report-set manifest separately records renderer identity plus exact output hashes and sizes.</p></section>
</main></body></html>"""
