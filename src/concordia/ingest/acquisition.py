"""Resumable, fail-closed acquisition and exact selective extraction."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from concordia.ingest.contracts import (
    ARCHIVE_BY_NAME,
    ARCHIVES,
    BIM4LCA_COPYRIGHT,
    BIM4LCA_LANDING_URL,
    BIM4LCA_LICENSE,
    BIM4LCA_LICENSE_URL,
    BIM4LCA_PUBLISHER,
    BIM4LCA_TITLE,
    EXTRACTED_FILES,
    ArchiveSpec,
    ExtractedFileSpec,
)

CHUNK_SIZE = 4 * 1024 * 1024
USER_AGENT = "Concordia-Lite-source-fetcher/0.1 (+reproducible research)"


class SourceIntegrityError(RuntimeError):
    """Raised when publisher content does not satisfy the pinned contract."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path, *, chunk_size: int = CHUNK_SIZE) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


def portable_path(path: Path) -> str:
    """Return a repository-relative path and never serialize a developer root."""

    resolved = path.resolve()
    for candidate in (resolved.parent, *resolved.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "src").is_dir():
            return resolved.relative_to(candidate).as_posix()
    return path.name


def verify_file(path: Path, *, expected_size: int, expected_sha256: str) -> dict[str, Any]:
    observed_size = path.stat().st_size
    observed_sha256 = sha256_file(path)
    return {
        "path": portable_path(path),
        "expected_size": expected_size,
        "observed_size": observed_size,
        "expected_sha256": expected_sha256,
        "observed_sha256": observed_sha256,
        "verified": observed_size == expected_size and observed_sha256 == expected_sha256,
    }


def _preserve_mismatch(path: Path, observed_sha256: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = path.with_name(f"{path.name}.mismatch-{stamp}-{observed_sha256[:12]}")
    counter = 1
    while target.exists():
        target = path.with_name(f"{path.name}.mismatch-{stamp}-{observed_sha256[:12]}-{counter}")
        counter += 1
    path.replace(target)
    return target


def _inspect_completed_partial(
    partial: Path,
    spec: ArchiveSpec,
) -> tuple[bool, str | None]:
    """Validate a complete/oversized partial before issuing another Range request."""

    if not partial.exists() or partial.stat().st_size < spec.size:
        return False, None
    verification = verify_file(
        partial,
        expected_size=spec.size,
        expected_sha256=spec.sha256,
    )
    if verification["verified"]:
        return True, None
    preserved = _preserve_mismatch(partial, str(verification["observed_sha256"]))
    return False, portable_path(preserved)


def _response_metadata(response: Any) -> dict[str, Any]:
    headers = {key.lower(): value for key, value in response.headers.items()}
    return {
        "http_status": int(response.status),
        "resolved_url": response.geturl(),
        "headers": {
            key: headers[key]
            for key in (
                "accept-ranges",
                "content-length",
                "content-range",
                "content-type",
                "date",
                "etag",
                "last-modified",
            )
            if key in headers
        },
    }


def probe_remote(spec: ArchiveSpec, *, timeout: float = 30.0) -> dict[str, Any]:
    request = urllib.request.Request(
        spec.url,
        method="HEAD",
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return _response_metadata(response)


def download_archive(
    spec: ArchiveSpec,
    archive_dir: Path,
    *,
    retries: int = 4,
    timeout: float = 90.0,
) -> dict[str, Any]:
    """Download one archive, resuming a partial response where the server permits."""

    archive_dir.mkdir(parents=True, exist_ok=True)
    target = archive_dir / spec.filename
    started_at = utc_now()
    if target.exists():
        verification = verify_file(
            target,
            expected_size=spec.size,
            expected_sha256=spec.sha256,
        )
        if verification["verified"]:
            remote = probe_remote(spec, timeout=min(timeout, 30.0))
            return {
                **asdict(spec),
                **verification,
                **remote,
                "original_url": spec.url,
                "download_started_at": started_at,
                "download_completed_at": utc_now(),
                "transfer": "verified_existing",
            }
        preserved = _preserve_mismatch(target, str(verification["observed_sha256"]))
        mismatch_note = portable_path(preserved)
    else:
        mismatch_note = None

    partial = target.with_suffix(target.suffix + ".part")
    completed_partial, partial_mismatch = _inspect_completed_partial(partial, spec)
    mismatch_note = partial_mismatch or mismatch_note
    if completed_partial:
        os.replace(partial, target)
        verification = verify_file(
            target,
            expected_size=spec.size,
            expected_sha256=spec.sha256,
        )
        remote = probe_remote(spec, timeout=min(timeout, 30.0))
        return {
            **asdict(spec),
            **verification,
            **remote,
            "original_url": spec.url,
            "download_started_at": started_at,
            "download_completed_at": utc_now(),
            "transfer": "resumed_verified_partial",
            "previous_mismatch": mismatch_note,
        }
    remaining = spec.size - (partial.stat().st_size if partial.exists() else 0)
    if remaining > 0 and shutil.disk_usage(archive_dir).free < remaining + 128 * 1024 * 1024:
        raise OSError(
            f"Insufficient free disk for {spec.filename}: need at least {remaining} bytes"
        )

    response_meta: dict[str, Any] = {}
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        offset = partial.stat().st_size if partial.exists() else 0
        headers = {"User-Agent": USER_AGENT}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(spec.url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                response_meta = _response_metadata(response)
                append = offset > 0 and response.status == 206
                mode = "ab" if append else "wb"
                with partial.open(mode) as stream:
                    shutil.copyfileobj(response, stream, length=CHUNK_SIZE)
            if partial.stat().st_size == spec.size:
                break
            if partial.stat().st_size > spec.size:
                actual = sha256_file(partial)
                preserved = _preserve_mismatch(partial, actual)
                raise SourceIntegrityError(
                    f"{spec.filename} exceeded expected length; preserved as {preserved}"
                )
            raise OSError(
                f"short transfer for {spec.filename}: {partial.stat().st_size}/{spec.size} bytes"
            )
        except (OSError, urllib.error.URLError) as error:
            last_error = error
            if attempt == retries:
                raise
            time.sleep(min(2 ** (attempt - 1), 8))
    else:  # pragma: no cover - loop exits by break or exception
        raise RuntimeError(f"download retries exhausted: {last_error}")

    verification = verify_file(
        partial,
        expected_size=spec.size,
        expected_sha256=spec.sha256,
    )
    if not verification["verified"]:
        preserved = _preserve_mismatch(partial, str(verification["observed_sha256"]))
        raise SourceIntegrityError(
            f"hash mismatch for {spec.filename}; differing file preserved as {preserved}"
        )
    os.replace(partial, target)
    verification["path"] = portable_path(target)
    return {
        **asdict(spec),
        **verification,
        **response_meta,
        "original_url": spec.url,
        "download_started_at": started_at,
        "download_completed_at": utc_now(),
        "transfer": "resumed" if response_meta.get("http_status") == 206 else "downloaded",
        "previous_mismatch": mismatch_note,
    }


def verify_archives(
    archive_dir: Path,
    *,
    probe: bool = True,
    specs: Iterable[ArchiveSpec] = ARCHIVES,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for spec in specs:
        target = archive_dir / spec.filename
        if not target.exists():
            raise FileNotFoundError(target)
        verification = verify_file(
            target,
            expected_size=spec.size,
            expected_sha256=spec.sha256,
        )
        if not verification["verified"]:
            raise SourceIntegrityError(f"archive contract failed: {spec.filename}")
        remote = probe_remote(spec) if probe else {}
        records.append(
            {
                **asdict(spec),
                **verification,
                **remote,
                "original_url": spec.url,
                "verified_at": utc_now(),
            }
        )
    return records


def _safe_member_target(extract_root: Path, member: str) -> Path:
    root = extract_root.resolve()
    target = (extract_root / Path(*member.split("/"))).resolve()
    if root != target and root not in target.parents:
        raise SourceIntegrityError(f"unsafe ZIP member path: {member}")
    return target


def extract_selected(
    archive_dir: Path,
    extract_root: Path,
    *,
    specs: Iterable[ExtractedFileSpec] = EXTRACTED_FILES,
) -> list[dict[str, Any]]:
    """Extract only the exact permit-phase federation and its interpretation documents."""

    grouped: dict[str, list[ExtractedFileSpec]] = {}
    for spec in specs:
        grouped.setdefault(spec.archive, []).append(spec)
    records: list[dict[str, Any]] = []
    for archive_name, members in sorted(grouped.items()):
        archive_spec = ARCHIVE_BY_NAME[archive_name]
        archive_path = archive_dir / archive_name
        archive_verification = verify_file(
            archive_path,
            expected_size=archive_spec.size,
            expected_sha256=archive_spec.sha256,
        )
        if not archive_verification["verified"]:
            raise SourceIntegrityError(f"refusing to extract unverified archive: {archive_name}")
        with zipfile.ZipFile(archive_path) as archive:
            available = {info.filename: info for info in archive.infolist()}
            for spec in sorted(members, key=lambda item: item.member):
                if spec.member not in available:
                    raise SourceIntegrityError(
                        f"required member is absent from {archive_name}: {spec.member}"
                    )
                info = available[spec.member]
                if info.file_size != spec.size:
                    raise SourceIntegrityError(
                        f"member size changed for {spec.member}: {info.file_size} != {spec.size}"
                    )
                target = _safe_member_target(extract_root, spec.member)
                target.parent.mkdir(parents=True, exist_ok=True)
                transfer = "extracted"
                previous_mismatch: str | None = None
                if target.exists():
                    verification = verify_file(
                        target,
                        expected_size=spec.size,
                        expected_sha256=spec.sha256,
                    )
                    if verification["verified"]:
                        transfer = "verified_existing"
                    else:
                        preserved = _preserve_mismatch(target, str(verification["observed_sha256"]))
                        previous_mismatch = portable_path(preserved)
                if transfer == "extracted":
                    partial = target.with_suffix(target.suffix + ".part")
                    digest = hashlib.sha256()
                    with archive.open(info) as source, partial.open("wb") as destination:
                        for block in iter(lambda: source.read(CHUNK_SIZE), b""):
                            destination.write(block)
                            digest.update(block)
                    observed_hash = digest.hexdigest()
                    observed_size = partial.stat().st_size
                    if observed_size != spec.size or observed_hash != spec.sha256:
                        preserved = _preserve_mismatch(partial, observed_hash)
                        raise SourceIntegrityError(
                            f"extracted member failed contract; preserved as {preserved}"
                        )
                    os.replace(partial, target)
                verification = verify_file(
                    target,
                    expected_size=spec.size,
                    expected_sha256=spec.sha256,
                )
                records.append(
                    {
                        **asdict(spec),
                        **verification,
                        "archive_sha256": archive_spec.sha256,
                        "archive_member": spec.member,
                        "compressed_size": info.compress_size,
                        "crc32": f"{info.CRC:08x}",
                        "extracted_at": utc_now(),
                        "license": BIM4LCA_LICENSE,
                        "license_url": BIM4LCA_LICENSE_URL,
                        "transfer": transfer,
                        "previous_mismatch": previous_mismatch,
                    }
                )
    return records


def manifest_payload(kind: str, records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    created_at = utc_now()
    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "kind": kind,
        "created_at": created_at,
        "access_date": created_at[:10],
        "title": BIM4LCA_TITLE,
        "publisher": BIM4LCA_PUBLISHER,
        "copyright_notice": BIM4LCA_COPYRIGHT,
        "source_landing_url": BIM4LCA_LANDING_URL,
        "license": BIM4LCA_LICENSE,
        "license_url": BIM4LCA_LICENSE_URL,
        "records": records,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    payload["manifest_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
    return payload


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
