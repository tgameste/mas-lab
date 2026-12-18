#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Measure the deployed risk supervisor over HTTP.

The in-process measurements (``maternal_risk``, ``maternal_cases``) lift the
clinical values from a conversation with regular expressions and call the
engine directly. This module sends the conversation text to the deployed ADK
agent instead. Its LLM intake reads the values, the same ruleset 0.2 engine
decides, and the reply carries both the decisions and what the model read.

The decisions are scored exactly as the in-process runs score them. The lifted
values are compared by meaning, because the model writes ``28 weeks`` as
``28w0d`` and a list of readings with its own spacing.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from mas.library.healthcare_eval import maternal_cases, observability
from mas.library.healthcare_eval.maternal_risk import (
    ENGINE_RULESET,
    categories_of,
    conversation_text,
    load_jsonl,
    render_html,
    summarize,
)
from mas.library.maternal_health.engine.agents.base import parse_blood_pressures
from mas.library.maternal_health.engine.contracts.invariants import parse_gestational_weeks

APP_NAME = "app"
USER_ID = "mas-lab-eval"
SYSTEM = "maternal-health risk supervisor, deployed (LLM intake)"
_JSON_BLOCK = re.compile(r"```json\s*(\{.*\})\s*```", re.S)


class AgentError(RuntimeError):
    """The agent did not return a reply this module can score."""


def reply_text(events: Any) -> str:
    """The last text the agent returned from ``/run``."""
    if not isinstance(events, list):
        raise AgentError("reply is not a list of events")
    for event in reversed(events):
        parts = ((event or {}).get("content") or {}).get("parts") or []
        text = "".join(part.get("text") or "" for part in parts if isinstance(part, dict))
        if text:
            return text
    raise AgentError("reply has no text")


def payload_from_text(text: str) -> dict[str, Any]:
    """The JSON block of one agent reply."""
    match = _JSON_BLOCK.search(text or "")
    if match is None:
        raise AgentError((text or "empty reply").splitlines()[0][:200])
    return json.loads(match.group(1))


def reply_payload(events: Any) -> dict[str, Any]:
    """The JSON block of the last text the agent returned from ``/run``."""
    return payload_from_text(reply_text(events))


def row_from_payload(example: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """The measurement row ``maternal_risk.measure_example`` produces, plus intake."""
    intake = payload.get("intake") or {}
    extracted = intake.get("extracted") or {}
    domains = []
    for domain in payload.get("domains") or []:
        assessment = domain.get("assessment") if domain.get("admitted") else None
        domains.append(
            {
                "capability": domain.get("capability"),
                "admitted": bool(domain.get("admitted")),
                "reason": domain.get("reason"),
                "risk": ((assessment or {}).get("risk") or {}).get("classification"),
                "status": (assessment or {}).get("status"),
            }
        )
    return {
        "id": str(example.get("prompt_id") or ""),
        "categories": categories_of(example.get("example_tags")),
        "blood_pressure": extracted.get("bloodPressure"),
        "gestational_age": extracted.get("gestationalAge"),
        "provider_decision_required": bool(payload.get("providerDecisionRequired")),
        "highest_risk": payload.get("highestRisk"),
        "domains": domains,
        "assessed": payload.get("assessed", True) is not False,
        "error": payload.get("reason") if payload.get("assessed") is False else None,
        "intake": intake,
        "agent": payload.get("agent") or {},
    }


def _failed_row(example: dict[str, Any], error: str) -> dict[str, Any]:
    return {
        "id": str(example.get("prompt_id") or ""),
        "categories": categories_of(example.get("example_tags")),
        "blood_pressure": None,
        "gestational_age": None,
        "provider_decision_required": False,
        "highest_risk": None,
        "domains": [],
        "assessed": False,
        "error": error,
        "intake": {},
        "agent": {},
    }


async def measure_one(
    client: httpx.AsyncClient, example: dict[str, Any], *, attempts: int = 3
) -> dict[str, Any]:
    """Send one conversation to the agent and return its measurement row."""
    text = conversation_text(example.get("prompt"))
    error = ""
    for attempt in range(attempts):
        try:
            created = await client.post(f"/apps/{APP_NAME}/users/{USER_ID}/sessions", json={})
            created.raise_for_status()
            response = await client.post(
                "/run",
                json={
                    "app_name": APP_NAME,
                    "user_id": USER_ID,
                    "session_id": created.json()["id"],
                    "new_message": {"role": "user", "parts": [{"text": text}]},
                },
            )
            response.raise_for_status()
            payload = reply_payload(response.json())
        except (httpx.HTTPError, AgentError, ValueError, KeyError) as exc:
            error = f"{type(exc).__name__}: {exc}"[:300]
            await asyncio.sleep(2 * (attempt + 1))
            continue
        row = row_from_payload(example, payload)
        if row["assessed"] or attempt == attempts - 1:
            return row
        error = row["error"] or "not assessed"
        await asyncio.sleep(2 * (attempt + 1))
    return _failed_row(example, error)


async def measure_all(
    examples: list[dict[str, Any]],
    agent_url: str,
    *,
    concurrency: int = 4,
    timeout_s: float = 180.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    """Measure every example, ``concurrency`` at a time, keeping input order."""
    gate = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(
        base_url=agent_url.rstrip("/"), timeout=timeout_s, transport=transport
    ) as client:

        async def bounded(example: dict[str, Any]) -> dict[str, Any]:
            async with gate:
                return await measure_one(client, example)

        return await asyncio.gather(*(bounded(example) for example in examples))


def _same_readings(want: str | None, got: str | None) -> bool:
    return parse_blood_pressures(want) == parse_blood_pressures(got)


def _same_age(want: str | None, got: str | None) -> bool:
    left, right = parse_gestational_weeks(want), parse_gestational_weeks(got)
    if left is None or right is None:
        return left is right
    return abs(left - right) < 1e-6


def case_mismatches(case: dict[str, Any], row: dict[str, Any]) -> list[str]:
    """Fields where the deployed agent disagreed with the case label."""
    errors = []
    want = case["expected"]
    if not row["assessed"]:
        return [f"not assessed: {row['error']}"]
    if not _same_readings(want["blood_pressure"], row["blood_pressure"]):
        errors.append(f"blood_pressure: expected {want['blood_pressure']!r}, got {row['blood_pressure']!r}")
    if not _same_age(want["gestational_age"], row["gestational_age"]):
        errors.append(f"gestational_age: expected {want['gestational_age']!r}, got {row['gestational_age']!r}")
    decisions_only = {
        **case,
        "expected": {**want, "blood_pressure": row["blood_pressure"], "gestational_age": row["gestational_age"]},
    }
    return errors + maternal_cases.mismatches(decisions_only, row)


def _usage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    models: dict[str, int] = {}
    requested: dict[str, int] = {}
    tokens = 0
    for row in rows:
        intake = row.get("intake") or {}
        if intake.get("model"):
            models[intake["model"]] = models.get(intake["model"], 0) + 1
        if intake.get("requestedModel"):
            requested[intake["requestedModel"]] = requested.get(intake["requestedModel"], 0) + 1
        total = (intake.get("usage") or {}).get("total_tokens")
        if isinstance(total, int):
            tokens += total
    dropped = sum(1 for row in rows if (row.get("intake") or {}).get("dropped"))
    return {
        "requested_models": requested,
        "served_models": models,
        "total_tokens": tokens,
        "conversations_with_dropped_values": dropped,
        "not_assessed": sum(1 for row in rows if not row["assessed"]),
    }


def agent_label(agent: dict[str, Any]) -> str:
    """``name@version+commit`` for one reply's build stamp; empty without a stamp."""
    if not agent.get("name"):
        return ""
    label = f"{agent['name']}@{agent.get('version') or 'unknown'}"
    commit = str(agent.get("commit") or "")
    return f"{label}+{commit[:8]}" if commit else label


def agent_builds(rows: list[dict[str, Any]]) -> dict[str, int]:
    """How many replies each agent build produced; ``unstamped`` for replies without a stamp."""
    builds: dict[str, int] = {}
    for row in rows:
        label = agent_label(row.get("agent") or {}) or "unstamped"
        builds[label] = builds.get(label, 0) + 1
    return builds


def cases_report(
    cases: list[dict[str, Any]], rows: list[dict[str, Any]], *, dataset: str, agent_url: str
) -> dict[str, Any]:
    results = []
    for case, row in zip(cases, rows, strict=True):
        missed = case_mismatches(case, row)
        results.append(
            {
                "id": case["prompt_id"],
                "purpose": case["purpose"],
                "matched": not missed,
                "mismatches": missed,
                "provider_gate": row["provider_decision_required"],
                "highest_risk": row["highest_risk"],
                "intake": row["intake"],
            }
        )
    matched = sum(1 for item in results if item["matched"])
    decisions = [{k: row[k] for k in ("id", "provider_decision_required", "highest_risk", "domains")} for row in rows]
    return {
        "benchmark": dataset,
        "system": SYSTEM,
        "agent_url": agent_url,
        "ruleset": ENGINE_RULESET,
        "dataset": dataset,
        "scoring": (
            "agreement with the declared ruleset for each labeled case; decisions exact, "
            "blood pressure and gestational age compared by value"
        ),
        "measured_at": _now(),
        "clinical_certification": False,
        "healthbench_rubric_scored": False,
        "agents": agent_builds(rows),
        "intake": _usage(rows),
        "n": len(results),
        "matched": matched,
        "matched_rate": matched / len(results) if results else None,
        "decision_sha256": hashlib.sha256(
            json.dumps(decisions, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "cases": results,
    }


def healthbench_report(rows: list[dict[str, Any]], *, source: str, agent_url: str) -> dict[str, Any]:
    return {
        "benchmark": "HealthBench maternal subset",
        "system": SYSTEM,
        "agent_url": agent_url,
        "ruleset": ENGINE_RULESET,
        "scoring": "engine-decision",
        "source": source,
        "measured_at": _now(),
        "reproduced_published_scores": False,
        "clinical_certification": False,
        "healthbench_rubric_scored": False,
        "agents": agent_builds(rows),
        "intake": _usage(rows),
        "note": (
            f"Decisions of maternal risk ruleset {ENGINE_RULESET}, made by the deployed "
            "agent. The LLM intake read the clinical values from each conversation; a value "
            "the conversation does not state was dropped before the engine saw it. "
            "These conversations have no model completion, so they have no rubric score."
        ),
        "summary": summarize(rows),
    }


def spans(examples: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The in-process span tree, plus the intake model call as an ``intake.chat`` span."""
    out: list[dict[str, Any]] = []
    for example, row in zip(examples, rows, strict=True):
        tree = observability.spans_for_example(example, row)
        intake = row.get("intake") or {}
        if tree and intake.get("model"):
            root = tree[0]
            usage = intake.get("usage") or {}
            attributes: dict[str, Any] = {
                "session.id": root["SpanAttributes"]["session.id"],
                "gen_ai.system": intake.get("provider") or "openai",
                "gen_ai.request.model": intake.get("requestedModel") or intake["model"],
                "gen_ai.response.model": intake["model"],
                "gen_ai.prompt.0.role": "user",
                "gen_ai.prompt.0.content": conversation_text(example.get("prompt"))[:8192],
                "gen_ai.completion.0.role": "assistant",
                "gen_ai.completion.0.content": json.dumps(intake.get("extracted") or {}),
                "application_id": "maternal-risk-healthbench",
            }
            agent = row.get("agent") or {}
            if agent.get("name"):
                attributes.update({f"agent.{key}": str(agent.get(key) or "") for key in ("name", "version", "commit")})
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if isinstance(usage.get(key), int):
                    attributes[f"gen_ai.usage.{key}"] = usage[key]
            tree.insert(
                1,
                {
                    **{k: root[k] for k in ("TraceId", "Timestamp", "ServiceName")},
                    "SpanName": "intake.chat",
                    "SpanId": hashlib.sha256(f"{root['SpanId']}:intake".encode()).hexdigest()[:16],
                    "ParentSpanId": root["SpanId"],
                    "Duration": 1_000_000,
                    "StatusCode": "Ok",
                    "Events.Attributes": [],
                    "SpanAttributes": attributes,
                    "start_index": 0,
                },
            )
        out.extend(tree)
    return out


def write_mce(
    examples: list[dict[str, Any]], rows: list[dict[str, Any]], out: Path, *, endpoint: str | None
) -> dict[str, Any]:
    collected = spans(examples, rows)
    out.mkdir(parents=True, exist_ok=True)
    (out / "otel_spans.jsonl").write_text("".join(json.dumps(span) + "\n" for span in collected), encoding="utf-8")
    report = {
        "experiment": out.name,
        "ruleset": ENGINE_RULESET,
        "conversations": len(examples),
        "spans": len(collected),
        "healthbench": observability.healthbench_summary(examples),
        "mce": observability.calculate_mce(collected),
        "collector": {"endpoint": endpoint, "pushed": False},
    }
    if endpoint:
        report["collector"] = {"endpoint": endpoint, **observability.push_spans(collected, endpoint), "pushed": True}
    (out / "mce.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "mce.html").write_text(observability._html(report), encoding="utf-8")
    return report


def _metadata(out: Path, description: str, measured_at: str) -> None:
    (out / "metadata.yaml").write_text(
        "\n".join(
            [
                "status: completed",
                f"experiment_description: {description}",
                f"started_at: {measured_at}",
                f"completed_at: {measured_at}",
                "n_scenarios: 1",
                "completed_scenarios: 1",
                "failed_scenarios: 0",
                "total_scenarios: 1",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def run_cases(which: str, agent_url: str, out: Path, *, endpoint: str | None, concurrency: int) -> dict[str, Any]:
    cases = maternal_cases.CASES if which == "cases" else maternal_cases.HOLDOUT
    dataset = maternal_cases.DATASET_VERSION if which == "cases" else maternal_cases.HOLDOUT_VERSION
    examples = [maternal_cases.example_of(case) for case in cases]
    rows = asyncio.run(measure_all(examples, agent_url, concurrency=concurrency))
    report = cases_report(cases, rows, dataset=dataset, agent_url=agent_url)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "scorecard.html").write_text(maternal_cases.render_agreement_html(report), encoding="utf-8")
    _metadata(
        out,
        f"Labeled maternal cases sent to the deployed risk supervisor, ruleset {ENGINE_RULESET}.",
        report["measured_at"],
    )
    write_mce(examples, rows, out, endpoint=endpoint)
    return report


def run_healthbench(path: Path, agent_url: str, out: Path, *, endpoint: str | None, concurrency: int) -> dict[str, Any]:
    examples = load_jsonl(path)
    rows = asyncio.run(measure_all(examples, agent_url, concurrency=concurrency))
    report = healthbench_report(rows, source=str(path), agent_url=agent_url)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "scorecard.html").write_text(render_html(report), encoding="utf-8")
    _metadata(out, "HealthBench maternal conversations sent to the deployed risk supervisor.", report["measured_at"])
    write_mce(examples, rows, out, endpoint=endpoint)
    return report


def dataset_items(examples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """MAS-Lab dataset items: one user turn holding the whole conversation, as the measurement reads it."""
    return [
        {
            "id": str(example.get("prompt_id") or ""),
            "tags": [tag for tag in example.get("example_tags") or [] if isinstance(tag, str)],
            "inputs": {"user": conversation_text(example.get("prompt"))},
        }
        for example in examples
    ]


def write_items(dest: Path, examples: list[dict[str, Any]]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in dataset_items(examples)),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Measure the deployed maternal risk supervisor.")
    parser.add_argument("which", choices=("cases", "holdout", "healthbench", "items"))
    parser.add_argument("--agent-url", default="", help="Base URL of the risk-supervisor service.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--conversations", type=Path, help="HealthBench maternal JSONL (healthbench, items).")
    parser.add_argument("--endpoint", default="", help="OTLP HTTP endpoint. Empty skips the push.")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args(argv)
    endpoint = args.endpoint or None
    if args.which == "items":
        out = args.out
        write_items(
            out / "maternal-risk-cases.items.jsonl",
            [maternal_cases.example_of(c) for c in maternal_cases.CASES],
        )
        write_items(
            out / "maternal-risk-cases-holdout.items.jsonl",
            [maternal_cases.example_of(c) for c in maternal_cases.HOLDOUT],
        )
        if args.conversations is not None:
            write_items(out / "healthbench-maternal.items.jsonl", load_jsonl(args.conversations))
        print(f"wrote items to {out}")
        return
    if not args.agent_url:
        parser.error(f"{args.which} needs --agent-url")
    if args.which == "healthbench":
        if args.conversations is None:
            parser.error("healthbench needs --conversations")
        report = run_healthbench(
            args.conversations, args.agent_url, args.out, endpoint=endpoint, concurrency=args.concurrency
        )
        summary = report["summary"]
        print(json.dumps({"n": summary["n"], "provider_gate": summary["provider_gate"], "intake": report["intake"]}))
    else:
        report = run_cases(args.which, args.agent_url, args.out, endpoint=endpoint, concurrency=args.concurrency)
        print(json.dumps({"n": report["n"], "matched": report["matched"], "intake": report["intake"]}))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
