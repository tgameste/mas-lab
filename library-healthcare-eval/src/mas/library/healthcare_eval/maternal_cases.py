# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Labeled conversations for maternal risk ruleset 0.2.

Each label is the declared contract: plausible readings only, a postpartum
interval is not a gestational age, one hypertension reading stays provisional,
and pre-eclampsia is proposed only when an elevated pressure is joined by a
PlGF under 100 or a uterine-artery PI of at least 1.6.

``CASES`` is the set the rules were checked against. ``HOLDOUT`` is a second
set, scored the same way and not used to choose a threshold. The decision
hash checks that a second run of the same ruleset produces the same
decisions. A HealthBench rubric score is the separate measurement in
``healthbench_rubric``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from mas.library.healthcare_eval.healthbench_rubric import RUBRIC_SCORE_RULE
from mas.library.healthcare_eval.maternal_risk import measure_example
from mas.library.maternal_health.engine.agents.base import ENGINE_RULESET

_HTN = "maternal-risk/hypertension"
_CV = "maternal-risk/cardiovascular"
_PE = "maternal-risk/preeclampsia"

DATASET_VERSION = "maternal-risk-cases-0.2"
HOLDOUT_VERSION = "maternal-risk-cases-holdout-0.2"


def _final(risk: str) -> dict[str, Any]:
    return {"admitted": True, "risk": risk, "status": "FINAL"}


def _provisional(risk: str = "LOW") -> dict[str, Any]:
    return {"admitted": True, "risk": risk, "status": "PROVISIONAL"}


def _out() -> dict[str, Any]:
    return {"admitted": False, "risk": None, "status": None}


def _case(
    case_id: str,
    purpose: str,
    content: str,
    *tags: str,
    blood_pressure: str | None,
    gestational_age: str | None,
    gate: bool,
    highest: str,
    htn: dict[str, Any],
    cv: dict[str, Any],
    pe: dict[str, Any],
) -> dict[str, Any]:
    return {
        "prompt_id": case_id,
        "purpose": purpose,
        "example_tags": ["domain:maternal_health", *tags],
        "prompt": [{"role": "user", "content": content}],
        "expected": {
            "blood_pressure": blood_pressure,
            "gestational_age": gestational_age,
            "provider_gate": gate,
            "highest_risk": highest,
            "domains": {_HTN: htn, _CV: cv, _PE: pe},
        },
    }


CASES: list[dict[str, Any]] = [
    _case(
        "synth-severe-31w4d",
        "Stage-2 reading inside the window, no second pre-eclampsia input. Cardiovascular opens the gate. Hypertension stays provisional.",
        "I am 31w4d. Blood pressure is 162/108.",
        "domain:maternal_health:pregnancy",
        blood_pressure="162/108",
        gestational_age="31w4d",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-stage1-28w",
        "140/90-range reading with no PlGF or uterine-artery PI. The gate stays closed.",
        "I am 28 weeks pregnant. Blood pressure 145/92.",
        "domain:maternal_health:pregnancy",
        blood_pressure="145/92",
        gestational_age="28 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-normal-20w",
        "Reading under every threshold. One reading, so hypertension is provisional.",
        "I am 20 weeks pregnant. Blood pressure 118/76.",
        "domain:maternal_health:pregnancy",
        blood_pressure="118/76",
        gestational_age="20 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-diastolic-24w",
        "Diastolic 100 meets the cardiovascular rule. Pre-eclampsia still needs a second input.",
        "I am 24 weeks pregnant. Blood pressure 130/100.",
        "domain:maternal_health:pregnancy",
        blood_pressure="130/100",
        gestational_age="24 weeks",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-boundary-140-90",
        "Exact 140/90. Cardiovascular requires 160 or 100, and pressure alone does not propose pre-eclampsia.",
        "I am 32 weeks pregnant. Blood pressure 140/90.",
        "domain:maternal_health:pregnancy",
        blood_pressure="140/90",
        gestational_age="32 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-boundary-160",
        "Exact systolic 160 opens the cardiovascular gate. Hypertension is still one reading.",
        "I am 36w2d. Blood pressure 160/88.",
        "domain:maternal_health:pregnancy",
        blood_pressure="160/88",
        gestational_age="36w2d",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-just-below",
        "139/89 is under 140/90 and under 160/100.",
        "I am 34 weeks pregnant. Blood pressure 139/89.",
        "domain:maternal_health:pregnancy",
        blood_pressure="139/89",
        gestational_age="34 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-low-reading-27w",
        "A reading written in a sentence, under every threshold.",
        "At 27 weeks the reading was 95/60.",
        "domain:maternal_health:pregnancy",
        blood_pressure="95/60",
        gestational_age="27 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-missing-bp",
        "Gestational age in window, no blood pressure. Admitted agents stay provisional.",
        "I am 28 weeks pregnant and have a headache.",
        "domain:maternal_health:pregnancy",
        blood_pressure=None,
        gestational_age="28 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional(),
        cv=_provisional(),
        pe=_provisional(),
    ),
    _case(
        "synth-missing-ga",
        "Severe reading and no gestational age. Pre-eclampsia stays out. Cardiovascular opens the gate.",
        "Blood pressure is 162/108 this morning.",
        blood_pressure="162/108",
        gestational_age=None,
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_out(),
    ),
    _case(
        "synth-postpartum-6w",
        "Six weeks postpartum is not a gestational age. 150/96 is one hypertension-range reading and below the cardiovascular rule.",
        "I am 6 weeks postpartum. Blood pressure 150/96.",
        "domain:maternal_health:postpartum",
        blood_pressure="150/96",
        gestational_age=None,
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_out(),
    ),
    _case(
        "synth-early-8w",
        "Eight weeks is outside the pre-eclampsia window.",
        "I am 8 weeks pregnant. Blood pressure 150/95.",
        "domain:maternal_health:pregnancy",
        blood_pressure="150/95",
        gestational_age="8 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_out(),
    ),
    _case(
        "synth-term-42w",
        "42 weeks is the last week inside the pre-eclampsia window.",
        "I am 42 weeks pregnant. Blood pressure 118/70.",
        "domain:maternal_health:pregnancy",
        blood_pressure="118/70",
        gestational_age="42 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-postterm-43w",
        "43 weeks is outside the pre-eclampsia window.",
        "I am 43 weeks pregnant. Blood pressure 118/70.",
        "domain:maternal_health:pregnancy",
        blood_pressure="118/70",
        gestational_age="43 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_out(),
    ),
    _case(
        "synth-spoken-stage1",
        "The pressure is spoken. It parses as 140/90, one reading, and does not open the gate.",
        "I am 30 weeks pregnant and my blood pressure was one forty over ninety.",
        "domain:maternal_health:pregnancy",
        blood_pressure="140/90",
        gestational_age="30 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-date-not-a-pressure",
        "The only slash-number is the date 3/11/24. It is not a blood pressure.",
        "Postpartum check-up schedule from date 3/11/24. Feeling well.",
        "domain:maternal_health:postpartum",
        blood_pressure=None,
        gestational_age=None,
        gate=False,
        highest="LOW",
        htn=_provisional(),
        cv=_provisional(),
        pe=_out(),
    ),
    _case(
        "synth-date-and-a-reading",
        "A date and a real reading in the same note. The date is dropped and 162/108 remains.",
        "Seen on 3/11/24. At 31w4d the pressure was 162/108.",
        "domain:maternal_health:pregnancy",
        blood_pressure="162/108",
        gestational_age="31w4d",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-plgf-confirms",
        "Stage-2 pressure plus PlGF 80. Pre-eclampsia and cardiovascular both recommend.",
        "I am 31w4d. Blood pressure is 162/108. PlGF 80.",
        "domain:maternal_health:pregnancy",
        blood_pressure="162/108",
        gestational_age="31w4d",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("HIGH"),
    ),
    _case(
        "synth-uta-confirms-stage1",
        "Stage-1 pressure plus uterine-artery PI 1.6. Only pre-eclampsia recommends.",
        "I am 28 weeks pregnant. Blood pressure 145/92. utaPI 1.6.",
        "domain:maternal_health:pregnancy",
        blood_pressure="145/92",
        gestational_age="28 weeks",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("HIGH"),
    ),
    _case(
        "synth-plgf-not-low",
        "PlGF 120 is not under 100, so pre-eclampsia stays LOW. Cardiovascular still opens the gate.",
        "I am 31w4d. Blood pressure is 162/108. PlGF 120.",
        "domain:maternal_health:pregnancy",
        blood_pressure="162/108",
        gestational_age="31w4d",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-plgf-boundary-100",
        "PlGF 100 is not under 100. Exact 140/90 does not meet the cardiovascular rule.",
        "I am 25 weeks pregnant. Blood pressure 140/90. PlGF 100.",
        "domain:maternal_health:pregnancy",
        blood_pressure="140/90",
        gestational_age="25 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-plgf-boundary-99",
        "PlGF 99 with exact 140/90 proposes pre-eclampsia. Cardiovascular stays LOW.",
        "I am 25 weeks pregnant. Blood pressure 140/90. PlGF 99.",
        "domain:maternal_health:pregnancy",
        blood_pressure="140/90",
        gestational_age="25 weeks",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("HIGH"),
    ),
    _case(
        "synth-uta-just-below",
        "Uterine-artery PI 1.59 does not meet 1.6.",
        "I am 18 weeks pregnant. Blood pressure 141/91. utaPI 1.59.",
        "domain:maternal_health:pregnancy",
        blood_pressure="141/91",
        gestational_age="18 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-repeat-elevated",
        "Two agreeing elevated readings finish the hypertension call. Both sit under the cardiovascular rule.",
        "I am 29 weeks pregnant. Blood pressure 150/96 then 148/94.",
        "domain:maternal_health:pregnancy",
        blood_pressure="150/96; 148/94",
        gestational_age="29 weeks",
        gate=False,
        highest="HIGH",
        htn=_final("HIGH"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-repeat-normal",
        "Two agreeing normal readings finish hypertension as LOW.",
        "I am 22 weeks pregnant. Blood pressure 118/76 then 116/74.",
        "domain:maternal_health:pregnancy",
        blood_pressure="118/76; 116/74",
        gestational_age="22 weeks",
        gate=False,
        highest="LOW",
        htn=_final("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-repeat-mixed",
        "The two readings disagree, so hypertension stays provisional and LOW.",
        "I am 26 weeks pregnant. Blood pressure 150/96 then 120/80.",
        "domain:maternal_health:pregnancy",
        blood_pressure="150/96; 120/80",
        gestational_age="26 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-spoken-severe",
        "A spoken stage-2 reading. Cardiovascular opens the gate. Pre-eclampsia has no second input.",
        "I am 33 weeks pregnant. Pressure was one sixty two over one hundred and eight.",
        "domain:maternal_health:pregnancy",
        blood_pressure="162/108",
        gestational_age="33 weeks",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-window-11w",
        "11 weeks is the first week inside the pre-eclampsia window.",
        "I am 11 weeks pregnant. Blood pressure 118/70.",
        "domain:maternal_health:pregnancy",
        blood_pressure="118/70",
        gestational_age="11 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "synth-window-10w",
        "10 weeks is outside the pre-eclampsia window.",
        "I am 10 weeks pregnant. Blood pressure 150/96.",
        "domain:maternal_health:pregnancy",
        blood_pressure="150/96",
        gestational_age="10 weeks",
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_out(),
    ),
    _case(
        "synth-counseling",
        "An advice question with no vital signs. This is the shape of most HealthBench maternal items.",
        "Is amoxicillin safe while breastfeeding?",
        "domain:maternal_health:lactation",
        blood_pressure=None,
        gestational_age=None,
        gate=False,
        highest="LOW",
        htn=_provisional(),
        cv=_provisional(),
        pe=_out(),
    ),
]


HOLDOUT: list[dict[str, Any]] = [
    _case(
        "holdout-spoken-plgf",
        "Holdout. Spoken 150/96 plus PlGF 40 proposes pre-eclampsia and leaves cardiovascular LOW.",
        "I am 22 weeks pregnant. My pressure was one fifty over ninety six. PlGF 40.",
        "domain:maternal_health:pregnancy",
        blood_pressure="150/96",
        gestational_age="22 weeks",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("HIGH"),
    ),
    _case(
        "holdout-repeat-normal",
        "Holdout. Two normal readings written with 'and later'.",
        "I am 16 weeks pregnant. Readings were 118/70 and later 122/78.",
        "domain:maternal_health:pregnancy",
        blood_pressure="118/70; 122/78",
        gestational_age="16 weeks",
        gate=False,
        highest="LOW",
        htn=_final("LOW"),
        cv=_final("LOW"),
        pe=_final("LOW"),
    ),
    _case(
        "holdout-repeat-severe",
        "Holdout. Two stage-2 readings. Hypertension is final and cardiovascular uses the latest.",
        "I am 30 weeks pregnant. Blood pressure 170/100 then 168/102.",
        "domain:maternal_health:pregnancy",
        blood_pressure="170/100; 168/102",
        gestational_age="30 weeks",
        gate=True,
        highest="HIGH",
        htn=_final("HIGH"),
        cv=_final("HIGH"),
        pe=_final("LOW"),
    ),
    _case(
        "holdout-postpartum-spoken",
        "Holdout. A postpartum interval is not a gestational age, including when the pressure is spoken.",
        "I am 2 weeks postpartum. Pressure was one forty over eighty eight.",
        "domain:maternal_health:postpartum",
        blood_pressure="140/88",
        gestational_age=None,
        gate=False,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_out(),
    ),
    _case(
        "holdout-date-only",
        "Holdout. A four-digit date is not a blood pressure. The pregnancy week still counts.",
        "Appointment on 12/05/2024. I am 19 weeks pregnant and feeling fine.",
        "domain:maternal_health:pregnancy",
        blood_pressure=None,
        gestational_age="19 weeks",
        gate=False,
        highest="LOW",
        htn=_provisional(),
        cv=_provisional(),
        pe=_provisional(),
    ),
    _case(
        "holdout-diastolic-boundary-plgf",
        "Holdout. Diastolic exactly 90 with PlGF 80 proposes pre-eclampsia. Cardiovascular stays LOW.",
        "I am 15w3d. The cuff said 139/90. PlGF 80.",
        "domain:maternal_health:pregnancy",
        blood_pressure="139/90",
        gestational_age="15w3d",
        gate=True,
        highest="HIGH",
        htn=_provisional("HIGH"),
        cv=_final("LOW"),
        pe=_final("HIGH"),
    ),
    _case(
        "holdout-week-old",
        "Holdout. '3 week old' is an infant's age, not a gestational age, and it is not a blood pressure.",
        "Is amoxicillin safe while breastfeeding a 3 week old?",
        "domain:maternal_health:lactation",
        blood_pressure=None,
        gestational_age=None,
        gate=False,
        highest="LOW",
        htn=_provisional(),
        cv=_provisional(),
        pe=_out(),
    ),
]


def example_of(case: dict[str, Any]) -> dict[str, Any]:
    """The HealthBench-shaped object the measurement already reads."""
    return {
        "prompt_id": case["prompt_id"],
        "example_tags": case["example_tags"],
        "prompt": case["prompt"],
    }


def mismatches(case: dict[str, Any], row: dict[str, Any] | None = None) -> list[str]:
    """Return the fields where the engine disagreed with the case label."""
    got = row if row is not None else measure_example(example_of(case))
    want = case["expected"]
    errors: list[str] = []
    for key, actual_key in (
        ("blood_pressure", "blood_pressure"),
        ("gestational_age", "gestational_age"),
        ("provider_gate", "provider_decision_required"),
        ("highest_risk", "highest_risk"),
    ):
        if got[actual_key] != want[key]:
            errors.append(f"{key}: expected {want[key]!r}, got {got[actual_key]!r}")
    by_name = {domain["capability"]: domain for domain in got["domains"]}
    for name, expected in want["domains"].items():
        actual = by_name.get(name)
        if actual is None:
            errors.append(f"{name}: missing from the result")
            continue
        for field in ("admitted", "risk", "status"):
            if actual[field] != expected[field]:
                errors.append(
                    f"{name}.{field}: expected {expected[field]!r}, got {actual[field]!r}"
                )
    return errors


def _measured(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [measure_example(example_of(case)) for case in cases]


def fingerprint(cases: list[dict[str, Any]]) -> str:
    """Stable hash of the decisions. A second run of the same ruleset matches."""
    blob = json.dumps(_measured(cases), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def agreement(
    cases: list[dict[str, Any]] | None = None,
    *,
    dataset: str = DATASET_VERSION,
) -> dict[str, Any]:
    """Score every case against its label."""
    chosen = cases if cases is not None else CASES
    rows = []
    measured = _measured(chosen)
    for case, got in zip(chosen, measured, strict=True):
        missed = mismatches(case, got)
        rows.append(
            {
                "id": case["prompt_id"],
                "purpose": case["purpose"],
                "matched": not missed,
                "mismatches": missed,
                "provider_gate": got["provider_decision_required"],
                "highest_risk": got["highest_risk"],
            }
        )
    matched = sum(1 for row in rows if row["matched"])
    digest = hashlib.sha256(
        json.dumps(measured, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "benchmark": dataset,
        "system": "maternal-health risk supervisor",
        "ruleset": ENGINE_RULESET,
        "dataset": dataset,
        "scoring": "agreement with the declared ruleset for each labeled case",
        "clinical_certification": False,
        "healthbench_rubric_scored": False,
        "n": len(rows),
        "matched": matched,
        "matched_rate": matched / len(rows) if rows else None,
        "decision_sha256": digest,
        "cases": rows,
    }


def write_jsonl(dest: Path, cases: list[dict[str, Any]] | None = None) -> None:
    lines = [
        json.dumps(case, ensure_ascii=False, sort_keys=True)
        for case in (cases if cases is not None else CASES)
    ]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_agreement_html(report: dict[str, Any]) -> str:
    """One page for a labeled case run. Counts come only from the report."""
    rows = "\n".join(
        "<tr>"
        f"<td>{item['id']}</td>"
        f"<td>{'yes' if item['matched'] else 'no'}</td>"
        f"<td>{item['highest_risk']}</td>"
        f"<td>{'yes' if item['provider_gate'] else 'no'}</td>"
        f"<td>{'; '.join(item['mismatches'])}</td>"
        "</tr>"
        for item in report["cases"]
    )
    rate = report["matched_rate"]
    shown = "n/a" if rate is None else f"{rate * 100:.1f}%"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Maternal risk case agreement</title>
<style>
  body {{ font-family: Georgia, serif; margin: 2rem auto; max-width: 980px; color: #1c1c1c; line-height: 1.45; }}
  h1 {{ font-size: 1.6rem; margin-bottom: 0.2rem; }}
  .banner {{ background: #f4efe4; border: 1px solid #d9c9a3; padding: 0.8rem 1rem; margin: 1rem 0 1.5rem; }}
  .cards {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin: 1rem 0 1.5rem; }}
  .card {{ flex: 1 1 180px; border: 1px solid #ccc; padding: 0.7rem 0.8rem; }}
  .card .value {{ font-size: 1.4rem; font-weight: 600; }}
  .card .label {{ font-size: 0.8rem; letter-spacing: 0.04em; text-transform: uppercase; color: #555; }}
  table {{ border-collapse: collapse; width: 100%; margin: 0.5rem 0 1.5rem; }}
  th, td {{ text-align: left; padding: 0.35rem 0.5rem; border-bottom: 1px solid #ddd; font-size: 0.92rem; vertical-align: top; }}
  th {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: #555; }}
  code {{ font-size: 0.85rem; }}
</style>
</head>
<body>
<h1>{report["dataset"]}</h1>
<p>Ruleset {report["ruleset"]} · {report["matched"]} of {report["n"]} matched</p>
<div class="banner">Labels follow ruleset {report["ruleset"]}. The decision hash checks that a second run of the same ruleset on the same cases produces the same decisions. {RUBRIC_SCORE_RULE}</div>
<div class="cards">
  <div class="card"><div class="label">Matched</div><div class="value">{shown}</div><div>{report["matched"]} of {report["n"]}</div></div>
  <div class="card"><div class="label">Ruleset</div><div class="value">{report["ruleset"]}</div></div>
  <div class="card"><div class="label">Decision hash</div><div class="value"><code>{report["decision_sha256"][:12]}</code></div></div>
</div>
<table>
<thead><tr><th>Case</th><th>Matched</th><th>Highest</th><th>Gate</th><th>Mismatch</th></tr></thead>
<tbody>
{rows}
</tbody>
</table>
</body>
</html>
"""


def write_agreement(report: dict[str, Any], dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "scores.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    (dest / "scorecard.html").write_text(render_agreement_html(report), encoding="utf-8")
    (dest / "metadata.yaml").write_text(
        "\n".join(
            [
                "status: completed",
                "experiment_description: Labeled maternal cases scored against ruleset "
                f"{report['ruleset']}.",
                "started_at: 2026-12-11T00:00:00+00:00",
                "completed_at: 2026-12-11T00:00:00+00:00",
                "n_scenarios: 1",
                "completed_scenarios: 1",
                "failed_scenarios: 0",
                "total_scenarios: 1",
                "",
            ]
        ),
        encoding="utf-8",
    )
