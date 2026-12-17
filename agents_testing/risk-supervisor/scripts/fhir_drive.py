#!/usr/bin/env python3
# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Drive the Risk Supervisor from real FHIR data, so the Splunk KPIs mean something.

Until now the supervisor's telemetry came from hand-written clinical events. This
reads the **LangCare FHIR R4 store** through its MCP service and turns real
pregnancy episodes into ``ClinicalEvent``s, so ``risk_supervisor.*`` governance
metrics and the AGNTCY MCE graph metrics reflect actual patient data.

    FHIR store ──MCP fhir_search──▶ this script ──▶ RiskSupervisor
                                                      │
                                       AGNTCY spans + risk_supervisor.* metrics
                                                      ▼
                                       OTel collector ──▶ Splunk O11y

Store:  projects/mktg-vdc-poc-r83n/locations/us-west2/datasets/langcare-demo/fhirStores/demo-r4
MCP:    https://langcare-mcp-fhir-<hash>-wl.a.run.app  (Cloud Run, IAM + app token)

Auth is two-layered and the header split matters
------------------------------------------------
The Cloud Run service is IAM-protected *and* the MCP app validates its own
bearer token (``MCP_AUTH_TOKENS``). Both would normally want ``Authorization``.
Google's documented escape hatch is to send the IAM identity token in
``X-Serverless-Authorization``, leaving ``Authorization`` for the application.
Sending the identity token in ``Authorization`` gets you a confusing
"Invalid Authorization header format" from the app, not a 401 from IAM.

Deriving gestational age (an explicit assumption)
-------------------------------------------------
The supervisor requires BOTH ``gestationalAge`` and ``bloodPressure``, and the
pre-eclampsia agent only applies between 11-42 weeks. The store has 245 blood
pressure panels but only ONE gestational-age observation, so gestational age is
derived from the pregnancy ``Condition`` window:

    gestational_weeks = (observation_date - condition.onsetDateTime) / 7 days

Synthea's "Normal pregnancy" onset approximates conception. Clinicians date
pregnancy from the last menstrual period, ~2 weeks earlier, so this derivation
runs ~2 weeks *young*. ``--lmp-offset-weeks`` (default 2) adds that back; set it
to 0 to use the raw onset. This matters: it moves events across the 11-week
applicability boundary, which is the difference between a FINAL assessment and a
PROVISIONAL one.

Usage (with the collector reachable, see deployment/k8s/README.md):
    OTLP_HTTP_ENDPOINT=http://localhost:25318 \
      .venv/bin/python scripts/fhir_drive.py --limit 25
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime

# Make `app` importable when run from the agent directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.app_utils import observe_setup
from app.supervisor import ClinicalEvent, RiskSupervisor

logger = logging.getLogger("risk_supervisor.fhir_drive")

MCP_URL = "https://langcare-mcp-fhir-7qtiac2pdq-wl.a.run.app/mcp"
MCP_SECRET = "langcare-mcp-auth-token"
GCP_PROJECT = "mktg-vdc-poc-r83n"

# LOINC codes. The BP panel carries systolic/diastolic as components.
LOINC_BP_PANEL = "85354-9"
LOINC_SYSTOLIC = "8480-6"
LOINC_DIASTOLIC = "8462-4"

DAYS_PER_WEEK = 7.0
# The supervisor's pre-eclampsia agent applies over this window (§ Appendix A.1).
APPLICABLE_MIN_WEEKS = 11
APPLICABLE_MAX_WEEKS = 42


# --------------------------------------------------------------------------- #
# Minimal MCP client (streamable HTTP + SSE framing)
# --------------------------------------------------------------------------- #


class McpFhirClient:
    """Just enough MCP to call ``fhir_search`` — no SDK dependency.

    The server answers JSON-RPC over HTTP with ``text/event-stream`` framing, so
    responses arrive as ``data: {...}`` lines rather than a bare JSON body.
    """

    def __init__(self, url: str, identity_token: str, mcp_token: str) -> None:
        import httpx

        self._url = url
        self._client = httpx.Client(timeout=120.0)
        self._headers = {
            # IAM goes here so the app keeps Authorization for itself.
            "X-Serverless-Authorization": f"Bearer {identity_token}",
            "Authorization": f"Bearer {mcp_token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self._id = 0
        self._session_id: str | None = None

    def __enter__(self) -> McpFhirClient:
        self.initialize()
        return self

    def __exit__(self, *exc) -> None:
        self._client.close()

    def _post(self, payload: dict, expect_response: bool = True):
        headers = dict(self._headers)
        if self._session_id:
            headers["mcp-session-id"] = self._session_id
        resp = self._client.post(self._url, headers=headers, json=payload)
        resp.raise_for_status()
        if self._session_id is None:
            self._session_id = resp.headers.get("mcp-session-id")
        if not expect_response:
            return None
        return self._parse(resp.text)

    @staticmethod
    def _parse(text: str) -> dict:
        """Pull the JSON-RPC object out of an SSE response body."""
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                line = line[5:].strip()
            if line.startswith("{"):
                return json.loads(line)
        raise RuntimeError(f"no JSON-RPC payload in response: {text[:200]}")

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def initialize(self) -> dict:
        result = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "risk-supervisor-fhir-drive", "version": "1"},
                },
            }
        )
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"},
                   expect_response=False)
        return result.get("result", {})

    def call_tool(self, name: str, arguments: dict) -> dict:
        payload = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        if "error" in payload:
            raise RuntimeError(f"MCP {name} failed: {payload['error']}")
        content = payload.get("result", {}).get("content", [])
        for item in content:
            if item.get("type") == "text":
                return json.loads(item["text"])
        return {}

    def search(self, resource_type: str, params: dict) -> dict:
        """Call ``fhir_search``; the server returns a FHIR Bundle as JSON text.

        Note the server takes ``queryParams`` as a raw FHIR query **string**
        ("code=85354-9&_count=200"), not a mapping. Passing a dict under any
        other key is silently ignored and you get the default first page — which
        looks like "the store only has one pregnancy" rather than an error.
        """
        from urllib.parse import urlencode

        return self.call_tool(
            "fhir_search",
            {"resourceType": resource_type, "queryParams": urlencode(params)},
        )


# --------------------------------------------------------------------------- #
# FHIR -> ClinicalEvent
# --------------------------------------------------------------------------- #


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _bundle_resources(bundle: dict) -> list[dict]:
    return [e["resource"] for e in bundle.get("entry", []) if "resource" in e]


def is_pregnancy(condition: dict) -> bool:
    text = " ".join(
        str(c.get("display", "")) for c in condition.get("code", {}).get("coding", [])
    ).lower()
    return "pregnancy" in text and "not in labor" not in text


def pregnancy_episodes(client: McpFhirClient, include_resolved: bool) -> list[dict]:
    """Pregnancy Conditions with a usable onset, newest first.

    An episode with no ``abatementDateTime`` is still active — those are the ones
    a live risk supervisor would actually be watching.
    """
    bundle = client.search("Condition", {"_count": "200"})
    episodes = []
    for cond in _bundle_resources(bundle):
        if not is_pregnancy(cond):
            continue
        onset = _parse_dt(cond.get("onsetDateTime"))
        if onset is None:
            continue
        abatement = _parse_dt(cond.get("abatementDateTime"))
        if abatement is not None and not include_resolved:
            continue
        subject = cond.get("subject", {}).get("reference")
        if not subject:
            continue
        episodes.append(
            {
                "subject": subject,
                "onset": onset,
                "abatement": abatement,
                "condition_id": cond.get("id"),
            }
        )
    episodes.sort(key=lambda e: e["onset"], reverse=True)
    return episodes


def blood_pressures(client: McpFhirClient, subject: str) -> list[dict]:
    """BP panels for a patient, as {when, systolic, diastolic, id}."""
    patient_id = subject.split("/")[-1]
    bundle = client.search(
        "Observation",
        {"subject": f"Patient/{patient_id}", "code": LOINC_BP_PANEL, "_count": "200"},
    )
    readings = []
    for obs in _bundle_resources(bundle):
        when = _parse_dt(obs.get("effectiveDateTime"))
        if when is None:
            continue
        systolic = diastolic = None
        for comp in obs.get("component", []):
            code = (comp.get("code", {}).get("coding") or [{}])[0].get("code")
            value = comp.get("valueQuantity", {}).get("value")
            if code == LOINC_SYSTOLIC:
                systolic = value
            elif code == LOINC_DIASTOLIC:
                diastolic = value
        if systolic is None or diastolic is None:
            continue
        readings.append(
            {"when": when, "systolic": systolic, "diastolic": diastolic,
             "id": obs.get("id")}
        )
    readings.sort(key=lambda r: r["when"])
    return readings


def gestational_weeks(onset: datetime, when: datetime, lmp_offset_weeks: float) -> float:
    """Weeks of gestation at ``when``, dated from the pregnancy onset.

    See the module docstring: Synthea's onset ~ conception, while clinical
    gestational age is dated from the last menstrual period ~2 weeks earlier.
    """
    delta_days = (when - onset).total_seconds() / 86400.0
    return delta_days / DAYS_PER_WEEK + lmp_offset_weeks


def build_events(
    client: McpFhirClient, episodes: list[dict], limit: int, lmp_offset_weeks: float
) -> list[ClinicalEvent]:
    """Turn (pregnancy episode x BP reading) pairs into ClinicalEvents."""
    events: list[ClinicalEvent] = []
    for ep in episodes:
        if len(events) >= limit:
            break
        for bp in blood_pressures(client, ep["subject"]):
            if len(events) >= limit:
                break
            # Only readings inside the pregnancy window describe this episode.
            if bp["when"] < ep["onset"]:
                continue
            if ep["abatement"] is not None and bp["when"] > ep["abatement"]:
                continue
            weeks = gestational_weeks(ep["onset"], bp["when"], lmp_offset_weeks)
            if weeks < 0 or weeks > APPLICABLE_MAX_WEEKS + 4:
                continue
            whole, days = int(weeks), int((weeks % 1) * DAYS_PER_WEEK)
            events.append(
                ClinicalEvent(
                    subject_ref=ep["subject"],
                    trigger_ref=f"Observation/{bp['id']}",
                    trigger_type="blood-pressure",
                    clinical_context={
                        "gestationalAge": f"{whole}w{days}d",
                        "bloodPressure": f"{bp['systolic']:.0f}/{bp['diastolic']:.0f} mmHg",
                    },
                )
            )
    return events


# --------------------------------------------------------------------------- #
# Credentials
# --------------------------------------------------------------------------- #


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def identity_token() -> str:
    return _run(["gcloud", "auth", "print-identity-token"])


def mcp_token(project: str, secret: str) -> str:
    return _run(
        ["gcloud", "secrets", "versions", "access", "latest",
         f"--secret={secret}", f"--project={project}"]
    )


# --------------------------------------------------------------------------- #


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=25,
                    help="max ClinicalEvents to run (default 25)")
    ap.add_argument("--include-resolved", action="store_true",
                    help="also use completed pregnancies, not just active ones")
    ap.add_argument("--lmp-offset-weeks", type=float, default=2.0,
                    help="weeks added to the onset-derived age to approximate "
                         "LMP dating (default 2; use 0 for raw onset)")
    ap.add_argument("--mcp-url", default=MCP_URL)
    ap.add_argument("--project", default=GCP_PROJECT)
    ap.add_argument("--secret", default=MCP_SECRET)
    ap.add_argument("--dry-run", action="store_true",
                    help="build and print events; do not run the supervisor")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if not args.dry_run and not os.getenv("OTLP_HTTP_ENDPOINT"):
        print(
            "warning: OTLP_HTTP_ENDPOINT is not set, so the supervisor will run "
            "but emit NO telemetry. See deployment/k8s/README.md for the "
            "port-forward.",
            file=sys.stderr,
        )

    print(f"Connecting to FHIR MCP service {args.mcp_url} ...")
    with McpFhirClient(
        args.mcp_url, identity_token(), mcp_token(args.project, args.secret)
    ) as client:
        episodes = pregnancy_episodes(client, args.include_resolved)
        scope = "all" if args.include_resolved else "active"
        print(f"Found {len(episodes)} {scope} pregnancy episodes.")
        events = build_events(client, episodes, args.limit, args.lmp_offset_weeks)

    if not events:
        print("No clinical events could be built; nothing to do.", file=sys.stderr)
        return 1

    print(f"Built {len(events)} clinical events "
          f"(gestational age dated from onset + {args.lmp_offset_weeks}w).\n")
    print(f"{'subject':26} {'gest.age':>9} {'blood pressure':>16}  applicable")
    for ev in events:
        ga = ev.clinical_context["gestationalAge"]
        weeks = int(ga.split("w")[0])
        applicable = APPLICABLE_MIN_WEEKS <= weeks <= APPLICABLE_MAX_WEEKS
        print(f"{ev.subject_ref[:26]:26} {ga:>9} "
              f"{ev.clinical_context['bloodPressure']:>16}  "
              f"{'yes' if applicable else 'NO (PROVISIONAL)'}")

    if args.dry_run:
        print("\n[dry-run] supervisor not run, no telemetry emitted.")
        return 0

    observe_setup.init_observe()
    print()
    gates = highest = 0
    counts: dict[str, int] = {}
    for ev in events:
        inv = observe_setup.start_invocation(json.dumps({
            "subject": ev.subject_ref,
            "trigger": ev.trigger_ref,
            "triggerType": ev.trigger_type,
            "clinicalContext": ev.clinical_context,
        }))
        rendered = ""
        try:
            supervisor = RiskSupervisor(
                observer=observe_setup.SpanEmittingObserver(inv)
            )
            result = supervisor.handle(ev)
            rendered = result.render()
            observe_setup.record_result(inv, result)
        finally:
            observe_setup.end_invocation(inv, rendered)
        level = result.highest_risk.value if result.highest_risk else "none"
        counts[level] = counts.get(level, 0) + 1
        if result.provider_decision_required:
            gates += 1
            highest += 1

    ts = datetime.now(UTC).isoformat()
    print(f"Ran {len(events)} events at {ts}")
    print("  highest admitted risk: "
          + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"  provider decision gates opened: {gates}")
    if os.getenv("OTLP_HTTP_ENDPOINT"):
        print("\nTelemetry emitted. Governance metrics are already on their way to "
              "Splunk; run observability/publish_mce_to_splunk.py to publish the "
              "MCE metrics for these sessions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
