# Risk Supervisor — AGNTCY observability → Splunk

Local observability stack for the Risk Supervisor: the agent emits AGNTCY-shaped
spans and `risk_supervisor.*` governance metrics, the AGNTCY Metrics Computation
Engine (MCE) computes metrics over the recorded sessions, and both reach Splunk
Observability Cloud through the OTel collector.

```
risk-supervisor ──OTLP──▶ otel-collector-rs ──┬──▶ ClickHouse ──▶ api-layer ──▶ MCE
  (spans + governance metrics)                ├──▶ Splunk APM      (traces)
                                              └──▶ Splunk O11y     (signalfx metrics)
                                                          ▲
                        publish_mce_to_splunk.py ─────────┘
                        (reads MCE, re-emits as agent.evaluation.*)
```

## What this agent publishes, and what it deliberately does not

The Risk Supervisor is **fully deterministic — it makes no LLM calls.** That is a
design property (enforcement must not depend on a probabilistic edge, §16), and
it decides which MCE metrics are meaningful here.

**Not published:** `Groundedness`, `ResponseCompleteness`, `GoalSuccessRate` and
the other LLM-as-a-judge metrics the email-quality-critic publishes. They all read
`session.llm_spans`, which MCE builds from `.chat` spans. This agent emits none,
so those metrics can only ever return null — publishing them would put empty
charts on a dashboard, not information.

**Published instead** — MCE's *deterministic* natives, which the supervisor's real
multi-agent topology does populate:

| Metric | Value shape | Reading |
| --- | --- | --- |
| `AgentToAgentInteractions` | dict of `"a -> b"` counts | delegation path, as a *chain*: MCE walks the timestamp-ordered agent spans and pairs each with the next, so a supervisor fanning out to three agents reads `supervisor -> a`, `a -> b`, `b -> c` — not three edges out of the supervisor |
| `AgentToToolInteractions`  | dict of `"a -> b"` counts | every assessment's path through the CEP |
| `Cycles`                   | count | contiguous cycles in the agent/tool sequence |
| `ToolErrorRate`            | **percent (0-100)** | share of CEP mediations that were *rejected* |
| `GraphDeterminismScore`    | avg graph edit distance | **lower is better**; 0 = every session ran an identical graph. Needs ≥ 2 sessions |

Plus `risk_supervisor.*` governance metrics emitted live by the agent (CEP
admission rate, rejections by reason, provider decision gate, highest risk,
assessment confidence, invocation latency). These are the signals that actually
matter for a clinical-governance orchestrator and that no generic MCE metric covers.

## Span shape (and three things that are easy to get wrong)

`app/app_utils/observe_setup.py` emits, per invocation:

```
risk_supervisor.agent                      AGENT   agent_id=risk_supervisor
└── contract_enforcement_point.tool        TOOL    one per CEP mediation
    └── <agent_id>.agent                   AGENT   only when the CEP admitted
```

MCE classifies entities purely by **span-name suffix** (`.agent` / `.tool` /
`.chat`), reads an agent's name from the `agent_id` attribute and a tool's from
`ioa_observe.entity.name`. Three non-obvious requirements, all found by running
this against a live MCE rather than by reading the docs:

1. **Agent-transition events must live on the `.agent` span itself.** MCE builds
   `agent_transitions` from spans whose `Events.Attributes[0]` contains
   `agent_name`. The ioa_observe `@agent` decorator puts that event on a throwaway
   child span named `agent_start_event` — but MCE's data parser drops every span
   whose name matches no known suffix, so those child spans are filtered out
   before the transformer runs and `AgentToAgentInteractions` stays permanently
   empty. We add the event to the `.agent` span, which survives.
2. **Tool spans must set `ioa_observe.workflow.name`.** `AgentToToolInteractions`
   indexes `SpanAttributes["ioa_observe.workflow.name"]` directly — a `KeyError`,
   not a miss, if absent, which fails the whole metric.
3. **Tool spans must carry their payloads under the `traceloop.*` keys.** MCE reads
   an *agent* span's payloads from `ioa_observe.entity.input`/`.output`, but a
   *tool* span's from `traceloop.entity.input`/`.output` (`PAYLOAD_CONFIG["tool"]`);
   only the tool *name* is looked up under both. A CEP span written with the
   `ioa_observe.*` spelling alone still counts correctly in `ToolErrorRate` but
   arrives with empty input/output. We write both spellings.

A CEP **rejection** sets the tool span's status to `ERROR`, which is what MCE's
`ToolErrorRate` counts (`span.contains_error`).

## Two ways to run this

| | Backend | When |
| --- | --- | --- |
| **Local** (this file) | docker compose on your machine | iterating on the agent, offline work |
| **GKE** ([deployment/k8s](../deployment/k8s/README.md)) | `lungo-gke` in `mktg-vdc-poc-r83n` | shared/persistent backend, the deployed path |

Both run the agent the same way — only `OTLP_HTTP_ENDPOINT` and the publisher's
ports differ. The GKE setup reuses the cluster's existing ClickHouse and adds a
**dedicated** collector so the shared lungo collector (and the coffee/logistics
demo workloads behind it) are left untouched.

Note the GKE backend builds obs-api and MCE from the telemetry-hub source: the
published images are mutually incompatible in a way that silently reports
`ToolErrorRate` as 0%. See [deployment/k8s/README.md](../deployment/k8s/README.md#why-the-images-are-built-from-source).

## Setup (local)

The telemetry-hub (api-layer + MCE) is an external repo and is gitignored:

```bash
cd agents/risk-supervisor/observability
git clone https://github.com/agntcy/telemetry-hub.git telemetry-hub
cp mce.env.example mce.env
cp splunk.env.example splunk.env   # then put a real realm + INGEST token in it
```

Without a real `SPLUNK_ACCESS_TOKEN` the collector still runs and still writes to
ClickHouse; the Splunk legs just log `401 Unauthorized` and drop their batches.

Bring the stack up:

```bash
docker compose up -d --build
```

| Service | Host port | Notes |
| --- | --- | --- |
| ClickHouse HTTP | 18124 | `admin` / `admin`, local dev only |
| ClickHouse native | 19001 | |
| OTel collector | 25318 (HTTP), 25317 (gRPC) | point the agent here |
| api-layer | 18081 | |
| MCE | 18001 | `/docs` for the OpenAPI UI |

Ports and container names are deliberately distinct from
`agents/email-quality-critic/observability`, so both stacks can run at once.

## Running the agent with telemetry on

Observability is **opt-in**: it activates only when `OTLP_HTTP_ENDPOINT` is set,
and never raises. Unset, the agent behaves exactly as before.

```bash
cd agents/risk-supervisor
OTLP_HTTP_ENDPOINT=http://localhost:25318 \
  uv run uvicorn app.fast_api_app:app --host 127.0.0.1 --port 8120
```

Then drive it — any JSON clinical event, via the ADK web UI, `/run`, or A2A:

```bash
curl -s localhost:8120/run -H 'content-type: application/json' -d '{
  "appName":"app","userId":"u","sessionId":"s",
  "newMessage":{"role":"user","parts":[{"text":"{\"subject\":\"Patient/1234\",\"trigger\":\"Observation/9876\",\"triggerType\":\"new-clinical-evidence\",\"clinicalContext\":{\"gestationalAge\":\"31w4d\",\"bloodPressure\":\"162/108\"}}"}]}}'
```

`risk_supervisor.*` governance metrics flow to Splunk continuously from here. The
MCE metrics are a **batch** step — run the publisher after a set of sessions:

```bash
.venv/bin/python observability/publish_mce_to_splunk.py --since '2026-09-22 00:00:00'
```

Useful flags: `--dry-run` (compute and print, emit nothing), `--cache FILE`
(reuse a previous computation), `--metrics` (override the metric list),
`--agent-version` (stamps the `agent_version` dimension).

Expected output over a handful of sessions:

```
=== MCE results (latest run) ===
metric                          n      mean  unit
AgentToAgentInteractions        3         7  transitions (total)
                                 risk_supervisor -> preeclampsia-risk-agent: 3
                                 preeclampsia-risk-agent -> cv-risk-agent: 2
                                 cv-risk-agent -> hypertension-agent: 2
AgentToToolInteractions         1         8  transitions (total)
                                 (Agent: risk_supervisor) -> (Tool: contract_enforcement_point): 8
Cycles                          4     0.000  cycles
ToolErrorRate                   4    25.000  %
GraphDeterminismScore           1     3.167  edit_distance
```

## Dashboard

`splunk/terraform_dashboards_splunk/risk_supervisor.tf` defines the
"Risk Supervisor (AGNTCY MCE + Governance)" dashboard: contract-governance tiles,
per-risk-domain charts, the deterministic MCE section (including the reconstructed
delegation topology) and APM service health.

```bash
cd splunk/terraform_dashboards_splunk
export SFX_AUTH_TOKEN=...    # an API token, not the ingest token
terraform init && terraform apply
```

## Verifying without Splunk

Everything except the final Splunk hop can be checked against the local
ClickHouse:

```bash
CH="http://localhost:18124/?user=admin&password=admin"

# span shape MCE keys on
curl -s "$CH" --data-binary "SELECT SpanName, count() FROM default.otel_traces GROUP BY SpanName FORMAT PrettyCompact"

# the agent_name events that drive AgentToAgentInteractions
curl -s "$CH" --data-binary "SELECT SpanName, Events.Attributes[1]['agent_name'] FROM default.otel_traces WHERE length(Events.Attributes) > 0 FORMAT PrettyCompact"

# governance metrics
curl -s "$CH" --data-binary "SELECT MetricName, sum(Value) FROM default.otel_metrics_sum WHERE startsWith(MetricName,'risk_supervisor') GROUP BY MetricName FORMAT PrettyCompact"

# republished MCE results
curl -s "$CH" --data-binary "SELECT MetricName, Attributes['metric_name'], Value FROM default.otel_metrics_gauge WHERE startsWith(MetricName,'agent.evaluation') FORMAT PrettyCompact"
```

Splunk delivery failures are visible in `docker logs otel-collector-rs` (a bad
token shows as `401 Unauthorized` from the `signalfx` / `otlp_http/splunk`
exporters).
