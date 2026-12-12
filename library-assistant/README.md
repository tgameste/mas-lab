<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# Assistant library

The mas-lab AI Assistant. It answers questions about the project and drives workflows
against it. The UI's assistant panel and AI Canvas talk to it through the controller's
`/api/assistant/*` routes; the workflow engine lives in the controller
(`mas.lab.controller.assistant`).

| Item | Ref | What it is |
| --- | --- | --- |
| App | `assistant:lab-assistant` | The chat agent (`lab-assistant`) and the tool-less `summarizer` that writes workflow summaries |
| Tool | `assistant:project-query` | Read-only project lookups, run immediately |
| Tool | `assistant:list-workflows` | The workflow catalog and the actions a step may call |
| Tool | `assistant:start-workflow` | Start a catalog workflow, or an ad-hoc one from steps |
| Tool | `assistant:workflow-status` | Follow a run |

The tools only work inside the controller (the lab UI), where the engine runs.

## Workflows

A workflow is a YAML file in any library's `workflows/` folder:

```yaml
name: run-app
title: Run an app
description: Validate an app, run it once you approve, and summarise the answer.
command: /run                 # typed in the assistant's prompt box
requires: [library, app]      # taken from the page the user is on
inputs:
  - name: query
    required: true
steps:
  - id: validate
    title: Validate the app
    kind: action              # action | ask | navigate | approval
    action: validate-app
    with: {library: "{{ inputs.library }}", app: "{{ inputs.app }}"}
  - id: run
    title: Run the app
    kind: action
    action: run-app           # runs something, so it waits for approval
    with: {library: "{{ inputs.library }}", app: "{{ inputs.app }}", query: "{{ inputs.query }}"}
  - id: summary
    title: Summarise
    kind: ask
    prompt: "Summarise: {{ steps.run.output }}"
```

- **Step kinds:** `action` calls a controller action, `ask` asks the summarizer, `navigate`
  opens a UI path, and `approval` waits for a person.
- **Actions** (`GET /api/assistant/workflows` lists them): `list-libraries`, `list-apps`,
  `get-app`, `list-tools`, `list-experiments`, `validate-app`, `get-job`, and the two that
  run something and therefore always wait for approval: `run-app` and `run-experiment`.
- **Templates:** `{{ inputs.x }}`, `{{ context.x }}` and `{{ steps.<id>.output.<path> }}`.
  Nothing is evaluated; a missing value fails the step.
- **Ad-hoc workflows** use the same steps and checks; the assistant composes one when no
  catalog workflow fits.

Shipped workflows: `/review` (app review), `/run` (run an app), `/tour` (library tour),
`/experiment` (run an experiment), `/overview` (project overview).

## Test

```bash
uv run pytest library-assistant/tests lab/components/controller/tests/test_assistant_*.py -q
```
