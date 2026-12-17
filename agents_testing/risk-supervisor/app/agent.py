# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""ADK entry point for the Risk Supervisor.

This is a thin adapter: it turns an inbound clinical-event message into a
``ClinicalEvent`` and runs the deterministic, contract-orchestrated supervisor.
All governance lives in ``app.contracts`` / ``app.supervisor`` — this layer only
parses input and renders output, so the probabilistic edge never touches
enforcement.

Input (JSON) example::

    {
      "subject": "Patient/1234",
      "trigger": "Observation/9876",
      "triggerType": "new-clinical-evidence",
      "clinicalContext": {"gestationalAge": "31w4d", "bloodPressure": "162/108"},
      "currentState": "LOW"
    }
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.apps import App
from google.adk.events.event import Event
from google.genai import types

from app.app_utils import observe_setup
from app.contracts.messages import ClassificationState
from app.supervisor import ClinicalEvent, RiskSupervisor

logger = logging.getLogger("risk_supervisor.agent")

_USAGE = (
    "risk-supervisor: send a JSON clinical event, e.g.\n"
    '{"subject":"Patient/1234","trigger":"Observation/9876",'
    '"triggerType":"new-clinical-evidence",'
    '"clinicalContext":{"gestationalAge":"31w4d","bloodPressure":"162/108"}}'
)


def _content_text(obj: Any) -> str:
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, types.Content):
        return "".join(
            p.text for p in (obj.parts or []) if getattr(p, "text", None)
        ).strip()
    return str(obj)


def _invocation_user_text(ctx: InvocationContext) -> str:
    text = _content_text(getattr(ctx, "user_content", None))
    if text:
        return text
    for event in reversed(getattr(getattr(ctx, "session", None), "events", []) or []):
        if getattr(event, "author", None) == "user" and event.content:
            candidate = _content_text(event.content)
            if candidate:
                return candidate
    return ""


def parse_event(text: str) -> ClinicalEvent | None:
    """Parse an inbound message into a ``ClinicalEvent`` (JSON only for now)."""
    text = (text or "").strip()
    if not text.startswith("{"):
        return None
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, dict) or "subject" not in obj or "trigger" not in obj:
        return None
    try:
        state = ClassificationState(obj.get("currentState", "LOW"))
    except ValueError:
        state = ClassificationState.LOW
    ctx = obj.get("clinicalContext") or {}
    return ClinicalEvent(
        subject_ref=str(obj["subject"]),
        trigger_ref=str(obj["trigger"]),
        trigger_type=str(obj.get("triggerType", "new-clinical-evidence")),
        clinical_context={str(k): str(v) for k, v in ctx.items()},
        trace_id=obj.get("traceId"),
        current_state=state,
    )


class RiskSupervisorAgent(BaseAgent):
    """ADK agent that runs the contract-orchestrated Risk Supervisor."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        user_text = _invocation_user_text(ctx)
        event = parse_event(user_text)
        if event is None:
            yield self._text_event(ctx, _USAGE)
            return

        # Opt-in AGNTCY telemetry. When OTLP_HTTP_ENDPOINT is unset these are
        # inert no-ops, so the agent behaves identically with or without it.
        invocation = observe_setup.start_invocation(user_text)
        rendered = ""
        try:
            supervisor = RiskSupervisor(
                observer=observe_setup.SpanEmittingObserver(invocation)
            )
            result = supervisor.handle(event)
            logger.info(
                "risk-supervisor: trace=%s domains=%d highest=%s provider_gate=%s",
                result.trace_id,
                len(result.outcomes),
                result.highest_risk.value if result.highest_risk else "n/a",
                result.provider_decision_required,
            )
            rendered = (
                result.render()
                + "\n\n```json\n"
                + json.dumps(result.to_wire(), indent=2)
                + "\n```"
            )
            observe_setup.record_result(invocation, result)
        finally:
            observe_setup.end_invocation(invocation, rendered)
        yield self._text_event(ctx, rendered)

    def _text_event(self, ctx: InvocationContext, text: str) -> Event:
        return Event(
            invocation_id=ctx.invocation_id,
            author=self.name,
            content=types.Content(
                role="model", parts=[types.Part.from_text(text=text)]
            ),
            output=text,
        )


root_agent = RiskSupervisorAgent(
    name="risk_supervisor",
    description=(
        "Contract orchestrator for the Belmont maternal-health MAS: determines "
        "affected risk domains for a clinical event, discovers conformant agents, "
        "runs each contracted assessment through the Contract Enforcement Point, "
        "reconciles the admitted results, and opens a Provider Decision Gate. It "
        "holds no authority to change a classification or notify a patient."
    ),
)

app = App(root_agent=root_agent, name="app")
