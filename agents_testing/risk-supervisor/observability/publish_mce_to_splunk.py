#!/usr/bin/env python3
"""Compute AGNTCY MCE metrics for a run and publish them to Splunk O11y.

The Risk Supervisor emits AGNTCY-shaped spans (``.agent`` / ``.tool``) into the
local ClickHouse via the OTel collector. The Metrics Computation Engine (MCE,
running from ``telemetry-hub/``) reads those spans and computes metrics. MCE only
returns them over HTTP — it does not push them anywhere. This bridge closes that
gap: it selects a run's sessions, asks MCE to compute, then emits the results
back through the SAME collector as ``agent.evaluation.*`` gauges so the
collector's signalfx exporter ships them to Splunk O11y, where the
risk-supervisor dashboard charts them (scoped by ``app_name``).

Why this differs from the email-quality-critic publisher
--------------------------------------------------------
The Risk Supervisor makes **no LLM calls**, so MCE's LLM-as-a-judge metrics
(Groundedness / ResponseCompleteness / GoalSuccessRate) cannot be computed —
they all read ``session.llm_spans``, built from ``.chat`` spans this agent never
produces. What it publishes instead are MCE's *deterministic* natives, which the
supervisor's real multi-agent topology does populate. Consequences for shape:

* no LLM judge config and no judge credentials are needed at all;
* values are **not** 0-1 scores. ``Cycles`` is a count, ``ToolErrorRate`` is a
  percentage (0-100, as MCE computes it), ``GraphDeterminismScore`` is an average
  graph edit distance where **lower = more deterministic**;
* ``AgentToAgentInteractions`` / ``AgentToToolInteractions`` return a **dict** of
  ``"a -> b"`` edge counts, not a scalar. Those are fanned out to one
  ``agent.evaluation.transitions`` datapoint per edge, plus a scalar total on
  ``agent.evaluation.metric`` so the metric still appears in summary charts.
  (The email-quality-critic publisher drops dict-valued metrics silently, which
  is why this is not a straight copy.)
* ``GraphDeterminismScore`` is a **population**-level metric: MCE returns one
  result for the whole run under ``population_metrics`` and needs >= 2 sessions.

Local dev tool. Run with the agent venv:
    .venv/bin/python observability/publish_mce_to_splunk.py --since '2026-09-22 00:00:00'
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from collections import defaultdict
from datetime import UTC, datetime

# --- Defaults (all overridable via CLI) -----------------------------------
CLICKHOUSE_HTTP = "http://localhost:18124"
CLICKHOUSE_USER = "admin"
CLICKHOUSE_PASS = "admin"
MCE_URL = "http://localhost:18001"
OTLP_ENDPOINT = "http://localhost:25318"  # collector OTLP/HTTP (host-mapped)
APP_NAME = "risk-supervisor"
SESSION_PREFIX = "risk-supervisor_"

# MCE natives that need no LLM judge. Everything here is computable from the
# span topology the supervisor emits.
DEFAULT_METRICS = [
    "AgentToAgentInteractions",
    "AgentToToolInteractions",
    "Cycles",
    "ToolErrorRate",
    "GraphDeterminismScore",
]

# Metrics whose value is a dict of {"a -> b": count} rather than a scalar.
GRAPH_METRICS = {"AgentToAgentInteractions", "AgentToToolInteractions"}
# Metrics MCE computes once per run rather than per session.
POPULATION_METRICS = {"GraphDeterminismScore"}

# Units, for the dashboard and the console summary. MCE reports ToolErrorRate as
# a percentage (0-100), not a fraction.
UNITS = {
    "AgentToAgentInteractions": "transitions",
    "AgentToToolInteractions": "transitions",
    "Cycles": "cycles",
    "ToolErrorRate": "%",
    "GraphDeterminismScore": "edit_distance",
}


def ch_query(sql: str) -> str:
    """Run a ClickHouse query over the HTTP interface, return raw text."""
    url = f"{CLICKHOUSE_HTTP}/?user={CLICKHOUSE_USER}&password={CLICKHOUSE_PASS}"
    req = urllib.request.Request(url, data=sql.encode("utf-8"), method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def get_session_ids(since: str, until: str | None) -> list[str]:
    """Distinct AGNTCY session ids for this agent within the time window."""
    where = [
        f"SpanAttributes['session.id'] LIKE '{SESSION_PREFIX}%'",
        f"Timestamp >= '{since}'",
    ]
    if until:
        where.append(f"Timestamp < '{until}'")
    sql = (
        "SELECT DISTINCT SpanAttributes['session.id'] FROM default.otel_traces "
        f"WHERE {' AND '.join(where)} FORMAT TabSeparated"
    )
    out = ch_query(sql).strip()
    return [s for s in out.splitlines() if s]


def compute_chunk(
    session_ids: list[str], metrics: list[str], levels: list[str]
) -> dict:
    """POST one chunk of session ids to MCE, return the raw results block.

    No ``llm_judge_config`` is sent: every metric here is deterministic, and
    MCE's request model defaults the field.
    """
    body = {
        "metrics": metrics,
        "data_fetching_infos": {"session_ids": session_ids},
        "metric_options": {"computation_level": levels},
    }
    req = urllib.request.Request(
        f"{MCE_URL}/compute_metrics",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=1200) as resp:
        payload = json.load(resp)
    res = payload.get("results", {})
    for f in res.get("failed_metrics", []):
        print(
            f"    ! failed {f.get('metric_name')}: "
            f"{str(f.get('error_message'))[:160]}",
            file=sys.stderr,
        )
    return res


def collect(results: dict) -> list[dict]:
    """Flatten MCE's session- and population-level results into one list."""
    out: list[dict] = []
    for key in ("session_metrics", "population_metrics"):
        for r in results.get(key, []) or []:
            out.append(r)
    return out


def summarize(all_results: list[dict], metrics: list[str]) -> None:
    """Console summary: run mean for scalars, top edges for graph metrics."""
    scalars: dict[str, list[float]] = defaultdict(list)
    edges: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in all_results:
        name = r.get("metric_name")
        value = r.get("value")
        if name is None:
            continue
        if isinstance(value, dict):
            for edge, count in value.items():
                if isinstance(count, (int, float)):
                    edges[name][str(edge)] += float(count)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            scalars[name].append(float(value))

    print("\n=== MCE results (latest run) ===")
    print(f"{'metric':28} {'n':>4} {'mean':>9}  unit")
    for name in metrics:
        unit = UNITS.get(name, "")
        if name in GRAPH_METRICS:
            edge_map = edges.get(name, {})
            total = sum(edge_map.values())
            print(f"{name:28} {len(edge_map):>4} {total:>9.0f}  {unit} (total)")
            for edge, count in sorted(
                edge_map.items(), key=lambda kv: -kv[1]
            )[:8]:
                print(f"{'':30}   {edge}: {count:.0f}")
            continue
        vals = scalars.get(name, [])
        if not vals:
            print(f"{name:28} {'0':>4}   (no values)")
            continue
        print(
            f"{name:28} {len(vals):>4} "
            f"{sum(vals) / len(vals):>9.3f}  {unit}"
        )


def emit_to_collector(all_results: list[dict], args) -> None:
    """Emit per-metric RUN aggregates through the collector -> signalfx -> Splunk.

    One gauge datapoint per metric_name (and per edge for the graph metrics).
    We deliberately do NOT stamp session_id: a synchronous OTel Gauge keeps only
    a LastValue per attribute set, so a distinct session_id on every point would
    collapse the whole run to the last session before export. A handful of
    low-cardinality per-metric series exports cleanly and is exactly what the
    dashboard's mean() charts consume.
    """
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
        OTLPMetricExporter,
    )
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource

    scalars: dict[str, dict] = defaultdict(
        lambda: {"vals": [], "category": "application"}
    )
    edges: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    sessions: dict[str, set] = defaultdict(set)

    for r in all_results:
        name = r.get("metric_name")
        value = r.get("value")
        if name is None:
            continue
        for sid in r.get("session_id") or []:
            sessions[name].add(sid)
        if isinstance(value, dict):
            for edge, count in value.items():
                if isinstance(count, (int, float)):
                    edges[name][str(edge)] += float(count)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            scalars[name]["vals"].append(float(value))
            scalars[name]["category"] = r.get("category", "application")

    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{args.otlp_endpoint.rstrip('/')}/v1/metrics"),
        export_interval_millis=3600_000,  # only export on force_flush
    )
    provider = MeterProvider(
        metric_readers=[reader],
        resource=Resource.create({"service.name": APP_NAME}),
    )
    meter = provider.get_meter("mce-publisher")
    g_metric = meter.create_gauge(
        "agent.evaluation.metric",
        description="MCE metric value aggregated over the run.",
    )
    g_transitions = meter.create_gauge(
        "agent.evaluation.transitions",
        description="MCE graph-metric edge count over the run, split by transition.",
    )
    g_sessions = meter.create_gauge(
        "agent.evaluation.sessions",
        description="Sessions the metric was computed over in the run.",
    )

    def dims(name: str, category: str = "application") -> dict[str, str]:
        return {
            "metric_name": name,
            "app_name": APP_NAME,
            "aggregation_level": (
                "population" if name in POPULATION_METRICS else "run"
            ),
            "category": category,
            "source": args.source,
            "agent_version": args.agent_version,
            "unit": UNITS.get(name, ""),
        }

    emitted = 0
    for name, d in scalars.items():
        vals = d["vals"]
        if not vals:
            continue
        g_metric.set(sum(vals) / len(vals), dims(name, d["category"]))
        emitted += 1

    for name, edge_map in edges.items():
        total = sum(edge_map.values())
        # Scalar total, so the graph metrics also appear in summary charts.
        g_metric.set(total, dims(name))
        emitted += 1
        for edge, count in edge_map.items():
            g_transitions.set(count, {**dims(name), "transition": edge})

    for name, sids in sessions.items():
        g_sessions.set(float(len(sids)), dims(name))

    provider.force_flush()
    provider.shutdown()
    ts = datetime.now(UTC).isoformat()
    total_edges = sum(len(m) for m in edges.values())
    print(
        f"\nEmitted {emitted} metric aggregates and {total_edges} transition "
        f"series to {args.otlp_endpoint} at {ts} "
        f"(app_name={APP_NAME}, agent_version={args.agent_version})."
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", required=True, help="ISO start, e.g. '2026-09-22 00:00:00'")
    ap.add_argument("--until", default=None, help="ISO end (exclusive); default = now")
    ap.add_argument("--metrics", default=",".join(DEFAULT_METRICS))
    ap.add_argument("--agent-version", default="latest", help="agent_version dimension tag")
    ap.add_argument("--source", default="mce", help="source dimension tag")
    ap.add_argument("--chunk-size", type=int, default=20)
    ap.add_argument("--otlp-endpoint", default=OTLP_ENDPOINT)
    ap.add_argument(
        "--cache",
        default=None,
        help="JSON path to cache/reuse per-session MCE results "
        "(load if present, else compute + save)",
    )
    ap.add_argument("--dry-run", action="store_true", help="compute + summarize, do not emit")
    args = ap.parse_args()

    metrics = [m.strip() for m in args.metrics.split(",") if m.strip()]
    levels = ["session"]
    if any(m in POPULATION_METRICS for m in metrics):
        levels.append("population")

    if args.cache and os.path.exists(args.cache):
        with open(args.cache, encoding="utf-8") as fh:
            all_results = json.load(fh)
        print(
            f"Loaded {len(all_results)} cached results from {args.cache} "
            f"(skipping MCE compute)."
        )
    else:
        session_ids = get_session_ids(args.since, args.until)
        if not session_ids:
            print("No sessions found in window; nothing to do.", file=sys.stderr)
            return 1
        print(
            f"Found {len(session_ids)} sessions; computing {metrics} "
            f"in chunks of {args.chunk_size}."
        )
        if len(session_ids) < 2 and any(m in POPULATION_METRICS for m in metrics):
            print(
                "  note: GraphDeterminismScore needs >= 2 sessions; it will be "
                "reported as failed for this window.",
                file=sys.stderr,
            )
        all_results = []
        for i in range(0, len(session_ids), args.chunk_size):
            chunk = session_ids[i : i + args.chunk_size]
            print(
                f"  chunk {i // args.chunk_size + 1}: {len(chunk)} sessions ...",
                flush=True,
            )
            all_results.extend(collect(compute_chunk(chunk, metrics, levels)))
        if args.cache:
            with open(args.cache, "w", encoding="utf-8") as fh:
                json.dump(all_results, fh)
            print(f"Cached {len(all_results)} results to {args.cache}.")

    summarize(all_results, metrics)

    if args.dry_run:
        print("\n[dry-run] not emitting to collector.")
        return 0

    emit_to_collector(all_results, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
