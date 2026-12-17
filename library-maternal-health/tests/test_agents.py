# Copyright 2026 Cisco Systems, Inc.
"""Contract-bound agents: capability is not authority; uncertainty is honest."""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.hypertension import HypertensionAgent
from mas.library.maternal_health.engine.agents.preeclampsia import PreeclampsiaRiskAgent
from mas.library.maternal_health.engine.contracts.messages import AssessmentRequest, AssessmentStatus, RiskLevel


def _request(ctx, capability) -> AssessmentRequest:
    return AssessmentRequest(
        traceId="TR-1",
        assessmentId="RA-1",
        subject={"reference": "Patient/1"},
        trigger={"reference": "Observation/9", "type": "new-clinical-evidence"},
        requestedCapability=capability,
        clinicalContext=ctx,
    )


def test_preeclampsia_proposes_when_pressure_and_plgf_agree():
    agent = PreeclampsiaRiskAgent()
    ctx = {"gestationalAge": "31w4d", "bloodPressure": "162/108", "plgf": "80"}
    resp = agent.assess(_request(ctx, "maternal-risk/preeclampsia"))
    assert resp.risk.classification is RiskLevel.HIGH
    assert resp.recommendation is not None
    assert resp.recommendation.to_state.value == "PROPOSED_HIGH"
    assert resp.status is AssessmentStatus.FINAL


def test_preeclampsia_does_not_propose_from_pressure_alone():
    agent = PreeclampsiaRiskAgent()
    ctx = {"gestationalAge": "31w4d", "bloodPressure": "162/108"}
    resp = agent.assess(_request(ctx, "maternal-risk/preeclampsia"))
    assert resp.risk.classification is RiskLevel.LOW
    assert resp.recommendation is None
    assert resp.status is AssessmentStatus.FINAL


def test_hypertension_never_recommends_even_when_severe():
    """capability ≠ authority: HTN detects HIGH but cannot recommend (§5)."""
    agent = HypertensionAgent()
    ctx = {"bloodPressure": "170/110"}
    resp = agent.assess(_request(ctx, "maternal-risk/hypertension"))
    assert resp.risk.classification is RiskLevel.HIGH
    # No authority.mayRecommendClassification => the base assembler drops it.
    assert resp.recommendation is None
    assert resp.status is AssessmentStatus.PROVISIONAL


def test_missing_required_input_is_surfaced_not_fabricated():
    agent = PreeclampsiaRiskAgent()
    ctx = {"gestationalAge": "31w4d"}  # bloodPressure missing (required)
    resp = agent.assess(_request(ctx, "maternal-risk/preeclampsia"))
    assert "bloodPressure" in resp.data_quality.missing
    assert resp.status is AssessmentStatus.PROVISIONAL
    assert resp.data_quality.completeness < 1.0
