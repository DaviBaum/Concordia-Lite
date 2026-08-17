"""Canonical serialization and content identity."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def _float_token(value: float) -> dict[str, str]:
    if not math.isfinite(value):
        raise ValueError("nonfinite floats cannot be canonically serialized")
    if value == 0.0:
        value = 0.0
    return {"__float__": format(value, ".17g")}


def canonical_data(value: Any) -> Any:
    """Return a JSON-compatible value with deterministic type-preserving floats."""

    if isinstance(value, BaseModel):
        return canonical_data(value.model_dump(mode="python", exclude_none=False))
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return canonical_data(dataclasses.asdict(value))  # type: ignore[arg-type]
    if isinstance(value, Enum):
        return canonical_data(value.value)
    if isinstance(value, Mapping):
        return {
            str(key): canonical_data(value[key])
            for key in sorted(value, key=lambda item: str(item))
        }
    if isinstance(value, (tuple, list)):
        return [canonical_data(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [canonical_data(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    if isinstance(value, float):
        return _float_token(value)
    if isinstance(value, (datetime, date)):
        if isinstance(value, datetime) and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.isoformat()
    if isinstance(value, Path):
        return value.as_posix()
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError(f"unsupported canonical type: {type(value)!r}")


def canonical_json(value: Any) -> str:
    return json.dumps(
        canonical_data(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def canonical_hash(value: Any, *, prefix: str = "sha256") -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"


def imported_stable_id(
    *,
    source_file_hash: str,
    discipline: str,
    ifc_guid: str,
    source_phase: str,
    semantic_role: str,
) -> str:
    return canonical_hash(
        {
            "kind": "imported",
            "source_file_hash": source_file_hash,
            "discipline": discipline,
            "ifc_guid": ifc_guid,
            "source_phase": source_phase,
            "semantic_role": semantic_role,
        },
        prefix="sid",
    )


def derived_stable_id(
    *, parent_ids: Sequence[str], transformation_hash: str, semantic_role: str, index: int
) -> str:
    return canonical_hash(
        {
            "kind": "derived",
            "parents": sorted(parent_ids),
            "transformation_hash": transformation_hash,
            "semantic_role": semantic_role,
            "index": index,
        },
        prefix="sid",
    )
