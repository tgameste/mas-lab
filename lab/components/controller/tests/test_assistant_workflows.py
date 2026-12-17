#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Assistant workflows: definitions, templates, and the run engine (approvals, failures, retry)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from mas.lab.controller.assistant import actions as actions_mod
from mas.lab.controller.assistant.engine import CHAT_SESSION, RunManager
from mas.lab.controller.assistant.workflows import (
    WorkflowError,
    load_catalog,
    parse_workflow,
    render,
    resolve_inputs,
)

LIBRARIES = {
    "libraries": [
        {"dir": "broken", "name": "Broken", "kind": "library"},
        {"dir": "demo", "name": "Demo Lab", "kind": "library"},
        {"dir": "demo-app", "name": "Demo App", "kind": "app"},
        {"dir": "library-demo", "name": "Library Demo", "kind": "library"},
    ]
}
APPS = {"mas_resources": {"trip-planner": {"path": "apps/trip-planner/mas.yaml", "agents": {"planner.yaml": "x"}}}}


def _controller(calls: list):
    """A fake controller: list apps, run an app (a job), poll the job."""

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, json.loads(request.content or b"null")))
        path = request.url.path
        if path == "/api/libraries":
            return httpx.Response(200, json=LIBRARIES)
        if path.endswith("/experiments"):
            names = [{"name": "e1"}] if path == "/api/libraries/demo/experiments" else []
            return httpx.Response(200, json={"experiments": names})
        if path == "/api/libraries/demo/apps":
            return httpx.Response(200, json=APPS)
        if path == "/api/libraries/demo/run-mas":
            return httpx.Response(202, json={"job_id": "j1"})
        if path == "/api/jobs/j1":
            return httpx.Response(200, json={"id": "j1", "status": "completed", "response": "Paris in May."})
        if path == "/api/libraries/broken/apps":
            return httpx.Response(404, json={"detail": "Library 'broken' not found"})
        return httpx.Response(404, json={"detail": "nope"})

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://controller")


async def _asker(prompt: str, run) -> str:
    return f"summary of: {prompt}"


def _manager(calls: list) -> RunManager:
    return RunManager(_controller(calls), _asker)


async def _settle(manager: RunManager, run_id: str, *states: str) -> dict:
    for _ in range(200):
        run = manager.get(run_id).to_dict()
        if run["status"] in states:
            return run
        await asyncio.sleep(0.01)
    raise AssertionError(f"run stuck in {run['status']}")


RUN_APP = {
    "name": "run-app",
    "title": "Run an app",
    "command": "/run",
    "requires": ["library"],
    "inputs": [{"name": "library"}, {"name": "app", "required": True}, {"name": "query", "required": True}],
    "steps": [
        {
            "id": "apps",
            "title": "Find the app",
            "kind": "action",
            "action": "list-apps",
            "with": {"library": "{{ inputs.library }}"},
        },
        {
            "id": "run",
            "title": "Run it",
            "kind": "action",
            "action": "run-app",
            "with": {"library": "{{ inputs.library }}", "app": "{{ inputs.app }}", "query": "{{ inputs.query }}"},
        },
        {"id": "sum", "title": "Summarise", "kind": "ask", "prompt": "Answer was: {{ steps.run.output.response }}"},
        {"id": "open", "title": "Open the app", "kind": "navigate", "to": "/apps/{{ inputs.app }}"},
    ],
}


@pytest.fixture(autouse=True)
def _fast_polls(monkeypatch):
    monkeypatch.setattr(actions_mod, "JOB_POLL_SECONDS", 0)


# -- definitions --------------------------------------------------------------------------


def test_parse_and_summary():
    wf = parse_workflow(RUN_APP, library="demo")
    summary = wf.summary()
    assert summary["command"] == "/run" and summary["library"] == "demo"
    assert [s["writes"] for s in summary["steps"]] == [False, True, False, False]


@pytest.mark.parametrize(
    "change,problem",
    [
        ({"steps": [{"id": "a", "title": "A", "kind": "action", "action": "rm-rf"}]}, "unknown action"),
        ({"steps": [{"id": "a", "title": "A", "kind": "ask"}]}, "needs 'prompt'"),
        ({"steps": [{"id": "a", "title": "A", "kind": "navigate", "to": "https://evil.example"}]}, "starting with '/'"),
        ({"steps": [{"id": "a", "title": "A", "kind": "approval"}] * 2}, "duplicate step id"),
        ({"steps": []}, "steps"),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_bad_definitions_are_refused(change, problem):
    with pytest.raises(WorkflowError, match=problem):
        parse_workflow({**RUN_APP, **change})


def test_catalog_skips_bad_files_and_duplicates(tmp_path):
    import yaml

    for lib in ("one", "two"):
        (tmp_path / lib / "workflows").mkdir(parents=True)
        (tmp_path / lib / "workflows" / "run.yaml").write_text(yaml.safe_dump(RUN_APP))
    (tmp_path / "one" / "workflows" / "bad.yaml").write_text("name: bad\nsteps: []\n")
    catalog, problems = load_catalog({"one": tmp_path / "one", "two": tmp_path / "two"})
    assert list(catalog) == ["run-app"] and catalog["run-app"].library == "one"
    assert len(problems) == 2 and any("already defined" in p for p in problems)


def test_render_templates():
    ns = {"inputs": {"app": "trip"}, "steps": {"a": {"output": {"items": [{"n": 1}]}}}}
    assert render("{{ steps.a.output }}", ns) == {"items": [{"n": 1}]}
    assert render("app={{ inputs.app }} n={{ steps.a.output.items.0.n }}", ns) == "app=trip n=1"
    assert render({"x": ["{{ inputs.app }}"]}, ns) == {"x": ["trip"]}
    with pytest.raises(WorkflowError, match="has no value"):
        render("{{ inputs.missing }}", ns)
    with pytest.raises(WorkflowError):
        render("{{ inputs.__class__ }}", {"inputs": {}})


def test_inputs_come_from_context_and_requirements_are_checked():
    wf = parse_workflow(RUN_APP)
    assert resolve_inputs(wf, {"app": "trip", "query": "q"}, {"library": "demo"}) == {
        "library": "demo",
        "app": "trip",
        "query": "q",
    }
    with pytest.raises(WorkflowError, match="'app' is required"):
        resolve_inputs(wf, {"query": "q"}, {"library": "demo"})
    with pytest.raises(WorkflowError, match="needs a selected library"):
        resolve_inputs(wf, {"app": "a", "query": "q"}, {})


# -- engine -------------------------------------------------------------------------------


async def test_write_step_waits_for_approval_then_runs_to_completion():
    calls: list = []
    manager = _manager(calls)
    run = manager.start(
        parse_workflow(RUN_APP), inputs={"app": "trip-planner", "query": "Where?"}, context={"library": "demo"}
    )

    waiting = await _settle(manager, run.id, "awaiting_approval")
    assert [s["status"] for s in waiting["steps"]] == ["completed", "awaiting_approval", "pending", "pending"]
    assert not any(path.endswith("run-mas") for _, path, _ in calls)  # nothing ran before approval
    assert manager.notifications()[0]["message"] == "Waiting for your approval: Run it"

    manager.approve(run.id)
    done = await _settle(manager, run.id, "completed")
    assert (
        "POST",
        "/api/libraries/demo/run-mas",
        {"mas_path": "apps/trip-planner/mas.yaml", "query": "Where?", "timeout": 300},
    ) in calls
    assert done["steps"][1]["output"]["response"] == "Paris in May."
    assert done["summary"] == "summary of: Answer was: Paris in May."
    assert done["steps"][3]["output"] == {"route": "/apps/trip-planner"}
    assert manager.notifications()[0]["status"] == "completed" and not manager.notifications()[0]["read"]
    manager.mark_read()
    assert manager.notifications()[0]["read"]


async def test_rejecting_a_write_step_cancels_the_run():
    calls: list = []
    manager = _manager(calls)
    run = manager.start(
        parse_workflow(RUN_APP), inputs={"app": "trip-planner", "query": "q"}, context={"library": "demo"}
    )
    await _settle(manager, run.id, "awaiting_approval")
    manager.reject(run.id, "not now")
    done = await _settle(manager, run.id, "cancelled")
    assert [s["status"] for s in done["steps"]] == ["completed", "skipped", "cancelled", "cancelled"]
    assert "not approved" in done["error"]
    assert not any(path.endswith("run-mas") for _, path, _ in calls)


async def test_failure_is_reported_and_retry_resumes_from_the_failed_step():
    calls: list = []
    manager = _manager(calls)
    wf = parse_workflow(
        {
            "name": "apps",
            "title": "Apps",
            "inputs": [{"name": "library"}],
            "steps": [
                {
                    "id": "apps",
                    "title": "List",
                    "kind": "action",
                    "action": "list-apps",
                    "with": {"library": "{{ inputs.library }}"},
                },
            ],
        }
    )
    run = manager.start(wf, context={"library": "broken"})
    failed = await _settle(manager, run.id, "failed")
    assert "Library 'broken' not found" in failed["steps"][0]["error"] and "List" in failed["error"]

    run.inputs["library"] = "demo"
    manager.retry(run.id)
    done = await _settle(manager, run.id, "completed")
    assert done["steps"][0]["output"][0]["name"] == "trip-planner"


async def test_cancel_while_waiting():
    manager = _manager([])
    wf = parse_workflow({"name": "gate", "title": "Gate", "steps": [{"id": "ok", "title": "OK?", "kind": "approval"}]})
    run = manager.start(wf)
    await _settle(manager, run.id, "awaiting_approval")
    manager.cancel(run.id)
    assert (await _settle(manager, run.id, "cancelled"))["steps"][0]["status"] == "cancelled"
    with pytest.raises(WorkflowError, match="already cancelled"):
        manager.cancel(run.id)


async def test_adhoc_runs_use_the_same_checks_and_join_the_chat_session():
    manager = _manager([])
    with pytest.raises(WorkflowError, match="unknown action"):
        manager.start_adhoc("x", [{"id": "a", "title": "A", "kind": "action", "action": "shell"}])
    CHAT_SESSION.set("assistant:abc")
    run = manager.start_adhoc(
        "List apps",
        [
            {
                "id": "a",
                "title": "A",
                "kind": "action",
                "action": "list-apps",
                "with": {"library": "{{ inputs.library }}"},
            }
        ],
        inputs={"library": "demo"},
    )
    done = await _settle(manager, run.id, "completed")
    assert done["adhoc"] and done["origin"] == "assistant" and done["session_id"] == "assistant:abc"
    assert [r.id for r in manager.list("assistant:abc")] == [run.id]


async def test_unknown_action_arguments_fail_the_step():
    manager = _manager([])
    wf = parse_workflow(
        {
            "name": "x",
            "title": "X",
            "steps": [
                {
                    "id": "a",
                    "title": "A",
                    "kind": "action",
                    "action": "list-apps",
                    "with": {"library": "demo", "rm": "1"},
                }
            ],
        }
    )
    run = manager.start(wf)
    assert "unknown argument" in (await _settle(manager, run.id, "failed"))["steps"][0]["error"]


async def test_an_app_job_that_fails_fails_its_step():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/libraries":
            return httpx.Response(200, json=LIBRARIES)
        if request.url.path == "/api/libraries/demo/apps":
            return httpx.Response(200, json=APPS)
        if request.url.path == "/api/libraries/demo/run-mas":
            return httpx.Response(202, json={"job_id": "j1"})
        return httpx.Response(
            200,
            json={"id": "j1", "status": "failed", "error": "exit code 1", "stderr": "boom\nno tool server\n"},
        )

    client = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://controller")  # noqa: E731
    manager = RunManager(client, _asker)
    run = manager.start(
        parse_workflow(RUN_APP), inputs={"app": "trip-planner", "query": "Where?"}, context={"library": "demo"}
    )
    await _settle(manager, run.id, "awaiting_approval")
    manager.approve(run.id)
    failed = await _settle(manager, run.id, "failed")
    assert failed["steps"][1]["status"] == "failed"
    assert failed["steps"][1]["error"] == "job j1 failed: exit code 1; no tool server"
    assert failed["steps"][2]["status"] == "pending"


@pytest.mark.parametrize("library", ["..", ".", ""])
async def test_dot_segments_cannot_reach_other_routes(library):
    calls: list = []
    manager = _manager(calls)
    run = manager.start_adhoc(
        "List apps",
        [{"id": "a", "title": "A", "kind": "action", "action": "list-apps", "with": {"library": library}}],
    )
    failed = await _settle(manager, run.id, "failed")
    assert failed["steps"][0]["status"] == "failed"
    assert all(path == "/api/libraries" for _, path, _ in calls)


@pytest.mark.parametrize("where", ["/evil.example", "\\evil.example"])
async def test_navigate_stays_inside_the_ui(where):
    manager = _manager([])
    run = manager.start_adhoc(
        "Go",
        [{"id": "n", "title": "N", "kind": "navigate", "to": "/{{ inputs.where }}"}],
        inputs={"where": where},
    )
    failed = await _settle(manager, run.id, "failed")
    assert "path inside the UI" in failed["steps"][0]["error"]


async def test_libraries_are_listed_by_id_and_found_by_display_name():
    calls: list = []
    manager = _manager(calls)
    manager.loop = asyncio.get_running_loop()
    libs = await manager.query("list-libraries", {})
    assert [lib["library"] for lib in libs] == ["broken", "demo"]
    assert libs[1]["title"] == "Demo Lab"
    apps = await manager.query("list-apps", {"library": "Demo Lab"})
    assert apps[0]["name"] == "trip-planner"
    assert ("GET", "/api/libraries/demo/apps", None) in calls


async def test_an_unknown_app_names_the_apps_the_library_has():
    manager = _manager([])
    for action in ("validate-app", "get-app"):
        with pytest.raises(
            actions_mod.ActionError, match="no app 'create-bio' in library 'demo'; its apps are: trip-planner"
        ):
            await manager.query(action, {"library": "demo", "app": "create-bio"})


async def test_experiments_across_the_project_skip_app_scopes_and_aliases():
    calls: list = []
    manager = _manager(calls)
    found = await manager.query("list-experiments", {})
    assert found == {"demo": {"kind": "library", "experiments": ["e1"]}}
    asked = {path for _, path, _ in calls if path.endswith("/experiments")}
    assert asked == {"/api/libraries/demo/experiments", "/api/libraries/broken/experiments"}


def test_tool_results_become_typed_objects(tmp_path):
    from mas.lab.controller.assistant.objects import load_sources, run_objects

    (tmp_path / "objects").mkdir()
    (tmp_path / "objects" / "contact.yaml").write_text(
        "name: contact\ntool: bio\ntype: contact\nid: email\ntitle: profile.full_name\n"
        "subtitle: profile.title\nfields: {email: email, company: profile.company, missing: profile.nope}\n"
    )
    (tmp_path / "objects" / "events.yaml").write_text(
        "name: events\ntool: find-events\ntype: event\neach: events\nid: id\ntitle: name\n"
    )
    (tmp_path / "objects" / "bad.yaml").write_text("name: bad\ntool: x\ntype: Not A Type\nid: id\ntitle: t\n")
    sources, problems = load_sources({"demo": tmp_path})
    assert [s.name for s in sources] == ["contact", "events"] and "bad.yaml" in problems[0]

    bio = {"email": "a@b.co", "profile": {"full_name": "Ann Bee", "title": "VP", "company": "Acme"}}
    steps = [
        {"output": {"tool_results": [{"tool": "bio", "output": bio}, {"tool": "bio", "output": {"email": "x@y.z"}}]}},
        {"output": {"tool_results": [{"tool": "find-events", "output": {"events": [{"id": "e1", "name": "TNF"}]}}]}},
        {"output": {"route": "/x"}},
        {"output": None},
    ]
    objects = run_objects(steps, sources)
    assert [o["key"] for o in objects] == ["contact/a@b.co", "event/e1"]
    assert objects[0] == {
        "key": "contact/a@b.co",
        "type": "contact",
        "id": "a@b.co",
        "title": "Ann Bee",
        "subtitle": "VP",
        "fields": {"email": "a@b.co", "company": "Acme"},
        "source": {"library": "demo", "tool": "bio"},
    }


def test_drop_objects_fill_templates():
    wf = parse_workflow(
        {
            "name": "offer",
            "title": "Offer",
            "accepts": {"object": "contact", "onto": "event"},
            "steps": [{"id": "a", "title": "A", "kind": "navigate", "to": "/x/{{ objects.subject.id }}"}],
        }
    )
    assert (
        render(
            "{{ objects.target.title }} for {{ objects.subject.id }}",
            {"objects": {"subject": {"id": "a@b.co"}, "target": {"title": "TNF"}}},
        )
        == "TNF for a@b.co"
    )
    with pytest.raises(WorkflowError, match="accepts|Input should match"):
        parse_workflow({**wf.model_dump(exclude={"library"}), "accepts": {"object": "Contact", "onto": "event"}})


def test_tool_results_come_from_the_run_events_without_raw_records(tmp_path):
    run_dir = tmp_path / f"{actions_mod.RUN_EVENTS_DIR_PREFIX}x"
    events = run_dir / "traces" / "events.jsonl"
    events.parent.mkdir(parents=True)
    bio = {"email": "a@b.co", "short_bio": "Short.", "record": {"raw": 1}}
    batch = {"results": [{"email": "c@d.co", "record": {"raw": 2}}]}
    rows = [
        {"kind": "tool_call_start", "tool_name": "generate-contact-bio"},
        {"kind": "tool_call_end", "tool_name": "generate-contact-bio", "output": json.dumps(bio)},
        {"kind": "tool_call_end", "tool_name": "read_skill_file", "output": "plain text"},
        {"kind": "tool_call_end", "tool_name": "generate-contact-bios", "output": json.dumps(batch)},
    ]
    events.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")

    assert actions_mod._tool_results(str(events)) == [
        {"tool": "generate-contact-bio", "output": {"email": "a@b.co", "short_bio": "Short."}},
        {"tool": "generate-contact-bios", "output": {"results": [{"email": "c@d.co"}]}},
    ]
    assert not run_dir.exists()
    assert actions_mod._tool_results(None) == [] and actions_mod._tool_results(str(events)) == []
