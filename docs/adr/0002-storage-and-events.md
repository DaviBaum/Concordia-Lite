# ADR 0002: Portable immutable run bundles

Status: accepted on 2026-08-16.

Completed runs contain a manifest-bound artifact inventory, a finalized JSONL event replay, tabular candidate artifacts, per-candidate evidence, geometry status, verification, and claims. Events are accumulated in memory and checkpoint snapshots during execution; this version does not provide a crash-durable append-only event ledger or pre-completion stream. DuckDB/Parquet are optional query accelerators; canonical JSON remains sufficient for offline replay and verification.

The computational inventory is immutable by contract. Reports, screenshots, and logs are derived after completion and are excluded from that inventory to avoid changing the sealed core; each report set has its own input and file-hash index. A standalone portable projection is schema-validated/read-only but cannot prove the outer inventory seal by itself.

The frontend obtains all metrics through the API or recorded bundle. Any missing metric payload is a hard presentation error.
