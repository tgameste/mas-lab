# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Base class for contract-bound risk agents.

Each agent supplies only its (probabilistic) clinical reasoning via
``classify``; this base assembles a **contract-correct** ``AssessmentResponse``:

* it never emits a recommendation the agent lacks *authority* to make
  (capability ≠ authority, §5) — a hypertension agent with
  ``mayRecommendClassification=false`` cannot recommend, no matter what it finds;
* it only ever proposes ``LOW -> PROPOSED_HIGH`` (the guarded state machine, §9);
* it surfaces missing required inputs and marks the result ``PROVISIONAL`` rather
  than fabricating certainty (§8, Invariant MH-005).

The clinical reasoning here is a deliberate placeholder — this milestone proves
the *message and contract* plumbing, not the clinical models.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from mas.library.maternal_health.engine.contracts.capability import CapabilityContract
from mas.library.maternal_health.engine.contracts.invariants import parse_gestational_weeks
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    AssessmentStatus,
    ClassificationState,
    DataQuality,
    EvidenceItem,
    ModelApplicability,
    ModelProvenance,
    Recommendation,
    RiskAssessment,
    RiskLevel,
)

_BP_RE = re.compile(r"(\d{2,3})\s*/\s*(\d{2,3})")


def parse_blood_pressure(value: str | None) -> tuple[int, int] | None:
    """Parse ``"162/108 mmHg"`` -> ``(162, 108)`` (systolic, diastolic)."""
    if not value:
        return None
    m = _BP_RE.search(value)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


@dataclass
class ClinicalFinding:
    """The output of an agent's own reasoning, before contract assembly."""

    risk: RiskLevel
    probability: float
    confidence: float
    evidence: list[EvidenceItem] = field(default_factory=list)
    model: ModelProvenance | None = None
    propose_high: bool = False
    limitations: list[str] = field(default_factory=list)
    rationale: str | None = None


class ContractBoundRiskAgent(ABC):
    """A risk agent whose every output is assembled to satisfy its contract."""

    def __init__(self, capability: CapabilityContract) -> None:
        self.capability = capability
        self.agent_id = capability.id

    @abstractmethod
    def classify(
        self, request: AssessmentRequest, missing_required: list[str]
    ) -> ClinicalFinding:
        """Agent-specific reasoning. May assume applicability was pre-checked."""

    # -- contract-correct assembly (shared, not overridden) --------------- #
    def _missing_required(self, request: AssessmentRequest) -> list[str]:
        provided = set(request.clinical_context.keys())
        return [name for name in self.capability.required_inputs() if name not in provided]

    def _applicable(self, request: AssessmentRequest) -> bool:
        window = self.capability.applicability.gestational_age
        if window is None:
            return True
        weeks = parse_gestational_weeks(request.clinical_context.get("gestationalAge"))
        return weeks is not None and window.contains(weeks)

    def assess(self, request: AssessmentRequest) -> AssessmentResponse:
        missing = self._missing_required(request)
        finding = self.classify(request, missing)

        required = self.capability.required_inputs()
        completeness = 1.0 if not required else 1.0 - len(missing) / len(required)
        applicable = self._applicable(request)

        # An agent may recommend only if its *authority* allows it (§5), and only
        # the guarded LOW -> PROPOSED_HIGH edge (§9). It never executes a change.
        recommendation: Recommendation | None = None
        if (
            finding.propose_high
            and self.capability.authority.may_recommend_classification
        ):
            recommendation = Recommendation(
                fromState=ClassificationState.LOW,
                toState=ClassificationState.PROPOSED_HIGH,
                rationale=finding.rationale
                or f"{self.capability.name}: {finding.risk.value} risk detected",
            )

        # Missing required inputs or non-applicability => never FINAL (§8).
        status = (
            AssessmentStatus.FINAL
            if not missing and applicable
            else AssessmentStatus.PROVISIONAL
        )

        limitations = list(finding.limitations)
        if missing:
            limitations.append(f"missing required inputs: {', '.join(missing)}")

        return AssessmentResponse(
            traceId=request.trace_id,
            assessmentId=request.assessment_id,
            riskDomain=self.capability.name,
            agentId=self.agent_id,
            risk=RiskAssessment(
                classification=finding.risk, probability=finding.probability
            ),
            evidence=finding.evidence,
            model=finding.model,
            recommendation=recommendation,
            confidence=finding.confidence,
            dataQuality=DataQuality(completeness=completeness, missing=missing),
            modelApplicability=ModelApplicability(
                applicable=applicable, limitations=limitations
            ),
            status=status,
        )


__all__ = [
    "ClinicalFinding",
    "ContractBoundRiskAgent",
    "parse_blood_pressure",
]
