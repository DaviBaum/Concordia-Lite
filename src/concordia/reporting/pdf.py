"""Paginated PDF evidence report built exclusively from stored bundle fields."""

# ruff: noqa: E501 - ReportLab story literals are kept intact for layout review.

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from html import escape
from pathlib import Path
from typing import Any

from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.enums import TA_CENTER  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # type: ignore[import-untyped]
from reportlab.lib.units import mm  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    BaseDocTemplate,
    Flowable,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from .common import (
    alternative_section_labels,
    as_mapping,
    as_sequence,
    ascii_text,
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

DARK = colors.HexColor("#0C1214")
INK = colors.HexColor("#172023")
MUTED = colors.HexColor("#647278")
LINE = colors.HexColor("#D7DFE0")
SOFT = colors.HexColor("#EDF2EF")
MINT = colors.HexColor("#187B65")
ACID = colors.HexColor("#B8DC4A")
RED = colors.HexColor("#B13E4B")
BLUE = colors.HexColor("#3183B5")
AMBER = colors.HexColor("#9B6A20")


def _p(value: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(ascii_text(value)).replace("\n", "<br/>"), style)


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "cover_brand": ParagraphStyle(
            "cover_brand",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=colors.white,
            tracking=1.6,
        ),
        "cover_title": ParagraphStyle(
            "cover_title",
            parent=base["Title"],
            fontName="Helvetica",
            fontSize=35,
            leading=37,
            textColor=colors.white,
            spaceAfter=10,
        ),
        "cover_lead": ParagraphStyle(
            "cover_lead",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=12,
            leading=18,
            textColor=colors.HexColor("#B8C4C2"),
        ),
        "eyebrow": ParagraphStyle(
            "eyebrow",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7,
            leading=9,
            textColor=MINT,
            tracking=1.3,
            spaceAfter=5,
        ),
        "h1": ParagraphStyle(
            "h1",
            parent=base["Heading1"],
            fontName="Helvetica",
            fontSize=22,
            leading=26,
            textColor=INK,
            spaceAfter=13,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=INK,
            spaceBefore=9,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "body",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.6,
            leading=13,
            textColor=colors.HexColor("#435055"),
            spaceAfter=6,
        ),
        "small": ParagraphStyle(
            "small",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=7,
            leading=10,
            textColor=MUTED,
        ),
        "mono": ParagraphStyle(
            "mono",
            parent=base["Code"],
            fontName="Courier",
            fontSize=6.4,
            leading=9,
            textColor=MUTED,
            wordWrap="CJK",
        ),
        "callout": ParagraphStyle(
            "callout",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=15,
            textColor=INK,
            borderColor=ACID,
            borderWidth=0,
            borderPadding=10,
            backColor=SOFT,
            spaceBefore=8,
            spaceAfter=8,
        ),
        "danger": ParagraphStyle(
            "danger",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=14,
            textColor=RED,
            borderColor=RED,
            borderWidth=0,
            borderPadding=10,
            backColor=colors.HexColor("#FAEFF0"),
            spaceBefore=8,
            spaceAfter=8,
        ),
        "table": ParagraphStyle(
            "table",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=6.8,
            leading=9,
            textColor=INK,
        ),
        "table_head": ParagraphStyle(
            "table_head",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=6.2,
            leading=8,
            textColor=MUTED,
        ),
        "metric": ParagraphStyle(
            "metric",
            parent=base["Normal"],
            fontName="Courier-Bold",
            fontSize=13,
            leading=15,
            textColor=INK,
        ),
        "center": ParagraphStyle(
            "center",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=MUTED,
            alignment=TA_CENTER,
        ),
    }


class ParetoChart(Flowable):  # type: ignore[misc]
    def __init__(self, bundle: Mapping[str, Any], width: float = 167 * mm, height: float = 68 * mm):
        super().__init__()
        self.bundle = bundle
        self.width = width
        self.height = height

    def draw(self) -> None:
        canvas = self.canv
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#F6F8F6"))
        canvas.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        keys = first_metric_keys(self.bundle, 2)
        if len(keys) < 2:
            canvas.setFillColor(RED)
            canvas.setFont("Helvetica-Oblique", 8)
            canvas.drawCentredString(
                self.width / 2, self.height / 2, "Two stored metrics are required for this chart."
            )
            canvas.restoreState()
            return
        points = plot_points(self.bundle, keys[0], keys[1], self.width, self.height)
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.5)
        for index in range(6):
            y = 20 + index * ((self.height - 62) / 5)
            canvas.line(54, y, self.width - 20, y)
        baseline_id = self.bundle.get("baseline_candidate_id")
        selected_id = self.bundle.get("selected_candidate_id")
        status_colors = {
            "verified_finalist": ACID,
            "pareto": colors.HexColor("#8B7CF6"),
            "verification_failed": colors.HexColor("#FF6978"),
            "screened_infeasible": colors.HexColor("#FF6978"),
            "dominated": colors.HexColor("#67757A"),
        }
        for point in points:
            candidate = as_mapping(point["candidate"])
            candidate_id = candidate.get("candidate_id")
            canvas.setFillColor(status_colors.get(text(candidate.get("status"), "unknown"), BLUE))
            canvas.setStrokeColor(colors.white if candidate_id == baseline_id else DARK)
            canvas.setLineWidth(1.2)
            radius = 4.5 if candidate_id == selected_id else 3.1
            canvas.circle(point["px"], point["py"], radius, stroke=1, fill=1)
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 6.5)
        canvas.drawCentredString(self.width / 2, 6, ascii_text(keys[0].replace("_", " ")))
        canvas.saveState()
        canvas.translate(7, self.height / 2)
        canvas.rotate(90)
        canvas.drawCentredString(0, 0, ascii_text(keys[1].replace("_", " ")))
        canvas.restoreState()
        canvas.restoreState()


def _table(
    data: list[list[Any]],
    widths: list[float],
    styles: dict[str, ParagraphStyle],
    repeat_rows: int = 1,
) -> Table:
    rendered: list[list[Paragraph]] = []
    for row_index, row in enumerate(data):
        style = styles["table_head"] if row_index == 0 else styles["table"]
        rendered.append([_p(cell, style) for cell in row])
    table = Table(rendered, colWidths=widths, repeatRows=repeat_rows, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SOFT),
                ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#ABB7BA")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("BACKGROUND", (0, 1), (-1, -1), colors.white),
            ]
        )
    )
    return table


def _bullets(
    values: list[str],
    styles: dict[str, ParagraphStyle],
    empty: str = "Not recorded in the portable bundle.",
) -> list[Flowable]:
    if not values:
        return [_p(empty, styles["danger"])]
    return [_p(f"* {value}", styles["body"]) for value in values]


def _page_heading(index: str, title: str, styles: dict[str, ParagraphStyle]) -> list[Flowable]:
    return [_p(index, styles["eyebrow"]), _p(title, styles["h1"])]


def _technical_appendix_story(
    bundle: Mapping[str, Any], styles: dict[str, ParagraphStyle]
) -> list[Flowable]:
    story: list[Flowable] = []
    for index, (title, lines) in enumerate(technical_evidence_sections(bundle), start=1):
        story.extend(
            [
                PageBreak(),
                *_page_heading(f"07.{index} / TECHNICAL APPENDIX", title, styles),
                *_bullets(lines, styles, "Unavailable - not stored in this run."),
            ]
        )
    return story


def _on_page_factory(
    run_id: str,
    candidate_id: str,
    commit: str,
    generated_at: str,
    report_set_hash: str | None,
) -> Callable[[Any, Any], None]:
    safe_run = ascii_text(run_id)
    safe_candidate = ascii_text(candidate_id)
    safe_commit = ascii_text(commit)
    safe_generated = ascii_text(generated_at)

    def on_page(canvas: Any, doc: Any) -> None:
        width, height = A4
        canvas.saveState()
        cover = doc.page == 1
        if cover:
            canvas.setFillColor(DARK)
            canvas.rect(0, 0, width, height, stroke=0, fill=1)
        canvas.setStrokeColor(colors.HexColor("#405156") if cover else LINE)
        canvas.setLineWidth(0.5)
        canvas.line(18 * mm, height - 14 * mm, width - 18 * mm, height - 14 * mm)
        canvas.setFillColor(colors.white if cover else INK)
        canvas.setFont("Helvetica-Bold", 7)
        canvas.drawString(18 * mm, height - 10 * mm, "CONCORDIA/LITE - ENGINEERING EVIDENCE")
        canvas.setFillColor(colors.HexColor("#A9B6B8") if cover else MUTED)
        canvas.setFont("Courier", 5.5)
        canvas.drawRightString(
            width - 18 * mm, height - 10 * mm, f"RUN {safe_run} | CANDIDATE {safe_candidate}"
        )
        canvas.line(18 * mm, 14 * mm, width - 18 * mm, 14 * mm)
        canvas.setFont("Courier", 5.2)
        canvas.drawString(18 * mm, 9.5 * mm, f"COMMIT {safe_commit} | GENERATED {safe_generated}")
        canvas.drawRightString(
            width - 18 * mm, 9.5 * mm, _page_footer_stamp(doc.page, report_set_hash)
        )
        canvas.restoreState()

    return on_page


def _page_footer_stamp(page: int, report_set_hash: str | None) -> str:
    safe_hash = ascii_text(report_set_hash)[:16] if report_set_hash else "UNAVAILABLE"
    return f"PAGE {page} | REPORT SET SHA256 {safe_hash}"


def render_pdf(
    bundle: Mapping[str, Any],
    output_path: Path,
    report_hash: str,
    generated_at: str,
    *,
    report_set_hash: str | None = None,
    renderer_config_hash: str | None = None,
) -> None:
    styles = _styles()
    manifest = as_mapping(bundle.get("manifest"))
    source = as_mapping(bundle.get("source"))
    baseline = baseline_candidate(bundle)
    selected = selected_candidate(bundle)
    run_id = text(manifest.get("run_id"))
    candidate_id = (
        text(selected.get("candidate_id"), "No selected finalist")
        if selected
        else "No selected finalist"
    )
    commit = text(manifest.get("code_commit"))
    cover_copy, contract_copy = source_contract_copy(source)
    mechanism_label = campaign_mechanism_label(manifest)
    alternatives_heading, comparison_heading, comparison_column = alternative_section_labels(bundle)
    doc = BaseDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=19 * mm,
        title=ascii_text(f"Concordia-Lite evidence report - {run_id}"),
        author="Concordia-Lite deterministic reporting pipeline",
        subject="Stored optimization, verification, and evidence artifacts",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="evidence-frame")
    on_page = _on_page_factory(run_id, candidate_id, commit, generated_at, report_set_hash)
    doc.addPageTemplates([PageTemplate(id="evidence", frames=[frame], onPage=on_page)])
    story: list[Flowable] = []

    # Page 1 - cover.
    story.extend(
        [
            Spacer(1, 27 * mm),
            _p("CONCORDIA/LITE", styles["cover_brand"]),
            Spacer(1, 22 * mm),
            _p(
                text(source.get("building_name"), text(source.get("project_name"))),
                styles["cover_title"],
            ),
            _p(mechanism_label, styles["cover_title"]),
            Spacer(1, 6 * mm),
            _p("Investor executive report and technical evidence appendix", styles["eyebrow"]),
            _p(
                cover_copy,
                styles["cover_lead"],
            ),
            Spacer(1, 33 * mm),
            _table(
                [
                    ["Run ID", "Selected candidate", "Code commit", "Generated"],
                    [run_id, candidate_id, commit, generated_at],
                ],
                [42 * mm, 48 * mm, 36 * mm, 41 * mm],
                styles,
            ),
            Spacer(1, 6 * mm),
            _p(f"Canonical report input SHA-256: {report_hash}", styles["mono"]),
            PageBreak(),
        ]
    )

    # Page 2 - source and intent.
    story.extend(_page_heading("01 / SOURCE AND CONTRACT", "Declared optimization scope", styles))
    story.extend(
        [
            _p(
                contract_copy,
                styles["callout"],
            ),
            _p("Source and attribution", styles["h2"]),
            _p(text(source.get("attribution")), styles["body"]),
            _p(f"Source hash: {text(source.get('source_hash'))}", styles["mono"]),
            _p(f"Source kind: {text(source.get('source_kind'))}", styles["body"]),
            _p(f"Source status: {text(source.get('status'))}", styles["body"]),
            _p(
                f"Optimization qualification: {text(source.get('optimization_qualification'))}",
                styles["body"],
            ),
            _p("Protected architecture", styles["h2"]),
            *_bullets(string_list(source.get("protected_architecture")), styles),
            _p("Modeled disciplines", styles["h2"]),
            *_bullets(string_list(source.get("modeled_disciplines")), styles),
            _p("Unmodeled disciplines", styles["h2"]),
            *_bullets(string_list(source.get("unmodeled_disciplines")), styles),
            _p("License", styles["h2"]),
            _p(
                f"{text(as_mapping(source.get('license')).get('spdx'))} - {text(as_mapping(source.get('license')).get('name'))}",
                styles["body"],
            ),
            _p("Stored source URLs", styles["h2"]),
            *_bullets(
                [
                    f"{key.replace('_', ' ')}: {value}"
                    for key, value in as_mapping(source.get("source_urls")).items()
                    if isinstance(value, str) and value
                ],
                styles,
                "No source URLs stored.",
            ),
            _p("Declared modifications", styles["h2"]),
            *_bullets(
                string_list(source.get("modifications")),
                styles,
                "No source modifications declared.",
            ),
            PageBreak(),
        ]
    )

    # Page 3 - search summary and capability scope.
    story.extend(_page_heading("02 / SEARCH CAMPAIGN", "Stored campaign summary", styles))
    statuses: Counter[str] = status_counts(bundle)
    events: Counter[str] = event_counts(bundle)
    actual_counts = as_mapping(manifest.get("actual_counts"))
    engineering_feasible = actual_counts.get("engineering_feasible_candidates")
    if not isinstance(engineering_feasible, (int, float)) or isinstance(engineering_feasible, bool):
        engineering_feasible = "Unavailable"
    story.extend(
        [
            _table(
                [
                    [
                        "Candidate rows",
                        "Proposals",
                        "F1 engineering-feasible rows",
                        "Verified finalists",
                        "Verification failures",
                    ],
                    [
                        len(candidates(bundle)),
                        events.get("candidate_proposed", 0),
                        engineering_feasible,
                        statuses.get("verified_finalist", 0),
                        verification_failure_count(bundle),
                    ],
                ],
                [33.4 * mm] * 5,
                styles,
            ),
            Spacer(1, 5 * mm),
            _p(
                "Candidate and proposal counts come from stored rows and the completed recorded event ledger. The F1 engineering-feasible count comes only from manifest.actual_counts.engineering_feasible_candidates and is unavailable when that field is absent. Counts are not campaign targets; implicitly pruned branches are excluded unless recorded separately.",
                styles["body"],
            ),
            _p("Candidate statuses", styles["h2"]),
            _table(
                [
                    ["Status", "Stored rows"],
                    *[
                        ["analytical Pareto" if key == "pareto" else key, value]
                        for key, value in statuses.items()
                    ],
                ],
                [90 * mm, 45 * mm],
                styles,
            ),
            _p("Layer capability badges", styles["h2"]),
            _table(
                [
                    ["Layer", "Capability"],
                    *[
                        [
                            text(as_mapping(raw).get("label"), text(as_mapping(raw).get("id"))),
                            text(as_mapping(raw).get("capability"), "not_modeled").replace(
                                "_", " "
                            ),
                        ]
                        for raw in as_sequence(bundle.get("layers"))
                    ],
                ],
                [100 * mm, 67 * mm],
                styles,
            ),
            PageBreak(),
        ]
    )

    # Page 4 - alternatives.
    story.extend(_page_heading("03 / ALTERNATIVES", alternatives_heading, styles))
    story.extend(
        [
            ParetoChart(bundle),
            Spacer(1, 3 * mm),
            _p(
                "Every marker is one stored candidate row. The renderer performs only coordinate scaling; it does not calculate engineering metrics or add decorative points.",
                styles["small"],
            ),
            _p(comparison_heading, styles["h2"]),
        ]
    )
    baseline_metrics = dict(metric_entries(baseline))
    selected_metrics = dict(metric_entries(selected))
    metric_keys = list(dict.fromkeys([*baseline_metrics, *selected_metrics]))
    metric_rows = [["Metric", "Baseline", comparison_column, "Fidelity", "Evidence"]]
    for key in metric_keys:
        before, after = baseline_metrics.get(key), selected_metrics.get(key)
        representative = after or before or {}
        metric_rows.append(
            [
                text(representative.get("label"), key.replace("_", " ")),
                format_metric(before) if before else "Unavailable",
                format_metric(after) if after else "No selected finalist",
                text(representative.get("fidelity"), "unknown"),
                text(representative.get("evidence_id"), "missing"),
            ]
        )
    story.extend(
        [_table(metric_rows, [47 * mm, 31 * mm, 31 * mm, 20 * mm, 38 * mm], styles), PageBreak()]
    )

    # Page 5 - numerical claims.
    story.extend(_page_heading("04 / CLAIM LEDGER", "Verified metric table", styles))
    claim_rows = [["ID", "Statement", "Stored value", "Uncertainty", "Fidelity", "Status"]]
    for raw in as_sequence(bundle.get("claims")):
        claim = as_mapping(raw)
        claim_rows.append(
            [
                text(claim.get("claim_id")),
                claim_display_statement(bundle, claim),
                f"{format_number(claim.get('absolute_value'))} {text(claim.get('unit'), '')}",
                format_uncertainty(claim.get("uncertainty")),
                text(claim.get("fidelity"), "unknown"),
                text(claim.get("verification_status"), "unknown"),
            ]
        )
    if len(claim_rows) == 1:
        claim_rows.append(["-", "No numerical claims were stored.", "-", "-", "-", "unknown"])
    story.extend(
        [
            _table(claim_rows, [18 * mm, 59 * mm, 28 * mm, 27 * mm, 16 * mm, 19 * mm], styles),
            Spacer(1, 5 * mm),
            _p(
                "A numerical statement absent from the synchronized machine-readable claim ledger is not an authoritative report claim.",
                styles["callout"],
            ),
            PageBreak(),
        ]
    )

    # Page 6 - coupling and failure evidence.
    story.extend(
        _page_heading("05 / COUPLING AND FAILURE", "Discovery and repair evidence", styles)
    )
    qualified = [
        as_mapping(item)
        for item in as_sequence(bundle.get("causal_chains"))
        if as_mapping(item).get("qualified") is True or as_mapping(item).get("qualifies") is True
    ]
    if qualified:
        hero = qualified[0]
        story.extend(
            [
                _p("Automatically qualified discovery", styles["h2"]),
                _p(text(hero.get("discovery_id")), styles["callout"]),
                _p(
                    f"Compared candidates: {text(hero.get('baseline_candidate_id'), text(bundle.get('baseline_candidate_id')))} -> {text(hero.get('candidate_id'))}",
                    styles["body"],
                ),
                *_bullets(
                    [
                        text(as_mapping(node).get("label"))
                        for node in as_sequence(hero.get("nodes"))
                    ],
                    styles,
                ),
            ]
        )
    else:
        story.extend(
            [
                _p(
                    "No qualifying verified cross-domain discovery was found in this run.",
                    styles["danger"],
                )
            ]
        )
    failures = [as_mapping(item) for item in as_sequence(bundle.get("failures"))]
    story.append(_p("Recorded failure and repair", styles["h2"]))
    if failures:
        failure = failures[0]
        story.append(_p(f"Failed candidate: {text(failure.get('candidate_id'))}", styles["danger"]))
        reasons = string_list(failure.get("reasons"))
        if reasons:
            story.extend(_bullets(reasons, styles))
        violation_rows = [["Key", "Status", "Margin", "Message", "Evaluator", "Evidence"]]
        for raw_violation in as_sequence(failure.get("violations")):
            violation = as_mapping(raw_violation)
            margin = as_mapping(violation.get("margin"))
            violation_rows.append(
                [
                    text(violation.get("key")),
                    text(violation.get("status"), "unknown"),
                    format_quantity(margin) if margin else "Not stored",
                    text(violation.get("message"), "Not stored"),
                    text(violation.get("evaluator"), "Not stored"),
                    text(violation.get("evidence_id"), "Not stored"),
                ]
            )
        if len(violation_rows) == 1 and isinstance(failure.get("violation"), str):
            violation_rows.append(
                [
                    text(failure.get("violation")),
                    "fail",
                    "Not stored",
                    text(failure.get("calculation"), "Not stored"),
                    "Not stored",
                    "Not stored",
                ]
            )
        if len(violation_rows) == 1:
            violation_rows.append(["No structured violation rows stored", "-", "-", "-", "-", "-"])
        repair_rows = [
            ["Child", "Operator", "Transformation", "Outcome", "Metric deltas", "Remaining"]
        ]
        for raw_attempt in as_sequence(failure.get("repair_attempts")):
            attempt = as_mapping(raw_attempt)
            deltas = "; ".join(
                f"{key}: {format_quantity(as_mapping(value))}"
                for key, value in as_mapping(attempt.get("metric_deltas")).items()
            )
            repair_rows.append(
                [
                    text(attempt.get("repaired_child_id")),
                    text(attempt.get("repair_operator"), "Not stored"),
                    text(attempt.get("repair_transformation_id"), "Not stored"),
                    text(attempt.get("outcome"), "Not stored"),
                    deltas or "No metric deltas stored",
                    "; ".join(string_list(attempt.get("remaining_failure_reasons")))
                    or "None stored",
                ]
            )
        if len(repair_rows) == 1 and isinstance(failure.get("repair_child_id"), str):
            repair_rows.append(
                [
                    text(failure.get("repair_child_id")),
                    "Not stored",
                    "Not stored",
                    "Not stored",
                    text(failure.get("tradeoff"), "No metric deltas stored"),
                    "None stored",
                ]
            )
        if len(repair_rows) == 1:
            repair_rows.append(["No repair attempt stored", "-", "-", "-", "-", "-"])
        story.extend(
            [
                _table(
                    violation_rows,
                    [28 * mm, 14 * mm, 22 * mm, 45 * mm, 30 * mm, 28 * mm],
                    styles,
                ),
                Spacer(1, 4 * mm),
                _table(
                    repair_rows,
                    [30 * mm, 28 * mm, 27 * mm, 28 * mm, 32 * mm, 22 * mm],
                    styles,
                ),
            ]
        )
    else:
        story.append(
            _p(
                "No failure-and-repair artifact was stored. No presentation failure was scripted.",
                styles["danger"],
            )
        )
    story.append(PageBreak())

    # Page 7 - release status and limitations.
    story.extend(_page_heading("06 / VERIFICATION", "Release status and known limitations", styles))
    release_status = (
        text(selected.get("verification_status"), "No selected finalist")
        if selected
        else "No selected finalist"
    )
    release_copy = (
        "The stored selected candidate has a passing release status. Individual obligations remain traceable in the evidence ledger."
        if release_status == "pass"
        else "This report does not describe a verified finalist."
    )
    story.extend(
        [
            _p(
                f"Selected candidate release status: {release_status}",
                styles["callout"] if release_status == "pass" else styles["danger"],
            ),
            _p(release_copy, styles["body"]),
            _p("Evaluator inventory", styles["h2"]),
            *_bullets(
                sorted(
                    {
                        f"{text(as_mapping(item).get('evaluator'))} / {text(as_mapping(item).get('solver_version'), 'unknown')}"
                        for item in as_sequence(bundle.get("evidence"))
                    }
                ),
                styles,
            ),
            _p("Known limitations", styles["h2"]),
            *_bullets(
                string_list(source.get("limitations")),
                styles,
                "No limitations were stored; this is itself an evidence gap.",
            ),
            _p("Conceptual model statement", styles["h2"]),
            _p(
                "The numerical implementation can be verified for the stated conceptual model. The conceptual model has not been validated against measured performance of a constructed building unless an explicit validation artifact says otherwise.",
                styles["body"],
            ),
            PageBreak(),
        ]
    )

    # Page 8+ - technical artifact index.
    story.extend(_page_heading("07 / TECHNICAL APPENDIX", "Evidence artifact index", styles))
    bindings_by_evidence = evidence_binding_index(bundle)
    evidence_rows = [
        [
            "Evidence ID",
            "Candidate",
            "Binding",
            "Unit",
            "Evaluator / solver",
            "Fidelity",
            "Status",
            "Hash prefix",
        ]
    ]
    for raw in as_sequence(bundle.get("evidence")):
        item = as_mapping(raw)
        evidence_id = text(item.get("evidence_id"))
        bindings = bindings_by_evidence.get(evidence_id, []) or [
            {
                "candidate_id": "Unavailable",
                "kind": "unbound",
                "key": "No explicit binding",
                "unit": "Unavailable",
                "status": "unknown",
            }
        ]
        for binding in bindings:
            evidence_rows.append(
                [
                    evidence_id[:15],
                    text(binding.get("candidate_id"))[:15],
                    f"{text(binding.get('kind'))}/{text(binding.get('key'))}",
                    text(binding.get("unit")),
                    f"{text(item.get('evaluator'))} / {text(item.get('solver_version'), text(item.get('evaluator_version'), 'unknown'))}",
                    text(item.get("fidelity"), "unknown"),
                    text(binding.get("status"), "unknown"),
                    text(item.get("artifact_hash"))[:15],
                ]
            )
    if len(evidence_rows) == 1:
        evidence_rows.append(
            ["-", "-", "-", "-", "No evidence records stored", "-", "unknown", "-"]
        )
    story.extend(
        [
            _table(
                evidence_rows,
                [23 * mm, 25 * mm, 28 * mm, 14 * mm, 30 * mm, 13 * mm, 14 * mm, 20 * mm],
                styles,
            ),
            Spacer(1, 5 * mm),
            _p("Reproduction identity", styles["h2"]),
            _p(
                "The printed artifact index uses stable hash prefixes for legibility. Full identifiers and hashes are preserved in the synchronized machine-readable claim ledger and portable run bundle.",
                styles["small"],
            ),
            _p(
                f"Run: {run_id}\nCandidate: {candidate_id}\nCommit: {commit}\nGeneration time: {generated_at}\nCanonical report input SHA-256: {report_hash}"
                + (f"\nReport set SHA-256: {report_set_hash}" if report_set_hash else "")
                + (
                    f"\nRenderer/config SHA-256: {renderer_config_hash}"
                    if renderer_config_hash
                    else ""
                ),
                styles["mono"],
            ),
            _p(
                "The canonical-input hash binds the schema-validated report projection. It does not independently authenticate the original source file or full run archive. The versioned report-set manifest separately records renderer identity plus exact output hashes and sizes.",
                styles["small"],
            ),
        ]
    )

    story.extend(_technical_appendix_story(bundle, styles))

    doc.build(story)
