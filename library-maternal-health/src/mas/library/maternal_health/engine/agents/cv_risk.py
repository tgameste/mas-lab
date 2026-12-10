# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Cardiovascular risk agent (Appendix A.2).

Authority: assess ✓ · recommend ✓ · change ✗ · notify ✗. May request additional
capability via the supervisor; no gestational-age window declared.
"""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.base import (
    ClinicalFinding,
    ContractBoundRiskAgent,
    parse_blood_pressure,
)
from mas.library.maternal_health.engine.contracts.capability import (
    Authority,
    CapabilityContract,
    Delegation,
)
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    EvidenceItem,
    EvidenceRole,
    ModelProvenance,
    RiskLevel,
)

CAPABILITY = CapabilityContract(
    id="cv-risk-agent",
    version="1.4.0",
    name="maternal-risk/cardiovascular",
    accepts=["Observation", "DiagnosticReport", "Patient", "Condition"],
    requires={"bloodPressure": True},
    optional={"heartRate": True},
    produces="MaternalRiskAssessment-v1",
    authority=Authority(
        mayAssessRisk=True,
        mayRecommendClassification=True,
        mayChangeClassification=False,
        mayNotifyPatient=False,
    ),
    delegation=Delegation(mayDelegate=True, maxDelegationDepth=1),
    evidenceRequired=True,
)

_MODEL = ModelProvenance(id="CV-RISK-002", version="1.4", calibration="2026-03")


class CardiovascularRiskAgent(ContractBoundRiskAgent):
    def __init__(self) -> None:
        super().__init__(CAPABILITY)

    def classify(
        self, request: AssessmentRequest, missing_required: list[str]
    ) -> ClinicalFinding:
        ctx = request.clinical_context
        bp = parse_blood_pressure(ctx.get("bloodPressure"))
        evidence: list[EvidenceItem] = []

        # Stage-2 hypertension is a cardiovascular risk amplifier.
        elevated = bool(bp and (bp[0] >= 160 or bp[1] >= 100))
        if bp:
            evidence.append(
                EvidenceItem(
                    resource=request.trigger.reference,
                    value=f"{bp[0]}/{bp[1]} mmHg",
                    role=EvidenceRole.RISK_INCREASING
                    if elevated
                    else EvidenceRole.NEUTRAL,
                )
            )

        if elevated:
            return ClinicalFinding(
                risk=RiskLevel.HIGH,
                probability=0.71,
                confidence=0.68,
                evidence=evidence,
                model=_MODEL,
                propose_high=True,
                rationale="stage-2 hypertension elevates maternal cardiovascular risk",
            )
        return ClinicalFinding(
            risk=RiskLevel.LOW,
            probability=0.15,
            confidence=0.66,
            evidence=evidence,
            model=_MODEL,
            propose_high=False,
        )


__all__ = ["CAPABILITY", "CardiovascularRiskAgent"]
