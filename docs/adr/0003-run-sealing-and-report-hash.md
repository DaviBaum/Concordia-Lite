# ADR 0003: Run sealing and nonrecursive report hashes

Status: accepted on 2026-08-16.

The event replay becomes immutable when the computational core is sealed. A run writes its inventory and final `run_manifest.json` only after all core artifacts have been flushed, then atomically renames its staging directory. Interrupted work uses a separate checkpoint and never masquerades as a completed run. The sealed core is read-only by contract; `reports/`, `screenshots/`, and `logs/` are explicitly derived namespaces rather than members of the core inventory.

A PDF cannot contain its own complete-file hash without recursion. Each page therefore stamps the deterministic **report-set hash**, derived from the canonical validated input hash and the renderer/configuration hash. The full canonical-input hash remains in the technical appendix. Exact SHA-256 and byte size for the generated HTML, PDF, and claim ledger are recorded in `report_artifacts.json`; those output-file hashes are distinct from the report-set identity.
