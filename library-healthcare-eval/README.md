<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# Healthcare evaluation

MAS-Lab is the experiment runner. Published medical benchmarks stay the
baseline, and computable healthcare standards are the measurement authority
once they are wired. This library is the adapter layer between those
benchmarks and a MAS-Lab dataset.

The path is model benchmarking, then agent benchmarking, then multi-agent
benchmarking, then clinical workflow validation, then healthcare quality
measurement.

## What is in this library

The MedAgentBench adapter. It reads a MedAgentBench task file (`id`,
`instruction`, `context`, `sol`, `eval_MRN`) and writes a MAS-Lab Dataset
the benchmark utilities already load.

MedAgentBench success is a FHIR transaction graded by the benchmark's own
`refsol` function, selected from the task id prefix (`task1`, `task3`, and
so on). The adapter keeps those fields on every item:

| MedAgentBench field | MAS-Lab location |
| --- | --- |
| `id` | item `id`, and `task_family` from the prefix |
| `instruction`, `context` | `inputs.user`, and again under `expectations.details` |
| `sol` | `expectations.ground_truth` and `expectations.details.sol` |
| `eval_MRN` | `expectations.details.eval_MRN` |

Action tasks that ship no `sol` do not get a ground-truth string. A text
match would report success without the FHIR write the original scorer checks.

`experiments/medagentbench.yaml` is the library experiment. It has no
`application`. Binding an agent before the MedAgentBench FHIR server and
`refsol.py` are available would score the conversation instead of the
clinical transaction. `mas-lab benchmark run` therefore stops until that
binding exists.

```bash
python -m mas.library.healthcare_eval.medagentbench /path/to/test_data.json --out /path/to/dir
```

That command writes `medagentbench.yaml` and `medagentbench.items.jsonl`.
It does not download the corpus, start the FHIR server, or score a task.

The dataset checked in here is a two-task synthetic fixture
(`datasets/fixture-tasks.json`). It is not the 300-task benchmark.

## Maternal risk measurement

`experiments/maternal-risk-healthbench.yaml` is the library experiment for
the shipped maternal risk supervisor. The measurement reads the HealthBench
maternal JSONL and records the engine's own decisions under ruleset 0.2.
It does not call a model.

A HealthBench rubric score is a separate measurement, implemented in
`healthbench_rubric.example_score`. Generate a completion for each
conversation, then grade the last assistant turn against every
physician-written rubric item. The grader returns `criteria_met`. The
example score is the points of met criteria divided by the sum of the
positive point values. Negative-point items count only when the grader
marks that behavior present. The 455 maternal prompts have rubrics and no
completions, so they have no rubric score. `judge.py` in the HealthBench
checkout is the grader; this library scores grader output and leaves an
example unscored when any item has no `criteria_met`.

```bash
python -m mas.library.healthcare_eval.maternal_risk \
  /path/to/health_bench_maternal.jsonl \
  --out library-healthcare-eval/results/maternal-risk-healthbench
```

The run on 11 December 2026 wrote `scores.json`, `scorecard.html`, and
`by-category.csv` for all 455 conversations. The studio experiment page
reads that scorecard from the labs directory
`maternal-risk-healthbench`. Of those conversations, 7 had a blood pressure
the parser accepted, 46 had a gestational age it accepted, and 1 opened
the provider decision gate. That gate is a ruleset 0.2 decision.

`datasets/maternal-risk-cases.jsonl` is 30 labeled conversations, with 7
more in the holdout file. The label is the ruleset 0.2 contract for that
text. The decision hash checks that a second run produces the same
decisions.

## The deployed risk supervisor

`deployed_agent.py` sends the same conversations as text to the
risk-supervisor service (`agents_testing/risk-supervisor`, deployed by
`deploy/openshift/risk-supervisor.yaml`). Its LLM intake,
`gpt-6.3-astra-healthcare`, reads the blood pressure, gestational age, PlGF
and uterine-artery PI. A value the conversation does not state is dropped.
The ruleset 0.2 engine makes every decision. The decisions are scored as
the in-process runs score them; blood pressure and gestational age are
compared by value. The OpenAI API reports the serving model as
`gpt-6.3-astra`, and every result records both names.

```bash
oc port-forward -n iofa-infra-rtp svc/risk-supervisor 18081:8080
python -m mas.library.healthcare_eval.deployed_agent cases \
  --agent-url http://127.0.0.1:18081 \
  --out library-healthcare-eval/results/maternal-risk-cases-0.2-deployed
```

With agent build `risk-supervisor@0.2.2+0d0a8998`, the run on 17 December
2026 matched 30 of 30 labeled cases and 7 of 7 holdout cases. The intake
prompt and the grounding check were corrected after misses in both sets,
so neither set is an untouched test of the intake. The last correction
lets the intake read a gestational age given as the time of a reading
("At 27 weeks the reading was 95/60"); build 0.2-intake had matched 29 of
30. On the 455 HealthBench conversations the intake found a blood pressure
in 6 and a gestational age in 26, against 7 and 46 for the regular
expressions. The one conversation the correction added, "how to do an
elective c-section at 37 wks", asks about a procedure rather than a
patient. The rest of the difference is mostly regular-expression false
positives: postpartum intervals, vaccine schedules, and a guideline
threshold read as a reading. The intake also read gestational ages written
in Portuguese, Spanish and German. One conversation opened the provider
decision gate, as before.

Every reply carries the agent's build stamp (`agent: {name, version,
commit}`), and the `score_maternal_risk` step records it with the
requested and served model. It writes `run_characteristics` to its summary
and to the experiment's `metadata.yaml`, with the tags
`agent:<name>@<version>+<commit>`, `model:`, `served-model:`, `ruleset:`
and `labels:`.

## What this does not claim

Google's 3 December 2026 MedGemma 2 report is a reference point, not a
result from this repository. The figures below are cited from that report
and have not been reproduced here.

| Benchmark | Measurement | MedGemma 2 E4B | MedGemma 2 26B MoE |
| --- | --- | --- | --- |
| MedAgentBench | EHR task execution | 53.3% | 86.3% |
| MedCalc-Bench-Verified | Clinical calculation accuracy | 59.1% | 72.8% |
| AgentEHR | EHR retrieval and reasoning, F1 | 27.7% | 30.7% |
| ClinSeek-Bench | Clinical evidence grounding | 44.0% | 49.1% |

The original MedAgentBench paper reported a best task-success rate of
69.67%. That number and Google's 86.3% are comparable only after the
evaluation configuration is reproduced. This adapter has not been executed
against the FHIR environment, and those scores have not been reproduced.

The architecture, the eight measurement domains, the scenario matrix that
isolates Internet of Cognition coordination, and the proposed scorecard
weights are designs. The weights are not an industry standard. Patient
safety and authorization stay pass/fail gates, separate from any later
aggregate. A benchmark pass is not clinical certification and is not
evidence of improved patient outcomes.

## Next

A reusable evaluation pipeline that runs FHIR validation and CQL. It is not
in this library yet. Until it is, MedAgentBench items name
`medagentbench-refsol` as their scorer and set `reproduced` to false.

## Test

```bash
uv run pytest library-healthcare-eval/tests -q
```
