# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Optional AGNTCY Observe (ioa-observe-sdk) integration for the Risk Supervisor.

Opt-in: everything here activates only when ``OTLP_HTTP_ENDPOINT`` is set, and
nothing in this module is allowed to raise — observability must never change
what the supervisor decides. Enforcement stays in ``app.contracts``; this layer
only watches.

What it emits, and why that shape
---------------------------------
Every risk decision is deterministic. The one LLM call is the conversation
intake (``app.intake``), recorded by :func:`record_llm_call` as an
``intake.chat`` span, which is what MCE's LLM-as-a-judge metrics read through
``session.llm_spans``. A structured JSON event skips intake and emits no
``.chat`` span. For the multi-agent topology we emit the span shape MCE's
**deterministic** natives read:

* ``risk_supervisor.agent`` — one AGENT span per invocation (the orchestrator);
* ``contract_enforcement_point.tool`` — one TOOL span per CEP mediation, marked
  ``StatusCode=ERROR`` when the CEP rejects, which is what MCE's ``ToolErrorRate``
  counts (``span.contains_error``);
* ``<agent_id>.agent`` — one AGENT span per contract-bound risk agent that the
  CEP actually admitted into, nested under its CEP span.

MCE classifies entities by span-name **suffix** (``.agent`` / ``.tool``), reads
an agent's name from the ``agent_id`` attribute and a tool's from
``ioa_observe.entity.name``, and derives agent-to-agent transitions from child
spans carrying an ``agent_start_event`` / ``agent_end_event`` OTel *event* whose
attributes include ``agent_name``. We emit all of that explicitly rather than
via the ``@agent`` decorator, because the supervisor's sub-agents are plain
in-process contract objects, not decorated callables.

That yields real values for: ``AgentToAgentInteractions``, ``AgentToToolInteractions``,
``Cycles``, ``ToolErrorRate`` and ``GraphDeterminismScore``.

Alongside the spans we emit ``risk_supervisor.*`` governance gauges (CEP
admission rate, rejections by reason, provider-gate rate, highest risk) — the
signals that actually matter for this agent and that no generic MCE metric
covers. Both reach Splunk O11y through the collector's signalfx exporter.

See ``observability/README.md`` for the local stack and the MCE -> Splunk bridge.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from app import build_info

logger = logging.getLogger("risk_supervisor.observe")

_initialized = False

_SERVICE_NAME = "risk-supervisor"
# Names the orchestrating agent in MCE's agent->tool edges.
_WORKFLOW_NAME = "risk_supervisor"

# MCE reads an *agent* span's payloads from ioa_observe.entity.input/output, but
# a *tool* span's from the older traceloop.* keys (PAYLOAD_CONFIG["tool"] in
# entities/core/data_parser.py). Only the tool entity *name* is read from either.
# So tool spans carry both spellings — see _set_tool_payload.
_TRACELOOP_INPUT = "traceloop.entity.input"
_TRACELOOP_OUTPUT = "traceloop.entity.output"

# Governance instruments (created in _setup_metrics, None until then).
_events_counter = None
_domain_counter = None
_rejection_counter = None
_gate_counter = None
_risk_counter = None
_admission_rate_gauge = None
_confidence_hist = None
_duration_hist = None


def init_observe() -> bool:
    """Initialize AGNTCY Observe if ``OTLP_HTTP_ENDPOINT`` is configured.

    Returns True if Observe is active (or already was), else False. Never raises.
    """
    global _initialized
    if _initialized:
        return True

    # Import order isn't guaranteed, so make sure a local .env is loaded before
    # we read the endpoint. Idempotent.
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:
        pass

    # ioa_observe builds its exporter URLs as f"{endpoint}/v1/metrics" with no
    # normalization, so a configured trailing slash would yield "//v1/metrics".
    endpoint = (os.getenv("OTLP_HTTP_ENDPOINT") or "").rstrip("/")
    if not endpoint:
        logger.debug("OTLP_HTTP_ENDPOINT not set; AGNTCY Observe disabled.")
        return False

    # Splunk O11y (SignalFx) only charts counters/histograms sent with DELTA
    # temporality; the OTLP SDK defaults to CUMULATIVE and the collector's
    # signalfx exporter forwards as-is, leaving the dashboards blank. Set this
    # before any MeterProvider/exporter is constructed. Respects an override.
    os.environ.setdefault("OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE", "delta")
    # Observe.init installs the MeterProvider (see _setup_metrics), and its
    # reader takes the interval from this env var — default 60s, which is a long
    # wait when driving the agent by hand. Must be set before Observe.init.
    os.environ.setdefault("OTEL_METRIC_EXPORT_INTERVAL", "5000")
    # Without this, spans land in Splunk APM under "unknown_service".
    os.environ.setdefault("OTEL_SERVICE_NAME", _SERVICE_NAME)

    try:
        from ioa_observe.sdk import Observe

        # The AGNTCY session id is f"{app_name}_{uuid4}", so this name is also
        # the session-id prefix the MCE publisher selects on.
        Observe.init(
            _SERVICE_NAME,
            api_endpoint=endpoint,
            realtime_observability_enabled=False,
        )
        _setup_metrics()
        _initialized = True
        logger.info("AGNTCY Observe initialized (endpoint=%s).", endpoint)
        return True
    except Exception:
        logger.exception("AGNTCY Observe initialization failed; continuing without it.")
        return False


def is_initialized() -> bool:
    return _initialized


def _setup_metrics() -> None:
    """Create the ``risk_supervisor.*`` instruments. Call after ``Observe.init``.

    ``Observe.init`` already installs the metrics pipeline: unless
    ``OBSERVE_METRICS_ENABLED=false``, it builds an OTLP/HTTP exporter at
    ``{api_endpoint}/v1/metrics`` and calls ``set_meter_provider`` with it. So we
    only take a meter off the global provider — installing our own would be
    ignored by OTel (the provider is already set) and would silently detach
    AGNTCY's own metrics. Interval and temporality are steered by the env vars
    set in :func:`init_observe`. Failures never break the agent.
    """
    global _events_counter, _domain_counter, _rejection_counter, _gate_counter
    global _risk_counter, _admission_rate_gauge, _confidence_hist, _duration_hist
    try:
        from opentelemetry import metrics as otel_metrics
        from opentelemetry.sdk.metrics import MeterProvider

        if not isinstance(otel_metrics.get_meter_provider(), MeterProvider):
            # No SDK provider means no exporter: instruments would be no-ops.
            # Loud, because the dashboards would just be empty otherwise.
            logger.warning(
                "no SDK MeterProvider after Observe.init "
                "(OBSERVE_METRICS_ENABLED=false?); "
                "risk_supervisor.* governance metrics will not be exported."
            )
            return

        meter = otel_metrics.get_meter(_SERVICE_NAME)
        _events_counter = meter.create_counter(
            "risk_supervisor.events.processed",
            unit="{event}",
            description="Clinical events the supervisor orchestrated.",
        )
        _domain_counter = meter.create_counter(
            "risk_supervisor.domain.assessments",
            unit="{assessment}",
            description="Contracted domain assessments, split by CEP admission.",
        )
        _rejection_counter = meter.create_counter(
            "risk_supervisor.cep.rejections",
            unit="{rejection}",
            description="CEP rejections, split by capability and reason.",
        )
        _gate_counter = meter.create_counter(
            "risk_supervisor.provider_gate.opened",
            unit="{gate}",
            description="Provider Decision Gates (HITL) opened.",
        )
        _risk_counter = meter.create_counter(
            "risk_supervisor.risk.highest",
            unit="{event}",
            description="Highest admitted risk level per event, split by level.",
        )
        _admission_rate_gauge = meter.create_gauge(
            "risk_supervisor.cep.admission_rate",
            unit="1",
            description="Admitted / total contracted assessments for the event (0-1).",
        )
        _confidence_hist = meter.create_histogram(
            "risk_supervisor.assessment.confidence",
            unit="1",
            description="Admitted assessment confidence, split by capability.",
        )
        _duration_hist = meter.create_histogram(
            "risk_supervisor.invocation.duration",
            unit="s",
            description="Wall-clock duration of a supervisor invocation.",
        )
    except Exception:
        logger.exception("metrics setup failed; continuing without governance metrics.")


# --------------------------------------------------------------------------- #
# Span emission
# --------------------------------------------------------------------------- #


@dataclass
class Invocation:
    """Handle for one in-flight supervisor invocation.

    Carries its own span/context rather than using a module-level "current span",
    so concurrent invocations can't mis-parent each other's spans.
    """

    stack: Any = None
    span: Any = None
    parent_ctx: Any = None
    t0: int = field(default_factory=time.time_ns)
    active: bool = False


def _set_tool_payload(span: Any, ioa_key: str, traceloop_key: str, value: str) -> None:
    """Set a TOOL span payload under both the ioa_observe and traceloop keys.

    MCE's tool payload extraction reads ``traceloop.entity.input``/``.output``
    only, so a tool span carrying just the ``ioa_observe.entity.*`` spelling
    reaches MCE with empty input and output. Writing both keeps the span
    readable to anything keyed on either convention.
    """
    try:
        span.set_attribute(ioa_key, value)
        span.set_attribute(traceloop_key, value)
    except Exception:
        logger.exception("failed to set tool payload %s; continuing.", traceloop_key)


def _add_agent_event(span: Any, event_name: str, agent_name: str) -> None:
    """Attach an ``agent_name`` OTel event to an AGENT span.

    MCE's ``AgentTransitionTransformer`` builds agent-to-agent transitions from
    spans whose ``Events.Attributes[0]`` contains ``agent_name`` — a span *event*,
    not a span attribute.

    The ioa_observe ``@agent`` decorator emits these on throwaway child spans
    named ``agent_start_event``. That does not survive MCE's ingestion: its data
    parser assigns an entity type purely from the span-name suffix (".agent" /
    ".tool" / ".chat" / ...) and then drops every span that matched none, so a
    child span called ``agent_start_event`` is filtered out before the
    transformer ever runs — leaving AgentToAgentInteractions permanently empty.
    Verified against a live collector + MCE; see observability/README.md.

    So we put the event on the ``.agent`` span itself, which does survive.
    """
    try:
        span.add_event(event_name, {"agent_name": agent_name, "type": "agent"})
    except Exception:
        logger.exception("failed to add %s for %s; continuing.", event_name, agent_name)


def _set_build_attributes(span: Any) -> None:
    span.set_attribute("agent.name", build_info.AGENT_NAME)
    span.set_attribute("agent.version", build_info.AGENT_VERSION)
    span.set_attribute("agent.commit", build_info.COMMIT_SHA)


def start_invocation(input_text: str) -> Invocation:
    """Open an AGNTCY session and the supervisor's AGENT span.

    Returns an inert handle when Observe is disabled, so callers need no guard.
    """
    inv = Invocation()
    if not _initialized:
        return inv
    try:
        from contextlib import ExitStack

        from ioa_observe.sdk.tracing import get_tracer, session_start
        from ioa_observe.sdk.utils.const import (
            OBSERVE_ENTITY_INPUT,
            OBSERVE_ENTITY_NAME,
            OBSERVE_SPAN_KIND,
            OBSERVE_WORKFLOW_NAME,
            ObserveSpanKindValues,
        )
        from opentelemetry import trace as otel_trace

        session_start()
        stack = ExitStack()
        tracer = stack.enter_context(get_tracer())
        # MCE detects the entity type from the span-name suffix (".agent"), not
        # from the kind attribute. Don't pass the AGNTCY kind as OTel's `kind`
        # (that expects a SpanKind and breaks export).
        span = tracer.start_span("risk_supervisor.agent")
        span.set_attribute(OBSERVE_SPAN_KIND, ObserveSpanKindValues.AGENT.value)
        span.set_attribute(OBSERVE_ENTITY_NAME, "risk_supervisor")
        # For AGENT spans MCE prefers `agent_id` over the entity name.
        span.set_attribute("agent_id", "risk_supervisor")
        span.set_attribute(OBSERVE_WORKFLOW_NAME, _WORKFLOW_NAME)
        span.set_attribute(OBSERVE_ENTITY_INPUT, (input_text or "")[:8192])
        _set_build_attributes(span)
        _add_agent_event(span, "agent_start_event", "risk_supervisor")

        inv.stack = stack
        inv.span = span
        inv.parent_ctx = otel_trace.set_span_in_context(span)
        inv.active = True
    except Exception:
        logger.exception("start_invocation failed; continuing without spans.")
        inv.active = False
    return inv


def end_invocation(inv: Invocation, output_text: str) -> None:
    """Close the supervisor AGENT span opened by :func:`start_invocation`."""
    if not inv.active or inv.span is None:
        return
    try:
        from ioa_observe.sdk.utils.const import OBSERVE_ENTITY_OUTPUT

        _add_agent_event(inv.span, "agent_end_event", "risk_supervisor")
        if output_text:
            inv.span.set_attribute(OBSERVE_ENTITY_OUTPUT, output_text[:8192])
    except Exception:
        logger.exception("end_invocation failed; ending span anyway.")
    finally:
        try:
            inv.span.end()
        finally:
            if inv.stack is not None:
                inv.stack.close()
            inv.active = False


def record_llm_call(
    inv: Invocation,
    *,
    requested_model: str,
    model: str,
    messages: list[dict[str, str]],
    completion: str,
    usage: dict[str, Any],
    started_ns: int,
    ended_ns: int,
    error: str | None = None,
    system: str = "openai",
    temperature: float | None = None,
) -> None:
    """Emit the intake model call as a ``.chat`` span under the supervisor span.

    MCE builds ``session.llm_spans`` from spans named ``*.chat`` and reads the
    model from ``gen_ai.response.model`` and the turns from
    ``gen_ai.prompt.{i}.*`` / ``gen_ai.completion.{i}.*``.
    """
    if not inv.active:
        return
    try:
        from ioa_observe.sdk.tracing import get_tracer
        from ioa_observe.sdk.utils.const import OBSERVE_WORKFLOW_NAME
        from opentelemetry.trace import Status, StatusCode

        with get_tracer() as tracer:
            span = tracer.start_span(
                "intake.chat", context=inv.parent_ctx, start_time=started_ns
            )
            span.set_attribute("gen_ai.system", system)
            if temperature is not None:
                span.set_attribute("gen_ai.request.temperature", temperature)
            span.set_attribute("gen_ai.request.model", requested_model)
            span.set_attribute("gen_ai.response.model", model)
            span.set_attribute(OBSERVE_WORKFLOW_NAME, _WORKFLOW_NAME)
            _set_build_attributes(span)
            for i, message in enumerate(messages):
                span.set_attribute(f"gen_ai.prompt.{i}.role", message["role"])
                span.set_attribute(
                    f"gen_ai.prompt.{i}.content", message["content"][:8192]
                )
            if completion:
                span.set_attribute("gen_ai.completion.0.role", "assistant")
                span.set_attribute("gen_ai.completion.0.content", completion[:8192])
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if isinstance(usage.get(key), int):
                    span.set_attribute(f"gen_ai.usage.{key}", usage[key])
            if error:
                span.set_status(Status(StatusCode.ERROR, error))
            span.end(end_time=ended_ns)
    except Exception:
        logger.exception("record_llm_call failed; continuing.")


class SpanEmittingObserver:
    """``DomainObserver`` that turns each CEP mediation into MCE-shaped spans.

    Passed to ``RiskSupervisor`` as an optional hook, so ``app.supervisor`` and
    ``app.contracts`` stay free of telemetry imports. Every method swallows its
    own exceptions: a broken observer must never fail an enforcement decision.
    """

    def __init__(self, invocation: Invocation) -> None:
        self._inv = invocation

    def on_domain(
        self,
        capability: str,
        agent_id: str | None,
        admission: Any,
        started_ns: int,
        ended_ns: int,
    ) -> None:
        if not self._inv.active:
            return
        try:
            self._emit(capability, agent_id, admission, started_ns, ended_ns)
        except Exception:
            logger.exception("on_domain failed for %s; continuing.", capability)

    def _emit(
        self,
        capability: str,
        agent_id: str | None,
        admission: Any,
        started_ns: int,
        ended_ns: int,
    ) -> None:
        from ioa_observe.sdk.tracing import get_tracer
        from ioa_observe.sdk.utils.const import (
            OBSERVE_ENTITY_INPUT,
            OBSERVE_ENTITY_NAME,
            OBSERVE_ENTITY_OUTPUT,
            OBSERVE_SPAN_KIND,
            OBSERVE_WORKFLOW_NAME,
            ObserveSpanKindValues,
        )
        from opentelemetry import trace as otel_trace
        from opentelemetry.trace import Status, StatusCode

        admitted = bool(getattr(admission, "admitted", False))
        reason = getattr(admission, "reason", None) or ""
        response = getattr(admission, "response", None)

        with get_tracer() as tracer:
            # --- CEP mediation as a TOOL span ------------------------------- #
            # The CEP is a deterministic service the supervisor calls; a rejection
            # is a failed call. Marking the span ERROR is what makes MCE's
            # ToolErrorRate (span.contains_error) count it.
            cep_span = tracer.start_span(
                "contract_enforcement_point.tool",
                context=self._inv.parent_ctx,
                start_time=started_ns,
            )
            cep_span.set_attribute(OBSERVE_SPAN_KIND, ObserveSpanKindValues.TOOL.value)
            # Tool entity_name comes from ioa_observe.entity.name.
            cep_span.set_attribute(OBSERVE_ENTITY_NAME, "contract_enforcement_point")
            # MCE's AgentToToolInteractions indexes SpanAttributes with a bare
            # ["ioa_observe.workflow.name"] — a KeyError, not a miss, if absent.
            # It names the calling agent in the "(Agent: x) -> (Tool: y)" edge.
            cep_span.set_attribute(OBSERVE_WORKFLOW_NAME, _WORKFLOW_NAME)
            _set_tool_payload(
                cep_span, OBSERVE_ENTITY_INPUT, _TRACELOOP_INPUT, capability
            )
            cep_span.set_attribute("cep.capability", capability)
            cep_span.set_attribute("cep.admitted", admitted)
            if reason:
                cep_span.set_attribute("cep.reason", reason)
            cep_ctx = otel_trace.set_span_in_context(cep_span)

            # --- the contract-bound risk agent as an AGENT span ------------- #
            # Only when the CEP admitted it: a rejected call never reached the
            # agent, so recording an agent span would overstate the topology.
            if admitted and agent_id:
                agent_span = tracer.start_span(
                    f"{agent_id}.agent", context=cep_ctx, start_time=started_ns
                )
                agent_span.set_attribute(
                    OBSERVE_SPAN_KIND, ObserveSpanKindValues.AGENT.value
                )
                agent_span.set_attribute(OBSERVE_ENTITY_NAME, agent_id)
                agent_span.set_attribute("agent_id", agent_id)
                agent_span.set_attribute(OBSERVE_WORKFLOW_NAME, _WORKFLOW_NAME)
                agent_span.set_attribute("risk.domain", capability)
                agent_span.set_attribute(OBSERVE_ENTITY_INPUT, capability)
                if response is not None:
                    agent_span.set_attribute(
                        OBSERVE_ENTITY_OUTPUT, _response_summary(response)
                    )
                    _set_response_attributes(agent_span, response)
                _add_agent_event(agent_span, "agent_start_event", agent_id)
                _add_agent_event(agent_span, "agent_end_event", agent_id)
                agent_span.end(end_time=ended_ns)
            else:
                cep_span.set_status(Status(StatusCode.ERROR, reason or "rejected"))
                _set_tool_payload(
                    cep_span,
                    OBSERVE_ENTITY_OUTPUT,
                    _TRACELOOP_OUTPUT,
                    f"REJECT: {reason}",
                )

            if admitted:
                _set_tool_payload(
                    cep_span, OBSERVE_ENTITY_OUTPUT, _TRACELOOP_OUTPUT, "ADMIT"
                )
            cep_span.end(end_time=ended_ns)

        _record_domain_metrics(capability, admitted, reason, response)


def _response_summary(response: Any) -> str:
    """One-line summary of an ``AssessmentResponse`` for the span output."""
    try:
        risk = getattr(getattr(response, "risk", None), "classification", None)
        prob = getattr(getattr(response, "risk", None), "probability", None)
        status = getattr(response, "status", None)
        rec = getattr(response, "recommendation", None)
        parts = [
            f"risk={getattr(risk, 'value', risk)}",
            f"p={prob}",
            f"status={getattr(status, 'value', status)}",
            f"recommendation={'yes' if rec is not None else 'no'}",
        ]
        return "; ".join(parts)
    except Exception:
        return ""


def _set_response_attributes(span: Any, response: Any) -> None:
    """Copy the contract-relevant assessment fields onto the agent span."""
    try:
        risk = getattr(response, "risk", None)
        if risk is not None:
            level = getattr(risk, "classification", None)
            span.set_attribute("risk.level", str(getattr(level, "value", level)))
            prob = getattr(risk, "probability", None)
            if isinstance(prob, (int, float)):
                span.set_attribute("risk.probability", float(prob))
        confidence = getattr(response, "confidence", None)
        if isinstance(confidence, (int, float)):
            span.set_attribute("risk.confidence", float(confidence))
        status = getattr(response, "status", None)
        if status is not None:
            span.set_attribute("assessment.status", str(getattr(status, "value", status)))
        span.set_attribute("assessment.recommends", getattr(response, "recommendation", None) is not None)
    except Exception:
        logger.exception("failed to set response attributes; continuing.")


# --------------------------------------------------------------------------- #
# Governance metrics
# --------------------------------------------------------------------------- #


def _base_dims() -> dict[str, str]:
    return {"app_name": _SERVICE_NAME}


def _record_domain_metrics(
    capability: str, admitted: bool, reason: str, response: Any
) -> None:
    """Per-domain counters, recorded as each CEP mediation completes."""
    try:
        dims = {**_base_dims(), "capability": capability}
        if _domain_counter is not None:
            status = getattr(getattr(response, "status", None), "value", "n/a")
            _domain_counter.add(
                1,
                {
                    **dims,
                    "admitted": str(admitted).lower(),
                    "status": str(status),
                },
            )
        if not admitted and _rejection_counter is not None:
            _rejection_counter.add(1, {**dims, "reason": _reason_label(reason)})
        if admitted and _confidence_hist is not None:
            confidence = getattr(response, "confidence", None)
            if isinstance(confidence, (int, float)):
                _confidence_hist.record(float(confidence), dims)
    except Exception:
        logger.exception("failed to record domain metrics; continuing.")


def _reason_label(reason: str) -> str:
    """Bound rejection-reason cardinality for Splunk dimensions.

    CEP reasons can embed ids/values; keep the leading clause only and cap the
    length so a free-text reason can't explode the dimension space.
    """
    if not reason:
        return "unspecified"
    label = reason.split(":")[0].split("(")[0].strip().lower()
    return (label or "unspecified")[:64]


def record_result(inv: Invocation, result: Any) -> None:
    """Emit the per-event governance gauges once the supervisor has finished."""
    if not _initialized:
        return
    try:
        outcomes = list(getattr(result, "outcomes", []) or [])
        total = len(outcomes)
        admitted = sum(1 for o in outcomes if getattr(o.admission, "admitted", False))
        highest = getattr(result, "highest_risk", None)
        gate = bool(getattr(result, "provider_decision_required", False))
        dims = _base_dims()

        if _events_counter is not None:
            _events_counter.add(
                1, {**dims, "provider_gate": str(gate).lower()}
            )
        if _admission_rate_gauge is not None and total:
            _admission_rate_gauge.set(admitted / total, dims)
        if _gate_counter is not None and gate:
            _gate_counter.add(1, dims)
        if _risk_counter is not None:
            level = getattr(highest, "value", None) or "none"
            _risk_counter.add(1, {**dims, "level": str(level)})
        if _duration_hist is not None:
            _duration_hist.record(
                max(0.0, (time.time_ns() - inv.t0) / 1e9), dims
            )
    except Exception:
        logger.exception("failed to record supervisor result metrics; continuing.")


__all__ = [
    "Invocation",
    "SpanEmittingObserver",
    "end_invocation",
    "init_observe",
    "is_initialized",
    "record_result",
    "start_invocation",
]
