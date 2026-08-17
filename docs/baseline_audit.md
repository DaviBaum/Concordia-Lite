# Baseline audit

Audit executed 2026-08-16 with IfcOpenShell 0.8.5 against the exact verified Nordic BIM4LCA Timber Office permit-phase federation. The machine-readable audit is generated at `data/derived/bim4lca/audit/baseline_audit.json`; it is not committed because it contains source-derived CC BY-SA records.

## Acquisition gate

All three publisher archives returned HTTP 200 with byte ranges and matched the pinned byte count and SHA-256. All five required IFC members also matched exactly. Sixteen total source files were retained, including the material workbook, discipline specifications, and Finnish MEP nomenclature references.

## Parse gate

All five files parsed as IFC4. Their declared length scale is 0.001 m (millimetres). The audit gate passed.

| Discipline | File bytes | Total STEP entities | Storeys | Selected source counts |
|---|---:|---:|---:|---|
| Architecture | 80,494,660 | 800,203 | 10 | 306 spaces; 586 walls; 340 columns; 71 beams; 59 slabs |
| Site | 2,033,808 | 14,447 | 3 | 9 spaces; 2 walls |
| Structure | 2,459,650 | 33,832 | 1 | 85 beams; 257 columns; 162 slabs; 422 walls; 995 assemblies |
| HVAC/plumbing/sprinkler | 403,631,472 | 4,336,605 | 8 | 146 distribution systems; 4,323 duct segments; 17,667 pipe segments |
| Electrical | 6,253,677 | 46,880 | 7 | 1,190 cable-carrier segments; 1,411 light fixtures; 10 distribution systems |

Architecture also contains 12 pipe segments, 44 light fixtures, and 12 distribution systems; source discipline boundaries are therefore not treated as perfect semantic truth.

## Federation alignment and unresolved issues

Placement-coordinate overlap was plausible across disciplines, but this is not a full exact-geometry bounding-box proof. The 10/1/8/7 architectural/structural/HVAC/electrical storey mismatch confirms that containment alone is insufficient. The normalized baseline retains original relationships and creates separately tagged world-Z level inferences with confidence and tolerance.

System connectivity, Finnish classifications, and incomplete ports remain explicit qualification issues. Hydronic/plumbing optimization and detailed electrical connectivity cannot be assumed merely because geometry exists. Sprinklers remain checked/visualized rather than hydraulically optimized.

This audit establishes source integrity and parseability. It does not establish engineering validity, code compliance, or construction readiness.
