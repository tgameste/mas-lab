# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Minimal ADK + A2A server for the Risk Supervisor.

Serves the ADK dev web UI + REST API (``/run``, ``/run_sse``, session routes)
*and* an A2A surface (agent card + JSON-RPC under ``/a2a/app``) with in-memory
session/artifact services. Deliberately free of the GCP auth / Cloud Logging
wiring the other agents carry, so it starts locally with no cloud credentials.

AGNTCY observability is opt-in and local-only: set ``OTLP_HTTP_ENDPOINT`` to the
collector in ``observability/`` and the agent emits the AGNTCY span shape the
Metrics Computation Engine reads, plus ``risk_supervisor.*`` governance metrics.
Unset, it stays exactly as cloud-free as before.

The A2A routes are attached in a FastAPI ``lifespan`` because the agent card is
built asynchronously from the ADK ``root_agent``. A2A calls flow through the
same Runner as ``/run``, so the Contract Enforcement Point governs both paths.

Run::

    uv run uvicorn app.fast_api_app:app --host 127.0.0.1 --port 8120

A2A discovery/invocation once running::

    GET  http://127.0.0.1:8120/a2a/app/.well-known/agent-card.json
    POST http://127.0.0.1:8120/a2a/app         # JSON-RPC message/send
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import AsyncIterator

from fastapi import FastAPI
from google.adk.cli.fast_api import get_fast_api_app

from app.app_utils import observe_setup, services
from app.app_utils.reasoning_engine_adapter import attach_reasoning_engine_routes

try:  # optional: load a local .env if present
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

# The agents dir is this package's parent (contains the ``app`` agent package).
AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

allow_origins = (
    os.getenv("ALLOW_ORIGINS", "").split(",") if os.getenv("ALLOW_ORIGINS") else None
)

# Advertised base URL for the A2A agent card's rpc_url. Override via APP_URL when
# fronted by a gateway / different host:port.
APP_URL = os.getenv("APP_URL", "http://127.0.0.1:8120")
AGENT_VERSION = os.getenv("AGENT_VERSION", "0.1.0")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from a2a.server.tasks import InMemoryTaskStore
    from google.adk.runners import Runner

    # No-op unless OTLP_HTTP_ENDPOINT is set; never raises.
    observe_setup.init_observe()

    from app.agent import app as adk_app
    from app.agent import root_agent
    from app.app_utils.a2a import attach_a2a_routes

    runner = Runner(
        app=adk_app,
        session_service=services.get_session_service(),
        artifact_service=services.get_artifact_service(),
        auto_create_session=True,
    )
    await attach_a2a_routes(
        app,
        agent=root_agent,
        runner=runner,
        task_store=InMemoryTaskStore(),
        rpc_path=f"/a2a/{adk_app.name}",
        agent_version=AGENT_VERSION,
        app_url=APP_URL,
    )
    yield


app = get_fast_api_app(
    agents_dir=AGENT_DIR,
    web=True,
    artifact_service_uri=services.ARTIFACT_SERVICE_URI,
    allow_origins=allow_origins,
    session_service_uri=services.SESSION_SERVICE_URI,
    otel_to_cloud=False,
    lifespan=lifespan,
)
attach_reasoning_engine_routes(app)
app.title = "risk-supervisor"
app.description = "Belmont Maternal Health Risk Supervisor (contract orchestrator)"


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8120")))
