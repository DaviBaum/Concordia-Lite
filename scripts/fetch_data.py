#!/usr/bin/env python3
"""Fetch and verify the exact Nordic BIM4LCA hero snapshot."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from concordia.ingest.acquisition import (  # noqa: E402
    download_archive,
    extract_selected,
    manifest_payload,
    portable_path,
    verify_archives,
    write_json_atomic,
)
from concordia.ingest.contracts import ARCHIVES  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Resumably fetch, hash, and selectively extract BIM4LCA source data."
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=("fetch", "verify", "extract", "all"),
        default="all",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=REPOSITORY_ROOT / "data" / "raw" / "archives",
    )
    parser.add_argument(
        "--extract-root",
        type=Path,
        default=REPOSITORY_ROOT / "data" / "raw" / "extracted",
    )
    parser.add_argument(
        "--provenance-dir",
        type=Path,
        default=REPOSITORY_ROOT / "data" / "provenance",
    )
    parser.add_argument("--retries", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument(
        "--no-probe",
        action="store_true",
        help="Skip remote HEAD metadata while verifying already-downloaded archives.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    archive_records: list[dict[str, object]] = []
    extracted_records: list[dict[str, object]] = []
    if args.action in {"fetch", "all"}:
        archive_records = [
            download_archive(
                spec,
                args.archive_dir,
                retries=args.retries,
                timeout=args.timeout,
            )
            for spec in ARCHIVES
        ]
    elif args.action in {"verify", "extract"}:
        archive_records = verify_archives(args.archive_dir, probe=not args.no_probe)

    if args.action in {"extract", "all"}:
        extracted_records = extract_selected(args.archive_dir, args.extract_root)

    archive_manifest = manifest_payload("bim4lca_archive_manifest", archive_records)
    write_json_atomic(args.provenance_dir / "archive_manifest.json", archive_manifest)
    if extracted_records:
        extracted_manifest = manifest_payload("bim4lca_extracted_file_manifest", extracted_records)
        write_json_atomic(
            args.provenance_dir / "extracted_file_manifest.json",
            extracted_manifest,
        )
    print(
        json.dumps(
            {
                "archives_verified": len(archive_records),
                "files_extracted_or_verified": len(extracted_records),
                "archive_manifest": portable_path(args.provenance_dir / "archive_manifest.json"),
                "extracted_manifest": (
                    portable_path(args.provenance_dir / "extracted_file_manifest.json")
                    if extracted_records
                    else None
                ),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
