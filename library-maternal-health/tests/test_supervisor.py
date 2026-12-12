# Copyright 2026 Cisco Systems, Inc.
"""End-to-end contract orchestration through the supervisor (§15)."""

from __future__ import annotations

from mas.library.maternal_health.engine.contracts.messages import ClassificationState, RiskLevel
from mas.library.maternal_health.engine.supervisor import ClinicalEvent, RiskSupervisor


def _event(ctx, **over) -> ClinicalEvent:
    base = {
        "subject_ref": "Patient/1234",
        "trigger_ref": "Observation/9876",
        "trigger_type": "new-clinical-evidence",
        "clinical_context": ctx,
        "trace_id": "TR-abc",
    }
    base.update(over)
    return ClinicalEvent(**base)


def test_severe_event_opens_provider_gate_and_supervisor_cannot_change():
    sup = RiskSupervisor()
    ctx = {"gestationalAge": "31w4d", "bloodPressure": "162/108"}
    result = sup.handle(_event(ctx))

    # All three domains ran and were admitted.
    assert len(result.outcomes) == 3
    assert all(o.admission.admitted for o in result.outcomes)

    # Reconciliation: highest risk HIGH; a proposed transition is opened.
    assert result.highest_risk is RiskLevel.HIGH
    assert result.provider_decision_required
    assert result.proposed_transition.to_state is ClassificationState.PROPOSED_HIGH

    # Cardiovascular recommends on the stage-2 reading. Pre-eclampsia does
    # not recommend from pressure alone. Hypertension has no authority.
    assert result.contributing == ["maternal-risk/cardiovascular"]

    # Trust boundary: the supervisor itself is forbidden to execute the change.
    assert not result.supervisor_change_decision.permitted

    # Every admitted assessment is attested on one trace.
    assert result.ledger.trace_id == "TR-abc"
    assert len(result.ledger.events) == 3


def test_benign_event_proposes_no_change():
    sup = RiskSupervisor()
    ctx = {"gestationalAge": "20w0d", "bloodPressure": "118/76"}
    result = sup.handle(_event(ctx))
    assert not result.provider_decision_required
    assert result.proposed_transition is None
    assert result.contributing == []


def test_out_of_window_excludes_preeclampsia_but_cv_still_contributes():
    sup = RiskSupervisor()
    ctx = {"gestationalAge": "44w0d", "bloodPressure": "162/108"}
    result = sup.handle(_event(ctx))

    by_cap = {o.capability: o.admission for o in result.outcomes}
    # Pre-eclampsia is out of its 11-42w window => not admitted.
    assert not by_cap["maternal-risk/preeclampsia"].admitted
    assert "NOT_APPLICABLE" in by_cap["maternal-risk/preeclampsia"].reason
    # Cardiovascular has no window and still contributes a proposal.
    assert by_cap["maternal-risk/cardiovascular"].admitted
    assert result.provider_decision_required
    assert "maternal-risk/cardiovascular" in result.contributing


def test_result_renders_and_serializes():
    sup = RiskSupervisor()
    ctx = {"gestationalAge": "31w4d", "bloodPressure": "162/108"}
    result = sup.handle(_event(ctx))
    text = result.render()
    assert "Provider Decision Gate" in text
    wire = result.to_wire()
    assert wire["providerDecisionRequired"] is True
    assert wire["highestRisk"] == "HIGH"
    assert len(wire["domains"]) == 3
