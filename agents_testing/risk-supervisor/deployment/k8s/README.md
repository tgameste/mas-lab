# risk-supervisor telemetry backend on `lungo-gke`

Deploys the observability backend the risk-supervisor needs into the existing
GKE cluster, so its AGNTCY spans are computed by MCE and shipped to Splunk
Observability Cloud.

```
risk-supervisor (local) ──OTLP──▶ risk-supervisor-otelcol ──┬──▶ lungo ClickHouse (shared)
                                        (NEW, dedicated)    ├──▶ Splunk APM      (traces)
                                                            └──▶ Splunk O11y     (signalfx)
                                                                       ▲
  risk-supervisor-obs-api ──▶ risk-supervisor-mce ──▶ publish_mce_to_splunk.py
       (NEW)                       (NEW)              (run locally, re-emits
                                                       agent.evaluation.* )
```

| Cluster | `lungo-gke`, `us-central1`, project `mktg-vdc-poc-r83n` |
| --- | --- |
| Namespace | `default` (alongside the lungo workloads) |
| Console | https://console.cloud.google.com/kubernetes/clusters/details/us-central1/lungo-gke/overview?project=mktg-vdc-poc-r83n |

## What this adds, and what it deliberately leaves alone

**Added** (all prefixed `risk-supervisor-`, all labelled
`app.kubernetes.io/part-of=risk-supervisor`):

| Resource | Purpose |
| --- | --- |
| `risk-supervisor-otelcol` | Dedicated OTel collector: ClickHouse + Splunk exporters |
| `risk-supervisor-obs-api` | telemetry-hub api-layer — the span source MCE reads |
| `risk-supervisor-mce` | Metrics Computation Engine |
| `risk-supervisor-splunk` | ExternalSecret → Splunk ingest token from Secret Manager |

**Reused, unmodified:** `lungo-gcp-cluster-clickhouse` (span storage, including
its `admin-password` secret) and the `gcp-secret-store` ClusterSecretStore.

**Deliberately NOT touched:** `lungo-gcp-cluster-opentelemetry-collector`. That
collector is shared by the coffee/logistics demo workloads and exports only to
ClickHouse. Adding a `signalfx` exporter there would have shipped every one of
those workloads' traces and metrics to Splunk as a side effect, so the
risk-supervisor got its own collector instead. Blast radius is this agent only.

## Why the images are built from source

The published images are mutually incompatible for our purposes:

* `ghcr.io/agntcy/mce:1.2.1` works against `obs-api:0.1.1`, but its data parser
  doesn't read `ioa_observe.entity.name` for tool spans (tool shows as
  `unknown`) and doesn't surface the span error status — so **`ToolErrorRate`
  reports 0% even when the CEP rejected assessments**. A tile reading "0%
  rejections" when rejections happened is worse than no tile.
* `ghcr.io/agntcy/mce:1.2.2` fixes the parser but calls a *batched* api-layer
  endpoint (`/traces/sessions/spans`) that `obs-api:0.1.1` does not serve —
  every session comes back "not found" and all metrics return empty.
* `obs-api` has no published tag newer than `0.1.1` (`latest` is the same
  digest), but the telemetry-hub source **does** have that batch endpoint.

So both are built from the pinned telemetry-hub source (MCE `1.2.9`) into
`us-central1-docker.pkg.dev/mktg-vdc-poc-r83n/agntcy-telemetry`. The cluster is
`amd64` and dev laptops are `arm64`, so builds go through Cloud Build rather
than local cross-compilation:

```bash
cd agents/risk-supervisor/observability/telemetry-hub
AR=us-central1-docker.pkg.dev/mktg-vdc-poc-r83n/agntcy-telemetry

# api-layer: plain build is fine.
gcloud builds submit --tag $AR/obs-api:src-1.2.9 --region=us-central1 ./api-layer

# MCE: its Dockerfile uses `RUN --mount=type=cache,...`, which needs BuildKit.
# `gcloud builds submit --tag` does NOT enable it and fails with
#   "the --mount option requires BuildKit"
# so MCE goes through ../cloudbuild-mce.yaml, which sets DOCKER_BUILDKIT=1.
gcloud builds submit --config=../../deployment/cloudbuild-mce.yaml \
  --region=us-central1 ./metrics_computation_engine
```

Both images are `linux/amd64` (Cloud Build's native arch), which is what the
cluster nodes run.

## First-time setup

The Splunk ingest token is read from GCP Secret Manager by the external-secrets
operator already in the cluster — no token is ever committed here. Create it
once (realm `us1`):

```bash
printf '%s' '<SPLUNK INGEST TOKEN>' | gcloud secrets create splunk-o11y-ingest-token \
  --data-file=- --replication-policy=automatic --project=mktg-vdc-poc-r83n
```

To rotate later, add a new version; the ExternalSecret re-syncs hourly:

```bash
printf '%s' '<NEW TOKEN>' | gcloud secrets versions add splunk-o11y-ingest-token \
  --data-file=- --project=mktg-vdc-poc-r83n
```

## Apply

```bash
kubectl apply -f agents/risk-supervisor/deployment/k8s/
kubectl rollout status deploy/risk-supervisor-otelcol -n default
kubectl rollout status deploy/risk-supervisor-obs-api -n default
kubectl rollout status deploy/risk-supervisor-mce     -n default
```

MCE runs with `WORKERS=1`: its default of 2 uvicorn workers dies during startup
on this Autopilot cluster while the heavy judge-adapter imports load, leaving
the port unbound. One worker is ample — the publisher calls `/compute_metrics`
as a single batch job.

## Running the agent against the cluster

The agent stays local and reaches the cluster collector over a port-forward:

```bash
kubectl port-forward -n default svc/risk-supervisor-otelcol 25318:4318 &
kubectl port-forward -n default svc/risk-supervisor-mce     18001:8000 &
kubectl port-forward -n default svc/lungo-gcp-cluster-clickhouse 18124:8123 &

cd agents/risk-supervisor
OTLP_HTTP_ENDPOINT=http://localhost:25318 \
  uv run uvicorn app.fast_api_app:app --host 127.0.0.1 --port 8120
```

Governance metrics (`risk_supervisor.*`) flow to Splunk continuously from here.
The MCE metrics are a batch step — after driving some clinical events:

```bash
.venv/bin/python observability/publish_mce_to_splunk.py --since '2026-09-22 00:00:00'
```

The publisher's defaults already point at these forwarded ports.

## Verifying

```bash
# spans reached the shared ClickHouse
kubectl exec -n default lungo-gcp-cluster-clickhouse-shard0-0 -- \
  clickhouse-client --user admin --password admin --query \
  "SELECT SpanName, count() FROM default.otel_traces GROUP BY SpanName FORMAT PrettyCompact"

# Splunk export health — no output means no failures
kubectl logs -n default -l app.kubernetes.io/name=risk-supervisor-otelcol --tail=200 \
  | grep -E "Exporting failed|401|Unauthorized"
```

A bad or missing ingest token shows up as repeated
`Exporting failed ... 401 Unauthorized` from the `signalfx` / `otlp_http/splunk`
exporters, while the ClickHouse exporter keeps working.

## Teardown

```bash
kubectl delete -f agents/risk-supervisor/deployment/k8s/
```

The ExternalSecret uses `deletionPolicy: Retain`, so the synced Kubernetes
secret survives; delete `secret/risk-supervisor-splunk` separately if you want
it gone. Nothing in the lungo stack is affected.
