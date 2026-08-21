"""Self-contained HTML report and GLB export for a site study run.

The page is a drafting-sheet style evidence document: title block, site plan,
massing axonometric with the evaluated service routes, trade-off chart, and the
full candidate table.  All engineering numbers come from stored evaluation
results; the page computes nothing.
"""

from __future__ import annotations

import html
import json
import math
import time
from collections.abc import Callable
from pathlib import Path

from concordia.kernel.models import FrozenModel

from .geodata import SiteContext
from .parcel import ParcelModel
from .services import EvaluatedBuilding
from .zoning import BuildableEnvelope, ZoningRules

SYSTEM_COLORS = {"ventilation": "var(--s1)", "hydronic": "var(--s2)", "electrical": "var(--s3)"}


class SiteRunBundle(FrozenModel):
    run_id: str
    seed: int
    address: str
    created_at: str
    wall_time_s: float
    context: SiteContext
    parcel: ParcelModel
    rules: ZoningRules
    envelope: BuildableEnvelope
    buildings: tuple[EvaluatedBuilding, ...]
    pareto_ids: tuple[str, ...]
    hero_id: str | None

    @property
    def hero(self) -> EvaluatedBuilding | None:
        return next((b for b in self.buildings if b.candidate_id == self.hero_id), None)


def _fmt(value: float, digits: int = 0) -> str:
    return f"{value:,.{digits}f}"


def _poly_points(
    points: tuple[tuple[float, float], ...],
    tx: Callable[[float], float],
    ty: Callable[[float], float],
) -> str:
    return " ".join(f"{tx(x):.1f},{ty(y):.1f}" for x, y in points)


def _site_plan_svg(bundle: SiteRunBundle) -> str:
    parcel = bundle.parcel.polygon()
    pad = 36.0
    min_x, min_y, max_x, max_y = (float(value) for value in parcel.bounds)
    min_x -= pad
    min_y -= pad
    max_x += pad
    max_y += pad
    width_m, height_m = max_x - min_x, max_y - min_y
    view_w = 960.0
    scale = view_w / width_m
    view_h = height_m * scale

    def tx(x: float) -> float:
        return (x - min_x) * scale

    def ty(y: float) -> float:
        return view_h - (y - min_y) * scale

    parts = [
        f'<svg viewBox="0 0 {view_w:.0f} {view_h:.0f}" role="img" '
        'aria-label="Site plan with parcel, buildable envelope, and selected footprint" '
        'style="width:100%;height:auto">'
    ]
    road_widths = {
        "motorway": 12.0,
        "trunk": 11.0,
        "primary": 10.0,
        "secondary": 9.0,
        "tertiary": 8.0,
        "residential": 6.5,
        "unclassified": 6.0,
        "living_street": 5.0,
        "pedestrian": 4.0,
        "service": 3.5,
        "footway": 1.6,
        "path": 1.4,
        "cycleway": 2.0,
    }
    for road in bundle.context.roads:
        stroke_w = road_widths.get(road.highway, 5.0) * scale
        parts.append(
            f'<polyline points="{_poly_points(road.points, tx, ty)}" fill="none" '
            f'stroke="var(--map-road)" stroke-width="{stroke_w:.1f}" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
        )
    for building in bundle.context.buildings:
        parts.append(
            f'<polygon points="{_poly_points(building.points, tx, ty)}" '
            'fill="var(--map-building)" stroke="none"/>'
        )
    parts.append(
        f'<polygon points="{_poly_points(bundle.parcel.exterior, tx, ty)}" fill="none" '
        'stroke="var(--ink)" stroke-width="2" stroke-dasharray="10 5"/>'
    )
    parts.append(
        f'<polygon points="{_poly_points(bundle.envelope.exterior, tx, ty)}" '
        'fill="var(--envelope-fill)" stroke="var(--s1)" stroke-width="1.5" '
        'stroke-dasharray="3 4"/>'
    )
    hero = bundle.hero
    if hero is not None:
        holes = "".join(
            f" M {' L '.join(f'{tx(x):.1f} {ty(y):.1f}' for x, y in ring)} Z"
            for ring in hero.massing.footprint_holes
        )
        outer = " L ".join(f"{tx(x):.1f} {ty(y):.1f}" for x, y in hero.massing.footprint_exterior)
        parts.append(
            f'<path d="M {outer} Z{holes}" fill="var(--footprint-fill)" fill-rule="evenodd" '
            'stroke="var(--s1)" stroke-width="2.5"/>'
        )
    arrow_x, arrow_y = view_w - 44.0, 56.0
    parts.append(
        f'<g stroke="var(--ink)" fill="var(--ink)">'
        f'<line x1="{arrow_x}" y1="{arrow_y}" x2="{arrow_x}" y2="{arrow_y - 30}" stroke-width="1.5"/>'
        f'<path d="M {arrow_x - 5} {arrow_y - 26} L {arrow_x} {arrow_y - 38} L {arrow_x + 5} {arrow_y - 26} Z"/>'
        f'<text x="{arrow_x}" y="{arrow_y + 16}" text-anchor="middle" class="svg-label">N</text></g>'
    )
    bar_m = 20.0
    bar_px = bar_m * scale
    bar_x, bar_y = 24.0, view_h - 24.0
    parts.append(
        f'<g><line x1="{bar_x}" y1="{bar_y}" x2="{bar_x + bar_px:.1f}" y2="{bar_y}" '
        'stroke="var(--ink)" stroke-width="3"/>'
        f'<text x="{bar_x + bar_px / 2:.1f}" y="{bar_y - 8}" text-anchor="middle" '
        f'class="svg-label">{bar_m:.0f} m</text></g>'
    )
    parts.append("</svg>")
    return "".join(parts)


def _iso(u: float, v: float, z: float) -> tuple[float, float]:
    return (u - v) * 0.866, (u + v) * 0.5 - z


def _axon_svg(bundle: SiteRunBundle) -> str:
    hero = bundle.hero
    if hero is None:
        return "<p>No feasible building; nothing to draw.</p>"
    massing = hero.massing
    height = massing.height_m
    wings = sorted(massing.wings, key=lambda w: w.u_min + w.v_min)
    primary = max(massing.wings, key=lambda w: (w.u_max - w.u_min) * (w.v_max - w.v_min))
    horizontal = (primary.u_max - primary.u_min) >= (primary.v_max - primary.v_min)

    def bay_to_uv(x: float, y: float) -> tuple[float, float]:
        if horizontal:
            return primary.u_min + x, primary.v_min + y
        return primary.u_min + y, primary.v_min + x

    raw: list[tuple[float, float]] = []
    for wing in wings:
        for u, v in (
            (wing.u_min, wing.v_min),
            (wing.u_max, wing.v_min),
            (wing.u_max, wing.v_max),
            (wing.u_min, wing.v_max),
        ):
            raw.append(_iso(u, v, 0.0))
            raw.append(_iso(u, v, height))
    xs = [p[0] for p in raw]
    ys = [p[1] for p in raw]
    pad = 4.0
    min_x, max_x = min(xs) - pad, max(xs) + pad
    min_y, max_y = min(ys) - pad, max(ys) + pad + 2.0
    view_w = 960.0
    scale = view_w / (max_x - min_x)
    view_h = (max_y - min_y) * scale

    def pt(u: float, v: float, z: float) -> str:
        px, py = _iso(u, v, z)
        return f"{(px - min_x) * scale:.1f},{(py - min_y) * scale:.1f}"

    parts = [
        f'<svg viewBox="0 0 {view_w:.0f} {view_h:.0f}" role="img" '
        'aria-label="Axonometric of the selected massing with evaluated service routes" '
        'style="width:100%;height:auto">'
    ]
    for wing in wings:
        u0, v0, u1, v1 = wing.u_min, wing.v_min, wing.u_max, wing.v_max
        right = f"{pt(u1, v0, 0)} {pt(u1, v1, 0)} {pt(u1, v1, height)} {pt(u1, v0, height)}"
        left = f"{pt(u0, v1, 0)} {pt(u1, v1, 0)} {pt(u1, v1, height)} {pt(u0, v1, height)}"
        top = f"{pt(u0, v0, height)} {pt(u1, v0, height)} {pt(u1, v1, height)} {pt(u0, v1, height)}"
        parts.append(
            f'<polygon points="{right}" fill="var(--face-right)" stroke="var(--ink)" stroke-width="1"/>'
        )
        parts.append(
            f'<polygon points="{left}" fill="var(--face-left)" stroke="var(--ink)" stroke-width="1"/>'
        )
        parts.append(
            f'<polygon points="{top}" fill="var(--face-top)" stroke="var(--ink)" stroke-width="1"/>'
        )
        for floor in range(1, massing.floors):
            z = floor * massing.floor_height_m
            parts.append(
                f'<polyline points="{pt(u1, v0, z)} {pt(u1, v1, z)} {pt(u0, v1, z)}" '
                'fill="none" stroke="var(--ink)" stroke-opacity="0.22" stroke-width="0.7"/>'
            )
    shaft_u, shaft_v = bay_to_uv(*hero.shaft_center_uv)
    half = hero.shaft_side_m / 2.0
    su0, su1 = shaft_u - half, shaft_u + half
    sv0, sv1 = shaft_v - half, shaft_v + half
    shaft_top = height + 1.2
    for edge in ((su0, sv0), (su1, sv0), (su1, sv1), (su0, sv1)):
        parts.append(
            f'<line x1="{pt(*edge, 0.0).split(",")[0]}" y1="{pt(*edge, 0.0).split(",")[1]}" '
            f'x2="{pt(*edge, shaft_top).split(",")[0]}" y2="{pt(*edge, shaft_top).split(",")[1]}" '
            'stroke="var(--s1)" stroke-width="1.2" stroke-dasharray="5 4"/>'
        )
    parts.append(
        f'<polygon points="{pt(su0, sv0, shaft_top)} {pt(su1, sv0, shaft_top)} '
        f'{pt(su1, sv1, shaft_top)} {pt(su0, sv1, shaft_top)}" '
        'fill="var(--s1)" fill-opacity="0.55" stroke="var(--s1)" stroke-width="1.4"/>'
    )
    for system, points in hero.route_points:
        if len(points) < 2:
            continue
        color = SYSTEM_COLORS[system]
        path = " ".join(pt(*bay_to_uv(x, y), z) for x, y, z in points)
        parts.append(
            f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2.4" '
            'stroke-linejoin="round" stroke-opacity="0.95"/>'
        )
        end_u, end_v = bay_to_uv(points[-1][0], points[-1][1])
        ex, ey = pt(end_u, end_v, points[-1][2]).split(",")
        parts.append(f'<circle cx="{ex}" cy="{ey}" r="4" fill="{color}"/>')
    parts.append("</svg>")
    legend = "".join(
        f'<span class="key"><span class="swatch" style="background:{color}"></span>{name}</span>'
        for name, color in (
            ("Ventilation route", SYSTEM_COLORS["ventilation"]),
            ("Hydronic route", SYSTEM_COLORS["hydronic"]),
            ("Electrical route", SYSTEM_COLORS["electrical"]),
        )
    )
    legend += (
        '<span class="key"><span class="swatch swatch-dash"></span>Riser shaft (hidden)</span>'
    )
    return "".join(parts) + f'<div class="legend">{legend}</div>'


def _scatter_svg(bundle: SiteRunBundle) -> str:
    feasible = [b for b in bundle.buildings if b.feasible]
    if len(feasible) < 2:
        return ""

    def intensity(b: EvaluatedBuilding) -> tuple[float, float]:
        usable = max(b.totals.usable_area_m2, 1e-9)
        return (
            b.totals.annual_distribution_energy_kwh / usable,
            b.totals.modeled_cost_eur / usable,
        )

    xs = [intensity(b)[0] for b in feasible]
    ys = [intensity(b)[1] for b in feasible]
    gfas = [b.massing.gfa_m2 for b in feasible]
    x_lo, x_hi = min(xs), max(xs)
    y_lo, y_hi = min(ys), max(ys)

    def pad_for(lo: float, hi: float) -> float:
        spread = hi - lo
        return spread * 0.14 if spread > 0.0 else max(abs(hi) * 0.05, 1e-6)

    x_pad = pad_for(x_lo, x_hi)
    y_pad = pad_for(y_lo, y_hi)
    x_lo, x_hi = x_lo - x_pad, x_hi + x_pad
    y_lo, y_hi = y_lo - y_pad, y_hi + y_pad
    view_w, view_h = 960.0, 460.0
    m_left, m_right, m_top, m_bottom = 86.0, 24.0, 18.0, 56.0

    def sx(value: float) -> float:
        return m_left + (value - x_lo) / (x_hi - x_lo) * (view_w - m_left - m_right)

    def sy(value: float) -> float:
        return view_h - m_bottom - (value - y_lo) / (y_hi - y_lo) * (view_h - m_top - m_bottom)

    def ticks(lo: float, hi: float, count: int = 5) -> list[float]:
        step = (hi - lo) / (count - 1)
        return [lo + index * step for index in range(count)]

    parts = [
        f'<svg viewBox="0 0 {view_w:.0f} {view_h:.0f}" role="img" '
        'aria-label="Scatter of annual distribution energy versus modeled cost" '
        'style="width:100%;height:auto">'
    ]
    for value in ticks(x_lo + x_pad, x_hi - x_pad):
        parts.append(
            f'<line x1="{sx(value):.1f}" y1="{m_top}" x2="{sx(value):.1f}" '
            f'y2="{view_h - m_bottom}" stroke="var(--grid)" stroke-width="1"/>'
            f'<text x="{sx(value):.1f}" y="{view_h - m_bottom + 22}" text-anchor="middle" '
            f'class="svg-tick">{_fmt(value, 2)}</text>'
        )
    for value in ticks(y_lo + y_pad, y_hi - y_pad):
        parts.append(
            f'<line x1="{m_left}" y1="{sy(value):.1f}" x2="{view_w - m_right}" '
            f'y2="{sy(value):.1f}" stroke="var(--grid)" stroke-width="1"/>'
            f'<text x="{m_left - 10}" y="{sy(value):.1f}" text-anchor="end" dy="4" '
            f'class="svg-tick">{_fmt(value, 2)}</text>'
        )
    parts.append(
        f'<line x1="{m_left}" y1="{view_h - m_bottom}" x2="{view_w - m_right}" '
        f'y2="{view_h - m_bottom}" stroke="var(--axis)" stroke-width="1.5"/>'
        f'<text x="{(m_left + view_w - m_right) / 2:.0f}" y="{view_h - 8}" text-anchor="middle" '
        'class="svg-axis">Distribution-energy intensity proxy (kWh/yr per m² usable)</text>'
        f'<text x="18" y="{(m_top + view_h - m_bottom) / 2:.0f}" text-anchor="middle" '
        f'class="svg-axis" transform="rotate(-90 18 {(m_top + view_h - m_bottom) / 2:.0f})">'
        "Cost-intensity proxy (EUR per m² usable)</text>"
    )
    g_lo, g_hi = min(gfas), max(gfas)
    for building in sorted(feasible, key=lambda b: -b.massing.gfa_m2):
        totals = building.totals
        energy_i, cost_i = intensity(building)
        cx, cy = sx(energy_i), sy(cost_i)
        spread = (building.massing.gfa_m2 - g_lo) / (g_hi - g_lo) if g_hi > g_lo else 0.5
        radius = 7.0 + 11.0 * math.sqrt(spread)
        on_front = building.candidate_id in bundle.pareto_ids
        is_hero = building.candidate_id == bundle.hero_id
        fill = "var(--s1)" if on_front else "var(--dot-muted)"
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" fill="{fill}" '
            f'fill-opacity="0.85" stroke="var(--surface)" stroke-width="2" class="dot" '
            f'data-name="{html.escape(building.massing.name)}" '
            f'data-energy="{_fmt(totals.annual_distribution_energy_kwh)}" '
            f'data-cost="{_fmt(totals.modeled_cost_eur)}" '
            f'data-carbon="{_fmt(totals.modeled_carbon_kgco2e)}" '
            f'data-gfa="{_fmt(building.massing.gfa_m2)}"/>'
        )
        if is_hero:
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius + 5:.1f}" fill="none" '
                'stroke="var(--ink)" stroke-width="1.8" stroke-dasharray="4 3"/>'
            )
        if on_front:
            offset = radius + (12.0 if is_hero else 7.0)
            parts.append(
                f'<text x="{cx + offset:.1f}" y="{cy:.1f}" dy="4" class="svg-label">'
                f"{html.escape(building.massing.name)}</text>"
            )
    parts.append("</svg>")
    return "".join(parts)


def _table_rows(bundle: SiteRunBundle) -> str:
    rows = []
    order = sorted(
        bundle.buildings,
        key=lambda b: (not b.feasible, b.totals.annual_distribution_energy_kwh or math.inf),
    )
    for building in order:
        massing = building.massing
        totals = building.totals
        badge = ""
        if building.candidate_id == bundle.hero_id:
            badge = '<span class="badge badge-hero">selected</span>'
        elif building.candidate_id in bundle.pareto_ids:
            badge = '<span class="badge">pareto</span>'
        if building.feasible:
            cells = (
                f"<td>{_fmt(totals.annual_distribution_energy_kwh)}</td>"
                f"<td>{_fmt(totals.modeled_cost_eur)}</td>"
                f"<td>{_fmt(totals.modeled_carbon_kgco2e)}</td>"
                f"<td>{_fmt(totals.usable_area_m2)}</td>"
                f"<td>{building.topologies_feasible}/{building.topologies_evaluated}</td>"
            )
        else:
            reason = html.escape("; ".join(building.failure_reasons)[:120] or "infeasible")
            cells = f'<td colspan="5" class="fail">{reason}</td>'
        rows.append(
            "<tr>"
            f"<td>{html.escape(massing.name)} {badge}</td>"
            f"<td>{html.escape(massing.typology)}</td>"
            f"<td>{massing.floors}</td>"
            f"<td>{_fmt(massing.gfa_m2)}</td>"
            f"<td>{massing.far:.2f}</td>"
            f"<td>{massing.coverage:.2f}</td>"
            f"<td>{_fmt(massing.height_m, 1)}</td>"
            f"{cells}</tr>"
        )
    return "".join(rows)


def render_report(bundle: SiteRunBundle) -> str:
    hero = bundle.hero
    address_name = bundle.address.split(",")[0].strip() or "Site"
    title = f"{html.escape(address_name)} Site Study"
    provenance = (
        "parcel polygon provided as GeoJSON"
        if bundle.parcel.provenance == "provided_geojson"
        else f"assumed rectangular lot oriented to {html.escape(bundle.parcel.front_road_name)} — not a legal boundary"
    )
    hero_block = ""
    if hero is not None:
        totals = hero.totals
        evidence = "".join(
            f"<code>{html.escape(eid[:26])}…</code>" for eid in hero.headline_evidence_ids
        )
        hero_block = f"""
<section class="sheet">
  <h2><span class="sheet-no">Sheet 03</span>Selected massing — {html.escape(hero.massing.name)}</h2>
  <div class="stat-row">
    <div class="stat"><div class="stat-label">Gross floor area</div>
      <div class="stat-value">{_fmt(hero.massing.gfa_m2)}<span class="unit">m²</span></div>
      <div class="stat-sub">{hero.massing.floors} floors · FAR {hero.massing.far:.2f}</div></div>
    <div class="stat"><div class="stat-label">Distribution energy*</div>
      <div class="stat-value">{_fmt(totals.annual_distribution_energy_kwh)}<span class="unit">kWh/yr</span></div>
      <div class="stat-sub">fan + pump + feeder loss</div></div>
    <div class="stat"><div class="stat-label">Cost proxy*</div>
      <div class="stat-value">{_fmt(totals.modeled_cost_eur)}<span class="unit">EUR</span></div>
      <div class="stat-sub">service-spine scope only</div></div>
    <div class="stat"><div class="stat-label">Carbon proxy*</div>
      <div class="stat-value">{_fmt(totals.modeled_carbon_kgco2e)}<span class="unit">kgCO₂e</span></div>
      <div class="stat-sub">A1–A3, unsupported factors</div></div>
  </div>
  <p class="footnote">* Whole-building figures are the evaluated per-floor service bay
  ({_fmt(hero.bay_width_m, 1)} × {_fmt(hero.bay_depth_m, 1)} m) scaled by
  GFA / bay area = {totals.scale_factor:g}. {html.escape(totals.label)}.
  Evidence: {evidence}</p>
  <figure>{_axon_svg(bundle)}
  <figcaption>Axonometric. Service routes are the actual evaluated ground-floor routing
  solution (topology {html.escape(hero.choice.topology_family if hero.choice else "n/a")}),
  drawn from stored route geometry.</figcaption></figure>
</section>"""
    scatter = _scatter_svg(bundle)
    scatter_block = (
        f"""<section class="sheet">
  <h2><span class="sheet-no">Sheet 04</span>Trade-off space</h2>
  <figure>{scatter}
  <figcaption>Each dot is one massing candidate; dot area scales with gross floor area.
  <span class="key"><span class="swatch" style="background:var(--s1)"></span>Pareto front</span>
  <span class="key"><span class="swatch" style="background:var(--dot-muted)"></span>dominated</span>
  <span class="key"><span class="swatch swatch-ring"></span>selected</span>
  Hover a dot for details; the full table below is the authoritative view.</figcaption></figure>
  <div id="tooltip" class="tooltip" hidden></div>
</section>"""
        if scatter
        else ""
    )
    feasible_count = sum(1 for b in bundle.buildings if b.feasible)
    return f"""<title>{title}</title>
<style>
:root {{
  --surface:#fbfaf7; --page:#f4f2ec; --ink:#131311; --ink-2:#57554e; --muted:#898781;
  --grid:#e2e0d8; --axis:#c3c1b6; --hairline:#d9d6cc;
  --s1:#2a78d6; --s2:#eb6834; --s3:#1baf7a;
  --dot-muted:#a9a69b; --map-road:#e8e6de; --map-building:#dedbd0;
  --envelope-fill:rgba(42,120,214,0.07); --footprint-fill:rgba(42,120,214,0.28);
  --face-top:#efede6; --face-right:#dcd9cf; --face-left:#cbc8bd;
  --badge-bg:#e7e4da; --hero-badge:#2a78d6;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --surface:#1b1b19; --page:#121211; --ink:#f0efe9; --ink-2:#b9b7ac; --muted:#8b897f;
    --grid:#2b2b28; --axis:#3b3a35; --hairline:#33332f;
    --s1:#3987e5; --s2:#d95926; --s3:#199e70;
    --dot-muted:#5d5c55; --map-road:#242422; --map-building:#2c2c29;
    --envelope-fill:rgba(57,135,229,0.10); --footprint-fill:rgba(57,135,229,0.30);
    --face-top:#31312d; --face-right:#262622; --face-left:#1f1f1c;
    --badge-bg:#2e2e2a; --hero-badge:#3987e5;
  }}
}}
:root[data-theme="dark"] {{
  --surface:#1b1b19; --page:#121211; --ink:#f0efe9; --ink-2:#b9b7ac; --muted:#8b897f;
  --grid:#2b2b28; --axis:#3b3a35; --hairline:#33332f;
  --s1:#3987e5; --s2:#d95926; --s3:#199e70;
  --dot-muted:#5d5c55; --map-road:#242422; --map-building:#2c2c29;
  --envelope-fill:rgba(57,135,229,0.10); --footprint-fill:rgba(57,135,229,0.30);
  --face-top:#31312d; --face-right:#262622; --face-left:#1f1f1c;
  --badge-bg:#2e2e2a; --hero-badge:#3987e5;
}}
* {{ box-sizing:border-box }}
body {{
  margin:0; background:var(--page); color:var(--ink);
  font-family:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;
  font-size:15px; line-height:1.55;
}}
main {{ max-width:1080px; margin:0 auto; padding:28px 20px 72px }}
.titleblock {{
  border:2px solid var(--ink); background:var(--surface);
  display:grid; grid-template-columns:2.2fr 1fr 1fr; margin-bottom:26px;
}}
.titleblock > div {{ padding:14px 18px; border-right:1px solid var(--hairline) }}
.titleblock > div:last-child {{ border-right:none }}
.tb-label {{ font-family:"IBM Plex Mono",ui-monospace,monospace; font-size:10px;
  letter-spacing:0.14em; text-transform:uppercase; color:var(--muted); margin-bottom:4px }}
.tb-value {{ font-weight:600 }}
h1 {{ font-family:"IBM Plex Sans Condensed","IBM Plex Sans",sans-serif; font-weight:700;
  font-size:30px; margin:0; line-height:1.15; text-wrap:balance }}
h2 {{ font-family:"IBM Plex Sans Condensed","IBM Plex Sans",sans-serif; font-weight:600;
  font-size:21px; margin:0 0 14px; display:flex; align-items:baseline; gap:12px }}
.sheet-no {{ font-family:"IBM Plex Mono",ui-monospace,monospace; font-size:11px;
  letter-spacing:0.14em; text-transform:uppercase; color:var(--muted); white-space:nowrap }}
.sheet {{ background:var(--surface); border:1px solid var(--hairline); padding:22px 24px 20px;
  margin-bottom:26px }}
figure {{ margin:0 }}
figcaption {{ font-size:12.5px; color:var(--ink-2); margin-top:10px }}
.subtitle {{ color:var(--ink-2); margin:6px 0 0; font-size:13.5px }}
.stat-row {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
  gap:1px; background:var(--hairline); border:1px solid var(--hairline); margin-bottom:14px }}
.stat {{ background:var(--surface); padding:12px 16px }}
.stat-label {{ font-family:"IBM Plex Mono",ui-monospace,monospace; font-size:10px;
  letter-spacing:0.12em; text-transform:uppercase; color:var(--muted) }}
.stat-value {{ font-size:26px; font-weight:600; margin-top:2px }}
.stat-value .unit {{ font-size:13px; font-weight:400; color:var(--ink-2); margin-left:5px }}
.stat-sub {{ font-size:12px; color:var(--ink-2) }}
.footnote {{ font-size:12.5px; color:var(--ink-2) }}
.footnote code, td code {{ font-family:"IBM Plex Mono",ui-monospace,monospace; font-size:11px;
  background:var(--badge-bg); padding:1px 5px; margin-right:4px }}
.table-wrap {{ overflow-x:auto }}
table {{ border-collapse:collapse; width:100%; font-size:13.5px; font-variant-numeric:tabular-nums }}
th {{ text-align:left; font-family:"IBM Plex Mono",ui-monospace,monospace; font-size:10.5px;
  letter-spacing:0.1em; text-transform:uppercase; color:var(--muted); font-weight:500;
  border-bottom:1.5px solid var(--axis); padding:6px 10px 6px 0; white-space:nowrap }}
td {{ border-bottom:1px solid var(--grid); padding:7px 10px 7px 0; white-space:nowrap }}
td.fail {{ color:var(--muted); font-size:12.5px; white-space:normal }}
.badge {{ display:inline-block; font-family:"IBM Plex Mono",ui-monospace,monospace;
  font-size:9.5px; letter-spacing:0.1em; text-transform:uppercase; background:var(--badge-bg);
  color:var(--ink-2); padding:2px 7px; margin-left:6px; vertical-align:1px }}
.badge-hero {{ background:var(--hero-badge); color:#fff }}
.legend {{ display:flex; flex-wrap:wrap; gap:16px; margin-top:10px; font-size:12.5px;
  color:var(--ink-2) }}
.key {{ display:inline-flex; align-items:center; gap:6px; margin-right:14px }}
.swatch {{ width:12px; height:12px; display:inline-block }}
.swatch-dash {{ border:1.5px dashed var(--s1); background:transparent }}
.swatch-ring {{ border:1.8px dashed var(--ink); border-radius:50%; background:transparent }}
.svg-label {{ font-family:"IBM Plex Sans",sans-serif; font-size:13px; fill:var(--ink) }}
.svg-tick {{ font-family:"IBM Plex Mono",ui-monospace,monospace; font-size:11px; fill:var(--muted) }}
.svg-axis {{ font-family:"IBM Plex Sans",sans-serif; font-size:12.5px; fill:var(--ink-2) }}
.limits {{ font-size:13px; color:var(--ink-2) }}
.limits li {{ margin-bottom:4px }}
.tooltip {{ position:fixed; pointer-events:none; background:var(--ink); color:var(--surface);
  font-size:12px; line-height:1.5; padding:8px 11px; max-width:260px; z-index:10;
  font-variant-numeric:tabular-nums }}
.dot {{ cursor:pointer }}
</style>
<link rel="stylesheet"
 href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Sans+Condensed:wght@600;700&family=IBM+Plex+Mono:wght@400;500&display=swap">
<main>
<header class="titleblock">
  <div><h1>{title}</h1>
    <p class="subtitle">{html.escape(bundle.context.geocode.display_name)}</p></div>
  <div><div class="tb-label">Run</div><div class="tb-value"><code>{html.escape(bundle.run_id)}</code></div>
    <div class="tb-label" style="margin-top:10px">Seed</div><div class="tb-value">{bundle.seed}</div></div>
  <div><div class="tb-label">Date</div><div class="tb-value">{html.escape(bundle.created_at[:10])}</div>
    <div class="tb-label" style="margin-top:10px">Candidates</div>
    <div class="tb-value">{len(bundle.buildings)} massings · {feasible_count} feasible</div></div>
</header>

<section class="sheet">
  <h2><span class="sheet-no">Sheet 01</span>Site plan</h2>
  <figure>{_site_plan_svg(bundle)}
  <figcaption>
  <span class="key"><span class="swatch" style="border:2px dashed var(--ink);background:transparent"></span>parcel ({provenance})</span>
  <span class="key"><span class="swatch" style="border:1.5px dashed var(--s1);background:var(--envelope-fill)"></span>buildable envelope</span>
  <span class="key"><span class="swatch" style="background:var(--footprint-fill);border:2px solid var(--s1)"></span>selected footprint</span>
  Context roads and buildings © OpenStreetMap contributors (ODbL).
  </figcaption></figure>
</section>

<section class="sheet">
  <h2><span class="sheet-no">Sheet 02</span>Declared zoning inputs</h2>
  <div class="stat-row">
    <div class="stat"><div class="stat-label">Setbacks F/S/R</div>
      <div class="stat-value">{bundle.rules.front_setback_m:g}/{bundle.rules.side_setback_m:g}/{bundle.rules.rear_setback_m:g}<span class="unit">m</span></div></div>
    <div class="stat"><div class="stat-label">Height limit</div>
      <div class="stat-value">{bundle.rules.max_height_m:g}<span class="unit">m</span></div>
      <div class="stat-sub">≤ {bundle.rules.max_floors} floors @ {bundle.rules.floor_height_m:g} m</div></div>
    <div class="stat"><div class="stat-label">Max FAR</div>
      <div class="stat-value">{bundle.rules.max_far:g}</div>
      <div class="stat-sub">≤ {_fmt(bundle.envelope.max_gfa_m2)} m² GFA</div></div>
    <div class="stat"><div class="stat-label">Max coverage</div>
      <div class="stat-value">{bundle.rules.max_coverage:.0%}</div>
      <div class="stat-sub">≤ {_fmt(bundle.envelope.max_footprint_m2)} m² footprint</div></div>
  </div>
  <p class="footnote">These are user-declared inputs, not a jurisdictional zoning lookup.
  Parcel area {_fmt(bundle.envelope.parcel_area_m2)} m²; buildable envelope
  {_fmt(bundle.envelope.area_m2)} m² after the simplified setback model.</p>
</section>
{hero_block}{scatter_block}
<section class="sheet">
  <h2><span class="sheet-no">Sheet 05</span>All candidates</h2>
  <div class="table-wrap"><table>
  <thead><tr><th>Candidate</th><th>Typology</th><th>Floors</th><th>GFA m²</th><th>FAR</th>
  <th>Cov.</th><th>H m</th><th>Energy kWh/yr</th><th>Cost EUR</th><th>Carbon kg</th>
  <th>Usable m²</th><th>Topo ok</th></tr></thead>
  <tbody>{_table_rows(bundle)}</tbody></table></div>
  <p class="footnote">Energy, cost, carbon, and usable area are whole-building proxies:
  the best feasible service-spine topology for one representative per-floor bay, evaluated by the
  frozen Concordia-Lite discipline stack (Darcy–Weisbach ventilation and hydronics, radial feeder,
  conceptual timber member), scaled by GFA / bay area. “Topo ok” counts feasible topology choices
  in the evaluated sample.</p>
</section>

<section class="sheet">
  <h2><span class="sheet-no">Sheet 06</span>Scope and limitations</h2>
  <ul class="limits">
    <li>Massings are machine-generated from declared zoning inputs; no architect has reviewed them. All source campaigns are marked <em>unqualified</em> in the evaluator.</li>
    <li>The parcel is {provenance}.</li>
    <li>Setback model is simplified (front along the road-facing edge, one general setback elsewhere); no jurisdictional zoning database is consulted.</li>
    <li>One representative service bay per floor stands in for the whole building; whole-building numbers are declared proxies, not measurements.</li>
    <li>Cost and carbon factors are illustrative fixture values labeled unsupported by the evaluator; they are search proxies, not estimates.</li>
    <li>No structural system design, egress, fire, daylight, acoustics, or energy-code analysis is performed. Nothing here is permit-ready or a design.</li>
    <li>Best-found results hold only under the recorded seed ({bundle.seed}), topology budget, and model scope — never a global optimum.</li>
  </ul>
</section>
</main>
<script>
(function () {{
  var tip = document.getElementById("tooltip");
  if (!tip) return;
  document.querySelectorAll(".dot").forEach(function (dot) {{
    dot.addEventListener("mousemove", function (event) {{
      tip.innerHTML = "<strong>" + dot.dataset.name + "</strong><br>" +
        dot.dataset.energy + " kWh/yr · " + dot.dataset.cost + " EUR<br>" +
        dot.dataset.carbon + " kgCO₂e · GFA " + dot.dataset.gfa + " m²";
      tip.hidden = false;
      tip.style.left = Math.min(event.clientX + 14, window.innerWidth - 280) + "px";
      tip.style.top = (event.clientY + 14) + "px";
    }});
    dot.addEventListener("mouseleave", function () {{ tip.hidden = true; }});
  }});
}})();
</script>
"""


def export_hero_glb(bundle: SiteRunBundle, path: Path) -> bool:
    hero = bundle.hero
    if hero is None:
        return False
    import numpy as np
    import trimesh

    meshes = []
    for wing in hero.massing.wings:
        extent = (wing.u_max - wing.u_min, wing.v_max - wing.v_min, hero.massing.height_m)
        center = (
            (wing.u_min + wing.u_max) / 2.0,
            (wing.v_min + wing.v_max) / 2.0,
            hero.massing.height_m / 2.0,
        )
        box = trimesh.creation.box(extents=extent)
        box.apply_translation(np.array(center))
        meshes.append(box)
    scene = trimesh.Scene(meshes)
    path.write_bytes(scene.export(file_type="glb"))  # type: ignore[no-untyped-call]
    return True


def write_bundle(bundle: SiteRunBundle, out_root: Path) -> Path:
    out_dir = out_root / bundle.run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "site_run.json").write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "report.html").write_text(render_report(bundle), encoding="utf-8")
    export_hero_glb(bundle, out_dir / "hero_massing.glb")
    return out_dir


def bundle_run_id(address: str, seed: int) -> str:
    import hashlib

    digest = hashlib.sha256(f"{address.strip().lower()}|{seed}".encode()).hexdigest()[:12]
    return f"site_{digest}"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def summary_json(bundle: SiteRunBundle) -> str:
    hero = bundle.hero
    return json.dumps(
        {
            "run_id": bundle.run_id,
            "address": bundle.address,
            "massings": len(bundle.buildings),
            "feasible": sum(1 for b in bundle.buildings if b.feasible),
            "pareto": len(bundle.pareto_ids),
            "hero": hero.massing.name if hero else None,
            "hero_gfa_m2": hero.massing.gfa_m2 if hero else None,
            "wall_time_s": bundle.wall_time_s,
        },
        indent=2,
    )
