# Fidelity models

| Level | Purpose | Implemented release meaning |
|---|---|---|
| F0 | exact locks, bounds, coarse feasibility and objective bounds | explicit proposal/screening; not engineering verification |
| F1 | deterministic coupled routing and reduced analytical physics | conceptual calculation with stored residuals and validity domain |
| F2 | independently assembled detailed solver/fine geometry | unavailable unless an actually installed independent solver path runs |
| F3 | independent high-fidelity solver or validated detailed model | unavailable in this prototype; recorded F3 call count is zero |

Fidelity labels attach to each metric. The implemented campaign evaluates F0/F1 only. Its release gate is a separate-process, frozen-exchange duplicate analytical recomputation with independently coded network routing/balance checks; it is not relabeled F3. Critical unknowns fail release, and a lower-fidelity value never inherits another value's verification status. Post-selection scenario summaries are uncertainty evidence, not F3 computation.
