#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import asyncio
import importlib.util
import threading
from pathlib import Path

import pytest
import yaml
from mas.lab.controller.assistant import engine as engine_mod
from mas.lab.controller.assistant.engine import RunManager
from mas.lab.controller.assistant.workflows import load_catalog

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {
    "project-query": "ProjectQueryTool",
    "list-workflows": "ListWorkflowsTool",
    "start-workflow": "StartWorkflowTool",
    "workflow-status": "WorkflowStatusTool",
}


@pytest.fixture(scope="module")
def tools():
    spec = importlib.util.spec_from_file_location("assistant_tools", ROOT / "tools" / "assistant_tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_shipped_workflow_is_valid():
    catalog, problems = load_catalog({"assistant": ROOT})
    assert problems == []
    assert set(catalog) == {p.stem for p in (ROOT / "workflows").glob("*.yaml")}
    commands = [w.command for w in catalog.values()]
    assert len(commands) == len(set(commands)) and all(commands)


@pytest.mark.parametrize("manifest,cls", TOOLS.items())
def test_tool_manifests_match_the_implementation(tools, manifest, cls):
    doc = yaml.safe_load((ROOT / "tools" / f"{manifest}.tool.yaml").read_text())
    advertised = getattr(tools, cls)().list_tools()[0]
    assert doc["spec"]["impl"]["class_name"] == cls and doc["metadata"]["name"] == advertised["name"]
    assert {p["name"] for p in doc["spec"]["parameters"]} == set(advertised["parameters"]["properties"])


def test_tools_report_a_missing_engine_instead_of_raising(tools, monkeypatch):
    monkeypatch.setattr(engine_mod, "_manager", None)
    out = tools.WorkflowStatusTool().call_tool("workflow-status", {"run_id": "x"})
    assert "inside the mas-lab controller" in out["error"]


class _Loop:
    """A controller-like event loop on a background thread, as the chat turn sees it."""

    def __enter__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        return self.loop

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


def test_tools_drive_the_engine_from_a_worker_thread(tools, monkeypatch):
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/libraries":
            return httpx.Response(
                200, json={"libraries": [{"dir": "samples", "name": "Samples", "description": "Samples"}]}
            )
        return httpx.Response(404, json={"detail": "nope"})

    async def asker(prompt, run):
        return "summary"

    manager = RunManager(lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://c"), asker)
    monkeypatch.setattr(engine_mod, "_manager", manager)
    from mas.lab.controller.assistant import chat

    monkeypatch.setattr(chat, "catalog", lambda: load_catalog({"assistant": ROOT}))

    with _Loop() as loop:
        manager.loop = loop
        assert (
            tools.ProjectQueryTool().call_tool("project-query", {"action": "list-libraries"})[0]["library"] == "samples"
        )
        refused = tools.ProjectQueryTool().call_tool(
            "project-query", {"action": "run-app", "args": {"library": "s", "app": "a", "query": "q"}}
        )
        assert "start it as a workflow step" in refused["error"]

        listed = tools.ListWorkflowsTool().call_tool("list-workflows", {})
        assert "run-app" in {w["name"] for w in listed["workflows"]}

        started = tools.StartWorkflowTool().call_tool("start-workflow", {"workflow": "project-overview"})
        for _ in range(200):
            status = tools.WorkflowStatusTool().call_tool("workflow-status", {"run_id": started["run_id"]})
            if status["status"] == "completed":
                break
            threading.Event().wait(0.01)
        assert status["status"] == "completed" and status["summary"] == "summary"

        gated = tools.StartWorkflowTool().call_tool(
            "start-workflow", {"workflow": "run-app", "library": "samples", "app": "qa", "inputs": {"query": "hi"}}
        )
        for _ in range(200):
            gated = tools.WorkflowStatusTool().call_tool("workflow-status", {"run_id": gated["run_id"]})
            if gated["status"] != "running":
                break
            threading.Event().wait(0.01)
        # validate-app hits the fake controller's 404 first, so the run fails before the gated step
        assert gated["status"] == "failed"

        missing = tools.StartWorkflowTool().call_tool(
            "start-workflow", {"workflow": "run-app", "inputs": {"query": "q"}}
        )
        assert "needs a selected library" in missing["error"]
