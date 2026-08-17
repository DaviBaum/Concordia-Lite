"""Isolated process entrypoint for one frozen candidate exchange."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from concordia.kernel.models import CandidateRecord
from concordia.representation.service_bay import ServiceSpineDesign

from .independent import verify_candidate


def main(arguments: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if arguments is None else arguments)
    if len(args) != 3:
        raise SystemExit("usage: worker DESIGN_JSON CANDIDATE_JSON REPORT_JSON")
    design_path, candidate_path, report_path = (Path(item) for item in args)
    design = ServiceSpineDesign.model_validate_json(design_path.read_text(encoding="utf-8"))
    candidate = CandidateRecord.model_validate_json(candidate_path.read_text(encoding="utf-8"))
    report = verify_candidate(design, candidate)
    report_path.write_text(
        json.dumps(report.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
