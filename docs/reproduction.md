# Reproduction

On a clean machine with Python 3.12, `uv`, Node 20+, npm, and sufficient disk:

```sh
uv sync --extra dev --frozen
uv run concordia doctor
uv run concordia fetch-data
uv run concordia audit-baseline
uv run concordia baseline
uv run pytest
uv run concordia benchmark --seed 20260816
uv run concordia optimize --profile smoke --seed 20260816
# Capture the emitted run_id and selected_candidate_id, then independently reload it:
uv run concordia verify --run <run_id> --candidate <selected_candidate_id>
uv run concordia report --run <run_id>
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

The fetch command is resumable and refuses publisher content that differs from the pinned hashes. Raw archives are not needed to replay a portable completed run.

To launch a completed run:

```sh
uv run concordia demo --run <run_id>
```

Docker is optional. It cannot currently be exercised on the audited workstation because the Docker Desktop Linux daemon is not running.

The fixture browser suite runs in CI. Release verification additionally points the real-bundle spec at the newly sealed source run and requires the packaged GLB:

```sh
CONCORDIA_BUNDLE_PATH=artifacts/runs/<run_id>/demo_bundle.json CONCORDIA_REQUIRE_REAL_GLB=1 npm --prefix frontend run test:e2e -- real-bundle-compat.spec.ts
```

An unqualified source campaign may correctly emit no selected finalist. In that case, run the explicit verifier against the reported baseline candidate to observe the fail-closed `unknown` result (exit code 3), and still generate the evidence report from the completed run. `make reproduce` exercises the cache-independent synthetic/CI path; the commands above are the full source-data path.
