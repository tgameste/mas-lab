#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from mas.library.healthcare_eval import deployed_agent, label_step, maternal_cases
from mas.library.healthcare_eval.adk_loop import AdkHttpLoop, MaternalEngineLoop
from mas.library.healthcare_eval.maternal_risk import conversation_text
from mas.runtime.boundary.loop import LoopError, LoopTask

LIBRARY = Path(__file__).resolve().parents[1]


def _reply_events(wire: dict) -> list[dict]:
    text = "Assessment.\n```json\n" + json.dumps(wire) + "\n```"
    return [{"author": "risk_supervisor", "content": {"role": "model", "parts": [{"text": text}]}}]


def _engine_reply(text: str, task_id: str = "t1") -> str:
    return MaternalEngineLoop().run(LoopTask(text=text, task_id=task_id)).text


def test_adk_http_loop_opens_a_session_and_returns_the_reply():
    seen: list[tuple[str, dict]] = []
    wire = {"assessed": True, "highest_risk": "low"}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        seen.append((request.url.path, body))
        if request.url.path.endswith("/sessions"):
            return httpx.Response(200, json={"id": "s-1"})
        return httpx.Response(200, json=_reply_events(wire))

    loop = AdkHttpLoop("http://agent:8080/", transport=httpx.MockTransport(handler))
    reply = loop.run(LoopTask(text="I am 31w4d. BP 162/108."))
    loop.close()

    assert [path for path, _ in seen] == ["/apps/app/users/mas-lab/sessions", "/run"]
    assert seen[1][1]["session_id"] == "s-1"
    assert seen[1][1]["new_message"]["parts"][0]["text"] == "I am 31w4d. BP 162/108."
    assert reply.context_id == "s-1"
    assert deployed_agent.payload_from_text(reply.text) == wire


@pytest.mark.parametrize("status", [401, 503])
def test_adk_http_loop_raises_loop_error_on_http_failure(status):
    loop = AdkHttpLoop("http://agent:8080", transport=httpx.MockTransport(lambda _: httpx.Response(status)))
    with pytest.raises(LoopError):
        loop.run(LoopTask(text="hello"))


def test_adk_http_loop_raises_loop_error_without_a_reply():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sessions"):
            return httpx.Response(200, json={"id": "s-1"})
        return httpx.Response(200, json=[])

    loop = AdkHttpLoop("http://agent:8080", transport=httpx.MockTransport(handler))
    with pytest.raises(LoopError):
        loop.run(LoopTask(text="hello"))


def test_engine_loop_matches_every_labeled_case():
    for case in maternal_cases.CASES + maternal_cases.HOLDOUT:
        reply = _engine_reply(conversation_text(case["prompt"]))
        row = label_step.score_run(case["prompt_id"], reply, {case["prompt_id"]: case})
        assert row["matched"], (case["prompt_id"], row["mismatches"])


def _write_run(root: Path, scenario: str, item_id: str, reply: str | None) -> None:
    traces = root / scenario / f"item{item_id}" / "r1" / "traces"
    traces.mkdir(parents=True)
    events = [{"kind": "user_request", "content": "q"}]
    if reply is not None:
        events.append({"kind": "user_response", "content": reply})
    (traces / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def test_score_step_writes_agreement_for_labeled_runs(tmp_path):
    good, bad = maternal_cases.CASES[0], maternal_cases.CASES[1]
    _write_run(tmp_path, "risk-agents", good["prompt_id"], _engine_reply(conversation_text(good["prompt"])))
    _write_run(tmp_path, "risk-agents", bad["prompt_id"], "no json here")

    step = label_step.ScoreMaternalRiskStep(name="score", config={"labels": "cases"})
    ctx = SimpleNamespace(output_dir=tmp_path, base_dir=tmp_path, results={}, artifacts={})
    out = asyncio.run(step.execute(ctx))

    summary = json.loads((tmp_path / "results" / "maternal_risk_summary.json").read_text())
    assert summary["runs"] == 2 and summary["matched"] == 1
    assert out.metadata["matched_rate"] == 0.5
    rows = (tmp_path / "results" / "maternal_risk_runs.csv").read_text().splitlines()
    assert len(rows) == 3


def test_items_files_match_the_labeled_sets():
    for name, cases in (("maternal-risk-cases", maternal_cases.CASES),
                        ("maternal-risk-cases-holdout", maternal_cases.HOLDOUT)):
        lines = (LIBRARY / "datasets" / f"{name}.items.jsonl").read_text().splitlines()
        assert [json.loads(line)["id"] for line in lines] == [case["prompt_id"] for case in cases]
