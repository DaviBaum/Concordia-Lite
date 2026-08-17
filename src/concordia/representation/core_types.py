"""General typed contracts shared by source-derived building materializations.

The executable service-bay schema specializes these records, while keeping source
identity, topology, embedding, semantics, and obligations explicitly separated.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from concordia.kernel.models import Fidelity, FrozenModel, VerificationStatus
from concordia.kernel.units import Quantity


class StableEntityId(FrozenModel):
    value: str
    provenance: Literal["imported", "derived"]


class SourceEntity(FrozenModel):
    stable_id: StableEntityId
    source_file_hash: str
    source_discipline: str
    ifc_guid: str | None
    source_phase: str
    semantic_role: str
    source_relationships: tuple[str, ...] = ()
    inferred_relationships: tuple[str, ...] = ()


class SpatialCell(FrozenModel):
    stable_id: StableEntityId
    semantic_role: str
    topology_id: str
    geometry_hash: str
    volume: Quantity
    adjacent_cell_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _volume(self) -> SpatialCell:
        self.volume.require("volume")
        return self


class Boundary(FrozenModel):
    stable_id: StableEntityId
    cell_ids: tuple[str, ...]
    geometry_hash: str
    protected: bool


class Opening(FrozenModel):
    stable_id: StableEntityId
    boundary_id: str
    geometry_hash: str
    opening_type: str


class ProtectedIntent(FrozenModel):
    contract_id: str
    protected_stable_ids: tuple[str, ...]
    tolerance: Quantity
    contract_hash: str

    @model_validator(mode="after")
    def _tolerance(self) -> ProtectedIntent:
        self.tolerance.require("length")
        return self


class ChoiceDomain(FrozenModel):
    choice_id: str
    semantic_role: str
    discrete_values: tuple[str, ...] = ()
    lower_bound: Quantity | None = None
    upper_bound: Quantity | None = None

    @model_validator(mode="after")
    def _valid_domain(self) -> ChoiceDomain:
        if not self.discrete_values and (self.lower_bound is None or self.upper_bound is None):
            raise ValueError("choice domain requires discrete values or both bounds")
        if self.lower_bound and self.upper_bound:
            if self.lower_bound.dimension != self.upper_bound.dimension:
                raise ValueError("choice bounds must share a dimension")
            if self.lower_bound.si_value > self.upper_bound.si_value:
                raise ValueError("choice lower bound exceeds upper bound")
        return self


class Element(FrozenModel):
    stable_id: StableEntityId
    semantic_role: str
    topology_id: str | None = None
    geometry_hash: str | None = None
    catalog_id: str | None = None
    source_entity_id: str | None = None


class Port(FrozenModel):
    stable_id: StableEntityId
    element_id: str
    system_type: str
    demand: Quantity
    position: tuple[Quantity, Quantity, Quantity]

    @model_validator(mode="after")
    def _position(self) -> Port:
        for coordinate in self.position:
            coordinate.require("length")
        return self


class NetworkNode(FrozenModel):
    stable_id: StableEntityId
    port_ids: tuple[str, ...]
    node_role: str


class NetworkEdge(FrozenModel):
    stable_id: StableEntityId
    start_node_id: str
    end_node_id: str
    system_type: str
    inferred: bool
    demand_or_flow: Quantity


class RouteClass(FrozenModel):
    route_class_id: str
    network_edge_ids: tuple[str, ...]
    shaft_id: str | None
    lane_id: str | None
    homotopy_signature: tuple[str, ...]


class RouteEmbedding(FrozenModel):
    route_class_id: str
    points: tuple[tuple[Quantity, Quantity, Quantity], ...]
    section_catalog_id: str
    method: Literal["exact", "heuristic", "repaired_heuristic", "imported_baseline"]
    geometry_hash: str

    @model_validator(mode="after")
    def _points(self) -> RouteEmbedding:
        if len(self.points) < 2:
            raise ValueError("route embedding requires at least two points")
        for point in self.points:
            for coordinate in point:
                coordinate.require("length")
        return self


class SystemNetwork(FrozenModel):
    stable_id: StableEntityId
    system_type: str
    nodes: tuple[NetworkNode, ...]
    edges: tuple[NetworkEdge, ...]
    route_classes: tuple[RouteClass, ...]
    embeddings: tuple[RouteEmbedding, ...]
    evidence_obligation_ids: tuple[str, ...]


class ClearanceEnvelope(FrozenModel):
    element_id: str
    geometry_hash: str
    clearance: Quantity

    @model_validator(mode="after")
    def _clearance(self) -> ClearanceEnvelope:
        self.clearance.require("length")
        return self


class MaintenanceEnvelope(ClearanceEnvelope):
    access_direction: str


class StructuralMember(Element):
    material_family: str
    length: Quantity
    conceptual_capacity: Quantity


class Equipment(Element):
    port_ids: tuple[str, ...]
    capacity: Quantity
    eligible_cell_ids: tuple[str, ...]


class AssemblyFamily(FrozenModel):
    family_id: str
    member_element_ids: tuple[str, ...]
    occurrence_transforms: tuple[str, ...]
    exception_ids: tuple[str, ...] = ()


class TransformationContract(FrozenModel):
    name: str
    version: str
    parameter_schema: dict[str, Any]
    preconditions: tuple[str, ...]
    postconditions: tuple[str, ...]
    preserved_contracts: tuple[str, ...]
    invalidated_analyses: tuple[str, ...]
    repair_options: tuple[str, ...]
    reversible: bool
    deterministic_hash: str


class DependencyEdge(FrozenModel):
    source: str
    target: str
    dependency_type: Literal[
        "semantic", "geometric", "physical", "quantity", "cost_carbon", "evidence"
    ]


class InvalidationCone(FrozenModel):
    transformation_id: str
    affected_stable_ids: tuple[str, ...]
    invalidated_analyses: tuple[str, ...]
    runtime_read_paths: tuple[str, ...]
    cone_hash: str


class AnalysisDescriptor(FrozenModel):
    name: str
    semantic_version: str
    required_inputs: tuple[str, ...]
    validity_domain: tuple[str, ...]
    fidelity: Fidelity
    expected_compute_cost_s: float = Field(ge=0.0)
    solver_tolerances: dict[str, Quantity]
    uncertainty_model: str
    evidence_grade: str
    known_omissions: tuple[str, ...]


class ObjectiveResult(FrozenModel):
    key: str
    value: Quantity
    direction: Literal["minimize", "maximize"]
    fidelity: Fidelity
    evidence_id: str


class VerificationObligation(FrozenModel):
    obligation_id: str
    description: str
    critical: bool
    status: VerificationStatus
    evidence_id: str | None


class CandidateLineage(FrozenModel):
    candidate_id: str
    parent_candidate_id: str | None
    transformation_ids: tuple[str, ...]
    repair_parent_id: str | None
    changed_variables: tuple[str, ...]
