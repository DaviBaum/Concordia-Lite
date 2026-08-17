"""Budgeted IFC triangulation and dependency-free binary glTF export."""

from __future__ import annotations

import json
import os
import struct
import sys
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from concordia.ingest.acquisition import portable_path, sha256_file, write_json_atomic
from concordia.ingest.ifc_reader import stable_entity_id

LAYER_TYPES: dict[str, tuple[str, ...]] = {
    "architecture": (
        "IfcWall",
        "IfcCurtainWall",
        "IfcSlab",
        "IfcRoof",
        "IfcDoor",
        "IfcWindow",
        "IfcStair",
        "IfcRamp",
        "IfcColumn",
        "IfcBeam",
    ),
    "site": ("IfcSite", "IfcGeographicElement", "IfcSlab"),
    "structure": (
        "IfcBeam",
        "IfcColumn",
        "IfcMember",
        "IfcPlate",
        "IfcSlab",
        "IfcWall",
        "IfcElementAssembly",
    ),
    "hvac_plumbing_sprinkler": (
        "IfcDuctSegment",
        "IfcPipeSegment",
        "IfcDuctFitting",
        "IfcPipeFitting",
        "IfcFlowTerminal",
        "IfcDistributionFlowElement",
        "IfcFireSuppressionTerminal",
    ),
    "electrical": (
        "IfcCableCarrierSegment",
        "IfcCableCarrierFitting",
        "IfcCableSegment",
        "IfcLightFixture",
        "IfcDistributionControlElement",
        "IfcElectricDistributionBoard",
    ),
}

LAYER_COLORS: dict[str, tuple[float, float, float, float]] = {
    "architecture": (0.82, 0.85, 0.88, 1.0),
    "site": (0.35, 0.48, 0.34, 1.0),
    "structure": (0.78, 0.54, 0.28, 1.0),
    "hvac_plumbing_sprinkler": (0.19, 0.60, 0.86, 1.0),
    "electrical": (0.95, 0.73, 0.18, 1.0),
}


@dataclass(slots=True)
class MeshLayer:
    discipline: str
    source_path: str
    source_sha256: str
    positions: list[float] = field(default_factory=list)
    indices: list[int] = field(default_factory=list)
    elements: list[dict[str, Any]] = field(default_factory=list)
    candidate_products: int = 0
    scheduled_products: int = 0
    attempted_products: int = 0
    successful_products: int = 0
    skipped_products: int = 0
    triangle_budget: int = 0
    product_budget: int = 0
    truncated: bool = False
    stop_reason: str = "source_exhausted"
    errors: list[str] = field(default_factory=list)

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3


class GeometryUnavailable(RuntimeError):
    """Raised when the qualified IfcOpenShell geometry path is unavailable."""


def _products_for_layer(model: Any, discipline: str) -> list[Any]:
    seen: set[int] = set()
    by_type: list[list[Any]] = []
    for ifc_class in LAYER_TYPES.get(discipline, ("IfcProduct",)):
        try:
            candidates = [item for item in model.by_type(ifc_class) if item.id() not in seen]
        except RuntimeError:
            candidates = []
        candidates.sort(key=lambda item: int(item.id()))
        for item in candidates:
            seen.add(int(item.id()))
        by_type.append(candidates)
    # Round-robin prevents a large pipe collection from exhausting the budget
    # before other source system classes receive any visual coverage.
    result: list[Any] = []
    max_length = max((len(items) for items in by_type), default=0)
    for index in range(max_length):
        for items in by_type:
            if index < len(items):
                result.append(items[index])
    return result


def extract_mesh_layer(
    path: Path,
    discipline: str,
    *,
    max_triangles: int = 150_000,
    max_products: int = 2_500,
    sufficient_fill_ratio: float = 0.95,
    workers: int = 1,
) -> MeshLayer:
    if max_triangles <= 0:
        raise ValueError("max_triangles must be positive")
    if max_products <= 0:
        raise ValueError("max_products must be positive")
    if not 0 < sufficient_fill_ratio <= 1:
        raise ValueError("sufficient_fill_ratio must be in (0, 1]")
    try:
        import ifcopenshell
        import ifcopenshell.geom
    except ModuleNotFoundError as error:  # pragma: no cover - qualified env has the wheel
        raise GeometryUnavailable("IfcOpenShell geometry support is not installed") from error

    source_hash = sha256_file(path)
    model = ifcopenshell.open(path.as_posix())
    products = _products_for_layer(model, discipline)
    scheduled_products = products[:max_products]
    layer = MeshLayer(
        discipline=discipline,
        source_path=path.name,
        source_sha256=source_hash,
        candidate_products=len(products),
        scheduled_products=len(scheduled_products),
        triangle_budget=max_triangles,
        product_budget=max_products,
    )
    if not products:
        return layer
    settings = ifcopenshell.geom.settings()  # type: ignore[no-untyped-call]
    settings.set(settings.USE_WORLD_COORDS, True)
    iterator = ifcopenshell.geom.iterator(
        settings,
        model,
        max(1, workers),
        include=scheduled_products,
    )
    if not iterator.initialize():
        layer.errors.append("IfcOpenShell geometry iterator did not initialize")
        layer.stop_reason = "iterator_initialization_failed"
        layer.truncated = True
        return layer
    sufficient_triangles = max(1, int(max_triangles * sufficient_fill_ratio))
    while True:
        shape = iterator.get()  # type: ignore[no-untyped-call]
        layer.attempted_products += 1
        vertices = list(shape.geometry.verts)
        faces = list(shape.geometry.faces)
        triangles = len(faces) // 3
        if triangles and layer.triangle_count + triangles <= max_triangles:
            vertex_offset = len(layer.positions) // 3
            index_start = len(layer.indices)
            layer.positions.extend(float(value) for value in vertices)
            layer.indices.extend(vertex_offset + int(value) for value in faces)
            guid = str(getattr(shape, "guid", "")) or None
            source_id = int(getattr(shape, "id", 0))
            layer.elements.append(
                {
                    "source_entity_id": source_id,
                    "guid": guid,
                    "stable_id": stable_entity_id(
                        source_hash,
                        discipline,
                        guid,
                        "building_permit",
                        "triangulated_product",
                        source_id,
                    ),
                    "vertex_start": vertex_offset,
                    "vertex_count": len(vertices) // 3,
                    "index_start": index_start,
                    "index_count": len(faces),
                }
            )
            layer.successful_products += 1
        else:
            layer.skipped_products += 1
            if triangles:
                layer.truncated = True
        if layer.triangle_count >= sufficient_triangles:
            layer.truncated = True
            layer.stop_reason = (
                "triangle_budget_reached"
                if layer.triangle_count >= max_triangles
                else "sufficient_geometry_reached"
            )
            break
        if not iterator.next():
            break
    if layer.stop_reason == "source_exhausted" and len(products) > len(scheduled_products):
        layer.stop_reason = "product_budget_reached"
    layer.truncated = layer.truncated or (layer.successful_products < layer.candidate_products)
    return layer


def _bounds(positions: Sequence[float]) -> tuple[list[float], list[float]]:
    minimum = [float("inf"), float("inf"), float("inf")]
    maximum = [float("-inf"), float("-inf"), float("-inf")]
    for index in range(0, len(positions), 3):
        for axis in range(3):
            value = positions[index + axis]
            minimum[axis] = min(minimum[axis], value)
            maximum[axis] = max(maximum[axis], value)
    return minimum, maximum


def _pad4(data: bytes, padding: bytes = b"\x00") -> bytes:
    return data + padding * ((-len(data)) % 4)


def _native_array_bytes(typecode: str, values: Sequence[float] | Sequence[int]) -> bytes:
    output = array(typecode, values)
    if sys.byteorder != "little":  # pragma: no cover - supported targets are little-endian
        output.byteswap()
    return output.tobytes()


def _write_glb(
    layers: list[MeshLayer], output_path: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    populated = [layer for layer in layers if layer.positions and layer.indices]
    if not populated:
        raise GeometryUnavailable("no source product geometry could be triangulated")
    all_positions = [value for layer in populated for value in layer.positions]
    source_min, source_max = _bounds(all_positions)
    origin = [(source_min[index] + source_max[index]) / 2 for index in range(3)]
    binary = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    primitives: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    sidecar_layers: list[dict[str, Any]] = []
    for material_index, layer in enumerate(populated):
        transformed: list[float] = []
        for index in range(0, len(layer.positions), 3):
            x, y, z = layer.positions[index : index + 3]
            transformed.extend((x - origin[0], z - origin[2], -(y - origin[1])))
        position_min, position_max = _bounds(transformed)
        position_bytes = _native_array_bytes("f", transformed)
        position_offset = len(binary)
        binary.extend(position_bytes)
        binary.extend(b"\x00" * ((-len(binary)) % 4))
        position_view = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": position_offset,
                "byteLength": len(position_bytes),
                "target": 34962,
            }
        )
        position_accessor = len(accessors)
        accessors.append(
            {
                "bufferView": position_view,
                "componentType": 5126,
                "count": len(transformed) // 3,
                "type": "VEC3",
                "min": position_min,
                "max": position_max,
            }
        )
        index_bytes = _native_array_bytes("I", layer.indices)
        index_offset = len(binary)
        binary.extend(index_bytes)
        binary.extend(b"\x00" * ((-len(binary)) % 4))
        index_view = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": index_offset,
                "byteLength": len(index_bytes),
                "target": 34963,
            }
        )
        index_accessor = len(accessors)
        accessors.append(
            {
                "bufferView": index_view,
                "componentType": 5125,
                "count": len(layer.indices),
                "type": "SCALAR",
                "min": [min(layer.indices)],
                "max": [max(layer.indices)],
            }
        )
        color = LAYER_COLORS.get(layer.discipline, (0.7, 0.7, 0.7, 1.0))
        materials.append(
            {
                "name": layer.discipline,
                "pbrMetallicRoughness": {
                    "baseColorFactor": list(color),
                    "metallicFactor": 0.05,
                    "roughnessFactor": 0.78,
                },
                "doubleSided": True,
            }
        )
        primitives.append(
            {
                "attributes": {"POSITION": position_accessor},
                "indices": index_accessor,
                "material": material_index,
                "mode": 4,
                "extras": {
                    "discipline": layer.discipline,
                    "source_sha256": layer.source_sha256,
                },
            }
        )
        sidecar_layers.append(
            {
                "discipline": layer.discipline,
                "source_file": layer.source_path,
                "source_sha256": layer.source_sha256,
                "candidate_products": layer.candidate_products,
                "scheduled_products": layer.scheduled_products,
                "attempted_products": layer.attempted_products,
                "successful_products": layer.successful_products,
                "skipped_products": layer.skipped_products,
                "scheduled_without_result": max(
                    0,
                    layer.scheduled_products - layer.attempted_products,
                ),
                "unscheduled_products": max(
                    0,
                    layer.candidate_products - layer.scheduled_products,
                ),
                "triangles": layer.triangle_count,
                "triangle_budget": layer.triangle_budget,
                "product_budget": layer.product_budget,
                "truncated": layer.truncated,
                "stop_reason": layer.stop_reason,
                "elements": layer.elements,
                "errors": layer.errors,
            }
        )
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "Concordia-Lite IfcOpenShell source exporter",
            "extras": {
                "coordinate_conversion": "IFC Z-up to glTF Y-up: (x,z,-y)",
                "source_origin_m": origin,
                "source_hashes": [layer.source_sha256 for layer in populated],
            },
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "BIM4LCA federation"}],
        "meshes": [{"name": "discipline layers", "primitives": primitives}],
        "materials": materials,
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    json_bytes = _pad4(
        json.dumps(gltf, sort_keys=True, separators=(",", ":")).encode("utf-8"), b" "
    )
    binary_bytes = _pad4(bytes(binary))
    total_length = 12 + 8 + len(json_bytes) + 8 + len(binary_bytes)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(struct.pack("<4sII", b"glTF", 2, total_length))
        stream.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
        stream.write(json_bytes)
        stream.write(struct.pack("<I4s", len(binary_bytes), b"BIN\x00"))
        stream.write(binary_bytes)
    os.replace(temporary, output_path)
    summary = {
        "path": portable_path(output_path),
        "byte_size": output_path.stat().st_size,
        "sha256": sha256_file(output_path),
        "source_origin_m": origin,
        "source_bbox_m": {"min": source_min, "max": source_max},
        "triangle_count": sum(layer.triangle_count for layer in populated),
        "layer_count": len(populated),
    }
    return summary, sidecar_layers


def export_federation_glb(
    sources: Mapping[str, Path],
    output_glb: Path,
    semantic_sidecar: Path,
    *,
    max_triangles_per_layer: int = 150_000,
    max_products_per_layer: int = 2_500,
    sufficient_fill_ratio: float = 0.95,
) -> dict[str, Any]:
    """Export actual budgeted source geometry and a source-ID semantic sidecar."""

    layers = [
        extract_mesh_layer(
            path,
            discipline,
            max_triangles=max_triangles_per_layer,
            max_products=max_products_per_layer,
            sufficient_fill_ratio=sufficient_fill_ratio,
            workers=1,
        )
        for discipline, path in sorted(sources.items())
    ]
    summary, sidecar_layers = _write_glb(layers, output_glb)
    sidecar = {
        "schema_version": "1.0.0",
        "geometry_sha256": summary["sha256"],
        "coordinate_conversion": "IFC Z-up to glTF Y-up: (x,z,-y)",
        "source_origin_m": summary["source_origin_m"],
        "layers": sidecar_layers,
        "coverage_definitions": {
            "candidate_products": "Relevant source products discovered for the layer.",
            "scheduled_products": "Deterministic prefix submitted to the geometry iterator.",
            "attempted_products": "Geometry results actually examined by the exporter.",
            "successful_products": "Examined results included in the GLB.",
            "skipped_products": "Examined results excluded as empty or over budget.",
            "scheduled_without_result": (
                "Scheduled products not examined before deterministic stop, including any for "
                "which the iterator emitted no result."
            ),
            "unscheduled_products": "Candidates excluded by the per-layer product budget.",
        },
        "coverage_note": (
            "Coverage is explicit per layer. Budget truncation is visualization-only and must not "
            "be treated as engineering geometry coverage."
        ),
    }
    write_json_atomic(semantic_sidecar, sidecar)
    summary["semantic_sidecar"] = portable_path(semantic_sidecar)
    summary["semantic_sidecar_sha256"] = sha256_file(semantic_sidecar)
    return summary


def validate_glb_header(path: Path) -> bool:
    with path.open("rb") as stream:
        magic, version, declared_length = struct.unpack("<4sII", stream.read(12))
    return bool(magic == b"glTF" and version == 2 and declared_length == path.stat().st_size)
