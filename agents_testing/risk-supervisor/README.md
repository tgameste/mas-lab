# Risk Supervisor — Belmont Maternal Health MAS

A contract-orchestrated multi-agent system implementing the **Maternal Health
Agent Contract** from `belmont-agent-spec-and-validation.docx`. Agents reason
freely inside their boundary but may only cooperate through deterministic,
machine-verifiable contracts enforced at every boundary by a **Contract
Enforcement Point (CEP)**.

> **Milestone status.** This iteration lands the *message and contract* plumbing
> end-to-end. Agent clinical reasoning is intentionally a placeholder — the
> hypertension agent especially is a stub — so the contract control plane can be
> proven first.

## Architecture

```
              AGENTIC / PROBABILISTIC LAYER
                    Risk Supervisor  (app/supervisor.py)
                          │  discover → request per domain
        ┌─────────────────┼──────────────────┐
        ▼                 ▼                   ▼
   Preeclampsia        CV Risk           Hypertension     (app/agents/*)
════════════════════ TRUST BOUNDARY ════════════════════
              DETERMINISTIC CONTROL PLANE
        Contract Enforcement Point  (app/contracts/enforcement.py)
   schema → FHIR → semantic → policy(authority + invariants) → attest
                          │
                          ▼
                 Provider HITL Gate  (proposal only; never executed)
```

The whole `app/contracts/` package is framework-agnostic (pydantic only) so the
governance layer is testable in isolation — no agent framework touches
enforcement.

## Contract layers → spec mapping

| Module | Spec | Responsibility |
|---|---|---|
| `contracts/messages.py` | §§3, 6, 8, 10 | Canonical request/response + protocol messages (strict, camelCase wire) |
| `contracts/capability.py` | §§4, 5, 11 | Capability, **authority** (separate from capability), applicability, delegation |
| `contracts/authority.py` | §5 | Default-deny Principal·Action·Resource·Context engine (Cedar/OPA-shaped) |
| `contracts/invariants.py` | §7 | Executable MH-001 … MH-008 |
| `contracts/state_machine.py` | §9 | Guarded `LOW → PROPOSED_HIGH → HIGH/REJECTED` (agent vs provider-gated) |
| `contracts/validation.py` | §3 | Layered validator, short-circuits at first failing layer |
| `contracts/attestation.py` | §12 | Output attestation + single end-to-end trace ledger |
| `contracts/enforcement.py` | §13 | The CEP: request gate → dispatch → response gate |
| `supervisor.py` | §15 | Contract orchestrator (discover → assess via CEP → reconcile → HITL) |
| `agent.py` | — | ADK `root_agent` / `App` adapter |

### The two rules to remember

- **Capability ≠ authority (§5).** The hypertension agent detects HIGH risk but
  has `mayRecommendClassification=false`, so the contract layer strips any
  recommendation. Capability says what it *can* do; authority says what it *may*.
- **No agent executes a change (§9, MH-001).** Agents only ever *propose*
  `LOW → PROPOSED_HIGH`. The supervisor itself is forbidden to change
  classification — only an authenticated provider resolves the gate.

## Run

```bash
uv sync
uv run pytest -q                 # contract pipeline end-to-end
uv run adk web                   # serve the ADK agent locally (adk run / adk web)

# ADK dev UI/API + A2A surface on one server (in-memory session/artifact):
PORT=8120 uv run uvicorn app.fast_api_app:app --host 127.0.0.1 --port 8120
```

Send the agent a clinical event:

```json
{
  "subject": "Patient/1234",
  "trigger": "Observation/9876",
  "triggerType": "new-clinical-evidence",
  "clinicalContext": {"gestationalAge": "31w4d", "bloodPressure": "162/108"},
  "currentState": "LOW"
}
```

The supervisor fans the event out to every affected domain through the CEP,
reconciles the admitted results, and returns a rendered summary plus the
machine-readable synthesis (per-domain assessments, attestations, and the
Provider Decision Gate).

### A2A (Agent2Agent)

`app/fast_api_app.py` attaches an A2A surface (`app/app_utils/a2a.py`) in a
FastAPI `lifespan`, so the same server exposes the ADK routes *and* A2A. A2A
calls flow through the same Runner as `/run`, so the CEP governs both paths.
Override the advertised base URL with `APP_URL` when fronted by a gateway.

```bash
# Agent card (discovery)
curl http://127.0.0.1:8120/a2a/app/.well-known/agent-card.json

# Invoke (JSON-RPC message/send); the text part is the clinical-event JSON
curl -X POST http://127.0.0.1:8120/a2a/app -H 'Content-Type: application/json' -d '{
  "jsonrpc":"2.0","id":"req-1","method":"message/send",
  "params":{"message":{"role":"user","messageId":"msg-1","parts":[
    {"kind":"text","text":"{\"subject\":\"Patient/1234\",\"trigger\":\"Observation/9876\",\"clinicalContext\":{\"bloodPressure\":\"162/108\"},\"currentState\":\"LOW\"}"}
  ]}}}'
```

The AGNTCY Directory record (OASF 1.0.0) advertises the Agent Runtime A2A
surface via an `integration/a2a` module whose agent card `url` is
`https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/projects/689632009240/locations/us-central1/reasoningEngines/6727266786791653376/api/a2a/app`.
Local development still uses `http://127.0.0.1:8120/a2a/app`.

## Observability (AGNTCY MCE → Splunk)

Opt-in and local-only: set `OTLP_HTTP_ENDPOINT` and the agent emits AGNTCY-shaped
spans plus `risk_supervisor.*` governance metrics. Unset, nothing changes — the
telemetry path is inert and never raises, so it cannot perturb an enforcement
decision.

```bash
cd observability && docker compose up -d --build     # collector + ClickHouse + MCE
OTLP_HTTP_ENDPOINT=http://localhost:25318 uv run uvicorn app.fast_api_app:app --port 8120
# ... drive some clinical events, then publish the MCE results:
.venv/bin/python observability/publish_mce_to_splunk.py --since '2026-09-22 00:00:00'
```

Because the supervisor is **fully deterministic** (no LLM calls), the MCE metrics
published are the *deterministic natives* over its real agent topology —
`AgentToAgentInteractions`, `AgentToToolInteractions`, `Cycles`, `ToolErrorRate`
(CEP rejection rate) and `GraphDeterminismScore` — not the LLM-as-a-judge grades
the email-quality-critic publishes, which need `.chat` spans this agent never
emits. Alongside them the agent emits CEP admission rate, rejections by reason,
provider-gate rate, highest risk, assessment confidence and invocation latency.

The telemetry backend runs either locally (docker compose) or in the
`lungo-gke` cluster — see [deployment/k8s/README.md](deployment/k8s/README.md)
for the GKE path, which reuses the cluster's ClickHouse and adds a dedicated
collector so the shared lungo collector stays untouched.

Dashboard: `splunk/terraform_dashboards_splunk/risk_supervisor.tf`.
Full details, span shape and verification queries: [observability/README.md](observability/README.md).

## What's deferred

- Real clinical models (hypertension trending, PlGF/UtA-PI, calibrated scores).
- Real FHIR profile validation at the `validation.validate_fhir` seam.
- Cryptographic signing: `attestation.sign` currently produces a SHA-256
  **integrity digest** (labelled as such); production upgrades it to JWS/EdDSA
  with KMS/HSM-held keys.
- Splitting each **sub-agent** into its own A2A service + AGNTCY Directory
  record (Appendix A). Today the supervisor is A2A-invokable and directory-
  discoverable, but the three domain agents still run in-process behind it.
