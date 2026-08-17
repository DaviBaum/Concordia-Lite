"""Small deterministic quantity type used at engineering API boundaries.

The project pins Pint in its full environment, but the executable benchmark keeps
its serialized contract independent of Pint internals.  ``Quantity`` rejects
unknown and dimensionally incompatible units and serializes as ``value``/``unit``.
"""

from __future__ import annotations

import math
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, field_validator

# unit -> (dimension, multiplier to the dimension's canonical SI/reporting unit)
_UNITS: dict[str, tuple[str, float]] = {
    "1": ("dimensionless", 1.0),
    "%": ("dimensionless", 0.01),
    "m": ("length", 1.0),
    "mm": ("length", 1e-3),
    "cm": ("length", 1e-2),
    "m2": ("area", 1.0),
    "mm2": ("area", 1e-6),
    "cm2": ("area", 1e-4),
    "m3": ("volume", 1.0),
    "L": ("volume", 1e-3),
    "m3/s": ("flow", 1.0),
    "L/s": ("flow", 1e-3),
    "m3/h": ("flow", 1.0 / 3600.0),
    "m/s": ("velocity", 1.0),
    "Pa": ("pressure", 1.0),
    "kPa": ("pressure", 1e3),
    "W": ("power", 1.0),
    "kW": ("power", 1e3),
    "Wh": ("energy", 1.0),
    "kWh": ("energy", 1e3),
    "J": ("energy", 1.0 / 3600.0),
    "s": ("time", 1.0),
    "h": ("time", 3600.0),
    "kg": ("mass", 1.0),
    "kg/m3": ("density", 1.0),
    "Pa*s": ("dynamic_viscosity", 1.0),
    "N": ("force", 1.0),
    "kN": ("force", 1e3),
    "N/m": ("line_load", 1.0),
    "kN/m": ("line_load", 1e3),
    "N*m": ("moment", 1.0),
    "kN*m": ("moment", 1e3),
    "Pa_modulus": ("modulus", 1.0),
    "MPa": ("modulus", 1e6),
    "GPa": ("modulus", 1e9),
    "m4": ("second_moment", 1.0),
    "mm4": ("second_moment", 1e-12),
    "m3_section": ("section_modulus", 1.0),
    "V": ("voltage", 1.0),
    "A": ("current", 1.0),
    "ohm/m": ("resistance_per_length", 1.0),
    "EUR": ("currency", 1.0),
    "EUR/m": ("cost_per_length", 1.0),
    "EUR/m2": ("cost_per_area", 1.0),
    "EUR/m3": ("cost_per_volume", 1.0),
    "EUR/item": ("cost_per_item", 1.0),
    "kgCO2e": ("carbon", 1.0),
    "kgCO2e/m": ("carbon_per_length", 1.0),
    "kgCO2e/m2": ("carbon_per_area", 1.0),
    "kgCO2e/m3": ("carbon_per_volume", 1.0),
    "kgCO2e/item": ("carbon_per_item", 1.0),
}


class Quantity(BaseModel):
    """Immutable finite scalar with an explicit recognized unit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: float
    unit: str

    _registry: ClassVar[dict[str, tuple[str, float]]] = _UNITS

    @field_validator("value")
    @classmethod
    def _finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("quantity values must be finite")
        return 0.0 if value == 0.0 else float(value)

    @field_validator("unit")
    @classmethod
    def _known_unit(cls, unit: str) -> str:
        if unit not in cls._registry:
            raise ValueError(f"unsupported unit: {unit!r}")
        return unit

    @property
    def dimension(self) -> str:
        return self._registry[self.unit][0]

    @property
    def si_value(self) -> float:
        return self.value * self._registry[self.unit][1]

    def to(self, unit: str) -> Quantity:
        if unit not in self._registry:
            raise ValueError(f"unsupported unit: {unit!r}")
        dimension, factor = self._registry[unit]
        if dimension != self.dimension:
            raise ValueError(
                f"cannot convert {self.dimension} quantity to {dimension} unit {unit!r}"
            )
        return Quantity(value=self.si_value / factor, unit=unit)

    def require(self, dimension: str) -> Quantity:
        if self.dimension != dimension:
            raise ValueError(f"expected {dimension}, got {self.dimension}")
        return self


def q(value: float, unit: str) -> Quantity:
    """Concise quantity constructor used by fixtures and tests."""

    return Quantity(value=value, unit=unit)
