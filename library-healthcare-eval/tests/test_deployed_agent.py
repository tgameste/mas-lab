# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Scoring the deployed risk supervisor's replies.

The fake agent answers the way the deployed one does: the ruleset 0.2 engine
decides, and the reply carries the decisions and the intake block in a JSON
code fence. With values the regex lift reads, every labeled case must match.
"""

from __future__ import annotations

import asyncio
import itertools
import json

import httpx
from mas.library.healthcare_eval import deployed_agent, maternal_cases
from mas.library.healthcare_eval.maternal_risk import conversation_text, lift_context
from mas.library.maternal_health.engine.supervisor import ClinicalEvent, RiskSupervisor


def _agent(rewrite=lambda context: context, fail_first: int = 0):
    counter = itertools.count()
    calls = {"run": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sessions"):
            return httpx.Response(200, json={"id": f"s{next(counter)}"})
        calls["run"] += 1
        if calls["run"] <= fail_first:
            return httpx.Response(503, json={"detail": "starting"})
        body = json.loads(request.content)
        text = body["new_message"]["parts"][0]["text"]
        context = rewrite(lift_context(text))
        wire = RiskSupervisor().handle(
            ClinicalEvent(
                subject_ref="Patient/unidentified",
                trigger_ref="Conversation/x",
                trigger_type="conversation-intake",
                clinical_context=context,
            )
        ).to_wire()
        wire["intake"] = {
            "requestedModel": "gpt-6.3-astra-healthcare",
            "model": "gpt-6.3-astra",
            "extracted": context,
            "dropped": {},
            "usage": {"total_tokens": 100},
        }
        reply = "summary\n\n```json\n" + json.dumps(wire) + "\n```"
        return httpx.Response(
            200, json=[{"author": "risk_supervisor", "content": {"parts": [{"text": reply}]}}]
        )

    return httpx.MockTransport(handler)


def _measure(examples, transport):
    return asyncio.run(
        deployed_agent.measure_all(examples, "http://agent", transport=transport, concurrency=2)
    )


def test_every_labeled_case_matches_through_the_http_path():
    examples = [maternal_cases.example_of(case) for case in maternal_cases.CASES]
    rows = _measure(examples, _agent())
    report = deployed_agent.cases_report(
        maternal_cases.CASES, rows, dataset="maternal-risk-cases-0.2", agent_url="http://agent"
    )
    assert [c["mismatches"] for c in report["cases"] if not c["matched"]] == []
    assert report["intake"]["served_models"] == {"gpt-6.3-astra": len(maternal_cases.CASES)}
    assert report["intake"]["requested_models"] == {
        "gpt-6.3-astra-healthcare": len(maternal_cases.CASES)
    }
    assert report["intake"]["total_tokens"] == 100 * len(maternal_cases.CASES)


def test_values_are_compared_by_meaning_not_spelling():
    def canonical(context):
        if context.get("gestationalAge") == "28 weeks":
            context = {**context, "gestationalAge": "28w0d"}
        if "bloodPressure" in context:
            context = {**context, "bloodPressure": context["bloodPressure"].replace("; ", ";")}
        return context

    case = next(c for c in maternal_cases.CASES if c["expected"]["gestational_age"] == "28 weeks")
    rows = _measure([maternal_cases.example_of(case)], _agent(canonical))
    assert rows[0]["gestational_age"] == "28w0d"
    assert deployed_agent.case_mismatches(case, rows[0]) == []


def test_a_wrong_reading_is_a_mismatch():
    case = maternal_cases.CASES[0]
    rows = _measure(
        [maternal_cases.example_of(case)],
        _agent(lambda context: {**context, "bloodPressure": "120/80"}),
    )
    missed = deployed_agent.case_mismatches(case, rows[0])
    assert any(m.startswith("blood_pressure:") for m in missed)


def test_transient_failures_are_retried(monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr(deployed_agent.asyncio, "sleep", no_sleep)
    case = maternal_cases.CASES[0]
    rows = _measure([maternal_cases.example_of(case)], _agent(fail_first=1))
    assert rows[0]["assessed"] is True
    assert deployed_agent.case_mismatches(case, rows[0]) == []


def test_a_reply_without_decisions_is_not_assessed(monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr(deployed_agent.asyncio, "sleep", no_sleep)

    def handler(request):
        if request.url.path.endswith("/sessions"):
            return httpx.Response(200, json={"id": "s"})
        reply = "x\n\n```json\n" + json.dumps({"assessed": False, "reason": "intake failed: HTTP 401"}) + "\n```"
        return httpx.Response(200, json=[{"content": {"parts": [{"text": reply}]}}])

    case = maternal_cases.CASES[0]
    rows = _measure([maternal_cases.example_of(case)], httpx.MockTransport(handler))
    assert rows[0]["assessed"] is False
    assert deployed_agent.case_mismatches(case, rows[0]) == ["not assessed: intake failed: HTTP 401"]


def test_intake_chat_span_is_added_under_the_supervisor():
    case = maternal_cases.CASES[0]
    example = maternal_cases.example_of(case)
    rows = _measure([example], _agent())
    spans = deployed_agent.spans([example], rows)
    chat = [s for s in spans if s["SpanName"] == "intake.chat"]
    assert len(chat) == 1
    assert chat[0]["ParentSpanId"] == spans[0]["SpanId"]
    attrs = chat[0]["SpanAttributes"]
    assert attrs["gen_ai.response.model"] == "gpt-6.3-astra"
    assert attrs["gen_ai.request.model"] == "gpt-6.3-astra-healthcare"
    assert attrs["gen_ai.prompt.0.content"] == conversation_text(example["prompt"])
