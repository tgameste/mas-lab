#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Pipeline step that scores maternal risk replies from a MAS-Lab run.

Each run's last ``user_response`` event is the agent's reply. Its JSON block
carries the decisions and the values the intake read. For the labeled sets
the step scores agreement with ruleset 0.2 exactly as ``deployed_agent`` does;
for HealthBench it counts decisions as ``maternal_risk.summarize`` does.

.. code-block:: yaml

    post:
      - name: score-maternal-risk
        type: score_maternal_risk
        config:
          labels: cases        # cases | holdout | healthbench
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mas.lab.benchmark.pipeline import PipelineStep, StepOutput, register_step_type
from mas.lab.benchmark.pipeline.artifact_paths import resolve_step_artifact_path, resolve_step_input_path
from mas.library.healthcare_eval import deployed_agent, maternal_cases
from mas.library.healthcare_eval.maternal_risk import ENGINE_RULESET, summarize

if TYPE_CHECKING:
    from mas.lab.benchmark.pipeline import ExecutionContext

logger = logging.getLogger(__name__)


def last_reply(run_dir: Path) -> str | None:
    """The content of the run's last ``user_response`` event."""
    from mas.lab.benchmark.cache.trace_store import resolve_run_events_path

    path = resolve_run_events_path(run_dir)
    if path is None:
        return None
    reply = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("kind") == "user_response" and isinstance(event.get("content"), str):
            reply = event["content"]
    return reply


TAG_PREFIXES = ("agent:", "model:", "served-model:", "ruleset:", "labels:")


def agent_label(agent: dict[str, Any]) -> str:
    """``name@version+commit`` for one reply's build stamp; empty without a stamp."""
    if not agent.get("name"):
        return ""
    label = f"{agent['name']}@{agent.get('version') or 'unknown'}"
    commit = str(agent.get("commit") or "")
    return f"{label}+{commit[:8]}" if commit else label


def run_characteristics(rows: list[dict[str, Any]], labels: str) -> dict[str, Any]:
    """What ran: agent builds, models, items, runs and when the runs were scored."""
    agents: dict[str, int] = {}
    for row in rows:
        label = agent_label(row.get("agent") or {}) or "unstamped"
        agents[label] = agents.get(label, 0) + 1
    usage = deployed_agent._usage(rows)
    return {
        "labels": labels,
        "ruleset": ENGINE_RULESET,
        "scenarios": sorted({row["scenario"] for row in rows}),
        "items": len({row["id"] for row in rows}),
        "runs": len(rows),
        "agents": agents,
        "requested_models": usage["requested_models"],
        "served_models": usage["served_models"],
        "total_tokens": usage["total_tokens"],
        "not_assessed": usage["not_assessed"],
        "scored_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def run_tags(characteristics: dict[str, Any]) -> list[str]:
    """Version-stamp tags: the agent build, the requested and served model, the ruleset."""
    tags = [f"agent:{label}" for label in characteristics["agents"] if label != "unstamped"]
    tags += [f"model:{name}" for name in characteristics["requested_models"]] or ["model:none"]
    tags += [f"served-model:{name}" for name in characteristics["served_models"]]
    tags += [f"ruleset:{characteristics['ruleset']}", f"labels:{characteristics['labels']}"]
    return sorted(set(tags))


def stamp_metadata(output_dir: Path, characteristics: dict[str, Any], tags: list[str]) -> None:
    """Record the run characteristics and tags in the experiment's ``metadata.yaml``.

    The stamp tags replace the previous run's; other tags are kept.
    """
    from mas.lab.benchmark.metadata import BenchmarkMetadata

    path = output_dir / "metadata.yaml"
    if not path.is_file():
        return
    meta = BenchmarkMetadata.from_yaml(path)
    kept = [tag for tag in meta.tags or [] if not tag.startswith(TAG_PREFIXES)]
    meta.tags = kept + tags
    meta.metadata["run_characteristics"] = characteristics
    meta.to_yaml(path)


def score_run(item_id: str, reply: str | None, cases: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """One scored row for one run. ``cases`` is None for unlabeled sets."""
    example = {"prompt_id": item_id, "example_tags": []}
    try:
        payload = deployed_agent.payload_from_text(reply or "")
    except (deployed_agent.AgentError, ValueError) as exc:
        row = deployed_agent._failed_row(example, f"{type(exc).__name__}: {exc}")
    else:
        row = deployed_agent.row_from_payload(example, payload)
    if cases is not None:
        case = cases.get(item_id)
        row["mismatches"] = deployed_agent.case_mismatches(case, row) if case else ["no label for this item"]
        row["matched"] = not row["mismatches"]
    return row


class ScoreMaternalRiskStep(PipelineStep):
    """Score maternal risk replies against ruleset 0.2 labels, or count decisions."""

    type = "score_maternal_risk"

    async def execute(self, ctx: ExecutionContext) -> StepOutput:
        cfg = self.config
        labels = str(cfg.get("labels") or "cases")
        cases = None
        if labels in ("cases", "holdout"):
            chosen = maternal_cases.CASES if labels == "cases" else maternal_cases.HOLDOUT
            cases = {case["prompt_id"]: case for case in chosen}
        runs_dir = resolve_step_input_path(ctx, self.name, cfg, "runs_dir", ".")
        rows = []
        for run_dir in sorted(Path(runs_dir).glob("*/item*/r*")):
            if not run_dir.is_dir():
                continue
            item_id = run_dir.parent.name.removeprefix("item")
            row = score_run(item_id, last_reply(run_dir), cases)
            row["scenario"] = run_dir.parent.parent.name
            row["run"] = run_dir.name
            rows.append(row)

        characteristics = run_characteristics(rows, labels)
        tags = run_tags(characteristics)
        summary: dict[str, Any] = {"labels": labels, "ruleset": ENGINE_RULESET, "runs": len(rows)}
        summary["intake"] = deployed_agent._usage(rows)
        summary["run_characteristics"] = characteristics
        summary["tags"] = tags
        if cases is not None:
            matched = sum(1 for row in rows if row["matched"])
            summary.update(matched=matched, matched_rate=matched / len(rows) if rows else None)
        else:
            summary["decisions"] = summarize(rows)

        runs_csv = resolve_step_artifact_path(
            ctx, None, self.name, "maternal_risk_runs.csv", cfg,
            key="output_runs", default_subdir="results", name_keys=(), mkdir=True,
        )
        with Path(runs_csv).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                ["scenario", "item_id", "run", "agent", "model", "assessed", "highest_risk", "provider_gate",
                 "blood_pressure", "gestational_age", "matched", "mismatches", "error"]
            )
            for row in rows:
                writer.writerow(
                    [row["scenario"], row["id"], row["run"], agent_label(row.get("agent") or {}),
                     (row.get("intake") or {}).get("model") or "", row["assessed"], row["highest_risk"],
                     row["provider_decision_required"], row["blood_pressure"], row["gestational_age"],
                     row.get("matched", ""), "; ".join(row.get("mismatches") or []), row["error"] or ""]
                )
        summary_json = resolve_step_artifact_path(
            ctx, None, self.name, "maternal_risk_summary.json", cfg,
            key="output_summary", default_subdir="results", name_keys=(), mkdir=True,
        )
        Path(summary_json).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        stamp_metadata(Path(ctx.output_dir), characteristics, tags)
        logger.info("%s: scored %d runs (%s)", self.name, len(rows), labels)
        return StepOutput(data={"summary": summary}, files=[runs_csv, summary_json], metadata=summary)


register_step_type("score_maternal_risk", ScoreMaternalRiskStep)
