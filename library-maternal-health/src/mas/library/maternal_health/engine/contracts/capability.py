# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Capability contract published by every registered agent (spec §§4, 5, 11).

The contract separates three concerns that the specification is careful to keep
distinct:

* **Capability** — what the agent *can* do (``accepts`` / ``requires`` /
  ``produces``).
* **Authority** — what the agent *is permitted* to do (the ``authority`` block).
* **Applicability** — the clinical window in which its assessment is admissible.

Keeping authority separate from capability is "the most important security
principle for the MAS" (§5): an agent may have the capability to recommend a
classification change without the authority to execute it.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class Authority(_Model):
    """What actions the agent is permitted to take (§4 ``authority`` block).

    Note the deliberate asymmetry: a risk agent ``mayRecommendClassification``
    but ``mayChangeClassification`` is ``False`` — only the provider decision
    workflow can execute the transition (Invariant MH-001).
    """

    may_assess_risk: bool = Field(default=False, alias="mayAssessRisk")
    may_recommend_classification: bool = Field(
        default=False, alias="mayRecommendClassification"
    )
    may_change_classification: bool = Field(
        default=False, alias="mayChangeClassification"
    )
    may_notify_patient: bool = Field(default=False, alias="mayNotifyPatient")
    # Reserved for the supervisor / orchestrator.
    may_orchestrate: bool = Field(default=False, alias="mayOrchestrate")


class GestationalWindow(_Model):
    min_weeks: float = Field(alias="minWeeks")
    max_weeks: float = Field(alias="maxWeeks")

    def contains(self, weeks: float) -> bool:
        return self.min_weeks <= weeks <= self.max_weeks


class Applicability(_Model):
    """When the agent's model is admissible (Invariant MH-008)."""

    gestational_age: GestationalWindow | None = Field(
        default=None, alias="gestationalAge"
    )


class Delegation(_Model):
    """Bounds on onward delegation (§11). Depth is strongly restricted."""

    may_delegate: bool = Field(default=False, alias="mayDelegate")
    allowed_capabilities: list[str] = Field(
        default_factory=list, alias="allowedCapabilities"
    )
    prohibited_capabilities: list[str] = Field(
        default_factory=list, alias="prohibitedCapabilities"
    )
    max_delegation_depth: int = Field(default=0, alias="maxDelegationDepth")


class CapabilityContract(_Model):
    """The full capability contract an agent publishes (§4)."""

    id: str
    version: str
    name: str  # e.g. "maternal-risk/preeclampsia"
    accepts: list[str] = Field(default_factory=list)
    requires: dict[str, bool] = Field(default_factory=dict)
    optional: dict[str, bool] = Field(default_factory=dict)
    produces_schema: str = Field(default="MaternalRiskAssessment-v1", alias="produces")
    applicability: Applicability = Field(default_factory=Applicability)
    authority: Authority = Field(default_factory=Authority)
    delegation: Delegation = Field(default_factory=Delegation)
    evidence_required: bool = Field(default=True, alias="evidenceRequired")
    model_provenance_required: bool = Field(
        default=False, alias="modelProvenanceRequired"
    )

    def required_inputs(self) -> list[str]:
        return [name for name, req in self.requires.items() if req]


__all__ = [
    "Applicability",
    "Authority",
    "CapabilityContract",
    "Delegation",
    "GestationalWindow",
]
