#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from mas.library.contact_bio import bios
from mas.library.contact_bio.bio_client import BioResult

TOOLS_DIR = Path(__file__).resolve().parents[1] / "tools"

BIO = {
    "_internal_evaluation_justifications": {"identity_reasoning": "internal"},
    "contact_bio": {
        "executive_bio": "Exec.",
        "short_bio": "Short.",
        "profile": {
            "identity_confidence": "LOW",
            "identity_note": "verify",
            "current_title": "Data not available.",
            "company": "Data not available.",
        },
    },
    "company_bio": {"about": "Data not available.", "one_liner": "Data not available.", "snapshot": {}},
    "pipeline_snapshot": {
        "narrative": "N.",
        "total_pipeline_usd": "$1,000",
        "unique_opportunity_count": 8,
        "opportunities": [{"opportunity_id": str(i)} for i in range(8)],
    },
}


@pytest.fixture(scope="module")
def tools_module():
    spec = importlib.util.spec_from_file_location("contact_bio_tools", TOOLS_DIR / "contact_bio_tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_single_bio_view(monkeypatch):
    async def fake_fetch(email, client=None):
        return BioResult(email="jane@example.com", status="ok", bio=BIO)

    monkeypatch.setattr(bios, "fetch_bio", fake_fetch)
    out = await bios.generate_contact_bio("jane@example.com")
    assert out["status"] == "ok" and out["identity_confidence"] == "LOW" and out["identity_note"] == "verify"
    record = out.pop("record")
    assert record == BIO  # complete endpoint JSON for calling agents, untouched
    assert "_internal_evaluation_justifications" not in json.dumps(out)
    assert len(out["pipeline_snapshot"]["top_opportunities"]) == bios.TOP_OPPORTUNITIES


async def test_error_passthrough(monkeypatch):
    async def fake_fetch(email, client=None):
        return BioResult(email=email, status="model_error", error="quota")

    monkeypatch.setattr(bios, "fetch_bio", fake_fetch)
    assert await bios.generate_contact_bio("jane@example.com") == {
        "email": "jane@example.com",
        "status": "model_error",
        "error": "quota",
    }


async def test_batch_dedupes_caps_and_counts(monkeypatch):
    seen = []

    async def fake_fetch(email, client=None):
        seen.append(email)
        if email.startswith("bad"):
            return BioResult(email=email, status="invalid_email", error="x")
        return BioResult(email=email, status="ok", bio=BIO)

    monkeypatch.setattr(bios, "fetch_bio", fake_fetch)
    emails = ["A@x.com", "a@x.com", "bad"] + [f"u{i}@x.com" for i in range(12)]
    out = await bios.generate_contact_bios(emails)
    assert len(seen) == bios.MAX_BATCH and seen[0] == "a@x.com"  # deduped, capped
    assert [r["email"] for r in out["results"]][:2] == ["a@x.com", "bad"]  # input order kept
    assert out["counts"] == {"ok": 9, "invalid_email": 1}
    assert out["not_processed"] == [f"u{i}@x.com" for i in range(8, 12)]
    assert "executive_bio" not in out["results"][0]  # compact rows


async def test_tools_dispatch_by_name(tools_module, monkeypatch):
    async def fake_one(email):
        return {"email": email}

    async def fake_many(emails):
        return {"emails": emails}

    monkeypatch.setattr(bios, "generate_contact_bio", fake_one)
    monkeypatch.setattr(bios, "generate_contact_bios", fake_many)
    one, many = tools_module.GenerateContactBioTool(), tools_module.GenerateContactBiosTool()
    assert await one.call_tool("generate-contact-bio", {"email": "a@x.com"}) == {"email": "a@x.com"}
    assert await many.call_tool("generate-contact-bios", {"emails": "a@x.com"}) == {"emails": ["a@x.com"]}
    assert await one.call_tool("generate-contact-bios", {}) is None


@pytest.mark.parametrize(
    "manifest,cls",
    [("generate-contact-bio", "GenerateContactBioTool"), ("generate-contact-bios", "GenerateContactBiosTool")],
)
def test_manifests_match_the_implementation(tools_module, manifest, cls):
    doc = yaml.safe_load((TOOLS_DIR / f"{manifest}.tool.yaml").read_text())
    advertised = getattr(tools_module, cls)().list_tools()[0]
    assert doc["spec"]["impl"]["class_name"] == cls
    assert doc["metadata"]["name"] == advertised["name"]
    assert {p["name"] for p in doc["spec"]["parameters"]} == set(advertised["parameters"]["properties"])
    assert {p["name"] for p in doc["spec"]["parameters"] if p.get("required")} == set(
        advertised["parameters"]["required"]
    )
