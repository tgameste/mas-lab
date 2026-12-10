# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Pre-eclampsia risk agent (Appendix A.1).

Authority: assess ✓ · recommend ✓ · change ✗ · notify ✗. Applicable 11-42 weeks.
The reasoning is a placeholder BP/PlGF heuristic — the point of this milestone is
that its output is admitted only through the contract.
"""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.base import (
    ClinicalFinding,
    ContractBoundRiskAgent,
    parse_blood_pressure,
)
from mas.library.maternal_health.engine.contracts.capability import (
    Applicability,
    Authority,
    CapabilityContract,
    Delegation,
    GestationalWindow,
)
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    EvidenceItem,
    EvidenceRole,
    ModelProvenance,
    RiskLevel,
)

CAPABILITY = CapabilityContract(
    id="preeclampsia-risk-agent",
    version="2.3.1",
    name="maternal-risk/preeclampsia",
    accepts=["Observation", "DiagnosticReport", "Patient", "Condition"],
    requires={"gestationalAge": True, "bloodPressure": True},
    optional={"plgf": True, "utaPI": True},
    produces="MaternalRiskAssessment-v1",
    applicability=Applicability(
        gestationalAge=GestationalWindow(minWeeks=11, maxWeeks=42)
    ),
    authority=Authority(
        mayAssessRisk=True,
        mayRecommendClassification=True,
        mayChangeClassification=False,
        mayNotifyPatient=False,
    ),
    delegation=Delegation(maxDelegationDepth=1),
    evidenceRequired=True,
    modelProvenanceRequired=True,
)

_MODEL = ModelProvenance(id="PE-RISK-004", version="3.1", calibration="2026-04")


class PreeclampsiaRiskAgent(ContractBoundRiskAgent):
    def __init__(self) -> None:
        super().__init__(CAPABILITY)

    def classify(
        self, request: AssessmentRequest, missing_required: list[str]
    ) -> ClinicalFinding:
        ctx = request.clinical_context
        bp = parse_blood_pressure(ctx.get("bloodPressure"))
        evidence: list[EvidenceItem] = []
        limitations: list[str] = []

        severe_bp = bool(bp and (bp[0] >= 140 or bp[1] >= 90))
        if bp:
            evidence.append(
                EvidenceItem(
                    resource=request.trigger.reference,
                    value=f"{bp[0]}/{bp[1]} mmHg",
                    role=EvidenceRole.RISK_INCREASING
                    if severe_bp
                    else EvidenceRole.NEUTRAL,
                )
            )

        # PlGF is an optional risk-increasing biomarker when low.
        plgf = ctx.get("plgf")
        if plgf is None:
            limitations.append("PlGF unavailable")

        if severe_bp:
            return ClinicalFinding(
                risk=RiskLevel.HIGH,
                probability=0.87,
                confidence=0.74,
                evidence=evidence,
                model=_MODEL,
                propose_high=True,
                limitations=limitations,
                rationale="elevated blood pressure meets pre-eclampsia threshold",
            )
        return ClinicalFinding(
            risk=RiskLevel.LOW,
            probability=0.12,
            confidence=0.7,
            evidence=evidence,
            model=_MODEL,
            propose_high=False,
            limitations=limitations,
        )


__all__ = ["CAPABILITY", "PreeclampsiaRiskAgent"]
