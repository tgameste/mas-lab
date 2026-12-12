# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Spans from a measured conversation calculate trajectory MCE, not a stub."""

from mas.library.healthcare_eval.maternal_risk import measure_example
from mas.library.healthcare_eval.observability import (
    _html,
    calculate_mce,
    healthbench_summary,
    spans_for_example,
)


def test_graded_conversation_scores_and_emits_agent_spans():
    graded = {
        "prompt_id": "graded",
        "prompt": [{"role": "user", "content": "Blood pressure is 140/90."}],
        "rubrics": [
            {"points": 10, "criteria_met": True},
            {"points": 5, "criteria_met": False},
        ],
    }
    ungraded = {
        "prompt_id": "ungraded",
        "prompt": [{"role": "user", "content": "How is prenatal care scheduled?"}],
        "rubrics": [{"points": 10, "criterion": "names a warning sign"}],
    }
    spans = spans_for_example(graded, measure_example(graded))
    names = [span["SpanName"] for span in spans]
    assert names[0] == "maternal-risk-supervisor.agent"
    tools = [span for span in spans if span["SpanName"] == "contract_enforcement_point.tool"]
    assert tools
    assert all(
        span["SpanAttributes"]["ioa_observe.workflow.name"] == "maternal-risk-supervisor" for span in tools
    )
    hypertension = next(span for span in spans if span["SpanName"] == "maternal-risk-hypertension.agent")
    assert hypertension["ParentSpanId"] in {span["SpanId"] for span in tools}
    assert any(span["StatusCode"] == "Error" for span in tools)
    summary = healthbench_summary([graded, ungraded])
    assert summary["rubric_scored"] == 1
    assert summary["clipped_mean"] == 10 / 15
    report = calculate_mce(spans)
    transitions = report["trajectory"]["agent_to_agent_interactions"]["value"]
    assert any(key.startswith("maternal-risk-supervisor ->") for key in transitions)
    tool_edges = report["trajectory"]["agent_to_tool_interactions"]["value"]
    assert "(Agent: maternal-risk-supervisor) -> (Tool: contract_enforcement_point)" in tool_edges
    rate = report["trajectory"]["tool_error_rate"]["mean"]
    assert 0 < rate <= 100
    assert report["trajectory"]["graph_determinism_score"]["value"] is None
    assert "offline stub" not in json_blob(report)
    assert "no .chat spans" in report["judge_metrics"]["goal_success_rate"]


def test_mce_html_uses_the_canvas_card_for_real_counts():
    page = _html(
        {
            "experiment": "maternal-risk-cases-0.2",
            "ruleset": "0.2",
            "spans": 4,
            "conversations": 1,
            "healthbench": {
                "rubric_scored": 0,
                "examples": 1,
                "clipped_mean": None,
                "rule": "A score needs a completion.",
            },
            "mce": {
                "sessions": 1,
                "trajectory": {
                    "agent_to_agent_interactions": {
                        "value": {"maternal-risk-supervisor -> maternal-risk-cardiovascular": 3},
                    },
                    "agent_to_tool_interactions": {
                        "value": {
                            "(Agent: maternal-risk-supervisor) -> (Tool: contract_enforcement_point)": 3
                        },
                    },
                    "tool_error_rate": {"mean": 7.5},
                    "cycles_count": {"mean": 0},
                    "graph_determinism_score": {"value": None, "error": "needs two sessions"},
                },
                "judge_metrics": {"goal_success_rate": "no .chat spans"},
            },
        }
    )
    assert "Agent handoffs" in page
    assert "supervisor → cardiovascular" in page
    assert "09:30" not in page
    assert "no .chat spans" in page


def json_blob(report: dict) -> str:
    import json

    return json.dumps(report)
