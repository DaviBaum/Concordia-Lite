"""Public optimization API, loaded lazily to keep subsystem imports acyclic."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS = {
    "ABLATION_CAPABILITIES": (".ablations", "ABLATION_CAPABILITIES"),
    "AblationSummary": (".ablations", "AblationSummary"),
    "CampaignResult": (".campaign", "CampaignResult"),
    "LiveChallengeContract": (".campaign", "LiveChallengeContract"),
    "ParetoArchive": (".pareto", "ParetoArchive"),
    "RunContext": (".campaign", "RunContext"),
    "SEARCH_CAPABILITIES": (".capabilities", "SEARCH_CAPABILITIES"),
    "SEARCH_CAPABILITIES_VERSION": (".capabilities", "SEARCH_CAPABILITIES_VERSION"),
    "SUPPORTED_LIVE_CHALLENGES": (".campaign", "SUPPORTED_LIVE_CHALLENGES"),
    "rank_pareto_for_verification": (".pareto", "rank_pareto_for_verification"),
    "run_coupled_service_bay": (".campaign", "run_coupled_service_bay"),
    "run_live_challenge": (".campaign", "run_live_challenge"),
    "run_mechanism_ablations": (".ablations", "run_mechanism_ablations"),
    "run_service_spine_campaign": (".campaign", "run_service_spine_campaign"),
    "select_balanced_finalist": (".pareto", "select_balanced_finalist"),
    "summarize_mechanism_ablations": (".ablations", "summarize_mechanism_ablations"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute_name = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    value = getattr(import_module(module_name, __name__), attribute_name)
    globals()[name] = value
    return value
