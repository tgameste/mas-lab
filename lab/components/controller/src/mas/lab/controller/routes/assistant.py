#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""AI Assistant endpoints: chat, the workflow catalog, workflow runs with approvals, and canvases."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from mas.lab.controller.assistant import chat
from mas.lab.controller.assistant.actions import ACTIONS
from mas.lab.controller.assistant.engine import CHAT_SESSION, RunManager, WorkflowRun, get_manager
from mas.lab.controller.assistant.objects import TYPE_PATTERN, ObjectSource, run_objects
from mas.lab.controller.assistant.workflows import WorkflowError
from mas.lab.controller.manifest_validation import refuse_secret_fields
from mas.lab.controller.routes._api import jobs
from pydantic import BaseModel, ConfigDict, Field, model_validator

router = APIRouter()

_Short = Field(default="", max_length=200)


class AssistantContext(BaseModel):
    library: str = _Short
    app: str = _Short
    page: str = _Short


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=20_000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20_000)
    session_id: Optional[str] = Field(default=None, max_length=200)
    context: AssistantContext = Field(default_factory=AssistantContext)
    history: list[ChatTurn] = Field(default_factory=list, max_length=200, description="Earlier turns, oldest first")
    timeout: int = Field(default=300, ge=10, le=1800)


MAX_OBJECT_BYTES = 64_000
MAX_CANVAS_ITEMS = 300


class CanvasObject(BaseModel):
    """An object as the UI holds it: what a tool result became (``assistant.objects``)."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=400)
    type: str = Field(..., pattern=TYPE_PATTERN)
    id: str = Field(..., min_length=1, max_length=300)
    title: str = Field(..., min_length=1, max_length=300)
    subtitle: str = Field(default="", max_length=500)
    fields: dict[str, Any] = Field(default_factory=dict)
    source: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _bounded(self) -> "CanvasObject":
        if len(json.dumps(self.fields, default=str)) > MAX_OBJECT_BYTES:
            raise ValueError(f"an object's fields must be under {MAX_OBJECT_BYTES} bytes")
        return self


class Drop(BaseModel):
    subject: CanvasObject
    target: Optional[CanvasObject] = None


class CanvasItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=400)
    kind: Literal["object", "run"]
    object: Optional[CanvasObject] = None
    run_id: str = Field(default="", max_length=100)
    x: float
    y: float


class CanvasRequest(BaseModel):
    items: list[CanvasItem] = Field(default_factory=list, max_length=MAX_CANVAS_ITEMS)


class StartRunRequest(BaseModel):
    workflow: Optional[str] = Field(default=None, description="Catalog workflow name; omit to run 'steps'")
    title: str = Field(default="", max_length=120)
    steps: list[dict[str, Any]] = Field(default_factory=list, description="Ad-hoc steps when no workflow is named")
    inputs: dict[str, str] = Field(default_factory=dict)
    context: AssistantContext = Field(default_factory=AssistantContext)
    session_id: str = Field(default="", max_length=200)
    drop: Optional[Drop] = Field(default=None, description="The objects dropped on each other to start a drop workflow")


class RejectRequest(BaseModel):
    reason: str = Field(default="", max_length=500)


class MarkReadRequest(BaseModel):
    run_ids: Optional[list[str]] = None


def _manager() -> RunManager:
    manager = get_manager()
    manager.loop = asyncio.get_running_loop()
    return manager


def _bad(exc: WorkflowError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _view(run: WorkflowRun, sources: list[ObjectSource] | None = None) -> dict[str, Any]:
    """A run as the UI shows it, with the objects its tool results became."""
    data = run.to_dict()
    data["objects"] = run_objects(data["steps"], chat.object_sources() if sources is None else sources)
    return data


@router.get("/api/assistant/workflows", tags=["Assistant"])
async def list_workflows():
    """The workflow catalog (every library's ``workflows/*.yaml``) and the actions a step may call."""
    workflows, problems = chat.catalog()
    return {
        "workflows": [w.summary() for w in sorted(workflows.values(), key=lambda w: w.title.lower())],
        "actions": [a.describe() for a in ACTIONS.values()],
        "problems": problems,
    }


@router.post("/api/assistant/chat", tags=["Assistant"], status_code=202)
async def assistant_chat(req: ChatRequest):
    """Send one message to the assistant. Returns a job_id to poll at /api/jobs/{job_id}."""
    _manager()
    try:
        text, base = chat.agent_manifest(chat.CHAT_AGENT)
    except (HTTPException, OSError) as exc:
        raise HTTPException(status_code=503, detail="the assistant library is not installed") from exc
    text = chat.with_history(text, [t.model_dump() for t in req.history])
    query = chat.with_context(req.message, req.context.model_dump())
    session_id = req.session_id or f"assistant:{uuid.uuid4()}"
    CHAT_SESSION.set(session_id)  # copied into the turn's task, so runs its tools start join this thread
    job = jobs.submit_agent_chat_job(
        endpoint="/api/assistant/chat",
        manifest_yaml=text,
        query=query,
        lib_dir=base,
        session_id=session_id,
        timeout=req.timeout,
        request_body={"message": req.message, "context": req.context.model_dump()},
    )
    return {"job_id": job.id, "status": job.status.value, "session_id": job.session_id}


@router.post("/api/assistant/runs", tags=["Assistant"], status_code=201)
async def start_run(req: StartRunRequest):
    """Start a catalog workflow, or an ad-hoc one from ``steps``. Write steps wait for approval."""
    refuse_secret_fields(req.model_dump())
    manager = _manager()
    context = req.context.model_dump()
    try:
        if req.workflow:
            workflows, _ = chat.catalog()
            if req.workflow not in workflows:
                raise WorkflowError(f"no workflow {req.workflow!r}")
            run = manager.start(
                workflows[req.workflow],
                inputs=req.inputs,
                context=context,
                session_id=req.session_id,
                drop=req.drop.model_dump(exclude_none=True) if req.drop else None,
            )
        elif req.drop:
            raise WorkflowError("dropped objects start a catalog workflow that accepts them")
        elif req.steps:
            run = manager.start_adhoc(
                req.title, req.steps, inputs=req.inputs, context=context, origin="user", session_id=req.session_id
            )
        else:
            raise WorkflowError("needs: workflow or steps")
    except WorkflowError as exc:
        raise _bad(exc) from None
    return _view(run)


@router.get("/api/assistant/runs", tags=["Assistant"])
async def list_runs(session_id: str = ""):
    sources = chat.object_sources()
    return {"runs": [_view(r, sources) for r in _manager().list(session_id)]}


@router.get("/api/assistant/runs/{run_id}", tags=["Assistant"])
async def get_run(run_id: str):
    try:
        return _view(_manager().get(run_id))
    except WorkflowError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.post("/api/assistant/runs/{run_id}/approve", tags=["Assistant"])
async def approve_run(run_id: str):
    try:
        return _view(_manager().approve(run_id))
    except WorkflowError as exc:
        raise _bad(exc) from None


@router.post("/api/assistant/runs/{run_id}/reject", tags=["Assistant"])
async def reject_run(run_id: str, req: RejectRequest):
    try:
        return _view(_manager().reject(run_id, req.reason))
    except WorkflowError as exc:
        raise _bad(exc) from None


@router.post("/api/assistant/runs/{run_id}/cancel", tags=["Assistant"])
async def cancel_run(run_id: str):
    try:
        return _view(_manager().cancel(run_id))
    except WorkflowError as exc:
        raise _bad(exc) from None


@router.post("/api/assistant/runs/{run_id}/retry", tags=["Assistant"])
async def retry_run(run_id: str):
    try:
        return _view(_manager().retry(run_id))
    except WorkflowError as exc:
        raise _bad(exc) from None


@router.get("/api/assistant/canvas", tags=["Assistant"])
async def get_canvas(session_id: str = Query(..., min_length=1, max_length=200)):
    """The objects and runs a conversation placed on its canvas."""
    return {"items": _manager().canvas(session_id)}


@router.put("/api/assistant/canvas", tags=["Assistant"])
async def save_canvas(req: CanvasRequest, session_id: str = Query(..., min_length=1, max_length=200)):
    refuse_secret_fields(req.model_dump())
    _manager().save_canvas(session_id, [item.model_dump() for item in req.items])
    return {"ok": True}


@router.get("/api/assistant/notifications", tags=["Assistant"])
async def list_notifications():
    return {"notifications": _manager().notifications()}


@router.post("/api/assistant/notifications/read", tags=["Assistant"])
async def mark_notifications_read(req: MarkReadRequest):
    _manager().mark_read(req.run_ids)
    return {"ok": True}
