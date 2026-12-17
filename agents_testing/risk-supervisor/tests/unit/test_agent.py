# Copyright 2026 Cisco Systems, Inc.
"""ADK adapter (`app.agent`): input parsing, user-text extraction, and the

async agent run. The adapter must never let a malformed message reach the
supervisor, and must render both the human summary and the machine-readable
synthesis on the happy path.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from google.genai import types

from app.agent import (
    RiskSupervisorAgent,
    _content_text,
    _invocation_user_text,
    parse_event,
)
from app.contracts.messages import ClassificationState
from app.supervisor import ClinicalEvent

_EVENT_JSON = json.dumps(
    {
        "subject": "Patient/1234",
        "trigger": "Observation/9876",
        "triggerType": "new-clinical-evidence",
        "clinicalContext": {"gestationalAge": "31w4d", "bloodPressure": "162/108"},
        "currentState": "LOW",
    }
)


def _ctx(user_content=None, events=None, invocation_id="inv-1"):
    session = SimpleNamespace(events=events or [])
    return SimpleNamespace(
        user_content=user_content, session=session, invocation_id=invocation_id
    )


def _run(agent: RiskSupervisorAgent, ctx) -> list:
    async def _collect() -> list:
        return [event async for event in agent._run_async_impl(ctx)]

    return asyncio.run(_collect())


def _event_text(event) -> str:
    return "".join(p.text for p in event.content.parts if p.text)


# --- parse_event -----------------------------------------------------------


def test_parse_event_valid_json_builds_clinical_event():
    event = parse_event(_EVENT_JSON)
    assert isinstance(event, ClinicalEvent)
    assert event.subject_ref == "Patient/1234"
    assert event.trigger_ref == "Observation/9876"
    assert event.clinical_context["bloodPressure"] == "162/108"
    assert event.current_state is ClassificationState.LOW


def test_parse_event_non_json_returns_none():
    assert parse_event("hello there") is None
    assert parse_event("") is None


def test_parse_event_malformed_json_returns_none():
    assert parse_event('{"subject": "Patient/1", ') is None


def test_parse_event_missing_required_fields_returns_none():
    assert parse_event('{"subject": "Patient/1"}') is None
    assert parse_event('{"trigger": "Observation/1"}') is None


def test_parse_event_invalid_state_defaults_to_low():
    event = parse_event(
        '{"subject": "Patient/1", "trigger": "Observation/1", '
        '"currentState": "NONSENSE"}'
    )
    assert event is not None
    assert event.current_state is ClassificationState.LOW


def test_parse_event_defaults_trigger_type_and_context():
    event = parse_event('{"subject": "Patient/1", "trigger": "Observation/1"}')
    assert event is not None
    assert event.trigger_type == "new-clinical-evidence"
    assert event.clinical_context == {}


# --- _content_text ---------------------------------------------------------


def test_content_text_handles_none_str_content_and_other():
    assert _content_text(None) == ""
    assert _content_text("plain") == "plain"
    content = types.Content(role="user", parts=[types.Part.from_text(text="hi ")])
    assert _content_text(content) == "hi"
    assert _content_text(42) == "42"


# --- _invocation_user_text -------------------------------------------------


def test_invocation_user_text_prefers_user_content():
    assert _invocation_user_text(_ctx(user_content="from-content")) == "from-content"


def test_invocation_user_text_falls_back_to_last_user_event():
    events = [
        SimpleNamespace(author="model", content="ignored"),
        SimpleNamespace(author="user", content="older"),
        SimpleNamespace(author="user", content="newest"),
    ]
    assert _invocation_user_text(_ctx(events=events)) == "newest"


def test_invocation_user_text_empty_when_nothing_present():
    assert _invocation_user_text(_ctx()) == ""


# --- RiskSupervisorAgent._run_async_impl -----------------------------------


def test_agent_run_renders_summary_and_json_on_valid_event():
    agent = RiskSupervisorAgent(name="risk_supervisor")
    events = _run(agent, _ctx(user_content=_EVENT_JSON))
    assert len(events) == 1
    text = _event_text(events[0])
    assert "Provider Decision Gate" in text
    assert "```json" in text
    payload = json.loads(text.split("```json", 1)[1].split("```", 1)[0])
    assert payload["highestRisk"] == "HIGH"
    assert payload["providerDecisionRequired"] is True
    assert len(payload["domains"]) == 3


def test_agent_run_emits_usage_on_unparseable_input(monkeypatch):
    monkeypatch.delenv("LLM_BASE_MODEL_URL", raising=False)
    agent = RiskSupervisorAgent(name="risk_supervisor")
    events = _run(agent, _ctx(user_content="not a clinical event"))
    assert len(events) == 1
    text = _event_text(events[0])
    assert text.startswith("risk-supervisor: send a JSON clinical event")
