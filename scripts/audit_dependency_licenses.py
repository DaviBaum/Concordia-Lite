"""Fail-closed license policy check for locked direct Python and all installed Node packages."""

from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

PYTHON_POLICY = {
    "duckdb": "MIT",
    "fastapi": "MIT",
    "ifcopenshell": "LGPL-3.0-or-later",
    "jinja2": "BSD-3-Clause",
    "networkx": "BSD-3-Clause",
    "numpy": "BSD-3-Clause AND bundled permissive licenses",
    "ortools": "Apache-2.0",
    "pint": "BSD-3-Clause",
    "psutil": "BSD-3-Clause",
    "pyarrow": "Apache-2.0",
    "pydantic": "MIT",
    "pyyaml": "MIT",
    "reportlab": "BSD-3-Clause",
    "scipy": "BSD-3-Clause AND bundled runtime exceptions",
    "shapely": "BSD-3-Clause",
    "structlog": "MIT OR Apache-2.0",
    "trimesh": "MIT",
    "typer": "MIT",
    "uvicorn": "BSD-3-Clause",
}

ALLOWED_NODE_LICENSES = {
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC-BY-4.0",
    "ISC",
    "MIT",
    "MIT-0",
}


def _node_records() -> tuple[list[dict[str, str]], list[str], list[str]]:
    lock_path = ROOT / "frontend" / "package-lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        return [], ["frontend/package-lock.json has no packages object"], []
    records: list[dict[str, str]] = []
    issues: list[str] = []
    skipped_optional: list[str] = []
    node_modules_root = (ROOT / "frontend" / "node_modules").resolve()
    for relative in sorted(key for key in packages if key):
        package_json = (ROOT / "frontend" / relative / "package.json").resolve()
        if node_modules_root not in package_json.parents:
            issues.append(f"locked Node package path escapes node_modules: {relative}")
            continue
        if not package_json.is_file():
            lock_record = packages.get(relative)
            if isinstance(lock_record, dict) and lock_record.get("optional") is True:
                skipped_optional.append(relative)
                continue
            issues.append(f"installed Node package is missing: frontend/{relative}")
            continue
        payload: Any = json.loads(package_json.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            issues.append(f"Node package metadata is malformed: frontend/{relative}")
            continue
        name = payload.get("name")
        version = payload.get("version")
        license_name = payload.get("license")
        if not all(isinstance(value, str) and value for value in (name, version, license_name)):
            issues.append(f"Node package has incomplete license identity: frontend/{relative}")
            continue
        name_string = str(name)
        version_string = str(version)
        license_string = str(license_name)
        records.append(
            {
                "name": name_string,
                "version": version_string,
                "license": license_string,
            }
        )
        if license_string not in ALLOWED_NODE_LICENSES:
            issues.append(
                f"Node package {name_string}@{version_string} uses unreviewed license "
                f"{license_string!r}"
            )
    return records, issues, skipped_optional


def main() -> int:
    python_records: list[dict[str, str]] = []
    issues: list[str] = []
    for name, reviewed_license in PYTHON_POLICY.items():
        try:
            metadata = importlib.metadata.metadata(name)
        except importlib.metadata.PackageNotFoundError:
            issues.append(f"direct Python dependency is not installed: {name}")
            continue
        python_records.append(
            {
                "name": name,
                "version": metadata.get("Version", "unknown"),
                "reviewed_license": reviewed_license,
                "metadata_license": (
                    metadata.get("License-Expression")
                    or metadata.get("License")
                    or "not_declared_in_wheel_metadata"
                ).splitlines()[0],
            }
        )
    node_records, node_issues, skipped_optional = _node_records()
    issues.extend(node_issues)
    result = {
        "status": "pass" if not issues else "fail",
        "policy": "reviewed direct Python dependencies and every installed locked Node package",
        "python_packages": python_records,
        "node_package_count": len(node_records),
        "node_optional_platform_packages_not_installed": skipped_optional,
        "node_license_counts": {
            license_name: sum(item["license"] == license_name for item in node_records)
            for license_name in sorted({item["license"] for item in node_records})
        },
        "issues": issues,
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
