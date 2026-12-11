#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Workflow runs: execute steps in order, hold for approval, report progress and notifications.

Runs live in memory on the controller's event loop. Assistant tools run on worker threads
and reach the manager through ``call_soon`` (``asyncio.run_coroutine_threadsafe``).
"""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Literal, Optional

import httpx
from mas.lab.controller.assistant.actions import ACTIONS, ActionError, ControllerApi
from mas.lab.controller.assistant.workflows import (
    Step,
    Workflow,
    WorkflowError,
    WorkflowInput,
    parse_workflow,
    render,
    resolve_inputs,
)

RunStatus = Literal["running", "awaiting_approval", "completed", "failed", "cancelled"]
StepStatus = Literal["pending", "running", "awaiting_approval", "completed", "failed", "skipped", "cancelled"]
Origin = Literal["user", "assistant"]

MAX_RUNS = 200
MAX_CANVASES = 200
NOTIFY_ON = {"awaiting_approval", "completed", "failed"}

# The chat session a turn belongs to, so runs the assistant starts show up in that thread.
CHAT_SESSION: contextvars.ContextVar[str] = contextvars.ContextVar("assistant_chat_session", default="")

ApiFactory = Callable[[], httpx.AsyncClient]
Asker = Callable[[str, "WorkflowRun"], Awaitable[str]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StepRun:
    step: Step
    status: StepStatus = "pending"
    output: Any = None
    error: str = ""
    approved: Optional[bool] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None

    @property
    def needs_approval(self) -> bool:
        return self.step.kind == "approval" or self.step.writes

    def to_dict(self) -> dict[str, Any]:
        s = self.step
        return {
            "id": s.id,
            "title": s.title,
            "kind": s.kind,
            "action": s.action,
            "writes": s.writes,
            "needs_approval": self.needs_approval,
            "message": s.message,
            "status": self.status,
            "output": self.output,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


@dataclass
class WorkflowRun:
    id: str
    workflow: Workflow
    inputs: dict[str, str]
    context: dict[str, str]
    origin: Origin
    session_id: str
    adhoc: bool
    steps: list[StepRun]
    drop: dict[str, dict[str, Any]] = field(default_factory=dict)
    status: RunStatus = "running"
    error: str = ""
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    read: bool = True
    _decision: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    _task: Optional[asyncio.Task] = field(default=None, repr=False)

    def set_status(self, status: RunStatus, error: str = "") -> None:
        if status != self.status:
            self.status = status
            if status in NOTIFY_ON:
                self.read = False
        self.error = error or self.error
        self.updated_at = _now()

    @property
    def summary(self) -> str:
        for sr in reversed(self.steps):
            if sr.status == "completed" and sr.step.kind == "ask" and isinstance(sr.output, dict):
                return str(sr.output.get("text", ""))
        return ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "workflow": self.workflow.name,
            "title": self.workflow.title,
            "library": self.workflow.library,
            "adhoc": self.adhoc,
            "origin": self.origin,
            "session_id": self.session_id,
            "inputs": self.inputs,
            "context": self.context,
            "drop": self.drop,
            "status": self.status,
            "error": self.error,
            "summary": self.summary,
            "steps": [sr.to_dict() for sr in self.steps],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "read": self.read,
        }


class RunManager:
    def __init__(self, api_factory: ApiFactory, asker: Asker, *, max_runs: int = MAX_RUNS) -> None:
        self._api_factory = api_factory
        self._asker = asker
        self._max_runs = max_runs
        self._runs: OrderedDict[str, WorkflowRun] = OrderedDict()
        self._canvases: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    # -- starting ---------------------------------------------------------------------------

    def start(
        self,
        workflow: Workflow,
        *,
        inputs: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        origin: Origin = "user",
        session_id: str = "",
        adhoc: bool = False,
        drop: dict[str, dict[str, Any]] | None = None,
    ) -> WorkflowRun:
        context = {k: str(v) for k, v in (context or {}).items() if v not in (None, "")}
        resolved = resolve_inputs(workflow, inputs or {}, context)
        run = WorkflowRun(
            id=str(uuid.uuid4()),
            workflow=workflow,
            inputs=resolved,
            context=context,
            origin=origin,
            session_id=session_id or CHAT_SESSION.get(),
            adhoc=adhoc,
            steps=[StepRun(step) for step in workflow.steps],
            drop=_check_drop(workflow, drop or {}),
        )
        self._remember(run)
        self._launch(run, 0)
        return run

    def start_adhoc(
        self,
        title: str,
        steps: list[dict[str, Any]],
        *,
        inputs: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        origin: Origin = "assistant",
        session_id: str = "",
    ) -> WorkflowRun:
        given = {k: str(v) for k, v in (inputs or {}).items()}
        workflow = parse_workflow({"name": "adhoc", "title": title or "Ad-hoc workflow", "steps": steps})
        try:
            workflow.inputs = [WorkflowInput(name=k) for k in given]
        except ValueError:
            raise WorkflowError("input names must be lower_snake_case") from None
        return self.start(workflow, inputs=given, context=context, origin=origin, session_id=session_id, adhoc=True)

    def _remember(self, run: WorkflowRun) -> None:
        self._runs[run.id] = run
        while len(self._runs) > self._max_runs:
            oldest = next(iter(self._runs.values()))
            if oldest.status in ("running", "awaiting_approval"):
                break
            self._runs.pop(oldest.id)

    def _launch(self, run: WorkflowRun, start: int) -> None:
        self.loop = asyncio.get_running_loop()
        run._decision.clear()
        run._task = asyncio.create_task(self._execute(run, start))

    # -- reading ----------------------------------------------------------------------------

    def get(self, run_id: str) -> WorkflowRun:
        try:
            return self._runs[run_id]
        except KeyError:
            raise WorkflowError(f"no workflow run {run_id!r}") from None

    def list(self, session_id: str = "") -> list[WorkflowRun]:
        runs = [r for r in self._runs.values() if not session_id or r.session_id == session_id]
        return sorted(runs, key=lambda r: r.created_at, reverse=True)

    def notifications(self) -> list[dict[str, Any]]:
        out = []
        for run in sorted(self._runs.values(), key=lambda r: r.updated_at, reverse=True):
            if run.status not in NOTIFY_ON:
                continue
            out.append(
                {
                    "run_id": run.id,
                    "title": run.workflow.title,
                    "status": run.status,
                    "message": _notice(run),
                    "at": run.updated_at,
                    "read": run.read,
                }
            )
        return out

    def mark_read(self, run_ids: list[str] | None = None) -> None:
        for run in self._runs.values():
            if run_ids is None or run.id in run_ids:
                run.read = True

    # -- canvases ---------------------------------------------------------------------------

    def canvas(self, session_id: str) -> list[dict[str, Any]]:
        """What a conversation has placed on its canvas: objects and runs, with positions."""
        return self._canvases.get(session_id, [])

    def canvas_object(self, session_id: str, key: str) -> dict[str, Any]:
        """An object the conversation placed on its canvas, by its key (``type/id``)."""
        for item in self.canvas(session_id):
            if item.get("kind") == "object" and item.get("id") == key and item.get("object"):
                return item["object"]
        raise WorkflowError(f"no {key!r} on this conversation's canvas; the user adds the tile there first")

    def save_canvas(self, session_id: str, items: list[dict[str, Any]]) -> None:
        self._canvases.pop(session_id, None)
        self._canvases[session_id] = items
        while len(self._canvases) > MAX_CANVASES:
            self._canvases.popitem(last=False)

    # -- decisions --------------------------------------------------------------------------

    def _waiting_step(self, run: WorkflowRun) -> StepRun:
        for sr in run.steps:
            if sr.status == "awaiting_approval":
                return sr
        raise WorkflowError("this run is not waiting for approval")

    def approve(self, run_id: str) -> WorkflowRun:
        run = self.get(run_id)
        self._waiting_step(run).approved = True
        run._decision.set()
        return run

    def reject(self, run_id: str, reason: str = "") -> WorkflowRun:
        run = self.get(run_id)
        sr = self._waiting_step(run)
        sr.approved = False
        sr.error = reason or "rejected"
        run._decision.set()
        return run

    def cancel(self, run_id: str) -> WorkflowRun:
        run = self.get(run_id)
        if run.status in ("completed", "failed", "cancelled"):
            raise WorkflowError(f"the run is already {run.status}")
        self._stop(run, "cancelled by user")
        if run._task is not None:
            run._task.cancel()
        return run

    def retry(self, run_id: str) -> WorkflowRun:
        run = self.get(run_id)
        if run.status != "failed":
            raise WorkflowError("only a failed run can be retried")
        start = next(i for i, sr in enumerate(run.steps) if sr.status == "failed")
        for sr in run.steps[start:]:
            sr.status, sr.output, sr.error, sr.approved = "pending", None, "", None
            sr.started_at = sr.finished_at = None
        run.error = ""
        run.set_status("running")
        self._launch(run, start)
        return run

    def _stop(self, run: WorkflowRun, why: str) -> None:
        for sr in run.steps:
            if sr.status in ("pending", "running", "awaiting_approval"):
                sr.status = "cancelled"
                sr.finished_at = _now()
        run.set_status("cancelled", why)

    # -- execution --------------------------------------------------------------------------

    async def _execute(self, run: WorkflowRun, start: int) -> None:
        for sr in run.steps[start:]:
            if run.status == "cancelled":
                return
            if sr.needs_approval and sr.approved is not True:
                sr.status = "awaiting_approval"
                run.set_status("awaiting_approval")
                await run._decision.wait()
                run._decision.clear()
                if run.status == "cancelled":
                    return
                if sr.approved is False:
                    sr.status = "skipped"
                    sr.finished_at = _now()
                    self._stop(run, f"step '{sr.step.title}' was not approved")
                    return
                run.set_status("running")
                if sr.step.kind == "approval":
                    sr.status, sr.output, sr.finished_at = "completed", {"approved": True}, _now()
                    continue
            sr.status, sr.started_at = "running", _now()
            run.updated_at = sr.started_at
            try:
                sr.output = await self._run_step(run, sr.step)
            except asyncio.CancelledError:
                self._stop(run, "cancelled by user")
                raise
            except (ActionError, WorkflowError) as exc:
                self._fail(run, sr, str(exc))
                return
            except Exception as exc:  # a step bug must not leave the run hanging as "running"
                self._fail(run, sr, f"{type(exc).__name__}: {exc}")
                return
            sr.status, sr.finished_at = "completed", _now()
        run.set_status("completed")

    @staticmethod
    def _fail(run: WorkflowRun, sr: StepRun, error: str) -> None:
        sr.status, sr.error, sr.finished_at = "failed", error, _now()
        run.set_status("failed", f"step '{sr.step.title}' failed: {error}")

    async def _run_step(self, run: WorkflowRun, step: Step) -> Any:
        namespace = {
            "inputs": run.inputs,
            "context": run.context,
            "objects": run.drop,
            "steps": {
                sr.step.id: {"status": sr.status, "output": sr.output} for sr in run.steps if sr.status == "completed"
            },
        }
        if step.kind == "action":
            action = ACTIONS[step.action or ""]
            args = action.check_args(render(step.args, namespace))
            async with self._api_factory() as client:
                return await action.invoke(ControllerApi(client), args)
        if step.kind == "ask":
            return {"text": await self._asker(str(render(step.prompt or "", namespace)), run)}
        if step.kind == "navigate":
            route = str(render(step.to or "", namespace))
            if not route.startswith("/") or route[1:2] in ("/", "\\"):
                raise WorkflowError(f"navigate target must be a path inside the UI, got {route!r}")
            return {"route": route}
        return {"approved": True}

    # -- threads ----------------------------------------------------------------------------

    async def query(self, action_name: str, args: dict[str, Any]) -> Any:
        """Run one read-only action now, outside any workflow (for answering questions)."""
        action = ACTIONS.get(action_name)
        if action is None:
            raise WorkflowError(f"unknown action {action_name!r}; known: {', '.join(sorted(ACTIONS))}")
        if action.writes:
            raise WorkflowError(f"{action_name} changes or runs something: start it as a workflow step instead")
        async with self._api_factory() as client:
            return await action.invoke(ControllerApi(client), action.check_args(dict(args)))

    def call_soon(self, fn: Callable[[], Any], timeout_s: float = 120) -> Any:
        """Run ``fn`` (sync or async) on the controller loop from a worker thread and return its result."""
        if self.loop is None or not self.loop.is_running():
            raise WorkflowError("the controller's event loop is not available")

        async def wrapper() -> Any:
            result = fn()
            return await result if inspect.isawaitable(result) else result

        return asyncio.run_coroutine_threadsafe(wrapper(), self.loop).result(timeout=timeout_s)


def _check_drop(workflow: Workflow, drop: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """A workflow that accepts objects needs them, of the types it accepts; others take none."""
    accepts = workflow.accepts
    if accepts is None:
        if drop:
            raise WorkflowError(f"workflow {workflow.name!r} does not take dropped objects")
        return {}
    roles = {"subject": accepts.object, **({"target": accepts.onto} if accepts.onto else {})}
    for role, wanted in roles.items():
        got = (drop.get(role) or {}).get("type")
        if got != wanted:
            raise WorkflowError(f"workflow {workflow.name!r} needs a {wanted} as its {role}, got {got or 'nothing'}")
    if not accepts.onto and drop.get("target"):
        raise WorkflowError(f"workflow {workflow.name!r} takes one {accepts.object}, not a drop onto another object")
    return {role: drop[role] for role in roles}


def _notice(run: WorkflowRun) -> str:
    if run.status == "awaiting_approval":
        waiting = next((sr for sr in run.steps if sr.status == "awaiting_approval"), None)
        return f"Waiting for your approval: {waiting.step.title}" if waiting else "Waiting for your approval"
    if run.status == "failed":
        return run.error
    return (run.summary or f"{len(run.steps)} steps completed")[:400]


_manager: Optional[RunManager] = None


def set_manager(manager: Optional[RunManager]) -> None:
    global _manager
    _manager = manager


def get_manager() -> RunManager:
    if _manager is None:
        raise WorkflowError(
            "the assistant runs inside the mas-lab controller; start it with the lab UI or mas-lab serve"
        )
    return _manager
