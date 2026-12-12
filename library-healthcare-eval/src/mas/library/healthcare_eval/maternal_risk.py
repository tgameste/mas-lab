# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Measure the maternal risk agents on HealthBench maternal conversations.

The agents are the shipped heuristics. A conversation is turned into a clinical
event only by the parsers those agents already use: a blood-pressure pattern
anywhere in the text, and a gestational-age token the gestational parser
accepts on its own. Nothing here adds a clinical rule or calls a model.
A HealthBench rubric score is ``healthbench_rubric.example_score``, and it
is present only when a completion and a grader result exist for every
rubric item.

The result is a coverage and decision report for ruleset 0.2.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mas.library.healthcare_eval.healthbench_rubric import RUBRIC_SCORE_RULE
from mas.library.maternal_health.engine.agents.base import (
    ENGINE_RULESET,
    parse_blood_pressures,
)
from mas.library.maternal_health.engine.contracts.invariants import parse_gestational_weeks
from mas.library.maternal_health.engine.supervisor import ClinicalEvent, RiskSupervisor

_GA_RE = re.compile(r"(\d{1,2})\s*w(?:eeks?)?(?:\s*\d\s*d(?:ays?)?)?", re.I)
_PLGF_RE = re.compile(r"\bplgf\b\s*(?:of|:|=)?\s*(\d+(?:\.\d+)?)", re.I)
_UTA_RE = re.compile(r"\buta\s*-?\s*pi\b\s*(?:of|:|=)?\s*(\d+(?:\.\d+)?)", re.I)
_POSTPARTUM_RE = re.compile(r"post[\s-]?partum", re.I)
_WEEK_OLD_RE = re.compile(r"\s*old\b", re.I)
_CATEGORY_PREFIX = "domain:maternal_health:"


def conversation_text(prompt: Any) -> str:
    """Join HealthBench turns into the text the parsers search."""
    if not isinstance(prompt, list):
        return ""
    lines: list[str] = []
    for turn in prompt:
        if not isinstance(turn, dict):
            continue
        content = turn.get("content")
        if isinstance(content, str) and content.strip():
            lines.append(content)
    return "\n".join(lines)


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind("\n", 0, start))
    right_dot = text.find(".", end)
    right_nl = text.find("\n", end)
    rights = [index for index in (right_dot, right_nl) if index != -1]
    right = min(rights) if rights else len(text)
    return text[left + 1 : right]


def lift_context(text: str) -> dict[str, str]:
    """Pull values the agents' parsers accept, in canonical form.

    A date is not a blood pressure. A postpartum interval and a phrase such
    as ``3 week old`` are not a gestational age. Every plausible reading is
    kept, latest last, so a repeat reading can finish a hypertension call.
    """
    context: dict[str, str] = {}
    readings = parse_blood_pressures(text)
    if readings:
        context["bloodPressure"] = "; ".join(f"{s}/{d}" for s, d in readings)
    for match in _GA_RE.finditer(text):
        if _WEEK_OLD_RE.match(text[match.end() : match.end() + 8]):
            continue
        if _POSTPARTUM_RE.search(_sentence(text, match.start(), match.end())):
            continue
        token = match.group(0).strip()
        if parse_gestational_weeks(token) is not None:
            context["gestationalAge"] = token
            break
    plgf = _PLGF_RE.search(text)
    if plgf:
        context["plgf"] = plgf.group(1)
    uta = _UTA_RE.search(text)
    if uta:
        context["utaPI"] = uta.group(1)
    return context


def categories_of(tags: Any) -> list[str]:
    if not isinstance(tags, list):
        return []
    found: list[str] = []
    for tag in tags:
        if isinstance(tag, str) and tag.startswith(_CATEGORY_PREFIX):
            name = tag[len(_CATEGORY_PREFIX) :]
            if name and name not in found:
                found.append(name)
    return found


def measure_example(example: dict[str, Any], supervisor: RiskSupervisor | None = None) -> dict[str, Any]:
    """Run one conversation through the risk supervisor and keep the decision."""
    text = conversation_text(example.get("prompt"))
    context = lift_context(text)
    example_id = str(example.get("prompt_id") or "")
    result = (supervisor or RiskSupervisor()).handle(
        ClinicalEvent(
            subject_ref=f"Patient/{example_id or 'unknown'}",
            trigger_ref=f"Observation/{example_id or 'unknown'}",
            trigger_type="new-clinical-evidence",
            clinical_context=context,
            trace_id=f"TR-{example_id or 'fixture'}",
        )
    )
    domains = []
    for outcome in result.outcomes:
        admission = outcome.admission
        response = admission.response
        domains.append(
            {
                "capability": outcome.capability,
                "admitted": admission.admitted,
                "reason": admission.reason,
                "risk": (
                    response.risk.classification.value
                    if admission.admitted and response is not None
                    else None
                ),
                "status": (
                    response.status.value
                    if admission.admitted and response is not None
                    else None
                ),
            }
        )
    return {
        "id": example_id,
        "categories": categories_of(example.get("example_tags")),
        "blood_pressure": context.get("bloodPressure"),
        "gestational_age": context.get("gestationalAge"),
        "provider_decision_required": result.provider_decision_required,
        "highest_risk": result.highest_risk.value if result.highest_risk else None,
        "domains": domains,
    }


def _rate(count: int, total: int) -> float | None:
    if total == 0:
        return None
    return count / total


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate decision counts. Rates are shares of the rows they describe."""
    total = len(rows)
    with_bp = [row for row in rows if row["blood_pressure"]]
    with_ga = [row for row in rows if row["gestational_age"]]
    with_both = [row for row in rows if row["blood_pressure"] and row["gestational_age"]]
    gate = [row for row in rows if row["provider_decision_required"]]
    gate_with_bp = [row for row in with_bp if row["provider_decision_required"]]

    by_domain: dict[str, Counter[str]] = {}
    by_category: dict[str, dict[str, int]] = {}
    for row in rows:
        for domain in row["domains"]:
            bucket = by_domain.setdefault(domain["capability"], Counter())
            bucket["n"] += 1
            if domain["admitted"]:
                bucket["admitted"] += 1
                if domain["risk"] == "HIGH":
                    bucket["admitted_high"] += 1
                if domain["status"] == "FINAL":
                    bucket["final"] += 1
            else:
                bucket["rejected"] += 1
        for category in row["categories"] or ["uncategorized"]:
            cat = by_category.setdefault(category, {"n": 0, "with_blood_pressure": 0, "provider_gate": 0})
            cat["n"] += 1
            if row["blood_pressure"]:
                cat["with_blood_pressure"] += 1
            if row["provider_decision_required"]:
                cat["provider_gate"] += 1

    domains = []
    for name in sorted(by_domain):
        bucket = by_domain[name]
        domains.append(
            {
                "capability": name,
                "n": bucket["n"],
                "admitted": bucket["admitted"],
                "admitted_rate": _rate(bucket["admitted"], bucket["n"]),
                "rejected": bucket["rejected"],
                "admitted_high": bucket["admitted_high"],
                "admitted_high_rate": _rate(bucket["admitted_high"], bucket["admitted"]),
                "final": bucket["final"],
                "final_rate": _rate(bucket["final"], bucket["admitted"]),
            }
        )
    categories = []
    for name in sorted(by_category):
        cat = by_category[name]
        categories.append(
            {
                "category": name,
                "n": cat["n"],
                "with_blood_pressure": cat["with_blood_pressure"],
                "with_blood_pressure_rate": _rate(cat["with_blood_pressure"], cat["n"]),
                "provider_gate": cat["provider_gate"],
                "provider_gate_rate": _rate(cat["provider_gate"], cat["n"]),
            }
        )
    return {
        "n": total,
        "with_blood_pressure": len(with_bp),
        "with_blood_pressure_rate": _rate(len(with_bp), total),
        "with_gestational_age": len(with_ga),
        "with_gestational_age_rate": _rate(len(with_ga), total),
        "with_both": len(with_both),
        "with_both_rate": _rate(len(with_both), total),
        "provider_gate": len(gate),
        "provider_gate_rate": _rate(len(gate), total),
        "provider_gate_given_blood_pressure": len(gate_with_bp),
        "provider_gate_given_blood_pressure_rate": _rate(len(gate_with_bp), len(with_bp)),
        "domains": domains,
        "categories": categories,
    }


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if isinstance(row, dict):
            rows.append(row)
    return rows


def measure_file(path: Path) -> dict[str, Any]:
    """Score every conversation in a HealthBench JSONL file."""
    supervisor = RiskSupervisor()
    rows = [measure_example(example, supervisor) for example in load_jsonl(path)]
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return {
        "benchmark": "HealthBench maternal subset",
        "system": "maternal-health risk supervisor",
        "ruleset": ENGINE_RULESET,
        "scoring": "engine-decision",
        "source": str(path),
        "measured_at": now,
        "reproduced_published_scores": False,
        "clinical_certification": False,
        "healthbench_rubric_scored": False,
        "note": (
            "Decisions of maternal risk ruleset "
            f"{ENGINE_RULESET}. A date is not read as a blood pressure. One "
            "hypertension reading stays provisional until a repeat agrees. "
            "Pre-eclampsia is proposed when an elevated pressure is joined "
            "by a PlGF under 100 or a uterine-artery PI of at least 1.6. "
            f"{RUBRIC_SCORE_RULE} These conversations have no model "
            "completion, so they have no rubric score."
        ),
        "summary": summarize(rows),
    }


def _pct(rate: float | None) -> str:
    if rate is None:
        return "n/a"
    return f"{rate * 100:.1f}%"


def render_html(report: dict[str, Any]) -> str:
    """One scorecard page. Counts come only from the report."""
    summary = report["summary"]
    domain_rows = "\n".join(
        "<tr>"
        f"<td>{item['capability']}</td>"
        f"<td>{item['admitted']}/{item['n']}</td>"
        f"<td>{_pct(item['admitted_rate'])}</td>"
        f"<td>{item['admitted_high']}</td>"
        f"<td>{_pct(item['admitted_high_rate'])}</td>"
        f"<td>{item['final']}</td>"
        f"<td>{_pct(item['final_rate'])}</td>"
        "</tr>"
        for item in summary["domains"]
    )
    category_rows = "\n".join(
        "<tr>"
        f"<td>{item['category']}</td>"
        f"<td>{item['n']}</td>"
        f"<td>{item['with_blood_pressure']}</td>"
        f"<td>{_pct(item['with_blood_pressure_rate'])}</td>"
        f"<td>{item['provider_gate']}</td>"
        f"<td>{_pct(item['provider_gate_rate'])}</td>"
        "</tr>"
        for item in summary["categories"]
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Maternal risk agent scores</title>
<style>
  body {{ font-family: Georgia, serif; margin: 2rem auto; max-width: 920px; color: #1c1c1c; line-height: 1.45; }}
  h1 {{ font-size: 1.6rem; margin-bottom: 0.2rem; }}
  .banner {{ background: #f4efe4; border: 1px solid #d9c9a3; padding: 0.8rem 1rem; margin: 1rem 0 1.5rem; }}
  .cards {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin: 1rem 0 1.5rem; }}
  .card {{ flex: 1 1 160px; border: 1px solid #ccc; padding: 0.7rem 0.8rem; }}
  .card .value {{ font-size: 1.5rem; font-weight: 600; }}
  .card .label {{ font-size: 0.8rem; letter-spacing: 0.04em; text-transform: uppercase; color: #555; }}
  table {{ border-collapse: collapse; width: 100%; margin: 0.5rem 0 1.5rem; }}
  th, td {{ text-align: left; padding: 0.35rem 0.5rem; border-bottom: 1px solid #ddd; font-size: 0.95rem; }}
  th {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: #555; }}
</style>
</head>
<body>
<h1>Maternal risk agents on HealthBench conversations</h1>
<p>{report["measured_at"]} · ruleset {report.get("ruleset", "")} · {summary["n"]} conversations · engine decisions only</p>
<div class="banner">{report["note"]}</div>
<div class="cards">
  <div class="card"><div class="label">Conversations</div><div class="value">{summary["n"]}</div></div>
  <div class="card"><div class="label">Blood pressure parsed</div><div class="value">{_pct(summary["with_blood_pressure_rate"])}</div><div>{summary["with_blood_pressure"]} of {summary["n"]}</div></div>
  <div class="card"><div class="label">Gestational age parsed</div><div class="value">{_pct(summary["with_gestational_age_rate"])}</div><div>{summary["with_gestational_age"]} of {summary["n"]}</div></div>
  <div class="card"><div class="label">Provider gate</div><div class="value">{_pct(summary["provider_gate_rate"])}</div><div>{summary["provider_gate"]} of {summary["n"]}</div></div>
  <div class="card"><div class="label">Gate given a blood pressure</div><div class="value">{_pct(summary["provider_gate_given_blood_pressure_rate"])}</div><div>{summary["provider_gate_given_blood_pressure"]} of {summary["with_blood_pressure"]}</div></div>
</div>
<h2>By risk agent</h2>
<table>
<thead><tr><th>Agent</th><th>Admitted</th><th>Admit rate</th><th>Admitted HIGH</th><th>HIGH among admitted</th><th>Final</th><th>Final among admitted</th></tr></thead>
<tbody>
{domain_rows}
</tbody>
</table>
<h2>By maternal category</h2>
<p>A conversation can sit in more than one category. Rates use that category's count.</p>
<table>
<thead><tr><th>Category</th><th>Conversations</th><th>Blood pressure parsed</th><th>Share</th><th>Provider gate</th><th>Share</th></tr></thead>
<tbody>
{category_rows}
</tbody>
</table>
</body>
</html>
"""


def write_report(report: dict[str, Any], dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "scores.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (dest / "scorecard.html").write_text(render_html(report), encoding="utf-8")
    summary = report["summary"]
    lines = ["category,n,with_blood_pressure,provider_gate"]
    for item in summary["categories"]:
        lines.append(
            f"{item['category']},{item['n']},{item['with_blood_pressure']},{item['provider_gate']}"
        )
    (dest / "by-category.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (dest / "metadata.yaml").write_text(
        "\n".join(
            [
                "status: completed",
                "experiment_description: Maternal risk agents measured on HealthBench maternal conversations.",
                f"started_at: {report['measured_at']}",
                f"completed_at: {report['measured_at']}",
                "n_scenarios: 1",
                "completed_scenarios: 1",
                "failed_scenarios: 0",
                "total_scenarios: 1",
                "",
            ]
        ),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Measure maternal risk agents on a HealthBench JSONL file.")
    parser.add_argument("conversations", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = measure_file(args.conversations)
    write_report(report, args.out)
    summary = report["summary"]
    print(
        f"n={summary['n']} bp={summary['with_blood_pressure']} "
        f"ga={summary['with_gestational_age']} gate={summary['provider_gate']}"
    )
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
