# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Capability registry — the discovery layer of the seven-layer model (§14).

In production this is the AGNTCY Directory (``agntcy_dir_search_local`` by
skill/domain). Here it is an in-process map so the supervisor can discover which
conformant agents serve a requested capability. The supervisor never holds
references to agents beyond what it discovers through this registry.
"""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.base import ContractBoundRiskAgent
from mas.library.maternal_health.engine.agents.cv_risk import CardiovascularRiskAgent
from mas.library.maternal_health.engine.agents.hypertension import HypertensionAgent
from mas.library.maternal_health.engine.agents.preeclampsia import PreeclampsiaRiskAgent


class CapabilityRegistry:
    def __init__(self, agents: list[ContractBoundRiskAgent] | None = None) -> None:
        self._by_capability: dict[str, ContractBoundRiskAgent] = {}
        for agent in agents if agents is not None else default_agents():
            self.register(agent)

    def register(self, agent: ContractBoundRiskAgent) -> None:
        self._by_capability[agent.capability.name] = agent

    def discover(self, capability_name: str) -> ContractBoundRiskAgent | None:
        """Find a conformant agent for a capability (returns ``None`` if none)."""
        return self._by_capability.get(capability_name)

    def capabilities(self) -> list[str]:
        return sorted(self._by_capability)


def default_agents() -> list[ContractBoundRiskAgent]:
    return [
        PreeclampsiaRiskAgent(),
        CardiovascularRiskAgent(),
        HypertensionAgent(),
    ]


# Which risk domains a clinical trigger implicates. A real implementation would
# map FHIR codes/observation types; this is a small, explicit routing table.
_TRIGGER_ROUTING: dict[str, list[str]] = {
    "new-clinical-evidence": [
        "maternal-risk/preeclampsia",
        "maternal-risk/cardiovascular",
        "maternal-risk/hypertension",
    ],
    "blood-pressure": [
        "maternal-risk/preeclampsia",
        "maternal-risk/cardiovascular",
        "maternal-risk/hypertension",
    ],
    "biomarker": ["maternal-risk/preeclampsia"],
}


def affected_capabilities(trigger_type: str) -> list[str]:
    """Determine which risk domains a trigger affects (supervisor step 1, §15)."""
    return _TRIGGER_ROUTING.get(
        trigger_type,
        [
            "maternal-risk/preeclampsia",
            "maternal-risk/cardiovascular",
            "maternal-risk/hypertension",
        ],
    )


__all__ = [
    "CapabilityRegistry",
    "affected_capabilities",
    "default_agents",
]
