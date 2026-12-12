# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Labeled maternal cases agree with ruleset 0.2, including a holdout."""

from __future__ import annotations

import json
from pathlib import Path

from mas.library.healthcare_eval.maternal_cases import (
    CASES,
    HOLDOUT,
    agreement,
    mismatches,
)

_ROOT = Path(__file__).resolve().parents[1] / "datasets"
_JSONL = _ROOT / "maternal-risk-cases.jsonl"
_HOLDOUT = _ROOT / "maternal-risk-cases-holdout.jsonl"


def test_every_case_matches_the_ruleset():
    report = agreement()
    missed = [row for row in report["cases"] if not row["matched"]]
    assert missed == []
    assert report["matched"] == len(CASES)
    assert report["ruleset"] == "0.2"


def test_holdout_matches_without_a_threshold_change():
    report = agreement(HOLDOUT, dataset="maternal-risk-cases-holdout-0.2")
    missed = [row for row in report["cases"] if not row["matched"]]
    assert missed == []
    assert report["matched"] == len(HOLDOUT)


def test_a_second_run_reproduces_the_decision_hash():
    first = agreement()
    second = agreement()
    holdout = agreement(HOLDOUT, dataset="maternal-risk-cases-holdout-0.2")
    again = agreement(HOLDOUT, dataset="maternal-risk-cases-holdout-0.2")
    assert first["decision_sha256"] == second["decision_sha256"]
    assert holdout["decision_sha256"] == again["decision_sha256"]
    assert first["decision_sha256"] != holdout["decision_sha256"]


def test_the_set_covers_the_gaps_healthbench_left():
    purposes = " ".join(case["purpose"] for case in CASES + HOLDOUT)
    assert any(not case["expected"]["provider_gate"] for case in CASES)
    assert any(case["expected"]["provider_gate"] for case in CASES)
    assert any(case["expected"]["blood_pressure"] is None for case in CASES)
    assert any(
        case["expected"]["domains"]["maternal-risk/preeclampsia"]["admitted"] is False
        for case in CASES
    )
    assert any(
        case["expected"]["domains"]["maternal-risk/hypertension"]["status"] == "FINAL"
        for case in CASES
    )
    assert "date" in purposes
    assert "spoken" in purposes
    assert "postpartum" in purposes


def test_checked_in_jsonl_is_the_case_list():
    for path, cases in ((_JSONL, CASES), (_HOLDOUT, HOLDOUT)):
        on_disk = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        assert [row["prompt_id"] for row in on_disk] == [
            case["prompt_id"] for case in cases
        ]
        for row, case in zip(on_disk, cases, strict=True):
            assert mismatches(row) == []
            assert row["purpose"] == case["purpose"]
