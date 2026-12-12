# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Export a maternal-risk experiment as OpenTelemetry spans and calculate MCE.

The span tree matches the shipped risk supervisor: one supervisor agent span,
one contract-enforcement tool span per domain, and a domain agent span only
when that call was admitted. A rejection is a tool span with status Error,
which is what MCE's tool-error rate counts. HealthBench rubric scores use
the official example formula and stay absent when a conversation has no
grader result. LLM-as-judge metrics are not computed: this agent makes no
LLM calls and emits no chat spans. Offline stub scores are never written.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from mas.library.healthcare_eval.healthbench_rubric import (
    RUBRIC_SCORE_RULE,
    clipped_mean,
    example_score,
)
from mas.library.healthcare_eval.maternal_risk import (
    ENGINE_RULESET,
    conversation_text,
    measure_example,
)

TRAJECTORY_METRICS = (
    "agent_to_agent_interactions",
    "agent_to_tool_interactions",
    "cycles_count",
    "tool_error_rate",
)

_UNITS = {
    "agent_to_agent_interactions": "transitions",
    "agent_to_tool_interactions": "transitions",
    "cycles_count": "cycles",
    "tool_error_rate": "%",
    "graph_determinism_score": "edit_distance",
}

_SUPERVISOR = "maternal-risk-supervisor"
_CEP_TOOL = "contract_enforcement_point"

JUDGE_METRICS = (
    "answer_relevancy",
    "goal_success_rate",
    "groundedness",
    "response_completeness",
    "workflow_cohesion_index",
    "workflow_efficiency",
    "consistency",
    "context_preservation",
    "information_retention",
    "intent_recognition_accuracy",
    "component_conflict_rate",
)

_NO_JUDGE = (
    "Not computed. This agent makes no LLM calls and emits no .chat spans, "
    "so an LLM judge has no completion to grade."
)


def rubric_items(example: dict[str, Any]) -> list[dict[str, Any]]:
    raw = example.get("rubrics")
    if not isinstance(raw, list):
        raw = example.get("rubric_items")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def spans_for_example(example: dict[str, Any], measurement: dict[str, Any]) -> list[dict[str, Any]]:
    """Supervisor, one CEP tool span per domain, and an agent span only if admitted."""
    session_id = str(measurement.get("id") or "fixture")
    trace_id = hashlib.sha256(session_id.encode()).hexdigest()[:32]
    score = example_score(rubric_items(example))
    text = conversation_text(example.get("prompt"))[:8192]
    decision = _decision_text(measurement)
    start = datetime(2026, 12, 11, tzinfo=timezone.utc)
    spans: list[dict[str, Any]] = []
    index = 0
    supervisor_id = _span_id(session_id, index)
    spans.append(
        _agent_span(
            name=f"{_SUPERVISOR}.agent",
            span_id=supervisor_id,
            parent_id=None,
            trace_id=trace_id,
            session_id=session_id,
            agent_id=_SUPERVISOR,
            when=start,
            index=index,
            agent_input=text,
            agent_output=decision,
            rubric_scored=score is not None,
            rubric_score=score,
        )
    )
    for domain in measurement.get("domains") or []:
        capability = str(domain.get("capability") or "agent").rsplit("/", 1)[-1]
        admitted = bool(domain.get("admitted"))
        reason = str(domain.get("reason") or "")
        index += 1
        tool_id = _span_id(session_id, index)
        spans.append(
            _tool_span(
                span_id=tool_id,
                parent_id=supervisor_id,
                trace_id=trace_id,
                session_id=session_id,
                when=start + timedelta(seconds=index),
                index=index,
                capability=capability,
                admitted=admitted,
                reason=reason,
            )
        )
        if not admitted:
            continue
        index += 1
        agent_id = f"maternal-risk-{capability}"
        spans.append(
            _agent_span(
                name=f"{agent_id}.agent",
                span_id=_span_id(session_id, index),
                parent_id=tool_id,
                trace_id=trace_id,
                session_id=session_id,
                agent_id=agent_id,
                when=start + timedelta(seconds=index),
                index=index,
                agent_input=capability,
                agent_output=_domain_text(domain),
                rubric_scored=score is not None,
                rubric_score=score,
            )
        )
    return spans


def calculate_mce(spans: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate the deterministic MCE metrics. Judge metrics stay uncomputed."""
    if not spans:
        return {"sessions": 0, "trajectory": {}, "judge_metrics": _judge_status()}
    from metrics_computation_engine.entities.core.trace_processor import (
        TraceProcessor,
        create_pseudo_grouped_sessions_from_file,
    )
    from mas.library.eval.mce.catalog import import_metric

    grouped = create_pseudo_grouped_sessions_from_file(spans)
    processed = TraceProcessor().process_grouped_sessions(grouped)
    sessions = processed.sessions
    totals: dict[str, Counter] = {name: Counter() for name in TRAJECTORY_METRICS}
    counted = {name: False for name in TRAJECTORY_METRICS}
    numeric: dict[str, list[float]] = {name: [] for name in TRAJECTORY_METRICS}
    errors: dict[str, str] = {}
    for session in sessions:
        for name in TRAJECTORY_METRICS:
            metric_cls = import_metric(name)
            if metric_cls is None:
                errors.setdefault(name, "metric unavailable")
                continue
            try:
                result = asyncio.run(metric_cls().compute(session))
            except Exception as exc:
                errors.setdefault(name, str(exc))
                continue
            if result is None or not result.success:
                message = "" if result is None else (result.error_message or "computation failed")
                errors.setdefault(name, message)
                continue
            value = result.value
            if isinstance(value, Counter):
                totals[name].update(value)
                counted[name] = True
            elif isinstance(value, dict):
                counted[name] = True
                for key, count in value.items():
                    if isinstance(count, (int, float)):
                        totals[name][str(key)] += count
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                numeric[name].append(float(value))
    trajectory: dict[str, Any] = {}
    for name in TRAJECTORY_METRICS:
        unit = _UNITS[name]
        if counted[name]:
            trajectory[name] = {"value": dict(totals[name]), "sessions": len(sessions), "unit": unit}
        elif numeric[name]:
            trajectory[name] = {
                "sum": sum(numeric[name]),
                "mean": sum(numeric[name]) / len(numeric[name]),
                "sessions": len(numeric[name]),
                "unit": unit,
            }
        else:
            trajectory[name] = {
                "value": None,
                "sessions": len(sessions),
                "unit": unit,
                "error": errors.get(name, ""),
            }
    trajectory["graph_determinism_score"] = _graph_determinism(processed)
    return {
        "sessions": len(sessions),
        "trajectory": trajectory,
        "judge_metrics": _judge_status(),
    }


def _graph_determinism(processed: Any) -> dict[str, Any]:
    """Population edit distance. Lower means the sessions ran more alike. Needs two sessions."""
    from metrics_computation_engine.metrics.population.graph_determinism_score import (
        GraphDeterminismScore,
    )

    sessions = len(getattr(processed, "sessions", []) or [])
    try:
        result = asyncio.run(GraphDeterminismScore().compute(processed))
    except Exception as exc:
        return {
            "value": None,
            "sessions": sessions,
            "unit": _UNITS["graph_determinism_score"],
            "error": str(exc),
        }
    value = getattr(result, "value", None)
    error = getattr(result, "error_message", None)
    if not getattr(result, "success", False) or not isinstance(value, (int, float)) or value < 0:
        return {
            "value": None,
            "sessions": sessions,
            "unit": _UNITS["graph_determinism_score"],
            "error": error or "computation failed",
        }
    return {
        "value": float(value),
        "sessions": sessions,
        "unit": _UNITS["graph_determinism_score"],
    }


def healthbench_summary(examples: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [score for example in examples if (score := example_score(rubric_items(example))) is not None]
    return {
        "rule": RUBRIC_SCORE_RULE,
        "examples": len(examples),
        "rubric_scored": len(scores),
        "clipped_mean": clipped_mean(scores),
    }


def push_spans(spans: list[dict[str, Any]], endpoint: str) -> dict[str, Any]:
    from mas.library.telemetry.collector.otlp import push_spans_to_collector

    sdk = [_sdk_span(span) for span in spans]
    return push_spans_to_collector(sdk, endpoint, app_name="maternal-risk-healthbench")


def run_experiment(
    conversations: Path,
    out: Path,
    *,
    endpoint: str | None,
) -> dict[str, Any]:
    """Measure conversations, write spans, calculate MCE, and push when an endpoint is set."""
    examples = _load_jsonl(conversations)
    spans: list[dict[str, Any]] = []
    for example in examples:
        spans.extend(spans_for_example(example, measure_example(example)))
    out.mkdir(parents=True, exist_ok=True)
    spans_path = out / "otel_spans.jsonl"
    spans_path.write_text("".join(json.dumps(span) + "\n" for span in spans), encoding="utf-8")
    report = {
        "experiment": out.name,
        "ruleset": ENGINE_RULESET,
        "conversations": len(examples),
        "spans": len(spans),
        "healthbench": healthbench_summary(examples),
        "mce": calculate_mce(spans),
        "collector": {"endpoint": endpoint, "pushed": False},
    }
    if endpoint:
        report["collector"] = {"endpoint": endpoint, **push_spans(spans, endpoint), "pushed": True}
    (out / "mce.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "mce.html").write_text(_html(report), encoding="utf-8")
    return report


def _judge_status() -> dict[str, str]:
    return {name: _NO_JUDGE for name in JUDGE_METRICS}


def _decision_text(measurement: dict[str, Any]) -> str:
    parts = [
        f"{_domain_name(domain)}:{'admitted' if domain.get('admitted') else 'rejected'}"
        for domain in measurement.get("domains") or []
        if isinstance(domain, dict)
    ]
    return (
        f"highest_risk={measurement.get('highest_risk')}; "
        f"provider_decision_required={measurement.get('provider_decision_required')}; "
        f"domains={', '.join(parts)}"
    )


def _domain_text(domain: dict[str, Any]) -> str:
    return f"risk={domain.get('risk')}; status={domain.get('status')}"


def _domain_name(domain: dict[str, Any]) -> str:
    return str(domain.get("capability") or "agent").rsplit("/", 1)[-1]


def _tool_span(
    *,
    span_id: str,
    parent_id: str,
    trace_id: str,
    session_id: str,
    when: datetime,
    index: int,
    capability: str,
    admitted: bool,
    reason: str,
) -> dict[str, Any]:
    output = "ADMIT" if admitted else f"REJECT: {reason or 'rejected'}"
    attributes: dict[str, Any] = {
        "session.id": session_id,
        "ioa_observe.entity.name": _CEP_TOOL,
        "ioa_observe.workflow.name": _SUPERVISOR,
        "traceloop.entity.name": _CEP_TOOL,
        "traceloop.entity.input": capability,
        "traceloop.entity.output": output,
        "cep.capability": capability,
        "cep.admitted": admitted,
        "application_id": "maternal-risk-healthbench",
    }
    if reason:
        attributes["cep.reason"] = reason
    return {
        "SpanName": f"{_CEP_TOOL}.tool",
        "SpanId": span_id,
        "ParentSpanId": parent_id,
        "TraceId": trace_id,
        "Timestamp": when.isoformat(),
        "Duration": 1_000_000,
        "StatusCode": "Ok" if admitted else "Error",
        "ServiceName": "maternal-risk-healthbench",
        "Events.Attributes": [],
        "SpanAttributes": attributes,
        "start_index": index,
    }


def _agent_span(
    *,
    name: str,
    span_id: str,
    parent_id: str | None,
    trace_id: str,
    session_id: str,
    agent_id: str,
    when: datetime,
    index: int,
    agent_input: str,
    agent_output: str,
    rubric_scored: bool,
    rubric_score: float | None,
) -> dict[str, Any]:
    attributes: dict[str, Any] = {
        "session.id": session_id,
        "agent_id": agent_id,
        "ioa_observe.entity.name": agent_id,
        "ioa_observe.workflow.name": _SUPERVISOR,
        "ioa_observe.entity.input": agent_input,
        "ioa_observe.entity.output": agent_output,
        "healthbench.ruleset": ENGINE_RULESET,
        "healthbench.rubric_scored": rubric_scored,
        "application_id": "maternal-risk-healthbench",
    }
    if rubric_score is not None:
        attributes["healthbench.rubric_score"] = rubric_score
    return {
        "SpanName": name,
        "SpanId": span_id,
        "ParentSpanId": parent_id,
        "TraceId": trace_id,
        "Timestamp": when.isoformat(),
        "Duration": 1_000_000,
        "StatusCode": "Ok",
        "ServiceName": "maternal-risk-healthbench",
        "Events.Attributes": [{"agent_name": agent_id}],
        "SpanAttributes": attributes,
        "start_index": index,
    }


def _sdk_span(span: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": span["SpanName"],
        "context": {"trace_id": span["TraceId"], "span_id": span["SpanId"]},
        "parent_id": span.get("ParentSpanId"),
        "start_time": "2026-12-11T00:00:00Z",
        "end_time": "2026-12-11T00:00:01Z",
        "kind": "INTERNAL",
        "status": {"status_code": "OK"},
        "attributes": span["SpanAttributes"],
        "resource": {"attributes": {"service.name": "maternal-risk-healthbench"}},
    }


def _span_id(session_id: str, index: int) -> str:
    return hashlib.sha256(f"{session_id}:{index}".encode()).hexdigest()[:16]


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


_SERIES = ("#ff87a9", "#17c2c2", "#6977f0")

_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>MCE metrics</title>
<style>
  html, body { margin: 0; min-height: 100%; background: #000; color: #f7f7f7;
    font-family: Inter, "Segoe UI", sans-serif; }
  .page { box-sizing: border-box; padding: 24px; display: flex; flex-direction: column; gap: 16px; }
  .card { background: #181c20; border: 2px solid #23282e; border-radius: 12px;
    box-shadow: 0 3px 8px #0000007a; padding: 24px; display: flex; flex-direction: column; gap: 16px; }
  .head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  h1 { margin: 0; font-size: 16px; line-height: 22px; font-weight: 700; color: #f0f1f2; }
  .tag { background: #373c42; border-radius: 14px; padding: 1px 8px;
    font-size: 12px; line-height: 18px; font-weight: 600; color: #f7f7f7; }
  .axis { margin: 0; font-size: 12px; line-height: 18px; font-weight: 600; text-align: center; }
  .plot { display: flex; flex-direction: column; gap: 12px; }
  .row { display: grid; grid-template-columns: minmax(120px, 28%) 1fr 48px; gap: 12px; align-items: center; }
  .name, .count, .legend, .note, .stat .label { font-size: 12px; line-height: 18px; }
  .count { text-align: right; font-variant-numeric: tabular-nums; }
  .track { position: relative; height: 8px; background:
    repeating-linear-gradient(to right, transparent 0, transparent calc(25% - 1px), #3a4149 calc(25% - 1px), #3a4149 25%); }
  .bar { height: 8px; border-radius: 2px; }
  .legend { display: flex; flex-wrap: wrap; gap: 8px 24px; align-items: center; }
  .item { display: flex; align-items: center; gap: 6px; }
  .swatch { width: 16px; height: 16px; border-radius: 2px; flex: none; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 16px; }
  .stat .value { font-size: 28px; line-height: 34px; font-weight: 700; color: #f0f1f2; }
  .note { margin: 0; max-width: 78ch; }
</style></head>
<body><div class="page">
<!--BODY-->
</div></body></html>
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _fmt_num(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _edge_label(raw: str) -> str:
    text = raw.replace("maternal-risk-", "")
    text = text.replace("(Agent: ", "").replace("(Tool: ", "").replace(")", "")
    return text.replace(" -> ", " → ")


def _pairs(payload: dict[str, Any]) -> list[tuple[str, float]]:
    value = payload.get("value")
    if not isinstance(value, dict):
        return []
    rows = [(str(key), float(count)) for key, count in value.items() if isinstance(count, (int, float))]
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows


def _bar_chart(title: str, tags: list[str], rows: list[tuple[str, float]], axis: str) -> str:
    peak = max((count for _, count in rows), default=0) or 1
    body = []
    legend = []
    for index, (label, count) in enumerate(rows):
        color = _SERIES[index % len(_SERIES)]
        width = max(count / peak * 100, 0)
        shown = _edge_label(label)
        body.append(
            "<div class='row'>"
            f"<div class='name' title='{_esc(label)}'>{_esc(shown)}</div>"
            f"<div class='track'><div class='bar' style='width:{width:.2f}%;background:{color}'></div></div>"
            f"<div class='count'>{_esc(_fmt_num(count))}</div>"
            "</div>"
        )
        legend.append(
            "<div class='item'>"
            f"<span class='swatch' style='background:{color}'></span>"
            f"<span>{_esc(shown)}</span>"
            f"<span class='tag'>{_esc(_fmt_num(count))}</span>"
            "</div>"
        )
    tag_html = "".join(f"<span class='tag'>{_esc(tag)}</span>" for tag in tags)
    return (
        "<section class='card'>"
        f"<div class='head'><h1>{_esc(title)}</h1>{tag_html}</div>"
        f"<div class='plot'>{''.join(body)}</div>"
        f"<p class='axis'>{_esc(axis)}</p>"
        f"<div class='legend'>{''.join(legend)}</div>"
        "</section>"
    )


def _stat(label: str, value: str, caption: str) -> str:
    return (
        "<div class='stat'>"
        f"<div class='value'>{_esc(value)}</div>"
        f"<div class='label'>{_esc(label)}</div>"
        f"<div class='label'>{_esc(caption)}</div>"
        "</div>"
    )


def _html(report: dict[str, Any]) -> str:
    """Render MCE in the canvas utilization card: title, tag, chart, legend."""
    health = report["healthbench"]
    trajectory = report["mce"]["trajectory"]
    handoffs = _pairs(trajectory.get("agent_to_agent_interactions", {}))
    sessions = report["mce"].get("sessions", report["conversations"])
    tags = [f"Ruleset {report['ruleset']}", f"{sessions} sessions"]
    cards = [
        _bar_chart("Agent handoffs", tags, handoffs, "Transitions"),
    ]
    rate = trajectory.get("tool_error_rate", {})
    cycles = trajectory.get("cycles_count", {})
    graph = trajectory.get("graph_determinism_score", {})
    tool_total = sum(count for _, count in _pairs(trajectory.get("agent_to_tool_interactions", {})))
    graph_value = graph.get("value")
    graph_text = "—" if not isinstance(graph_value, (int, float)) else _fmt_num(float(graph_value))
    graph_caption = "edit distance, lower means more alike"
    if graph_text == "—":
        graph_caption = str(graph.get("error") or "needs two sessions")
    mean = health.get("clipped_mean")
    rubric_value = f"{health['rubric_scored']} of {health['examples']}"
    rubric_caption = "no rubric score" if mean is None else f"clipped mean {_fmt_num(float(mean))}"
    stats = "".join(
        [
            _stat("Tool error rate", f"{_fmt_num(float(rate.get('mean') or 0))}%", "percent of tool spans"),
            _stat("Cycles", _fmt_num(float(cycles.get("mean") or 0)), "mean per session"),
            _stat("Graph determinism", graph_text, graph_caption),
            _stat("Tool calls", _fmt_num(tool_total), "supervisor to contract enforcement"),
            _stat("Rubric scored", rubric_value, rubric_caption),
        ]
    )
    reason = next(iter(report["mce"]["judge_metrics"].values()), "")
    cards.append(
        "<section class='card'>"
        "<div class='head'><h1>Session measures</h1>"
        f"<span class='tag'>{_esc(report['spans'])} spans</span></div>"
        f"<div class='stats'>{stats}</div>"
        f"<p class='note'>{_esc(health['rule'])}</p>"
        f"<p class='note'>{_esc(reason)}</p>"
        "</section>"
    )
    return _PAGE.replace("<!--BODY-->", "".join(cards))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Collect maternal-risk spans and calculate MCE.")
    parser.add_argument("--conversations", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--endpoint",
        default=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
        help="OTLP HTTP endpoint. Empty skips the push.",
    )
    args = parser.parse_args(argv)
    report = run_experiment(args.conversations, args.out, endpoint=args.endpoint or None)
    print(
        json.dumps(
            {
                "spans": report["spans"],
                "healthbench_rubric_scored": report["healthbench"]["rubric_scored"],
                "mce_sessions": report["mce"]["sessions"],
                "pushed": report["collector"].get("pushed", False),
            }
        )
    )


if __name__ == "__main__":
    main()
