<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# Maternal-health library

The Belmont maternal-health Risk Supervisor, ported from the ADK agent in
`demand-data-services/agents/risk-supervisor`.

The supervisor is a deterministic contract orchestrator. It makes no LLM calls.
For a clinical event it works out the affected risk domains, runs the pre-eclampsia,
hypertension and cardiovascular risk agents through a Contract Enforcement Point,
reconciles the admitted results and opens a Provider Decision Gate when a change to
HIGH is proposed. It holds no authority to change a classification or notify a
patient. The risk agents' clinical reasoning is a placeholder heuristic.

| Item | Ref | What it is |
| --- | --- | --- |
| Tool | `maternal-health:assess-maternal-risk` | Runs one event through the engine and returns the rendered summary and the wire result |
| App | `maternal-health:risk-supervisor` | One agent that turns a clinical note into the tool call and reports the result without overriding it |

The engine lives in `src/mas/library/maternal_health/engine/` (`contracts/`,
`agents/`, `supervisor.py`). Only the agent that calls the tool is probabilistic;
every admission decision is made by the engine.

## Run

```bash
mas-ctl run-mas library-maternal-health/apps/risk-supervisor/mas.yaml -q \
  "New BP reading for Patient/1234 (Observation/9876): 162/108 at 31w4d. Assess risk."
```

## Test

```bash
uv run pytest library-maternal-health/tests -q
```

## Not ported

- The ADK wrapper (`app/agent.py`, `fast_api_app.py`), the A2A server and the
  Agent Engine adapter. mas-lab runs the app and exposes it over A2A itself.
- The AGNTCY observe-sdk wiring (`observe_setup.py`) and the bundled
  telemetry-hub stack. mas-lab traces runs with `library-telemetry` and scores
  them with `library-eval`.
