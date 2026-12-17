# Copyright 2026 Cisco Systems, Inc.
"""Observability must be invisible to enforcement, and MCE-shaped when on.

Two properties are worth locking down:

1. **Inertness.** With ``OTLP_HTTP_ENDPOINT`` unset — and even when the observer
   itself is broken — the supervisor's decisions are byte-for-byte unchanged.
   Telemetry is not enforcement (§16).
2. **Span/metric shape.** The MCE natives this agent publishes key off exact
   span-name suffixes and attribute names (see ``app.app_utils.observe_setup``).
   These tests pin the observer's *contract with the supervisor*; the emitted
   OTel span shape itself is verified against a live collector + MCE (see
   ``observability/README.md``).
"""

from __future__ import annotations

from app.agents.preeclampsia import PreeclampsiaRiskAgent
from app.agents.registry import CapabilityRegistry
from app.app_utils import observe_setup
from app.supervisor import ClinicalEvent, RiskSupervisor

_SEVERE = {"gestationalAge": "31w4d", "bloodPressure": "162/108"}


def _event(ctx=None, **over) -> ClinicalEvent:
    base = {
        "subject_ref": "Patient/1234",
        "trigger_ref": "Observation/9876",
        "clinical_context": ctx if ctx is not None else dict(_SEVERE),
        "trace_id": "TR-obs",
    }
    base.update(over)
    return ClinicalEvent(**base)


class _RecordingObserver:
    """Captures what the supervisor reports, without any OTel involvement."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def on_domain(self, capability, agent_id, admission, started_ns, ended_ns):
        self.calls.append((capability, agent_id, admission, started_ns, ended_ns))


class _ExplodingObserver:
    def on_domain(self, *args, **kwargs):
        raise RuntimeError("observer is broken")


def test_observer_sees_every_mediated_domain_with_its_agent_id():
    obs = _RecordingObserver()
    result = RiskSupervisor(observer=obs).handle(_event())

    assert len(obs.calls) == len(result.outcomes) == 3
    # The agent_id is what MCE reads as the graph node name, so it must be the
    # contract id, not the capability name.
    assert [c[1] for c in obs.calls] == [
        "preeclampsia-risk-agent",
        "cv-risk-agent",
        "hypertension-agent",
    ]
    assert [c[0] for c in obs.calls] == [o.capability for o in result.outcomes]
    # Timings are real and ordered.
    for _, _, _, started, ended in obs.calls:
        assert ended >= started > 0


def test_observer_is_told_about_rejections_too():
    """A CEP rejection must reach the observer — that's what ToolErrorRate counts."""
    registry = CapabilityRegistry(agents=[])
    # Mis-register: a preeclampsia agent served under the hypertension
    # capability, which the CEP rejects on MH-004 identity mismatch.
    registry._by_capability["maternal-risk/hypertension"] = PreeclampsiaRiskAgent()

    obs = _RecordingObserver()
    result = RiskSupervisor(registry=registry, observer=obs).handle(
        _event(trigger_type="blood-pressure")
    )

    assert len(obs.calls) == 1
    _, _, admission, _, _ = obs.calls[0]
    assert admission.admitted is False
    assert not result.admitted()


def test_a_broken_observer_cannot_change_enforcement():
    """Telemetry must never perturb an admission decision."""
    baseline = RiskSupervisor().handle(_event()).to_wire()
    observed = RiskSupervisor(observer=_ExplodingObserver()).handle(_event()).to_wire()

    # Drop the fields that legitimately vary per run (ids, timestamps).
    def _stable(wire):
        return {
            "highestRisk": wire["highestRisk"],
            "providerDecisionRequired": wire["providerDecisionRequired"],
            "contributingDomains": wire["contributingDomains"],
            "domains": [
                (d["capability"], d["admitted"], d["reason"]) for d in wire["domains"]
            ],
        }

    assert _stable(observed) == _stable(baseline)


def test_no_observer_is_the_default():
    """The supervisor must run with no watcher at all."""
    assert RiskSupervisor().observer is None
    assert RiskSupervisor().handle(_event()).provider_decision_required


def test_disabled_observability_is_inert(monkeypatch):
    """With no OTLP endpoint, the whole telemetry path is a no-op."""
    monkeypatch.delenv("OTLP_HTTP_ENDPOINT", raising=False)
    monkeypatch.setattr(observe_setup, "_initialized", False)

    inv = observe_setup.start_invocation('{"subject":"Patient/1"}')
    assert inv.active is False

    # Driving a full invocation through the real emitting observer must not
    # raise and must not alter the result.
    supervisor = RiskSupervisor(observer=observe_setup.SpanEmittingObserver(inv))
    result = supervisor.handle(_event())
    observe_setup.record_result(inv, result)
    observe_setup.end_invocation(inv, result.render())

    assert len(result.outcomes) == 3
    assert result.provider_decision_required


def test_rejection_reason_labels_are_bounded():
    """Free-text CEP reasons must not explode Splunk dimension cardinality."""
    label = observe_setup._reason_label(
        "NOT_APPLICABLE: agent serves 'maternal-risk/preeclampsia', "
        "not 'maternal-risk/hypertension'"
    )
    assert label == "not_applicable"
    assert observe_setup._reason_label("") == "unspecified"
    assert len(observe_setup._reason_label("x" * 500)) <= 64


def test_tool_payloads_are_written_under_both_attribute_spellings():
    """MCE reads a TOOL span's payloads from ``traceloop.entity.*`` only.

    Agent spans use the ``ioa_observe.entity.*`` keys, but MCE's
    ``PAYLOAD_CONFIG["tool"]`` reads the older ``traceloop.*`` spelling, so a CEP
    span carrying only the ioa_observe keys arrives with empty input/output.
    Pinned here because the duplication looks redundant and invites cleanup.
    """

    class _Span:
        def __init__(self) -> None:
            self.attrs: dict[str, str] = {}

        def set_attribute(self, key, value):
            self.attrs[key] = value

    span = _Span()
    observe_setup._set_tool_payload(
        span, "ioa_observe.entity.input", observe_setup._TRACELOOP_INPUT, "cap"
    )

    assert span.attrs == {
        "ioa_observe.entity.input": "cap",
        "traceloop.entity.input": "cap",
    }
