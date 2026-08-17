# Representation specification

The kernel separates four layers:

- immutable source entities and original relationships;
- a frozen normalized `BuildingState` with explicit inference records;
- persistent candidate deltas made only by registered transformations;
- analyses, obligations, evidence, and claims keyed to the exact candidate hash.

Imported stable IDs hash source-file hash, discipline, IFC GUID, phase, and semantic role. Derived IDs hash parent stable IDs, transformation hash, role, and deterministic local index. Coordinate changes therefore do not erase correspondence.

Physical quantities cross engineering API boundaries as `{value, unit}` values validated by Pint. Canonical serialization sorts maps and stable-ID collections, rejects nonfinite numbers, emits canonical units, and excludes self-referential ID fields before SHA-256 hashing.

Network intent separates terminal/equipment connectivity, riser assignment, route class, geometric embedding, and catalog section. Candidate geometry is compiled output and is never the source of authoritative topology or metrics.
