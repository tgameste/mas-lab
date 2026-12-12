# Copyright 2026 Cisco Systems, Inc.
"""Contract Enforcement Point: request gate, response gate, attestation (§§13, 12)."""

from __future__ import annotations

import copy

from mas.library.maternal_health.engine.agents.preeclampsia import CAPABILITY as PE_CAP
from mas.library.maternal_health.engine.agents.preeclampsia import PreeclampsiaRiskAgent
from mas.library.maternal_health.engine.contracts.attestation import TraceLedger, verify
from mas.library.maternal_health.engine.contracts.capability import Authority
from mas.library.maternal_health.engine.contracts.enforcement import ContractEnforcementPoint
from mas.library.maternal_health.engine.contracts.messages import AssessmentRequest, ProtocolMessageType


def _request(ctx, capability="maternal-risk/preeclampsia") -> AssessmentRequest:
    return AssessmentRequest(
        traceId="TR-1",
        assessmentId="RA-1",
        subject={"reference": "Patient/1"},
        trigger={"reference": "Observation/9", "type": "new-clinical-evidence"},
        requestedCapability=capability,
        clinicalContext=ctx,
    )


IN_WINDOW = {
    "gestationalAge": "31w4d",
    "bloodPressure": "162/108",
    "plgf": "80",
}


def test_mediate_happy_path_admits_and_attests():
    cep = ContractEnforcementPoint()
    ledger = TraceLedger(trace_id="TR-1")
    admission = cep.mediate(_request(IN_WINDOW), PreeclampsiaRiskAgent(), ledger=ledger)

    assert admission.admitted
    assert admission.response is not None
    assert admission.response.risk.classification.value == "HIGH"
    assert admission.response.recommendation is not None  # PE may recommend
    assert admission.protocol.type is ProtocolMessageType.ASSESSMENT_COMPLETE

    # Attestation is recorded on the end-to-end trace and verifies.
    assert len(ledger.events) == 1
    assert verify(admission.response.to_wire(), admission.attestation)


def test_out_of_window_returns_not_applicable_without_dispatch():
    class ExplodingAgent(PreeclampsiaRiskAgent):
        def assess(self, request):  # pragma: no cover - must not be called
            raise AssertionError("agent must not be dispatched out of window")

    cep = ContractEnforcementPoint()
    ctx = {"gestationalAge": "44w0d", "bloodPressure": "162/108"}
    admission = cep.mediate(_request(ctx), ExplodingAgent())
    assert not admission.admitted
    assert admission.protocol.type is ProtocolMessageType.NOT_APPLICABLE


def test_capability_mismatch_is_not_applicable():
    cep = ContractEnforcementPoint()
    admission = cep.mediate(
        _request(IN_WINDOW, capability="maternal-risk/cardiovascular"),
        PreeclampsiaRiskAgent(),
    )
    assert not admission.admitted
    assert admission.protocol.type is ProtocolMessageType.NOT_APPLICABLE


def test_agent_without_assess_authority_is_denied_at_request_gate():
    # Strip assess authority from a copy of the capability.
    no_assess = PE_CAP.model_copy(deep=True)
    no_assess.authority = Authority(mayAssessRisk=False)

    class UnauthorizedAgent(PreeclampsiaRiskAgent):
        def __init__(self):
            super().__init__()
            self.capability = no_assess

    admission = ContractEnforcementPoint().mediate(_request(IN_WINDOW), UnauthorizedAgent())
    assert not admission.admitted
    assert admission.decision is not None and not admission.decision.permitted


def test_response_schema_rejection():
    cep = ContractEnforcementPoint()
    agent = PreeclampsiaRiskAgent()
    good = cep.mediate(_request(IN_WINDOW), agent).response.to_wire()

    # Corrupt the payload: drop a required field.
    broken = copy.deepcopy(good)
    del broken["status"]
    result = cep.admit_response(_request(IN_WINDOW), broken, agent)
    assert not result.admitted
    assert result.issues and result.issues[0].layer.value == "schema"
