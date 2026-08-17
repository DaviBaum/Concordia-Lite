"""Authoritative representation for the executable Coupled Service-Bay fixture.

The same schema accepts source-derived dimensions, ports, obstacles, choices and
catalogs.  The default factory is explicitly synthetic and must not be presented
as the BIM4LCA hero model.
"""

from __future__ import annotations

from pydantic import Field, model_validator

from concordia.kernel.hashing import canonical_hash, imported_stable_id
from concordia.kernel.models import FrozenModel
from concordia.kernel.units import Quantity, q


class Point3D(FrozenModel):
    x: Quantity
    y: Quantity
    z: Quantity

    @model_validator(mode="after")
    def _lengths(self) -> Point3D:
        for coordinate in (self.x, self.y, self.z):
            coordinate.require("length")
        return self

    def meters(self) -> tuple[float, float, float]:
        return self.x.to("m").value, self.y.to("m").value, self.z.to("m").value


class Box(FrozenModel):
    stable_id: str
    minimum: Point3D
    maximum: Point3D
    penetrable: bool = False
    semantic_role: str

    @model_validator(mode="after")
    def _ordered(self) -> Box:
        lo = self.minimum.meters()
        hi = self.maximum.meters()
        if any(a >= b for a, b in zip(lo, hi, strict=True)):
            raise ValueError("box minimum must be strictly below maximum")
        return self


class ShaftOption(FrozenModel):
    stable_id: str
    option_id: str
    center: Point3D
    width: Quantity
    depth: Quantity
    capacity_units: int = Field(gt=0)

    @model_validator(mode="after")
    def _dimensions(self) -> ShaftOption:
        self.width.require("length")
        self.depth.require("length")
        return self

    @property
    def area_m2(self) -> float:
        return self.width.to("m").value * self.depth.to("m").value


class ServiceLane(FrozenModel):
    lane_id: str
    elevation: Quantity
    capacity_units: int = Field(gt=0)
    route_cost_factor: float = Field(gt=0.0)

    @model_validator(mode="after")
    def _elevation(self) -> ServiceLane:
        self.elevation.require("length")
        return self


class EquipmentOption(FrozenModel):
    option_id: str
    y_offset: Quantity

    @model_validator(mode="after")
    def _offset(self) -> EquipmentOption:
        self.y_offset.require("length")
        return self


class ServicePorts(FrozenModel):
    ventilation_source: Point3D
    ventilation_terminal: Point3D
    hydronic_source: Point3D
    hydronic_terminal: Point3D
    electrical_source: Point3D
    electrical_terminal: Point3D


class DuctCatalogEntry(FrozenModel):
    catalog_id: str
    width: Quantity
    height: Quantity
    maximum_velocity: Quantity

    @model_validator(mode="after")
    def _dimensions(self) -> DuctCatalogEntry:
        self.width.require("length")
        self.height.require("length")
        self.maximum_velocity.require("velocity")
        return self


class PipeCatalogEntry(FrozenModel):
    catalog_id: str
    inside_diameter: Quantity
    maximum_velocity: Quantity

    @model_validator(mode="after")
    def _dimensions(self) -> PipeCatalogEntry:
        self.inside_diameter.require("length")
        self.maximum_velocity.require("velocity")
        return self


class ConductorCatalogEntry(FrozenModel):
    catalog_id: str
    area: Quantity
    ampacity: Quantity
    resistance_per_length: Quantity

    @model_validator(mode="after")
    def _dimensions(self) -> ConductorCatalogEntry:
        self.area.require("area")
        self.ampacity.require("current")
        self.resistance_per_length.require("resistance_per_length")
        return self


class StructuralCatalogEntry(FrozenModel):
    catalog_id: str
    elastic_modulus: Quantity
    second_moment: Quantity
    moment_capacity: Quantity
    cross_section_area: Quantity
    embodied_density: Quantity

    @model_validator(mode="after")
    def _dimensions(self) -> StructuralCatalogEntry:
        self.elastic_modulus.require("modulus")
        self.second_moment.require("second_moment")
        self.moment_capacity.require("moment")
        self.cross_section_area.require("area")
        self.embodied_density.require("density")
        return self


class Catalogs(FrozenModel):
    ducts: tuple[DuctCatalogEntry, ...]
    pipes: tuple[PipeCatalogEntry, ...]
    conductors: tuple[ConductorCatalogEntry, ...]
    structural: tuple[StructuralCatalogEntry, ...]

    @model_validator(mode="after")
    def _nonempty_unique(self) -> Catalogs:
        for name in ("ducts", "pipes", "conductors", "structural"):
            entries = getattr(self, name)
            if not entries:
                raise ValueError(f"{name} catalog cannot be empty")
            ids = [entry.catalog_id for entry in entries]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{name} catalog IDs must be unique")
        return self


class CostCarbonFactors(FrozenModel):
    currency: str
    geography: str
    source_date: str
    source_label: str
    supported: bool
    duct_cost: Quantity
    pipe_cost: Quantity
    tray_cost: Quantity
    structure_cost: Quantity
    shaft_cost: Quantity
    penetration_cost: Quantity
    rack_cost: Quantity
    duct_carbon: Quantity
    pipe_carbon: Quantity
    tray_carbon: Quantity
    structure_carbon: Quantity
    shaft_carbon: Quantity
    penetration_carbon: Quantity
    rack_carbon: Quantity
    relative_uncertainty: Quantity

    @model_validator(mode="after")
    def _dimensions(self) -> CostCarbonFactors:
        expected = {
            "duct_cost": "cost_per_area",
            "pipe_cost": "cost_per_length",
            "tray_cost": "cost_per_length",
            "structure_cost": "cost_per_volume",
            "shaft_cost": "cost_per_area",
            "penetration_cost": "cost_per_item",
            "rack_cost": "cost_per_length",
            "duct_carbon": "carbon_per_area",
            "pipe_carbon": "carbon_per_length",
            "tray_carbon": "carbon_per_length",
            "structure_carbon": "carbon_per_volume",
            "shaft_carbon": "carbon_per_area",
            "penetration_carbon": "carbon_per_item",
            "rack_carbon": "carbon_per_length",
            "relative_uncertainty": "dimensionless",
        }
        for field, dimension in expected.items():
            getattr(self, field).require(dimension)
        if not 0 <= self.relative_uncertainty.si_value < 1:
            raise ValueError("relative uncertainty must be in [0, 1)")
        return self


class ServiceBayParameters(FrozenModel):
    schema_version: str = "1.0"
    source_kind: str
    source_hash: str
    building_name: str
    attribution: str
    source_status: str
    limitations: tuple[str, ...]
    optimization_qualification: str = "qualified"
    qualification_evidence: tuple[str, ...] = ()
    source_observations: dict[str, object] = Field(default_factory=dict)
    width: Quantity
    depth: Quantity
    clear_height: Quantity
    grid_step: Quantity
    gross_usable_area: Quantity
    protected_contract_hash: str
    protected_architecture: tuple[str, ...]
    shafts: tuple[ShaftOption, ...]
    lanes: tuple[ServiceLane, ...]
    equipment_options: tuple[EquipmentOption, ...]
    ports: ServicePorts
    obstacles: tuple[Box, ...]
    catalogs: Catalogs
    factors: CostCarbonFactors
    ventilation_flow: Quantity
    duct_roughness: Quantity
    air_density: Quantity
    air_viscosity: Quantity
    fan_efficiency: Quantity
    annual_operating_hours: Quantity
    hydronic_flow: Quantity
    water_density: Quantity
    water_viscosity: Quantity
    pump_efficiency: Quantity
    electrical_load: Quantity
    line_voltage: Quantity
    power_factor: Quantity
    maximum_voltage_drop: Quantity
    electrical_diversity_factor: Quantity = Field(default_factory=lambda: q(1.0, "1"))
    electrical_tray_usable_area: Quantity = Field(default_factory=lambda: q(0.006, "m2"))
    electrical_tray_half_extent: Quantity = Field(default_factory=lambda: q(0.10, "m"))
    maximum_tray_fill: Quantity = Field(default_factory=lambda: q(40.0, "%"))
    imposed_line_load: Quantity
    structural_span: Quantity
    deflection_limit_ratio: float = Field(gt=0.0)
    penetration_capacity_penalty: Quantity
    maintenance_clearance: Quantity
    lane_load_ventilation: int = Field(default=3, gt=0)
    lane_load_hydronic: int = Field(default=1, gt=0)
    lane_load_electrical: int = Field(default=1, gt=0)

    @model_validator(mode="after")
    def _validate_parameters(self) -> ServiceBayParameters:
        expected = {
            "width": "length",
            "depth": "length",
            "clear_height": "length",
            "grid_step": "length",
            "gross_usable_area": "area",
            "ventilation_flow": "flow",
            "duct_roughness": "length",
            "air_density": "density",
            "air_viscosity": "dynamic_viscosity",
            "fan_efficiency": "dimensionless",
            "annual_operating_hours": "time",
            "hydronic_flow": "flow",
            "water_density": "density",
            "water_viscosity": "dynamic_viscosity",
            "pump_efficiency": "dimensionless",
            "electrical_load": "power",
            "line_voltage": "voltage",
            "power_factor": "dimensionless",
            "maximum_voltage_drop": "dimensionless",
            "electrical_diversity_factor": "dimensionless",
            "electrical_tray_usable_area": "area",
            "electrical_tray_half_extent": "length",
            "maximum_tray_fill": "dimensionless",
            "imposed_line_load": "line_load",
            "structural_span": "length",
            "penetration_capacity_penalty": "dimensionless",
            "maintenance_clearance": "length",
        }
        for field, dimension in expected.items():
            getattr(self, field).require(dimension)
        if not 0.0 < self.electrical_diversity_factor.si_value <= 1.0:
            raise ValueError("electrical diversity factor must be in (0, 1]")
        if self.electrical_tray_usable_area.to("m2").value <= 0.0:
            raise ValueError("electrical tray usable area must be positive")
        if not 0.0 < self.maximum_tray_fill.si_value <= 1.0:
            raise ValueError("maximum tray fill must be in (0, 1]")
        if len(self.shafts) < 2:
            raise ValueError("the coupled benchmark requires at least two shaft options")
        if len(self.lanes) < 2:
            raise ValueError("at least two service lanes are required")
        for sequence, key in (
            (self.shafts, "option_id"),
            (self.lanes, "lane_id"),
            (self.equipment_options, "option_id"),
        ):
            values = [getattr(item, key) for item in sequence]
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {key}")
        if self.optimization_qualification not in {"qualified", "unqualified"}:
            raise ValueError("optimization_qualification must be qualified or unqualified")
        return self


class TopologyChoice(FrozenModel):
    shaft_id: str
    ventilation_lane_id: str
    hydronic_lane_id: str
    electrical_lane_id: str
    structural_catalog_id: str
    equipment_option_id: str
    shared_rack: bool

    @property
    def topology_family(self) -> str:
        return "|".join(
            (
                self.shaft_id,
                self.ventilation_lane_id,
                self.hydronic_lane_id,
                self.electrical_lane_id,
                self.structural_catalog_id,
                self.equipment_option_id,
                "shared" if self.shared_rack else "separate",
            )
        )


class ServiceSpineDesign(FrozenModel):
    parameters: ServiceBayParameters
    choice: TopologyChoice
    protected_contract_hash: str
    inferred_relationships: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _valid_choices(self) -> ServiceSpineDesign:
        domains = {
            "shaft_id": {item.option_id for item in self.parameters.shafts},
            "ventilation_lane_id": {item.lane_id for item in self.parameters.lanes},
            "hydronic_lane_id": {item.lane_id for item in self.parameters.lanes},
            "electrical_lane_id": {item.lane_id for item in self.parameters.lanes},
            "structural_catalog_id": {
                item.catalog_id for item in self.parameters.catalogs.structural
            },
            "equipment_option_id": {item.option_id for item in self.parameters.equipment_options},
        }
        for field, allowed in domains.items():
            if getattr(self.choice, field) not in allowed:
                raise ValueError(f"{field} is outside its choice domain")
        return self

    @property
    def design_hash(self) -> str:
        return canonical_hash(self, prefix="design")

    @property
    def candidate_id(self) -> str:
        return canonical_hash(
            {"design_hash": self.design_hash, "source_hash": self.parameters.source_hash},
            prefix="candidate",
        )


def _sid(role: str, index: str) -> str:
    return imported_stable_id(
        source_file_hash="sha256:synthetic-coupled-service-bay-v1",
        discipline="benchmark",
        ifc_guid=index,
        source_phase="analytical-fixture",
        semantic_role=role,
    )


def coupled_service_bay_parameters() -> ServiceBayParameters:
    """Return a deterministic, enumeratable, explicitly synthetic fixture."""

    factors = CostCarbonFactors(
        currency="EUR",
        geography="illustrative-open-fixture",
        source_date="2026-08-16",
        source_label="unsupported synthetic analytical fixture factors; search proxy only",
        supported=False,
        duct_cost=q(82.0, "EUR/m2"),
        pipe_cost=q(52.0, "EUR/m"),
        tray_cost=q(38.0, "EUR/m"),
        structure_cost=q(1450.0, "EUR/m3"),
        shaft_cost=q(2300.0, "EUR/m2"),
        penetration_cost=q(420.0, "EUR/item"),
        rack_cost=q(95.0, "EUR/m"),
        duct_carbon=q(8.5, "kgCO2e/m2"),
        pipe_carbon=q(7.0, "kgCO2e/m"),
        tray_carbon=q(4.2, "kgCO2e/m"),
        structure_carbon=q(110.0, "kgCO2e/m3"),
        shaft_carbon=q(42.0, "kgCO2e/m2"),
        penetration_carbon=q(2.2, "kgCO2e/item"),
        rack_carbon=q(5.5, "kgCO2e/m"),
        relative_uncertainty=q(15.0, "%"),
    )
    catalogs = Catalogs(
        ducts=(
            DuctCatalogEntry(
                catalog_id="D500x400",
                width=q(0.5, "m"),
                height=q(0.4, "m"),
                maximum_velocity=q(6.0, "m/s"),
            ),
            DuctCatalogEntry(
                catalog_id="D700x500",
                width=q(0.7, "m"),
                height=q(0.5, "m"),
                maximum_velocity=q(6.0, "m/s"),
            ),
            DuctCatalogEntry(
                catalog_id="D800x600",
                width=q(0.8, "m"),
                height=q(0.6, "m"),
                maximum_velocity=q(6.0, "m/s"),
            ),
        ),
        pipes=(
            PipeCatalogEntry(
                catalog_id="P050",
                inside_diameter=q(0.05, "m"),
                maximum_velocity=q(2.0, "m/s"),
            ),
            PipeCatalogEntry(
                catalog_id="P080",
                inside_diameter=q(0.08, "m"),
                maximum_velocity=q(2.0, "m/s"),
            ),
            PipeCatalogEntry(
                catalog_id="P100",
                inside_diameter=q(0.10, "m"),
                maximum_velocity=q(2.0, "m/s"),
            ),
        ),
        conductors=(
            ConductorCatalogEntry(
                catalog_id="C070",
                area=q(70.0, "mm2"),
                ampacity=q(180.0, "A"),
                resistance_per_length=q(0.000268, "ohm/m"),
            ),
            ConductorCatalogEntry(
                catalog_id="C095",
                area=q(95.0, "mm2"),
                ampacity=q(230.0, "A"),
                resistance_per_length=q(0.000193, "ohm/m"),
            ),
            ConductorCatalogEntry(
                catalog_id="C120",
                area=q(120.0, "mm2"),
                ampacity=q(270.0, "A"),
                resistance_per_length=q(0.000153, "ohm/m"),
            ),
        ),
        structural=(
            StructuralCatalogEntry(
                catalog_id="GLT-L",
                elastic_modulus=q(12.0, "GPa"),
                second_moment=q(0.0105, "m4"),
                moment_capacity=q(285.0, "kN*m"),
                cross_section_area=q(0.18, "m2"),
                embodied_density=q(480.0, "kg/m3"),
            ),
            StructuralCatalogEntry(
                catalog_id="GLT-H",
                elastic_modulus=q(12.0, "GPa"),
                second_moment=q(0.0155, "m4"),
                moment_capacity=q(390.0, "kN*m"),
                cross_section_area=q(0.24, "m2"),
                embodied_density=q(480.0, "kg/m3"),
            ),
        ),
    )
    obstacle = Box(
        stable_id=_sid("secondary_beam", "beam-01"),
        minimum=Point3D(x=q(5.75, "m"), y=q(0.0, "m"), z=q(2.30, "m")),
        maximum=Point3D(x=q(6.25, "m"), y=q(8.0, "m"), z=q(2.62, "m")),
        penetrable=True,
        semantic_role="secondary timber beam crossing service bay",
    )
    protected = ("envelope", "floor elevations", "circulation boundary")
    contract_payload = {
        "protected": protected,
        "width_m": 12.0,
        "depth_m": 8.0,
        "height_m": 3.2,
    }
    return ServiceBayParameters(
        source_kind="synthetic_validation_fixture",
        source_hash="sha256:synthetic-coupled-service-bay-v1",
        building_name="Coupled Service-Bay Benchmark",
        attribution="Concordia-Lite analytical validation fixture",
        source_status="synthetic fixture; never the investor hero",
        limitations=(
            "Conceptual analytical fixture, not a constructed building.",
            "Cost and carbon factors are illustrative fixture inputs.",
            "No code-compliance or permit-ready conclusion is supported.",
        ),
        width=q(12.0, "m"),
        depth=q(8.0, "m"),
        clear_height=q(3.2, "m"),
        grid_step=q(1.0, "m"),
        gross_usable_area=q(92.0, "m2"),
        protected_contract_hash=canonical_hash(contract_payload, prefix="intent"),
        protected_architecture=protected,
        shafts=(
            ShaftOption(
                stable_id=_sid("eligible_shaft", "shaft-west"),
                option_id="shaft_west",
                center=Point3D(x=q(4.0, "m"), y=q(4.0, "m"), z=q(0.0, "m")),
                width=q(1.2, "m"),
                depth=q(1.2, "m"),
                capacity_units=6,
            ),
            ShaftOption(
                stable_id=_sid("eligible_shaft", "shaft-east"),
                option_id="shaft_east",
                center=Point3D(x=q(8.0, "m"), y=q(4.0, "m"), z=q(0.0, "m")),
                width=q(1.0, "m"),
                depth=q(1.0, "m"),
                capacity_units=5,
            ),
        ),
        lanes=(
            ServiceLane(
                lane_id="lane_low", elevation=q(2.05, "m"), capacity_units=4, route_cost_factor=1.03
            ),
            ServiceLane(
                lane_id="lane_mid", elevation=q(2.28, "m"), capacity_units=5, route_cost_factor=1.00
            ),
            ServiceLane(
                lane_id="lane_high",
                elevation=q(2.58, "m"),
                capacity_units=5,
                route_cost_factor=1.02,
            ),
            ServiceLane(
                lane_id="lane_top", elevation=q(2.95, "m"), capacity_units=3, route_cost_factor=1.08
            ),
        ),
        equipment_options=(
            EquipmentOption(option_id="equipment_north", y_offset=q(0.5, "m")),
            EquipmentOption(option_id="equipment_south", y_offset=q(-0.5, "m")),
        ),
        ports=ServicePorts(
            ventilation_source=Point3D(x=q(0.0, "m"), y=q(1.0, "m"), z=q(0.0, "m")),
            ventilation_terminal=Point3D(x=q(12.0, "m"), y=q(7.0, "m"), z=q(0.0, "m")),
            hydronic_source=Point3D(x=q(0.0, "m"), y=q(4.0, "m"), z=q(0.0, "m")),
            hydronic_terminal=Point3D(x=q(12.0, "m"), y=q(4.0, "m"), z=q(0.0, "m")),
            electrical_source=Point3D(x=q(0.0, "m"), y=q(7.0, "m"), z=q(0.0, "m")),
            electrical_terminal=Point3D(x=q(12.0, "m"), y=q(1.0, "m"), z=q(0.0, "m")),
        ),
        obstacles=(obstacle,),
        catalogs=catalogs,
        factors=factors,
        ventilation_flow=q(1.8, "m3/s"),
        duct_roughness=q(0.09, "mm"),
        air_density=q(1.204, "kg/m3"),
        air_viscosity=q(1.825e-5, "Pa*s"),
        fan_efficiency=q(68.0, "%"),
        annual_operating_hours=q(2800.0, "h"),
        hydronic_flow=q(0.014, "m3/s"),
        water_density=q(998.0, "kg/m3"),
        water_viscosity=q(1.002e-3, "Pa*s"),
        pump_efficiency=q(72.0, "%"),
        electrical_load=q(120.0, "kW"),
        line_voltage=q(400.0, "V"),
        power_factor=q(90.0, "%"),
        maximum_voltage_drop=q(3.0, "%"),
        imposed_line_load=q(25.0, "kN/m"),
        structural_span=q(8.0, "m"),
        deflection_limit_ratio=300.0,
        penetration_capacity_penalty=q(6.0, "%"),
        maintenance_clearance=q(0.10, "m"),
    )
