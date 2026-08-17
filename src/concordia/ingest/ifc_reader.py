"""Deterministic IFC metadata and placement reader.

IfcOpenShell is the qualification path.  A small STEP-stream fallback keeps
source-contract diagnostics usable when native geometry wheels are unavailable;
fallback results explicitly do not claim geometry coverage.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from concordia.ingest.acquisition import portable_path, sha256_file

_ENTITY_PATTERN = re.compile(r"^#(?P<id>\d+)\s*=\s*(?P<type>IFC[A-Z0-9_]+)\((?P<body>.*)\);$")
_SCHEMA_PATTERN = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.IGNORECASE)

TRACKED_PLACEMENT_TYPES = frozenset(
    {
        "IfcSpace",
        "IfcWall",
        "IfcWallStandardCase",
        "IfcSlab",
        "IfcBeam",
        "IfcColumn",
        "IfcMember",
        "IfcPlate",
        "IfcOpeningElement",
        "IfcDuctSegment",
        "IfcDuctFitting",
        "IfcPipeSegment",
        "IfcPipeFitting",
        "IfcCableCarrierSegment",
        "IfcCableCarrierFitting",
        "IfcCableSegment",
        "IfcFlowTerminal",
        "IfcSanitaryTerminal",
        "IfcFireSuppressionTerminal",
        "IfcAirTerminal",
        "IfcLightFixture",
        "IfcDistributionControlElement",
        "IfcDistributionBoard",
        "IfcElectricDistributionBoard",
        "IfcUnitaryEquipment",
        "IfcFan",
        "IfcPump",
    }
)


@dataclass(frozen=True, slots=True)
class StoreyRecord:
    source_entity_id: int
    guid: str | None
    name: str | None
    elevation_m: float | None
    placement_z_m: float | None
    stable_id: str


@dataclass(frozen=True, slots=True)
class PlacementSample:
    source_entity_id: int
    guid: str | None
    ifc_class: str
    name: str | None
    x_m: float
    y_m: float
    z_m: float
    stable_id: str


@dataclass(slots=True)
class IfcAudit:
    path: str
    filename: str
    discipline: str
    phase: str
    byte_size: int
    sha256: str
    parser: str
    parser_version: str | None
    parse_status: str
    schema: str | None
    header: dict[str, Any]
    length_unit_scale_to_m: float | None
    entity_count: int
    entity_counts: dict[str, int]
    storeys: list[StoreyRecord]
    systems: list[dict[str, Any]]
    placement_samples: list[PlacementSample]
    placement_sample_counts: dict[str, int]
    placement_bbox_m: dict[str, list[float]] | None
    placement_errors: int
    geometry_coverage: dict[str, Any]
    unit_inventory: list[dict[str, Any]] = field(default_factory=list)
    property_set_counts: dict[str, int] = field(default_factory=dict)
    property_name_counts: dict[str, int] = field(default_factory=dict)
    quantity_set_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["storeys"] = [asdict(item) for item in self.storeys]
        result["placement_samples"] = [asdict(item) for item in self.placement_samples]
        return result


def stable_entity_id(
    source_hash: str,
    discipline: str,
    guid: str | None,
    phase: str,
    semantic_role: str,
    source_entity_id: int,
) -> str:
    identity = "|".join(
        (
            source_hash,
            discipline,
            guid or f"step-{source_entity_id}",
            phase,
            semantic_role,
        )
    )
    return f"src_{hashlib.sha256(identity.encode()).hexdigest()[:24]}"


def _safe_text(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _header_value(sequence: Any) -> list[str]:
    if sequence is None:
        return []
    try:
        return [str(item) for item in sequence]
    except TypeError:
        return [str(sequence)]


def _sample_accept(count: int, limit: int) -> bool:
    """Retain a deterministic prefix; counts still cover the full file."""

    return count <= limit


def _unit_inventory(model: Any) -> list[dict[str, Any]]:
    """Return a compact inventory of explicitly assigned IFC project units."""

    projects = model.by_type("IfcProject")
    if not projects:
        return []
    assignment = getattr(projects[0], "UnitsInContext", None)
    units = getattr(assignment, "Units", None) if assignment is not None else None
    records: list[dict[str, Any]] = []
    for unit in units or ():
        record: dict[str, Any] = {
            "source_entity_id": int(unit.id()),
            "ifc_class": str(unit.is_a()),
            "unit_type": _safe_text(getattr(unit, "UnitType", None)),
            "name": _safe_text(getattr(unit, "Name", None)),
            "prefix": _safe_text(getattr(unit, "Prefix", None)),
        }
        conversion = getattr(unit, "ConversionFactor", None)
        value_component = (
            getattr(conversion, "ValueComponent", None) if conversion is not None else None
        )
        if value_component is not None:
            record["conversion_value"] = getattr(value_component, "wrappedValue", None)
        records.append(record)
    records.sort(
        key=lambda item: (
            item["unit_type"] or "",
            item["ifc_class"],
            item["source_entity_id"],
        )
    )
    return records


def _scan_with_ifcopenshell(
    path: Path,
    discipline: str,
    phase: str,
    source_hash: str,
    sample_limit_per_type: int,
) -> IfcAudit:
    import ifcopenshell
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale

    model = ifcopenshell.open(path.as_posix())
    parser_version = getattr(ifcopenshell, "version", None)
    if parser_version is None:
        parser_version = importlib.metadata.version("ifcopenshell")
    scale = float(calculate_unit_scale(model))
    counts: Counter[str] = Counter()
    property_set_counts: Counter[str] = Counter()
    property_name_counts: Counter[str] = Counter()
    quantity_set_counts: Counter[str] = Counter()
    sample_counts: Counter[str] = Counter()
    samples: list[PlacementSample] = []
    placement_errors = 0
    minimum = [float("inf"), float("inf"), float("inf")]
    maximum = [float("-inf"), float("-inf"), float("-inf")]
    for entity in model:
        ifc_class = entity.is_a()
        counts[ifc_class] += 1
        if ifc_class == "IfcPropertySet":
            property_set_name = _safe_text(getattr(entity, "Name", None)) or "(unnamed)"
            property_set_counts[property_set_name] += 1
            for prop in getattr(entity, "HasProperties", None) or ():
                property_name = _safe_text(getattr(prop, "Name", None)) or "(unnamed)"
                property_name_counts[f"{property_set_name}.{property_name}"] += 1
        elif ifc_class == "IfcElementQuantity":
            quantity_set_name = _safe_text(getattr(entity, "Name", None)) or "(unnamed)"
            quantity_set_counts[quantity_set_name] += 1
        if ifc_class not in TRACKED_PLACEMENT_TYPES:
            continue
        placement = getattr(entity, "ObjectPlacement", None)
        if placement is None:
            continue
        sample_counts[ifc_class] += 1
        try:
            matrix = get_local_placement(placement)
            x_m, y_m, z_m = (float(matrix[index, 3]) * scale for index in range(3))
            for index, coordinate in enumerate((x_m, y_m, z_m)):
                minimum[index] = min(minimum[index], coordinate)
                maximum[index] = max(maximum[index], coordinate)
            if _sample_accept(sample_counts[ifc_class], sample_limit_per_type):
                guid = _safe_text(getattr(entity, "GlobalId", None))
                samples.append(
                    PlacementSample(
                        source_entity_id=int(entity.id()),
                        guid=guid,
                        ifc_class=ifc_class,
                        name=_safe_text(getattr(entity, "Name", None)),
                        x_m=x_m,
                        y_m=y_m,
                        z_m=z_m,
                        stable_id=stable_entity_id(
                            source_hash,
                            discipline,
                            guid,
                            phase,
                            ifc_class,
                            int(entity.id()),
                        ),
                    )
                )
        except (AttributeError, RuntimeError, TypeError, ValueError):
            placement_errors += 1

    storeys: list[StoreyRecord] = []
    for storey in model.by_type("IfcBuildingStorey"):
        placement_z: float | None = None
        try:
            placement_z = float(get_local_placement(storey.ObjectPlacement)[2, 3]) * scale
        except (AttributeError, RuntimeError, TypeError, ValueError):
            placement_errors += 1
        elevation = getattr(storey, "Elevation", None)
        elevation_m = float(elevation) * scale if elevation is not None else None
        guid = _safe_text(getattr(storey, "GlobalId", None))
        storeys.append(
            StoreyRecord(
                source_entity_id=int(storey.id()),
                guid=guid,
                name=_safe_text(getattr(storey, "Name", None)),
                elevation_m=elevation_m,
                placement_z_m=placement_z,
                stable_id=stable_entity_id(
                    source_hash,
                    discipline,
                    guid,
                    phase,
                    "IfcBuildingStorey",
                    int(storey.id()),
                ),
            )
        )
    storeys.sort(
        key=lambda item: (
            item.placement_z_m if item.placement_z_m is not None else float("inf"),
            item.name or "",
        )
    )

    systems = []
    for system in model.by_type("IfcSystem"):
        systems.append(
            {
                "source_entity_id": int(system.id()),
                "ifc_class": system.is_a(),
                "guid": _safe_text(getattr(system, "GlobalId", None)),
                "name": _safe_text(getattr(system, "Name", None)),
                "description": _safe_text(getattr(system, "Description", None)),
                "predefined_type": _safe_text(getattr(system, "PredefinedType", None)),
            }
        )
    systems.sort(key=lambda item: (item["ifc_class"], item["name"] or "", item["source_entity_id"]))

    file_name = model.header.file_name
    header = {
        "name": _safe_text(getattr(file_name, "name", None)),
        "time_stamp": _safe_text(getattr(file_name, "time_stamp", None)),
        "author": _header_value(getattr(file_name, "author", None)),
        "organization": _header_value(getattr(file_name, "organization", None)),
        "preprocessor_version": _safe_text(getattr(file_name, "preprocessor_version", None)),
        "originating_system": _safe_text(getattr(file_name, "originating_system", None)),
        "authorization": _safe_text(getattr(file_name, "authorization", None)),
    }
    bbox = None
    if minimum[0] != float("inf"):
        bbox = {"min": minimum, "max": maximum}
    warnings = []
    if placement_errors:
        warnings.append(f"{placement_errors} tracked object placements could not be resolved")
    return IfcAudit(
        path=portable_path(path),
        filename=path.name,
        discipline=discipline,
        phase=phase,
        byte_size=path.stat().st_size,
        sha256=source_hash,
        parser="ifcopenshell",
        parser_version=str(parser_version),
        parse_status="pass",
        schema=str(model.schema),
        header=header,
        length_unit_scale_to_m=scale,
        entity_count=sum(counts.values()),
        entity_counts=dict(sorted(counts.items())),
        storeys=storeys,
        systems=systems,
        placement_samples=samples,
        placement_sample_counts=dict(sorted(sample_counts.items())),
        placement_bbox_m=bbox,
        placement_errors=placement_errors,
        geometry_coverage={
            "status": "not_evaluated",
            "attempted_products": 0,
            "successful_products": 0,
            "note": "Placement audit is not a triangulated-geometry audit.",
        },
        unit_inventory=_unit_inventory(model),
        property_set_counts=dict(sorted(property_set_counts.items())),
        property_name_counts=dict(sorted(property_name_counts.items())),
        quantity_set_counts=dict(sorted(quantity_set_counts.items())),
        warnings=warnings,
    )


def _iter_step_statements(path: Path) -> Iterator[str]:
    buffer: list[str] = []
    in_data = False
    with path.open("r", encoding="utf-8", errors="replace", newline="") as stream:
        for raw_line in stream:
            line = raw_line.strip()
            if not in_data:
                if line.upper() == "DATA;":
                    in_data = True
                continue
            if line.upper() == "ENDSEC;":
                return
            if not line:
                continue
            buffer.append(line)
            if line.endswith(";"):
                yield "".join(buffer)
                buffer.clear()
    if buffer:
        yield "".join(buffer)


def split_step_arguments(body: str) -> list[str]:
    values: list[str] = []
    start = 0
    depth = 0
    quoted = False
    index = 0
    while index < len(body):
        char = body[index]
        if char == "'":
            if quoted and index + 1 < len(body) and body[index + 1] == "'":
                index += 2
                continue
            quoted = not quoted
        elif not quoted:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == "," and depth == 0:
                values.append(body[start:index].strip())
                start = index + 1
        index += 1
    values.append(body[start:].strip())
    return values


def _decode_step_string(value: str) -> str | None:
    if value == "$":
        return None
    if len(value) >= 2 and value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    return value


def _scan_step_fallback(path: Path, discipline: str, phase: str, source_hash: str) -> IfcAudit:
    counts: Counter[str] = Counter()
    property_set_counts: Counter[str] = Counter()
    property_name_counts: Counter[str] = Counter()
    quantity_set_counts: Counter[str] = Counter()
    storeys: list[StoreyRecord] = []
    with path.open("r", encoding="utf-8", errors="replace") as stream:
        header_text = "".join(next(stream, "") for _ in range(16))
    schema_match = _SCHEMA_PATTERN.search(header_text)
    schema = schema_match.group(1) if schema_match else None
    for statement in _iter_step_statements(path):
        match = _ENTITY_PATTERN.match(statement)
        if match is None:
            continue
        entity_id = int(match.group("id"))
        ifc_class = match.group("type").title().replace("Ifc", "Ifc", 1)
        # Restore conventional IfcCamel-ish names only for the count key used by tests.
        raw_type = match.group("type")
        counts[raw_type] += 1
        values = split_step_arguments(match.group("body"))
        if raw_type == "IFCPROPERTYSET":
            property_set_name = _decode_step_string(values[2]) if len(values) > 2 else None
            property_set_counts[property_set_name or "(unnamed)"] += 1
        elif raw_type.startswith("IFCPROPERTY") and values:
            property_name_counts[_decode_step_string(values[0]) or "(unnamed)"] += 1
        elif raw_type == "IFCELEMENTQUANTITY":
            quantity_set_name = _decode_step_string(values[2]) if len(values) > 2 else None
            quantity_set_counts[quantity_set_name or "(unnamed)"] += 1
        if raw_type == "IFCBUILDINGSTOREY":
            guid = _decode_step_string(values[0]) if values else None
            name = _decode_step_string(values[2]) if len(values) > 2 else None
            elevation: float | None = None
            if values and values[-1] not in {"$", "*"}:
                try:
                    elevation = float(values[-1])
                except ValueError:
                    elevation = None
            storeys.append(
                StoreyRecord(
                    source_entity_id=entity_id,
                    guid=guid,
                    name=name,
                    elevation_m=elevation,
                    placement_z_m=None,
                    stable_id=stable_entity_id(
                        source_hash,
                        discipline,
                        guid,
                        phase,
                        ifc_class,
                        entity_id,
                    ),
                )
            )
    warnings = [
        "IfcOpenShell was unavailable; fallback STEP parsing does not qualify geometry, units, "
        "or world placements."
    ]
    return IfcAudit(
        path=portable_path(path),
        filename=path.name,
        discipline=discipline,
        phase=phase,
        byte_size=path.stat().st_size,
        sha256=source_hash,
        parser="step_stream_fallback",
        parser_version=None,
        parse_status="partial",
        schema=schema,
        header={},
        length_unit_scale_to_m=None,
        entity_count=sum(counts.values()),
        entity_counts=dict(sorted(counts.items())),
        storeys=storeys,
        systems=[],
        placement_samples=[],
        placement_sample_counts={},
        placement_bbox_m=None,
        placement_errors=0,
        geometry_coverage={
            "status": "not_modeled",
            "attempted_products": 0,
            "successful_products": 0,
        },
        property_set_counts=dict(sorted(property_set_counts.items())),
        property_name_counts=dict(sorted(property_name_counts.items())),
        quantity_set_counts=dict(sorted(quantity_set_counts.items())),
        warnings=warnings,
    )


def read_ifc_audit(
    path: Path,
    discipline: str,
    *,
    phase: str = "building_permit",
    validate_ifcopenshell: bool = True,
    sample_limit_per_type: int = 2_500,
) -> IfcAudit:
    """Parse one IFC and return a source-grounded, JSON-serializable audit."""

    path = path.resolve()
    source_hash = sha256_file(path)
    if validate_ifcopenshell:
        try:
            return _scan_with_ifcopenshell(
                path,
                discipline,
                phase,
                source_hash,
                sample_limit_per_type,
            )
        except ModuleNotFoundError:
            pass
    return _scan_step_fallback(path, discipline, phase, source_hash)


def placement_samples_by_class(audit: IfcAudit) -> dict[str, list[PlacementSample]]:
    grouped: dict[str, list[PlacementSample]] = defaultdict(list)
    for sample in audit.placement_samples:
        grouped[sample.ifc_class].append(sample)
    return dict(grouped)
