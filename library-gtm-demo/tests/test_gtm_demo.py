#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import pytest
import yaml
from mas.lab.controller.assistant.objects import extract, load_sources
from mas.lab.controller.assistant.workflows import load_catalog
from mas.library.gtm_demo import demo

ROOT = Path(__file__).resolve().parents[1]
CONTACT_BIO = ROOT.parent / "library-contact-bio"
TNF = "nfl-tnf-min-chi-2026-12-17"


@pytest.fixture(scope="module")
def tools():
    spec = importlib.util.spec_from_file_location("gtm_tools", ROOT / "tools" / "gtm_tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_thursday_night_football_in_minnesota_is_found():
    found = demo.find_events("Thursday Night Football in Minnesota")["events"]
    assert [e["id"] for e in found] == [TNF]
    assert len(demo.find_events("")["events"]) == len(demo.EVENTS)
    assert demo.find_events("cricket in Mumbai")["events"] == []


def test_holds_and_offers_are_simulated_and_checked():
    hold = demo.hold_seats(TNF, 2, "Ann.Bee@Example.com")
    assert hold["simulated"] and hold["contact_email"] == "ann.bee@example.com"
    with pytest.raises(ValueError, match="1-4 seats"):
        demo.hold_seats(TNF, 9, "ann@example.com")
    with pytest.raises(ValueError, match="not an email"):
        demo.hold_seats(TNF, 2, "ann")
    offer = demo.draft_offer(TNF, "ann@example.com", "Ann Bee", 2, "Join us", "Hi Ann", hold["hold_id"])
    assert offer["status"] == "draft" and offer["value_usd"] == 1300 and "nothing was sent" in offer["note"]
    with pytest.raises(ValueError, match="no event"):
        demo.draft_offer("nope", "ann@example.com", "Ann", 2, "s", "b")


def test_flows_and_enrolment():
    trials = demo.list_flows("free trial")["flows"]
    assert {f["purpose"] for f in trials} == {"free trial"} and all(f["step_count"] for f in trials)
    enrolled = demo.enroll_in_flow(trials[0]["id"], "ann@example.com", "Ann Bee", "met at TNF")
    assert enrolled["simulated"] and enrolled["first_step"] == trials[0]["steps"][0]


def test_tools_report_bad_arguments_as_errors(tools):
    run = lambda tool, args: asyncio.run(tool().call_tool(tool.NAME, args))  # noqa: E731
    assert run(tools.FindEventsTool, {"query": "Vikings"})["events"][0]["id"] == TNF
    assert run(tools.HoldSeatsTool, {"event_id": TNF, "seats": 7, "contact_email": "a@b.co"}) == {
        "error": "hold 1-4 seats for this event, not 7"
    }
    assert "error" in run(tools.EnrollInFlowTool, {"flow_id": "x"})
    for name in ("find-events", "hold-seats", "draft-offer", "list-flows", "enroll-in-flow"):
        manifest = yaml.safe_load((ROOT / "tools" / f"{name}.tool.yaml").read_text())
        cls = getattr(tools, manifest["spec"]["impl"]["class_name"])
        assert cls.NAME == name
        declared = {p["name"] for p in manifest["spec"]["parameters"]}
        assert declared == set(cls.PROPERTIES), name


def test_every_shipped_workflow_is_valid_and_drops_are_typed():
    catalog, problems = load_catalog({"gtm-demo": ROOT})
    assert problems == []
    assert set(catalog) == {p.stem for p in (ROOT / "workflows").glob("*.yaml")}
    accepts = sorted((w.accepts.object, w.accepts.onto or "", w.name) for w in catalog.values() if w.accepts)
    assert accepts == [
        ("company", "", "events-for-company"),
        ("contact", "", "events-for-contact"),
        ("contact", "", "flows-for-contact"),
        ("contact", "event", "offer-event-tickets"),
        ("contact", "flow", "enroll-in-gong-flow"),
    ]
    bio, bio_problems = load_catalog({"contact-bio": CONTACT_BIO})
    assert bio_problems == [] and bio["contact-bio"].command == "/bio"


def test_tool_results_become_canvas_objects():
    sources, problems = load_sources({"gtm-demo": ROOT, "contact-bio": CONTACT_BIO})
    assert problems == []
    offer = demo.draft_offer(TNF, "ann@example.com", "Ann Bee", 2, "Join us", "Hi Ann")
    bio = {
        "email": "ann@example.com",
        "identity_confidence": "HIGH",
        "executive_bio": "Ann Bee is ...",
        "profile": {"full_name": "Ann Bee", "current_title": "VP", "company": "Acme"},
        "company_bio": {"one_liner": "Acme makes things.", "about": "About Acme."},
        "pipeline_snapshot": {"total_pipeline_usd": 10, "top_opportunities": [{"id": "006X"}]},
    }
    results = [
        {"tool": "find-events", "output": demo.find_events("Minnesota")},
        {"tool": "list-flows", "output": demo.list_flows("free trial")},
        {"tool": "draft-offer", "output": offer},
        {"tool": "generate-contact-bio", "output": bio},
    ]
    objects = {o["key"]: o for o in extract(results, sources)}
    assert {k.split("/")[0] for k in objects} == {"event", "flow", "offer", "contact", "company"}
    assert objects[f"event/{TNF}"]["fields"]["state"] == "MN"
    contact = objects["contact/ann@example.com"]
    assert contact["title"] == "Ann Bee" and contact["fields"]["identity_confidence"] == "HIGH"
    assert objects["company/Acme"]["subtitle"] == "Acme makes things."
    assert "006X" not in str(objects)
