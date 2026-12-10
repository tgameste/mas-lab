# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Hypertension agent (Appendix A.3) — intentionally minimal for this milestone.

Authority: assess ✓ · recommend ✗ · change ✗ · notify ✗. This agent is the
clearest demonstration of *capability ≠ authority*: even when it detects
severe hypertension it has no authority to recommend a classification change, so
the contract layer strips any recommendation. Its clinical model is a stub — the
detailed hypertension logic is deferred, per the milestone plan.
"""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.base import (
    ClinicalFinding,
    ContractBoundRiskAgent,
    parse_blood_pressure,
)
from mas.library.maternal_health.engine.contracts.capability import Authority, CapabilityContract
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    EvidenceItem,
    EvidenceRole,
    ModelProvenance,
    RiskLevel,
)

CAPABILITY = CapabilityContract(
    id="hypertension-agent",
    version="1.2.0",
    name="maternal-risk/hypertension",
    accepts=["Observation", "Patient"],
    requires={"bloodPressure": True},
    produces="MaternalRiskAssessment-v1",
    authority=Authority(
        mayAssessRisk=True,
        mayRecommendClassification=False,  # assessment only
        mayChangeClassification=False,
        mayNotifyPatient=False,
    ),
    evidenceRequired=True,
)

_MODEL = ModelProvenance(id="HTN-STUB-000", version="0.1")


class HypertensionAgent(ContractBoundRiskAgent):
    def __init__(self) -> None:
        super().__init__(CAPABILITY)

    def classify(
        self, request: AssessmentRequest, missing_required: list[str]
    ) -> ClinicalFinding:
        # STUB: a real implementation would trend BP over time and distinguish
        # gestational vs chronic hypertension. For now, a single-reading check.
        bp = parse_blood_pressure(request.clinical_context.get("bloodPressure"))
        evidence: list[EvidenceItem] = []
        risk = RiskLevel.LOW
        if bp:
            elevated = bp[0] >= 140 or bp[1] >= 90
            risk = RiskLevel.HIGH if elevated else RiskLevel.LOW
            evidence.append(
                EvidenceItem(
                    resource=request.trigger.reference,
                    value=f"{bp[0]}/{bp[1]} mmHg",
                    role=EvidenceRole.RISK_INCREASING
                    if elevated
                    else EvidenceRole.NEUTRAL,
                )
            )
        return ClinicalFinding(
            risk=risk,
            probability=0.5 if risk is RiskLevel.HIGH else 0.1,
            confidence=0.6,
            evidence=evidence,
            model=_MODEL,
            # Even when elevated, this agent has no authority to recommend; the
            # base assembler will drop any recommendation regardless of this flag.
            propose_high=risk is RiskLevel.HIGH,
        )


__all__ = ["CAPABILITY", "HypertensionAgent"]
