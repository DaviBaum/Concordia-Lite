"""Command line entrypoint for portable report generation."""

from __future__ import annotations

import argparse
import sys

from .generator import generate_reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate Concordia-Lite HTML, PDF, and claim-ledger reports"
    )
    parser.add_argument("bundle", help="Path to a portable JSON run bundle")
    parser.add_argument("output_dir", help="Directory for generated report artifacts")
    args = parser.parse_args(argv)
    try:
        result = generate_reports(args.bundle, args.output_dir)
    except Exception as error:
        print(f"report generation failed: {error}", file=sys.stderr)
        return 1
    print(f"html={result.html_path}")
    print(f"pdf={result.pdf_path}")
    print(f"claim_ledger={result.claim_ledger_path}")
    print(f"report_artifacts={result.manifest_path}")
    print(f"canonical_input_sha256={result.canonical_input_hash}")
    print(f"renderer_config_sha256={result.renderer_config_hash}")
    print(f"report_set_sha256={result.report_hash}")
    print(f"status={'existing' if result.reused else 'created'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
