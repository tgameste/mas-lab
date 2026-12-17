# Copyright 2026 Cisco Systems, Inc.
"""Schema/contract behavior of the canonical messages (§§3, 6, 8)."""

from __future__ import annotations

import pytest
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
from pydantic import ValidationError


def _request() -> AssessmentRequest:
    return AssessmentRequest.model_validate(
        {
            "contract": "maternal-risk-assessment",
            "version": "1.2",
            "traceId": "TR-928382",
            "assessmentId": "RA-29102",
            "subject": {"reference": "Patient/1234"},
            "trigger": {"reference": "Observation/9876", "type": "new-clinical-evidence"},
            "requestedCapability": "maternal-risk/preeclampsia",
            "clinicalContext": {"gestationalAge": "31w4d"},
            "requiredOutput": {
                "riskDomain": True,
                "riskClassification": True,
                "evidence": True,
                "recommendation": True,
                "modelProvenance": True,
            },
        }
    )


def test_request_roundtrip_camelcase_wire():
    req = _request()
    assert req.trace_id == "TR-928382"
    assert req.requested_capability == "maternal-risk/preeclampsia"
    wire = req.to_wire()
    assert wire["traceId"] == "TR-928382"
    assert wire["requestedCapability"] == "maternal-risk/preeclampsia"
    # Round-trips back to an equivalent model.
    assert AssessmentRequest.model_validate(wire) == req


def test_unknown_field_is_rejected():
    with pytest.raises(ValidationError):
        AssessmentRequest.model_validate(
            {
                "traceId": "TR-1",
                "assessmentId": "RA-1",
                "subject": {"reference": "Patient/1"},
                "trigger": {"reference": "Observation/1", "type": "x"},
                "requestedCapability": "maternal-risk/preeclampsia",
                "rogueField": "should be rejected",
            }
        )


def test_malformed_fhir_reference_is_rejected():
    with pytest.raises(ValidationError):
        AssessmentRequest.model_validate(
            {
                "traceId": "TR-1",
                "assessmentId": "RA-1",
                "subject": {"reference": "not-a-reference"},
                "trigger": {"reference": "Observation/1", "type": "x"},
                "requestedCapability": "maternal-risk/preeclampsia",
            }
        )


def test_probability_bounds_enforced():
    with pytest.raises(ValidationError):
        RiskAssessment(classification=RiskLevel.HIGH, probability=1.5)


def test_response_wire_is_camelcase_and_drops_none():
    resp = AssessmentResponse(
        traceId="TR-1",
        assessmentId="RA-1",
        riskDomain="maternal-risk/preeclampsia",
        agentId="preeclampsia-risk-agent",
        risk=RiskAssessment(classification=RiskLevel.HIGH, probability=0.87),
        evidence=[
            EvidenceItem(
                resource="Observation/bp-1",
                value="162/108 mmHg",
                role=EvidenceRole.RISK_INCREASING,
            )
        ],
        model=ModelProvenance(id="PE-RISK-004", version="3.1"),
        recommendation=Recommendation(
            fromState=ClassificationState.LOW,
            toState=ClassificationState.PROPOSED_HIGH,
        ),
        confidence=0.74,
        dataQuality=DataQuality(completeness=1.0, missing=[]),
        modelApplicability=ModelApplicability(applicable=True),
        status=AssessmentStatus.FINAL,
    )
    wire = resp.to_wire()
    assert wire["riskDomain"] == "maternal-risk/preeclampsia"
    assert wire["risk"]["classification"] == "HIGH"
    assert wire["recommendation"]["toState"] == "PROPOSED_HIGH"
    assert wire["evidence"][0]["role"] == "risk-increasing"
    # calibration was None -> excluded.
    assert "calibration" not in wire["model"]
