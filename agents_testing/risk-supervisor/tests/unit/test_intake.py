# Copyright 2026 Cisco Systems, Inc.
"""Conversation intake (`app.intake`) and its hook in the ADK agent.

The model is the only probabilistic step, so the properties pinned here are:
the configured model is the one called, a value the conversation never states
cannot reach the supervisor, and an unusable model reply produces no
assessment rather than a guessed one.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app import build_info, intake
from app.agent import RiskSupervisorAgent

_CONFIG = intake.IntakeConfig(
    model="gpt-6.3-astra-healthcare",
    base_url="https://llm.example/v1",
    api_key="test-not-a-key",
)

_CONVERSATION = (
    "Patient is 31 weeks 4 days pregnant. Clinic blood pressure today was "
    "162/108 with a headache since this morning."
)


def _reply(content: dict | str, status: int = 200, model: str | None = None):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = json.loads(request.content)
        text = content if isinstance(content, str) else json.dumps(content)
        return httpx.Response(
            status,
            json={
                "model": model or body["model"],
                "choices": [{"message": {"role": "assistant", "content": text}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
            },
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), requests


def _extract(text: str, content, **kw):
    client, requests = _reply(content, **kw)
    return asyncio.run(intake.extract(text, _CONFIG, client=client)), requests


# --- configuration ---------------------------------------------------------


def test_config_reads_mce_style_env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_MODEL_URL", "https://llm.example/v1/")
    monkeypatch.setenv("LLM_API_KEY", "test-not-a-key")
    monkeypatch.delenv("LLM_MODEL_NAME", raising=False)
    config = intake.IntakeConfig.from_env()
    assert config is not None
    assert config.model == "gpt-6.3-astra-healthcare"
    assert config.base_url == "https://llm.example/v1"
    assert "test-not-a-key" not in repr(config)


def test_config_absent_without_endpoint_or_key(monkeypatch):
    monkeypatch.delenv("LLM_BASE_MODEL_URL", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "test-not-a-key")
    assert intake.IntakeConfig.from_env() is None
    monkeypatch.setenv("LLM_BASE_MODEL_URL", "https://llm.example/v1")
    monkeypatch.delenv("LLM_API_KEY")
    assert intake.IntakeConfig.from_env() is None


def test_config_temperature_and_provider_are_optional(monkeypatch):
    monkeypatch.setenv("LLM_BASE_MODEL_URL", "https://llm.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "test-not-a-key")
    monkeypatch.delenv("LLM_TEMPERATURE", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    config = intake.IntakeConfig.from_env()
    assert config.temperature is None and config.provider == "openai"
    monkeypatch.setenv("LLM_TEMPERATURE", "0")
    monkeypatch.setenv("LLM_PROVIDER", "vllm")
    config = intake.IntakeConfig.from_env()
    assert config.temperature == 0.0 and config.provider == "vllm"
    monkeypatch.setenv("LLM_TEMPERATURE", "cold")
    assert intake.IntakeConfig.from_env().temperature is None


def test_temperature_is_sent_only_when_set():
    _, requests = _extract(_CONVERSATION, {"bloodPressure": None})
    assert "temperature" not in json.loads(requests[0].content)

    config = intake.IntakeConfig(
        model="medgemma-2-26b-a4b-it", base_url="https://llm.example/v1",
        api_key="test-not-a-key", provider="vllm", temperature=0.0,
    )
    client, requests = _reply({"bloodPressure": None})
    result = asyncio.run(intake.extract(_CONVERSATION, config, client=client))
    assert json.loads(requests[0].content)["temperature"] == 0.0
    wire = result.to_wire()
    assert wire["provider"] == "vllm" and wire["temperature"] == 0.0


# --- extraction ------------------------------------------------------------


def test_extract_calls_the_configured_model_with_a_strict_schema():
    result, requests = _extract(
        _CONVERSATION,
        {"bloodPressure": "162/108", "gestationalAge": "31w4d", "plgf": None, "utaPI": None},
    )
    sent = json.loads(requests[0].content)
    assert str(requests[0].url) == "https://llm.example/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer test-not-a-key"
    assert sent["model"] == "gpt-6.3-astra-healthcare"
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert result.model == "gpt-6.3-astra-healthcare"
    assert result.extracted == {"bloodPressure": "162/108", "gestationalAge": "31w4d"}
    assert result.dropped == {}
    assert result.usage["total_tokens"] == 150


def test_requested_and_served_model_are_both_reported():
    result, _ = _extract(
        _CONVERSATION,
        {"bloodPressure": "162/108", "gestationalAge": None, "plgf": None, "utaPI": None},
        model="gpt-6.3-astra",
    )
    wire = result.to_wire()
    assert wire["requestedModel"] == "gpt-6.3-astra-healthcare"
    assert wire["model"] == "gpt-6.3-astra"


def test_values_the_conversation_does_not_state_are_dropped():
    result, _ = _extract(
        _CONVERSATION,
        {"bloodPressure": "162/108", "gestationalAge": "31w4d", "plgf": 45, "utaPI": 1.9},
    )
    assert result.extracted == {"bloodPressure": "162/108", "gestationalAge": "31w4d"}
    assert result.dropped == {"plgf": "45", "utaPI": "1.9"}


def test_whole_weeks_ground_on_the_week_number():
    result, _ = _extract("She is 28 weeks along.", {
        "bloodPressure": None, "gestationalAge": "28w0d", "plgf": None, "utaPI": None,
    })
    assert result.extracted == {"gestationalAge": "28w0d"}


def test_spoken_readings_are_grounded_by_the_engine_parser():
    text = "I am 30 weeks pregnant and my blood pressure was one forty over ninety."
    result, _ = _extract(text, {
        "bloodPressure": "140/90", "gestationalAge": "30w0d", "plgf": None, "utaPI": None,
    })
    assert result.extracted == {"bloodPressure": "140/90", "gestationalAge": "30w0d"}


def test_a_date_or_an_invented_reading_is_not_grounded():
    assert not intake.grounded_readings("12/10", "Seen on 12/10 for a checkup.")
    assert not intake.grounded_readings("150/96; 120/80", "Blood pressure 150/96.")
    assert intake.grounded_readings("150/96;158/104", "BP 150/96, repeat 158/104.")


def test_zero_padded_numbers_still_ground():
    assert intake.grounded("08w0d", "I am 8 weeks pregnant.")


def test_decimal_formatting_does_not_defeat_grounding():
    assert intake.grounded("1.6", "uterine artery PI 1.60 bilaterally")
    assert intake.grounded("85.0", "PlGF 85 pg/mL")
    assert not intake.grounded("1.6", "PI 1.65")


def test_no_inputs_means_an_empty_context():
    result, _ = _extract("How are you feeling today?", {
        "bloodPressure": None, "gestationalAge": None, "plgf": None, "utaPI": None,
    })
    assert result.extracted == {}
    assert result.event("How are you feeling today?").clinical_context == {}


def test_event_is_tagged_as_conversation_intake():
    result, _ = _extract(_CONVERSATION, {
        "bloodPressure": "162/108", "gestationalAge": "31w4d", "plgf": None, "utaPI": None,
    })
    event = result.event(_CONVERSATION)
    assert event is not None
    assert event.trigger_type == intake.TRIGGER_TYPE
    assert event.trigger_ref.startswith("Conversation/")
    assert event.clinical_context == {"bloodPressure": "162/108", "gestationalAge": "31w4d"}


@pytest.mark.parametrize(
    ("content", "status"),
    [("not json", 200), ("[1, 2]", 200), ({"error": "x"}, 401)],
)
def test_unusable_replies_raise(content, status):
    client, _ = _reply(content, status=status)
    with pytest.raises(intake.IntakeError):
        asyncio.run(intake.extract(_CONVERSATION, _CONFIG, client=client))


def test_http_errors_do_not_leak_the_key():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(intake.IntakeError) as excinfo:
        asyncio.run(intake.extract(_CONVERSATION, _CONFIG, client=client))
    assert "test-not-a-key" not in str(excinfo.value)


# --- agent hook ------------------------------------------------------------


def _run_agent(monkeypatch, text: str, content, status: int = 200) -> dict:
    monkeypatch.setenv("LLM_BASE_MODEL_URL", _CONFIG.base_url)
    monkeypatch.setenv("LLM_API_KEY", _CONFIG.api_key)
    monkeypatch.setenv("LLM_MODEL_NAME", _CONFIG.model)
    real_extract = intake.extract

    async def fake_extract(t, config):
        client, _ = _reply(content, status=status)
        return await real_extract(t, config, client=client)

    monkeypatch.setattr(intake, "extract", fake_extract)
    ctx = SimpleNamespace(
        user_content=text, session=SimpleNamespace(events=[]), invocation_id="inv-1"
    )

    async def collect():
        return [e async for e in RiskSupervisorAgent(name="risk_supervisor")._run_async_impl(ctx)]

    events = asyncio.run(collect())
    assert len(events) == 1
    body = "".join(p.text for p in events[0].content.parts if p.text)
    return json.loads(body.split("```json", 1)[1].split("```", 1)[0])


def test_agent_assesses_a_conversation_through_intake(monkeypatch):
    payload = _run_agent(monkeypatch, _CONVERSATION, {
        "bloodPressure": "162/108", "gestationalAge": "31w4d", "plgf": None, "utaPI": None,
    })
    assert payload["highestRisk"] == "HIGH"
    assert payload["providerDecisionRequired"] is True
    assert payload["intake"]["model"] == "gpt-6.3-astra-healthcare"
    assert payload["intake"]["extracted"]["bloodPressure"] == "162/108"
    assert payload["agent"] == build_info.stamp()
    assert payload["agent"]["name"] == "risk-supervisor"


def test_agent_makes_no_assessment_when_intake_fails(monkeypatch):
    payload = _run_agent(monkeypatch, _CONVERSATION, {"error": "x"}, status=401)
    assert payload["assessed"] is False
    assert "HTTP 401" in payload["reason"]
    assert payload["agent"] == build_info.stamp()


def test_agent_assesses_an_empty_context_without_opening_the_gate(monkeypatch):
    payload = _run_agent(monkeypatch, "Hello", {
        "bloodPressure": None, "gestationalAge": None, "plgf": None, "utaPI": None,
    })
    assert payload["intake"]["extracted"] == {}
    assert payload["providerDecisionRequired"] is False
    statuses = {
        d["capability"]: (d["admitted"], (d["assessment"] or {}).get("status"))
        for d in payload["domains"]
    }
    assert statuses["maternal-risk/preeclampsia"] == (False, None)
    assert statuses["maternal-risk/hypertension"] == (True, "PROVISIONAL")
