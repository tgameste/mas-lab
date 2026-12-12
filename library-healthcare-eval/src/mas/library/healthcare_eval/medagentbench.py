# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""MedAgentBench tasks as MAS-Lab dataset items.

MedAgentBench scores an agent by what it does against a FHIR server, using the
benchmark's own reference solutions (``refsol``, dispatched by task family).
This adapter keeps ``instruction``, ``context``, ``sol``, ``eval_MRN`` and the
task family on every item so that scorer can still be applied.

It does not call a model, start the FHIR server, grade a task, or treat a
dataset row as evidence of clinical performance.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

SCORING = "medagentbench-refsol"

_KEPT = ("id", "instruction", "context", "sol", "eval_MRN")


class TaskError(ValueError):
    """A MedAgentBench task is missing a field the adapter must preserve."""


def load_tasks(path: Path) -> list[dict[str, Any]]:
    """Load a MedAgentBench JSON array or a JSONL file of task objects."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".jsonl":
        rows: list[dict[str, Any]] = []
        for line_no, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise TaskError(f"{path}:{line_no} is not a task object")
            rows.append(row)
        return rows
    data = json.loads(text)
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise TaskError(f"{path} must be a JSON array of task objects, or JSONL")
    return data


def adapt_task(task: Mapping[str, Any]) -> dict[str, Any]:
    """Translate one MedAgentBench task into one MAS-Lab dataset item.

    Query tasks that carry ``sol`` also set ``expectations.ground_truth`` to
    that list. Action tasks often have no ``sol``; they do not receive a
    ground-truth answer, because success is a FHIR transaction checked by
    ``refsol``, not a string match.
    """
    if not isinstance(task, Mapping):
        raise TaskError("task must be an object")
    task_id = str(task.get("id") or "").strip()
    if not task_id:
        raise TaskError("task is missing id")
    instruction = task.get("instruction")
    if not isinstance(instruction, str) or not instruction.strip():
        raise TaskError(f"{task_id}: instruction must be a non-empty string")
    context = task.get("context", "")
    if not isinstance(context, str):
        raise TaskError(f"{task_id}: context must be a string")
    if "sol" in task and not isinstance(task.get("sol"), list):
        raise TaskError(f"{task_id}: sol must be a list when present")
    eval_mrn = task.get("eval_MRN")
    if eval_mrn is not None and not isinstance(eval_mrn, str):
        raise TaskError(f"{task_id}: eval_MRN must be a string when present")

    family = task_id.split("_", 1)[0]
    user = instruction if not context.strip() else f"{instruction}\n\n{context}"
    details: dict[str, Any] = {
        "benchmark": "MedAgentBench",
        "scoring": SCORING,
        "instruction": instruction,
        "context": context,
        "eval_MRN": eval_mrn,
        "task_family": family,
        "fhir_environment_required": True,
        "reproduced": False,
    }
    if "sol" in task:
        details["sol"] = list(task["sol"])
    extra = {key: task[key] for key in task if key not in _KEPT}
    if extra:
        details["source_fields"] = extra

    expectations: dict[str, Any] = {"details": details}
    if "sol" in task:
        expectations["ground_truth"] = list(task["sol"])
    return {
        "id": task_id,
        "category": family,
        "tags": [
            "benchmark:medagentbench",
            f"task-family:{family}",
            "scoring:medagentbench-refsol",
        ],
        "inputs": {"user": user},
        "expectations": expectations,
    }


def adapt_tasks(tasks: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Translate tasks in order. Duplicate ids are an error."""
    items = [adapt_task(task) for task in tasks]
    seen: set[str] = set()
    for item in items:
        if item["id"] in seen:
            raise TaskError(f"duplicate task id {item['id']}")
        seen.add(item["id"])
    return items


def write_dataset(tasks_path: Path, dest_dir: Path) -> Path:
    """Write a MAS-Lab Dataset YAML and an envelope JSONL sidecar.

    The sidecar is what ``spec.path`` loads. Official MedAgentBench rows are
    written only where the caller points ``dest_dir``; this function does not
    fetch the corpus or score it.
    """
    items = adapt_tasks(load_tasks(tasks_path))
    dest_dir.mkdir(parents=True, exist_ok=True)
    sidecar = dest_dir / "medagentbench.items.jsonl"
    sidecar.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
        encoding="utf-8",
    )
    manifest = dest_dir / "medagentbench.yaml"
    manifest.write_text(_dataset_yaml(len(items), tasks_path), encoding="utf-8")
    return manifest


def _dataset_yaml(count: int, tasks_path: Path) -> str:
    source = json.dumps(str(tasks_path))
    return f"""#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
apiVersion: lab/v1
kind: Dataset
metadata:
  name: medagentbench
  description: >
    {count} MedAgentBench tasks adapted from {source}. Each item keeps
    instruction, context, sol and eval_MRN for the original refsol scorer.
    Loading this file does not execute the FHIR environment or reproduce
    published scores.
spec:
  path: medagentbench.items.jsonl
"""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Write a MAS-Lab dataset from a MedAgentBench task file. "
            "Does not run the benchmark or score tasks."
        )
    )
    parser.add_argument("tasks", type=Path, help="MedAgentBench JSON array or JSONL")
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Directory for medagentbench.yaml and medagentbench.items.jsonl",
    )
    args = parser.parse_args(argv)
    manifest = write_dataset(args.tasks, args.out)
    print(f"wrote {manifest}")
    print("scores were not computed; the FHIR server was not started")


if __name__ == "__main__":
    main()
