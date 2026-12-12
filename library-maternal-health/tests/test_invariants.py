# Copyright 2026 Cisco Systems, Inc.
"""Executable invariants MH-001 … MH-008 (§7)."""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.preeclampsia import CAPABILITY as PE_CAP
from mas.library.maternal_health.engine.contracts import invariants as inv
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    AssessmentStatus,
    ClassificationState,
    DataQuality,
    EvidenceItem,
    EvidenceRole,
    ModelApplicability,
    ModelProvenance,
    Recommendation,
    RiskAssessment,
    RiskLevel,
)


def _request(ctx=None, capability="maternal-risk/preeclampsia") -> AssessmentRequest:
    return AssessmentRequest(
        traceId="TR-1",
        assessmentId="RA-1",
        subject={"reference": "Patient/1"},
        trigger={"reference": "Observation/9", "type": "new-clinical-evidence"},
        requestedCapability=capability,
        clinicalContext=ctx or {"gestationalAge": "31w4d", "bloodPressure": "162/108"},
    )


def _response(**over) -> AssessmentResponse:
    base = {
        "traceId": "TR-1",
        "assessmentId": "RA-1",
        "riskDomain": "maternal-risk/preeclampsia",
        "agentId": "preeclampsia-risk-agent",
        "risk": RiskAssessment(classification=RiskLevel.HIGH, probability=0.87),
        "evidence": [
            EvidenceItem(
                resource="Observation/9",
                value="162/108 mmHg",
                role=EvidenceRole.RISK_INCREASING,
            )
        ],
        "model": ModelProvenance(id="PE-RISK-004", version="3.1"),
        "recommendation": Recommendation(
            fromState=ClassificationState.LOW,
            toState=ClassificationState.PROPOSED_HIGH,
        ),
        "confidence": 0.74,
        "dataQuality": DataQuality(completeness=1.0, missing=[]),
        "modelApplicability": ModelApplicability(applicable=True),
        "status": AssessmentStatus.FINAL,
    }
    base.update(over)
    return AssessmentResponse(**base)


def _codes(vs):
    return {v.code for v in vs}


def test_clean_response_has_no_violations():
    assert inv.evaluate(_request(), _response(), PE_CAP) == []


def test_mh001_agent_cannot_produce_gated_state():
    resp = _response(
        recommendation=Recommendation(
            fromState=ClassificationState.PROPOSED_HIGH,
            toState=ClassificationState.HIGH,
        )
    )
    assert "MH-001" in _codes(inv.evaluate(_request(), resp, PE_CAP))


def test_mh002_recommendation_requires_evidence():
    resp = _response(evidence=[])
    assert "MH-002" in _codes(inv.evaluate(_request(), resp, PE_CAP))


def test_mh003_score_requires_model_provenance():
    resp = _response(model=None)
    assert "MH-003" in _codes(inv.evaluate(_request(), resp, PE_CAP))


def test_mh004_domain_must_match_capability():
    req = _request(capability="maternal-risk/cardiovascular")
    assert "MH-004" in _codes(inv.evaluate(req, _response(), PE_CAP))


def test_mh005_missing_input_must_be_reported_and_not_final():
    # bloodPressure required but absent; response hides it and claims FINAL.
    req = _request(ctx={"gestationalAge": "31w4d"})
    resp = _response(
        dataQuality=DataQuality(completeness=1.0, missing=[]),
        status=AssessmentStatus.FINAL,
    )
    codes = _codes(inv.evaluate(req, resp, PE_CAP))
    assert "MH-005" in codes


def test_mh005_ok_when_missing_is_surfaced_and_provisional():
    req = _request(ctx={"gestationalAge": "31w4d"})
    resp = _response(
        dataQuality=DataQuality(completeness=0.5, missing=["bloodPressure"]),
        status=AssessmentStatus.PROVISIONAL,
    )
    assert "MH-005" not in _codes(inv.evaluate(req, resp, PE_CAP))


def test_mh006_trace_must_propagate():
    resp = _response(traceId="TR-OTHER")
    assert "MH-006" in _codes(inv.evaluate(_request(), resp, PE_CAP))


def test_mh008_model_only_inside_window():
    req = _request(ctx={"gestationalAge": "44w0d", "bloodPressure": "162/108"})
    resp = _response(modelApplicability=ModelApplicability(applicable=True))
    assert "MH-008" in _codes(inv.evaluate(req, resp, PE_CAP))


def test_parse_gestational_weeks():
    assert inv.parse_gestational_weeks("31w4d") == 31 + 4 / 7.0
    assert inv.parse_gestational_weeks("40w") == 40.0
    assert inv.parse_gestational_weeks("garbage") is None
    assert inv.parse_gestational_weeks("6 weeks postpartum") is None
