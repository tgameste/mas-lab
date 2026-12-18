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

Any other text is treated as a conversation: when ``LLM_BASE_MODEL_URL`` and
``LLM_API_KEY`` are set, ``app.intake`` asks ``LLM_MODEL_NAME`` (default
``gpt-6.3-astra-healthcare``) to extract the clinical context, keeps only the
values the text actually states, and hands that event to the same supervisor.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.apps import App
from google.adk.events.event import Event
from google.genai import types

from app import build_info, intake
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


def _not_assessed(reason: str) -> str:
    wire: dict[str, Any] = {"assessed": False, "reason": reason, "agent": build_info.stamp()}
    return (
        f"risk-supervisor: no assessment was made; {reason}."
        + "\n\n```json\n"
        + json.dumps(wire, indent=2)
        + "\n```"
    )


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
        config = None if event is not None else intake.IntakeConfig.from_env()
        if event is None and (config is None or not user_text):
            yield self._text_event(ctx, _USAGE)
            return

        # Opt-in AGNTCY telemetry. When OTLP_HTTP_ENDPOINT is unset these are
        # inert no-ops, so the agent behaves identically with or without it.
        invocation = observe_setup.start_invocation(user_text)
        rendered = ""
        try:
            intake_result: intake.IntakeResult | None = None
            if event is None:
                intake_result, failure = await self._intake(invocation, user_text, config)
                if intake_result is not None:
                    event = intake_result.event(user_text)
                else:
                    rendered = _not_assessed(failure)
            if event is not None:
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
                wire = result.to_wire()
                wire["agent"] = build_info.stamp()
                if intake_result is not None:
                    wire["intake"] = intake_result.to_wire()
                rendered = (
                    result.render()
                    + "\n\n```json\n"
                    + json.dumps(wire, indent=2)
                    + "\n```"
                )
                observe_setup.record_result(invocation, result)
        finally:
            observe_setup.end_invocation(invocation, rendered)
        yield self._text_event(ctx, rendered)

    async def _intake(
        self,
        invocation: observe_setup.Invocation,
        text: str,
        config: intake.IntakeConfig,
    ) -> tuple[intake.IntakeResult | None, str]:
        started = time.time_ns()
        try:
            result = await intake.extract(text, config)
        except intake.IntakeError as exc:
            logger.warning("risk-supervisor: intake failed: %s", exc)
            observe_setup.record_llm_call(
                invocation,
                requested_model=config.model,
                model=config.model,
                messages=[
                    {"role": "system", "content": intake.SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
                completion="",
                usage={},
                started_ns=started,
                ended_ns=time.time_ns(),
                error=str(exc),
                system=config.provider,
                temperature=config.temperature,
            )
            return None, f"intake failed: {exc}"
        observe_setup.record_llm_call(
            invocation,
            requested_model=result.requested_model,
            model=result.model,
            messages=result.messages,
            completion=result.completion,
            usage=result.usage,
            started_ns=started,
            ended_ns=time.time_ns(),
            system=result.provider,
            temperature=result.temperature,
        )
        return result, ""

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
