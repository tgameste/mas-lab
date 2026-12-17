# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Hypertension agent (Appendix A.3).

Authority: assess ✓ · recommend ✗ · change ✗ · notify ✗. This agent is the
clearest demonstration of *capability ≠ authority*: even when it detects
severe hypertension it has no authority to recommend a classification change, so
the contract layer strips any recommendation.

A single reading can be HIGH, and it stays provisional until a repeat reading
agrees. The agent does not separate gestational from chronic hypertension.
"""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.base import (
    ClinicalFinding,
    ContractBoundRiskAgent,
    parse_blood_pressures,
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

_MODEL = ModelProvenance(id="HTN-STUB-000", version="0.2")


class HypertensionAgent(ContractBoundRiskAgent):
    def __init__(self) -> None:
        super().__init__(CAPABILITY)

    def classify(
        self, request: AssessmentRequest, missing_required: list[str]
    ) -> ClinicalFinding:
        readings = parse_blood_pressures(
            request.clinical_context.get("bloodPressure")
        )
        evidence: list[EvidenceItem] = []
        limitations: list[str] = []
        flags = [(pair[0] >= 140 or pair[1] >= 90) for pair in readings]
        provisional = False
        if len(readings) >= 2 and all(flags):
            risk = RiskLevel.HIGH
        elif len(readings) >= 2 and not any(flags):
            risk = RiskLevel.LOW
        elif len(readings) >= 2:
            risk = RiskLevel.LOW
            provisional = True
            limitations.append(
                "readings do not agree; classification stays provisional"
            )
        elif len(readings) == 1:
            risk = RiskLevel.HIGH if flags[0] else RiskLevel.LOW
            provisional = True
            limitations.append(
                "single reading; classification stays provisional until a "
                "repeat reading is present"
            )
        else:
            risk = RiskLevel.LOW
        if readings:
            latest = readings[-1]
            evidence.append(
                EvidenceItem(
                    resource=request.trigger.reference,
                    value=f"{latest[0]}/{latest[1]} mmHg",
                    role=EvidenceRole.RISK_INCREASING
                    if risk is RiskLevel.HIGH
                    else EvidenceRole.NEUTRAL,
                )
            )
        return ClinicalFinding(
            risk=risk,
            probability=0.5 if risk is RiskLevel.HIGH else 0.1,
            confidence=0.55 if provisional else 0.7,
            evidence=evidence,
            model=_MODEL,
            # Even when elevated, this agent has no authority to recommend; the
            # base assembler will drop any recommendation regardless of this flag.
            propose_high=risk is RiskLevel.HIGH,
            limitations=limitations,
            provisional=provisional,
        )


__all__ = ["CAPABILITY", "HypertensionAgent"]
