# Verification plan

1. Verify archive and extracted-file byte counts/hashes before parsing.
2. Verify canonical round trips, stable identities, units, and architectural locks.
3. Compare each analytical evaluator with closed-form or independently implemented fixtures.
4. Exhaustively enumerate the Coupled Service-Bay Benchmark and compare its exact Pareto set.
5. Freeze candidate exchange artifacts, start a separate verifier process, regenerate quantities/metrics, and compare within configured tolerances.
6. Exercise malformed candidates, stale/missing evidence, hash mismatch, intent violations, and unsupported source factors; release must fail closed.
7. Generate UI and report artifacts only from the sealed bundle and test value parity.

`pass` means the stated obligation passed. `fail` means it did not. `unknown` means evidence is insufficient and blocks critical release. `not_modeled` means the capability is intentionally outside scope.
