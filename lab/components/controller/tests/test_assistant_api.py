#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Assistant endpoints against the demo library: catalog, a real in-process run, approvals."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

_DEMO_LAB = Path(__file__).resolve().parent / "fixtures" / "demo_lab"

APP_REVIEW = {
    "name": "app-review",
    "title": "App review",
    "description": "List the apps, read one and validate it.",
    "command": "/review",
    "requires": ["library"],
    "inputs": [{"name": "library"}, {"name": "app", "required": True}],
    "steps": [
        {
            "id": "apps",
            "title": "List apps",
            "kind": "action",
            "action": "list-apps",
            "with": {"library": "{{ inputs.library }}"},
        },
        {
            "id": "read",
            "title": "Read the app",
            "kind": "action",
            "action": "get-app",
            "with": {"library": "{{ inputs.library }}", "app": "{{ inputs.app }}"},
        },
        {"id": "gate", "title": "Go on?", "kind": "approval", "message": "Validate now?"},
        {
            "id": "check",
            "title": "Validate",
            "kind": "action",
            "action": "validate-app",
            "with": {"library": "{{ inputs.library }}", "app": "{{ inputs.app }}"},
        },
    ],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from mas.lab.controller import fastapi_app
    from mas.lab.controller.lab_registry import LabRegistry
    from mas.lab.controller.manifest_store import ManifestStore

    lab = tmp_path / "demo_lab"
    shutil.copytree(_DEMO_LAB, lab)
    (lab / "workflows").mkdir()
    (lab / "workflows" / "app-review.yaml").write_text(yaml.safe_dump(APP_REVIEW))
    registry = LabRegistry(workspace=None)
    registry._libraries = {"demo": lab}
    registry._library_sources = {"demo": "test-fixture"}
    store = ManifestStore(registry=registry)
    store._libraries = {"demo": lab}
    monkeypatch.setattr("mas.lab.controller.deps.get_manifest_store", lambda: store)
    with TestClient(fastapi_app.create_app()) as c:
        yield c


def _wait(client, run_id: str, *states: str) -> dict:
    for _ in range(300):
        run = client.get(f"/api/assistant/runs/{run_id}").json()
        if run["status"] in states:
            return run
        time.sleep(0.02)
    raise AssertionError(run)


def test_catalog_lists_library_workflows_and_actions(client):
    body = client.get("/api/assistant/workflows").json()
    assert [w["name"] for w in body["workflows"]] == ["app-review"]
    assert body["workflows"][0]["library"] == "demo" and body["workflows"][0]["command"] == "/review"
    actions = {a["name"]: a for a in body["actions"]}
    assert actions["run-app"]["writes"] and not actions["validate-app"]["writes"]
    assert body["problems"] == []


def test_a_workflow_runs_in_process_and_holds_at_its_approval(client):
    started = client.post(
        "/api/assistant/runs",
        json={"workflow": "app-review", "inputs": {"app": "trip-planner"}, "context": {"library": "demo"}},
    )
    assert started.status_code == 201, started.text
    run_id = started.json()["id"]

    waiting = _wait(client, run_id, "awaiting_approval")
    assert waiting["steps"][0]["output"][0]["name"] == "trip-planner"
    assert "mas_yaml" in waiting["steps"][1]["output"]
    assert client.get("/api/assistant/notifications").json()["notifications"][0]["run_id"] == run_id

    client.post(f"/api/assistant/runs/{run_id}/approve").raise_for_status()
    done = _wait(client, run_id, "completed", "failed")
    assert done["status"] == "completed", done["error"]
    assert "mas.yaml" in done["steps"][3]["output"]["files"]


CONTACT = {"key": "contact/a@b.co", "type": "contact", "id": "a@b.co", "title": "Ann Bee", "fields": {"title": "VP"}}
EVENT = {"key": "event/tnf-1", "type": "event", "id": "tnf-1", "title": "Thursday Night Football"}


def test_a_drop_starts_the_workflow_that_accepts_it(client, monkeypatch):
    from mas.lab.controller.assistant import chat

    offer = {
        "name": "offer",
        "title": "Offer tickets",
        "accepts": {"object": "contact", "onto": "event"},
        "steps": [{"id": "go", "title": "Open", "kind": "navigate", "to": "/offers/{{ objects.target.id }}"}],
    }
    lab = chat.library_roots()["demo"]
    (lab / "workflows" / "offer.yaml").write_text(yaml.safe_dump(offer))
    summary = next(w for w in client.get("/api/assistant/workflows").json()["workflows"] if w["name"] == "offer")
    assert summary["accepts"] == {"object": "contact", "onto": "event"}

    wrong = client.post("/api/assistant/runs", json={"workflow": "offer", "drop": {"subject": EVENT, "target": EVENT}})
    assert wrong.status_code == 400 and "needs a contact as its subject" in wrong.json()["detail"]
    assert client.post("/api/assistant/runs", json={"workflow": "offer"}).status_code == 400
    not_a_drop = client.post(
        "/api/assistant/runs",
        json={
            "workflow": "app-review",
            "inputs": {"app": "x"},
            "context": {"library": "demo"},
            "drop": {"subject": CONTACT, "target": EVENT},
        },
    )
    assert not_a_drop.status_code == 400 and "does not take dropped objects" in not_a_drop.json()["detail"]

    run = client.post("/api/assistant/runs", json={"workflow": "offer", "drop": {"subject": CONTACT, "target": EVENT}})
    assert run.status_code == 201, run.text
    done = _wait(client, run.json()["id"], "completed", "failed")
    assert done["steps"][0]["output"] == {"route": "/offers/tnf-1"}
    assert done["drop"]["subject"]["title"] == "Ann Bee" and done["objects"] == []


def test_a_tile_on_its_own_starts_the_workflow_that_accepts_it(client):
    from mas.lab.controller.assistant import chat

    events = {
        "name": "events-for",
        "title": "Find events for them",
        "accepts": {"object": "contact"},
        "steps": [{"id": "go", "title": "Open", "kind": "navigate", "to": "/events/{{ objects.subject.id }}"}],
    }
    (chat.library_roots()["demo"] / "workflows" / "events-for.yaml").write_text(yaml.safe_dump(events))
    summary = next(w for w in client.get("/api/assistant/workflows").json()["workflows"] if w["name"] == "events-for")
    assert summary["accepts"] == {"object": "contact", "onto": None}

    dropped = client.post(
        "/api/assistant/runs", json={"workflow": "events-for", "drop": {"subject": CONTACT, "target": EVENT}}
    )
    assert dropped.status_code == 400 and "takes one contact" in dropped.json()["detail"]
    run = client.post("/api/assistant/runs", json={"workflow": "events-for", "drop": {"subject": CONTACT}})
    assert run.status_code == 201, run.text
    done = _wait(client, run.json()["id"], "completed", "failed")
    assert done["steps"][0]["output"] == {"route": "/events/a@b.co"}
    assert set(done["drop"]) == {"subject"}


def test_a_conversation_keeps_its_canvas(client):
    items = [
        {"id": "contact/a@b.co", "kind": "object", "object": CONTACT, "x": 10, "y": 20},
        {"id": "run:1", "kind": "run", "run_id": "1", "x": 300, "y": 20},
    ]
    assert client.put("/api/assistant/canvas", params={"session_id": "s1"}, json={"items": items}).status_code == 200
    saved = client.get("/api/assistant/canvas", params={"session_id": "s1"}).json()["items"]
    assert [i["id"] for i in saved] == ["contact/a@b.co", "run:1"] and saved[0]["object"]["title"] == "Ann Bee"
    assert client.get("/api/assistant/canvas", params={"session_id": "other"}).json() == {"items": []}
    huge = {**CONTACT, "fields": {"bio": "x" * 70_000}}
    too_big = [{"id": "c", "kind": "object", "object": huge, "x": 0, "y": 0}]
    assert client.put("/api/assistant/canvas", params={"session_id": "s1"}, json={"items": too_big}).status_code == 422


def test_steps_pass_the_bearer_check_that_outside_callers_must_meet(tmp_path, monkeypatch):
    from mas.lab.controller.fastapi_app import create_app
    from mas.lab.controller.settings import ControllerSettings

    token = "test-only-bearer"
    with TestClient(create_app(ControllerSettings(token=token, host="127.0.0.1"))) as c:
        assert c.get("/api/assistant/runs").status_code == 401
        auth = {"Authorization": f"Bearer {token}"}
        run_id = c.post(
            "/api/assistant/runs",
            json={"title": "List", "steps": [{"id": "a", "title": "A", "kind": "action", "action": "list-libraries"}]},
            headers=auth,
        ).json()["id"]
        for _ in range(300):
            run = c.get(f"/api/assistant/runs/{run_id}", headers=auth).json()
            if run["status"] != "running":
                break
            time.sleep(0.02)
        assert run["status"] == "completed", run["error"]


def test_bad_requests(client):
    assert client.post("/api/assistant/runs", json={}).status_code == 400
    missing = client.post("/api/assistant/runs", json={"workflow": "app-review", "context": {"library": "demo"}})
    assert missing.status_code == 400 and "'app' is required" in missing.json()["detail"]
    assert client.post("/api/assistant/runs", json={"workflow": "nope"}).status_code == 400
    adhoc = client.post(
        "/api/assistant/runs",
        json={"title": "x", "steps": [{"id": "a", "title": "A", "kind": "action", "action": "delete-everything"}]},
    )
    assert adhoc.status_code == 400 and "unknown action" in adhoc.json()["detail"]
    assert client.get("/api/assistant/runs/missing").status_code == 404
    run_id = client.post(
        "/api/assistant/runs",
        json={"title": "List", "steps": [{"id": "a", "title": "A", "kind": "action", "action": "list-libraries"}]},
    ).json()["id"]
    _wait(client, run_id, "completed")
    assert client.post(f"/api/assistant/runs/{run_id}/approve").status_code == 400


def test_chat_says_so_when_the_assistant_library_is_missing(client, tmp_path, monkeypatch):
    monkeypatch.setattr("mas.lab.controller.assistant.chat.library_root", lambda: tmp_path / "absent")
    reply = client.post("/api/assistant/chat", json={"message": "hi"})
    assert reply.status_code == 503 and "not installed" in reply.json()["detail"]


def test_history_rides_in_the_agent_context_trimmed():
    from mas.lab.controller.assistant.chat import with_history

    manifest = yaml.safe_dump({"kind": "Agent", "spec": {"context": {"role": "help"}}})
    assert with_history(manifest, []) == manifest
    turns = [{"role": "user", "content": f"turn {i} " + "x" * 3000} for i in range(30)]
    context = yaml.safe_load(with_history(manifest, turns))["spec"]["context"]
    kept = context["conversation_history"].splitlines()[1:]
    assert context["role"] == "help"
    assert len(kept) == 20 and kept[0].startswith("User: turn 10 ")
    assert all(len(line) <= len("User: ") + 2000 for line in kept)


def test_a_library_listed_under_several_aliases_loads_once(client, monkeypatch):
    from mas.lab.controller import deps

    store = deps.get_manifest_store()
    lab = store.library_root("demo")
    store._libraries = {"demo": lab, "demo-alias": lab}
    monkeypatch.setattr(
        store, "libraries", lambda: [{"name": "demo", "dir": "demo"}, {"name": "demo-alias", "dir": "demo-alias"}]
    )
    body = client.get("/api/assistant/workflows").json()
    assert [w["name"] for w in body["workflows"]] == ["app-review"] and body["problems"] == []


def test_library_listing_says_what_each_scope_is(tmp_path):
    from mas.lab.controller.manifest_store import _scope_kind

    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "library.yaml").write_text("name: lib\n")
    (tmp_path / "x.lab").mkdir()
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "mas.yaml").write_text("kind: MAS\n")
    assert [_scope_kind(tmp_path / n) for n in ("lib", "x.lab", "app")] == ["library", "lab", "app"]
