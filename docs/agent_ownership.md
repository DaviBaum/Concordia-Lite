# Agent ownership

Ownership is exclusive during the initial implementation wave. Cross-owned changes require coordination through the principal agent.

| Role | Owned paths | Review target |
|---|---|---|
| Principal/integration | root metadata, `configs/`, `docs/`, `src/concordia/cli/`, integration and release | all subsystems |
| Source/IFC engineer | `src/concordia/ingest/`, `scripts/fetch_data.py`, provenance manifests, ingest tests | kernel/representation |
| Engineering/search engineer | `src/concordia/kernel/`, `representation/`, `transformations/`, `dependencies/`, `routing/`, `disciplines/`, `optimization/`, engineering tests | ingest contract |
| Evidence/frontend engineer | `src/concordia/evidence/`, `verification/`, `causal/`, `reporting/`, `api/`, `frontend/`, related tests | run bundle and claims |
| Principal adversarial reviewer | release gate, full tests, clean-run review, documentation of failures | all submissions |

The agents are build-time collaborators only. Concordia-Lite has no LLM dependency at runtime.
