"""Bounded, measured campaign profiles."""

from __future__ import annotations

from pydantic import Field

from concordia.kernel.models import FrozenModel


class CampaignProfile(FrozenModel):
    name: str
    max_explicit_proposals: int = Field(gt=0)
    max_fidelity_1: int = Field(gt=0)
    max_verification_candidates: int = Field(gt=0)
    checkpoint_interval: int = Field(gt=0)
    target_wall_time_s: float = Field(gt=0.0)


PROFILES = {
    "ci": CampaignProfile(
        name="ci",
        max_explicit_proposals=48,
        max_fidelity_1=96,
        max_verification_candidates=2,
        checkpoint_interval=16,
        target_wall_time_s=300.0,
    ),
    "smoke": CampaignProfile(
        name="smoke",
        max_explicit_proposals=500,
        max_fidelity_1=1000,
        max_verification_candidates=4,
        checkpoint_interval=50,
        target_wall_time_s=1200.0,
    ),
    "benchmark": CampaignProfile(
        name="benchmark",
        max_explicit_proposals=25_000,
        max_fidelity_1=25_000,
        max_verification_candidates=10,
        checkpoint_interval=100,
        target_wall_time_s=3600.0,
    ),
    "showcase": CampaignProfile(
        name="showcase",
        max_explicit_proposals=25_000,
        max_fidelity_1=2_000,
        max_verification_candidates=20,
        checkpoint_interval=250,
        target_wall_time_s=43_200.0,
    ),
    "research": CampaignProfile(
        name="research",
        max_explicit_proposals=1_000_000,
        max_fidelity_1=100_000,
        max_verification_candidates=100,
        checkpoint_interval=500,
        target_wall_time_s=604_800.0,
    ),
}


def get_profile(name: str) -> CampaignProfile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise ValueError(f"unknown compute profile {name!r}; choose {sorted(PROFILES)}") from exc
