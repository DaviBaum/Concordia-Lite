from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

from concordia.ingest import acquisition
from concordia.ingest.acquisition import extract_selected, manifest_payload, verify_file
from concordia.ingest.contracts import ArchiveSpec, ExtractedFileSpec


def test_exact_selective_extraction_and_mismatch_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"pinned IFC bytes\n"
    payload_hash = hashlib.sha256(payload).hexdigest()
    archive_dir = tmp_path / "archives"
    archive_dir.mkdir()
    archive_path = archive_dir / "tiny.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("allowed/model.ifc", payload)
        archive.writestr("not-selected/other.ifc", b"must not be extracted")
    archive_spec = ArchiveSpec(
        "tiny.zip",
        "https://invalid.example/tiny.zip",
        archive_path.stat().st_size,
        acquisition.sha256_file(archive_path),
        "test",
    )
    member_spec = ExtractedFileSpec(
        "tiny.zip",
        "allowed/model.ifc",
        len(payload),
        payload_hash,
        "test",
        "hero_ifc",
    )
    monkeypatch.setitem(acquisition.ARCHIVE_BY_NAME, "tiny.zip", archive_spec)
    extract_root = tmp_path / "extracted"
    target = extract_root / "allowed" / "model.ifc"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"wrong")

    records = extract_selected(
        archive_dir,
        extract_root,
        specs=(member_spec,),
    )

    assert target.read_bytes() == payload
    assert records[0]["verified"] is True
    assert records[0]["transfer"] == "extracted"
    assert len(list(target.parent.glob("model.ifc.mismatch-*"))) == 1
    assert not (extract_root / "not-selected" / "other.ifc").exists()


def test_manifest_hash_changes_with_record_content() -> None:
    first = manifest_payload("test", [{"sha256": "a"}])
    second = manifest_payload("test", [{"sha256": "b"}])
    assert first["manifest_sha256"] != second["manifest_sha256"]


def test_verify_file_records_expected_and_observed(tmp_path: Path) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(b"source")
    expected = hashlib.sha256(b"source").hexdigest()
    record = verify_file(path, expected_size=6, expected_sha256=expected)
    assert record["verified"] is True
    assert record["expected_sha256"] == record["observed_sha256"]
    assert not Path(record["path"]).is_absolute()


def test_completed_partial_is_verified_or_preserved(tmp_path: Path) -> None:
    payload = b"complete transfer"
    spec = ArchiveSpec(
        "source.zip",
        "https://invalid.example/source.zip",
        len(payload),
        hashlib.sha256(payload).hexdigest(),
        "test",
    )
    partial = tmp_path / "source.zip.part"
    partial.write_bytes(payload)
    verified, mismatch = acquisition._inspect_completed_partial(partial, spec)
    assert verified is True
    assert mismatch is None
    assert partial.exists()

    partial.write_bytes(b"wrong payload....")
    verified, mismatch = acquisition._inspect_completed_partial(partial, spec)
    assert verified is False
    assert mismatch is not None
    assert not partial.exists()
    assert len(list(tmp_path.glob("source.zip.part.mismatch-*"))) == 1
