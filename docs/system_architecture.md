# System architecture

```text
verified IFC snapshot
        |
        v
immutable source audit -> frozen normalized BuildingState
                                  |
                        lawful CandidateDelta
                                  |
         dependency cone -> routing -> engineering evaluators
                                  |
                     quantities/objectives/evidence
                                  |
              Pareto archive + in-memory event records
                                  |
              frozen exchange -> independent verifier
                                  |
           portable bundle -> API / frontend / reports
```

The browser and reports consume the same stored metric/evidence records. They never calculate authoritative engineering results. Candidate IDs and cache keys use canonical content hashes. During a campaign, events and resumable snapshots are held in memory/a separate checkpoint; `events.jsonl` is materialized once when the computational bundle is sealed. The final manifest and artifact inventory are written after all core artifacts and the staging directory is atomically renamed. Reports, screenshots, and logs are explicitly excluded derived namespaces. Report sets receive a separate hash index; screenshots and logs remain unindexed and are not served by the generic artifact API.
