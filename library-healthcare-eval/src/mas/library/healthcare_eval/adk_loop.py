#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Agent loops for the maternal risk experiments.

``adk-http`` sends each task to a deployed ADK agent (the risk supervisor) and
returns its reply. ``maternal-engine`` runs the in-process ruleset 0.2 engine
on the values the regular expressions lift, and replies in the same shape, so
one scoring step reads both.
"""

from __future__ import annotations

import json
import threading
from importlib.metadata import PackageNotFoundError, version

import httpx
from mas.library.healthcare_eval.deployed_agent import AgentError, reply_text
from mas.library.healthcare_eval.maternal_risk import lift_context
from mas.library.maternal_health.engine.supervisor import ClinicalEvent, RiskSupervisor
from mas.runtime.boundary.loop import LoopError, LoopReply, LoopTask


def _engine_version() -> str:
    try:
        return version("mas-lab-library-maternal-health")
    except PackageNotFoundError:
        return ""


class AdkHttpLoop:
    """Send each task to an ADK agent's ``/run`` endpoint in a new session."""

    loop_id = "adk-http"

    def __init__(
        self,
        url: str,
        *,
        app_name: str = "app",
        user_id: str = "mas-lab",
        timeout: float = 180.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._app = app_name
        self._user = user_id
        self._client = httpx.Client(base_url=str(url).rstrip("/"), timeout=timeout, transport=transport)
        self._lock = threading.Lock()

    def run(self, task: LoopTask) -> LoopReply:
        try:
            with self._lock:
                created = self._client.post(f"/apps/{self._app}/users/{self._user}/sessions", json={})
                created.raise_for_status()
                session_id = created.json()["id"]
                response = self._client.post(
                    "/run",
                    json={
                        "app_name": self._app,
                        "user_id": self._user,
                        "session_id": session_id,
                        "new_message": {"role": "user", "parts": [{"text": task.text}]},
                    },
                )
                response.raise_for_status()
                text = reply_text(response.json())
        except (httpx.HTTPError, AgentError, ValueError, KeyError) as exc:
            raise LoopError(f"{type(exc).__name__}: {exc}") from exc
        return LoopReply(text=text, context_id=session_id)

    def close(self) -> None:
        self._client.close()


class MaternalEngineLoop:
    """Run the in-process engine on the regex-lifted values of each task."""

    loop_id = "maternal-engine"

    def run(self, task: LoopTask) -> LoopReply:
        context = lift_context(task.text)
        wire = RiskSupervisor().handle(
            ClinicalEvent(
                subject_ref="Patient/unidentified",
                trigger_ref=f"Observation/{task.task_id or 'task'}",
                trigger_type="new-clinical-evidence",
                clinical_context=context,
            )
        ).to_wire()
        wire["intake"] = {"model": None, "extracted": context, "dropped": {}}
        wire["agent"] = {"name": "maternal-engine", "version": _engine_version(), "commit": ""}
        return LoopReply(text="```json\n" + json.dumps(wire) + "\n```", context_id=task.session_id)

    def close(self) -> None:
        return None
