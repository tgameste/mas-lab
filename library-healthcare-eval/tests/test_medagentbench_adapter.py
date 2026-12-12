# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""The MedAgentBench adapter preserves scoring inputs and does not grade tasks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from mas.library.healthcare_eval.medagentbench import (
    SCORING,
    TaskError,
    adapt_task,
    load_tasks,
    write_dataset,
)

LIBRARY = Path(__file__).resolve().parents[1]
FIXTURE = LIBRARY / "datasets" / "fixture-tasks.json"
EXPERIMENT = LIBRARY / "experiments" / "medagentbench.yaml"


def test_query_task_keeps_sol_for_the_original_scorer():
    item = adapt_task(
        {
            "id": "task1_1",
            "instruction": "Find the record number.",
            "context": "",
            "sol": ["SYNTH-1"],
            "eval_MRN": "SYNTH-1",
        }
    )
    details = item["expectations"]["details"]
    assert item["inputs"]["user"] == "Find the record number."
    assert item["expectations"]["ground_truth"] == ["SYNTH-1"]
    assert details["sol"] == ["SYNTH-1"]
    assert details["eval_MRN"] == "SYNTH-1"
    assert details["context"] == ""
    assert details["task_family"] == "task1"
    assert details["scoring"] == SCORING
    assert details["fhir_environment_required"] is True
    assert details["reproduced"] is False


def test_action_task_has_no_string_answer_to_match():
    item = adapt_task(
        {
            "id": "task3_1",
            "instruction": "Record the reading.",
            "context": "Flowsheet BP.",
            "eval_MRN": "SYNTH-2",
        }
    )
    assert "ground_truth" not in item["expectations"]
    assert "sol" not in item["expectations"]["details"]
    assert item["inputs"]["user"] == "Record the reading.\n\nFlowsheet BP."
    assert item["category"] == "task3"
    assert item["expectations"]["details"]["instruction"] == "Record the reading."
    assert item["expectations"]["details"]["context"] == "Flowsheet BP."


def test_unknown_source_fields_are_kept():
    item = adapt_task(
        {
            "id": "task2_4",
            "instruction": "Look up the lab.",
            "note": "kept",
        }
    )
    assert item["expectations"]["details"]["source_fields"] == {"note": "kept"}


def test_missing_instruction_is_rejected():
    with pytest.raises(TaskError, match="instruction"):
        adapt_task({"id": "task1_9", "instruction": "  "})


def test_duplicate_ids_are_rejected(tmp_path: Path):
    path = tmp_path / "tasks.json"
    path.write_text(
        json.dumps(
            [
                {"id": "task1_1", "instruction": "one"},
                {"id": "task1_1", "instruction": "two"},
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(TaskError, match="duplicate"):
        write_dataset(path, tmp_path / "out")


def test_write_dataset_emits_envelope_jsonl_and_does_not_score(tmp_path: Path):
    manifest = write_dataset(FIXTURE, tmp_path)
    doc = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    assert doc["kind"] == "Dataset"
    assert doc["metadata"]["name"] == "medagentbench"
    assert "does not execute" in doc["metadata"]["description"]
    rows = [
        json.loads(line)
        for line in (tmp_path / "medagentbench.items.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [row["id"] for row in rows] == ["task1_fixture", "task3_fixture"]
    assert rows[0]["expectations"]["ground_truth"] == ["SYNTH-MRN-1"]
    assert "ground_truth" not in rows[1]["expectations"]
    assert load_tasks(FIXTURE)[1]["id"] == "task3_fixture"


def test_checked_in_experiment_is_unbound_and_not_a_reproduction():
    doc = yaml.safe_load(EXPERIMENT.read_text(encoding="utf-8"))
    experiment = doc["experiment"]
    assert "application" not in experiment
    assert experiment["metadata"]["executed"] is False
    assert experiment["metadata"]["scores_reproduced"] is False
    assert experiment["metadata"]["clinical_certification"] is False
    assert experiment["metadata"]["scoring"] == SCORING
    assert experiment["dataset"]["path"] == "../datasets/medagentbench.yaml"
    dataset = yaml.safe_load((LIBRARY / "datasets" / "medagentbench.yaml").read_text(encoding="utf-8"))
    assert dataset["spec"]["path"] == "fixture.items.jsonl"
    items = [
        json.loads(line)
        for line in (LIBRARY / "datasets" / "fixture.items.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [item["id"] for item in items] == ["task1_fixture", "task3_fixture"]
