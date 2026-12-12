#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Assistant tools: read the project, list and start workflows, follow a run.

They work inside the mas-lab controller only: the chat turn runs on a worker thread and
reaches the controller's workflow engine on its event loop.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List

from mas.runtime.contracts import ToolContract

MAX_OUTPUT = 4_000


def _engine():
    from mas.lab.controller.assistant import chat
    from mas.lab.controller.assistant.engine import get_manager

    return get_manager(), chat


def _guard(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except ImportError:
        return {"error": "the assistant tools run inside the mas-lab controller (the lab UI)"}
    except ValueError as exc:  # WorkflowError and ActionError messages are written to be shown
        return {"error": str(exc)}
    except RuntimeError as exc:
        return {"error": str(exc)}


def _trim(value: Any) -> Any:
    text = json.dumps(value, default=str)
    if len(text) <= MAX_OUTPUT:
        return value
    return {"truncated": True, "preview": text[:MAX_OUTPUT]}


def run_view(run: Dict[str, Any]) -> Dict[str, Any]:
    """What the model needs from a run: where it is, what is waiting, short outputs."""
    return {
        "run_id": run["id"],
        "title": run["title"],
        "status": run["status"],
        "error": run["error"] or None,
        "summary": run["summary"] or None,
        "steps": [
            {
                "id": s["id"],
                "title": s["title"],
                "status": s["status"],
                "needs_approval": s["needs_approval"],
                "error": s["error"] or None,
                "output": _trim(s["output"]) if s["status"] == "completed" else None,
            }
            for s in run["steps"]
        ],
        "note": NOTES.get(run["status"]),
    }


NOTES = {
    "awaiting_approval": "Waiting for the user's approval in the Actions tab. Tell them what is waiting; do not retry.",
    "running": "Still running; its progress shows on the canvas. Do not guess how it ends.",
    "failed": "The run failed. Tell the user the error as given; never say a failed step succeeded.",
}
# How long start-workflow waits for a run to reach approval, an end, or a failure (the tool times out at 60s).
SETTLE_SECONDS = 30
SETTLE_POLL_SECONDS = 0.5


def _chat_session() -> str:
    """The chat thread this tool call belongs to; read on the worker thread, where the turn's context is."""
    from mas.lab.controller.assistant.engine import CHAT_SESSION

    return CHAT_SESSION.get()


def _context(arguments: Dict[str, Any]) -> Dict[str, str]:
    return {k: str(arguments[k]) for k in ("library", "app") if arguments.get(k)}


class ProjectQueryTool(ToolContract):
    NAME = "project-query"

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": (
                    "Read the project now, without starting a workflow: list-libraries, list-apps, get-app, "
                    "list-tools, list-experiments, validate-app, get-job. Read-only; running apps or "
                    "experiments needs start-workflow."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "description": "A read-only action name."},
                        "args": {
                            "type": "object",
                            "description": 'The action\'s arguments, e.g. {"library": "samples", "app": "qa-mas"}.',
                        },
                    },
                    "required": ["action"],
                },
            }
        ]

    def call_tool(self, name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if name != self.NAME:
            return None

        def go() -> Any:
            manager, _ = _engine()
            return _trim(manager.call_soon(lambda: manager.query(arguments["action"], arguments.get("args") or {})))

        return _guard(go)


class ListWorkflowsTool(ToolContract):
    NAME = "list-workflows"

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": (
                    "List the workflow catalog (name, slash command, what it needs, its steps) and the actions "
                    "an ad-hoc workflow step may call."
                ),
                "parameters": {"type": "object", "properties": {}},
            }
        ]

    def call_tool(self, name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if name != self.NAME:
            return None

        def go() -> Any:
            manager, chat = _engine()
            workflows, problems = manager.call_soon(chat.catalog)
            from mas.lab.controller.assistant.actions import ACTIONS

            return {
                "workflows": [w.summary() for w in workflows.values()],
                "actions": [a.describe() for a in ACTIONS.values()],
                "problems": problems or None,
            }

        return _guard(go)


class StartWorkflowTool(ToolContract):
    NAME = "start-workflow"

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": (
                    "Start a workflow: a catalog one by `workflow` name, or an ad-hoc one from `steps` when no "
                    "catalog workflow fits. A workflow that `accepts` objects takes canvas tiles by key in "
                    "`objects`: {subject: 'company/Acme'} or, for a drop, {subject: <key>, target: <key>}. "
                    "Steps are {id, title, kind: action|ask|navigate|approval, action, "
                    "with, prompt, to, message}; templates like {{ inputs.app }} or {{ steps.<id>.output }} "
                    "carry values between steps. Steps that run or change something wait for the user's "
                    "approval. Returns the run once it waits for approval, ends or fails (or after 30s)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "workflow": {"type": "string", "description": "Catalog workflow name."},
                        "inputs": {"type": "object", "description": "Workflow inputs as strings."},
                        "objects": {
                            "type": "object",
                            "description": "Canvas tile keys for a workflow that accepts objects: subject, target.",
                        },
                        "library": {"type": "string", "description": "The library the user is working in."},
                        "app": {"type": "string", "description": "The app the user is working on, if any."},
                        "title": {"type": "string", "description": "Title for an ad-hoc workflow."},
                        "steps": {"type": "array", "items": {"type": "object"}, "description": "Ad-hoc steps."},
                    },
                },
            }
        ]

    def call_tool(self, name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if name != self.NAME:
            return None

        def go() -> Any:
            manager, chat = _engine()
            inputs = {k: str(v) for k, v in (arguments.get("inputs") or {}).items()}
            context = _context(arguments)
            session = _chat_session()
            keys = arguments.get("objects") or {}

            def start() -> Dict[str, Any]:
                if arguments.get("workflow"):
                    workflows, _ = chat.catalog()
                    workflow = workflows.get(arguments["workflow"])
                    if workflow is None:
                        raise ValueError(f"no workflow {arguments['workflow']!r}; call list-workflows")
                    drop = {
                        role: manager.canvas_object(session, str(keys[role]))
                        for role in ("subject", "target")
                        if keys.get(role)
                    }
                    run = manager.start(
                        workflow,
                        inputs=inputs,
                        context=context,
                        origin="assistant",
                        session_id=session,
                        drop=drop or None,
                    )
                elif arguments.get("steps"):
                    run = manager.start_adhoc(
                        arguments.get("title") or "", arguments["steps"], inputs=inputs, context=context
                    )
                else:
                    raise ValueError("needs: workflow or steps")
                return run.to_dict()

            run = manager.call_soon(start)
            deadline = time.monotonic() + SETTLE_SECONDS
            while run["status"] == "running" and time.monotonic() < deadline:
                time.sleep(SETTLE_POLL_SECONDS)
                run = manager.call_soon(lambda: manager.get(run["id"]).to_dict())
            return run_view(run)

        return _guard(go)


class WorkflowStatusTool(ToolContract):
    NAME = "workflow-status"

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": self.NAME,
                "description": "The current status, step outputs and summary of a workflow run.",
                "parameters": {
                    "type": "object",
                    "properties": {"run_id": {"type": "string", "description": "The run id from start-workflow."}},
                    "required": ["run_id"],
                },
            }
        ]

    def call_tool(self, name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if name != self.NAME:
            return None

        def go() -> Any:
            manager, _ = _engine()
            return run_view(manager.call_soon(lambda: manager.get(str(arguments["run_id"])).to_dict()))

        return _guard(go)
