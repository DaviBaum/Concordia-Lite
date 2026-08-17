from __future__ import annotations

from pathlib import Path

import pytest

from concordia.ingest.acquisition import verify_file
from concordia.ingest.contracts import HERO_IFC_FILES


@pytest.mark.golden
def test_downloaded_hero_ifcs_match_pinned_contract() -> None:
    source_root = Path("data/raw/extracted")
    if not source_root.exists():
        pytest.skip("official CC BY-SA source snapshot is not present")
    for spec in HERO_IFC_FILES:
        path = source_root / Path(*spec.member.split("/"))
        result = verify_file(
            path,
            expected_size=spec.size,
            expected_sha256=spec.sha256,
        )
        assert result["verified"], spec.filename
