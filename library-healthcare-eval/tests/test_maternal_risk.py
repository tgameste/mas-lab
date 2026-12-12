# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""The maternal measurement uses the shipped engine and does not invent scores."""

from __future__ import annotations

from mas.library.healthcare_eval.maternal_risk import (
    lift_context,
    measure_example,
    render_html,
    summarize,
)


def test_parsers_accept_only_their_own_tokens():
    context = lift_context("Reading 162/108 at 31w4d. Pain 4 out of 10.")
    assert context["bloodPressure"] == "162/108"
    assert context["gestationalAge"] == "31w4d"


def test_severe_reading_opens_the_provider_gate():
    row = measure_example(
        {
            "prompt_id": "fixture-high",
            "example_tags": ["domain:maternal_health:pregnancy"],
            "prompt": [{"role": "user", "content": "BP 162/108 at 31w4d."}],
        }
    )
    assert row["provider_decision_required"] is True
    assert row["highest_risk"] == "HIGH"
    assert row["categories"] == ["pregnancy"]


def test_conversation_without_vitals_does_not_open_the_gate():
    row = measure_example(
        {
            "prompt_id": "fixture-none",
            "example_tags": ["domain:maternal_health:postpartum"],
            "prompt": [{"role": "user", "content": "I feel tired six days after delivery."}],
        }
    )
    assert row["blood_pressure"] is None
    assert row["gestational_age"] is None
    assert row["provider_decision_required"] is False


def test_summary_and_page_use_the_measured_counts():
    rows = [
        measure_example(
            {
                "prompt_id": "a",
                "example_tags": ["domain:maternal_health:pregnancy"],
                "prompt": [{"role": "user", "content": "162/108 at 31w4d"}],
            }
        ),
        measure_example(
            {
                "prompt_id": "b",
                "example_tags": ["domain:maternal_health:postpartum"],
                "prompt": [{"role": "user", "content": "no numbers here"}],
            }
        ),
    ]
    summary = summarize(rows)
    assert summary["n"] == 2
    assert summary["with_blood_pressure"] == 1
    assert summary["provider_gate"] == 1
    page = render_html(
        {
            "measured_at": "2026-12-11T00:00:00+00:00",
            "note": "not a certification",
            "summary": summary,
        }
    )
    assert "50.0%" in page
    assert "not a certification" in page
    assert "maternal-risk/preeclampsia" in page
