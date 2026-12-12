#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""The assess-maternal-risk tool wraps the supervisor without changing its decisions."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

LIBRARY_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = LIBRARY_ROOT / "tools"


def _load_tool_module():
    spec = importlib.util.spec_from_file_location("assess_maternal_risk", TOOLS_DIR / "assess_maternal_risk.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool_module():
    return _load_tool_module()


def test_severe_event_opens_the_provider_gate(tool_module):
    out = tool_module.AssessMaternalRiskTool().call_tool(
        "assess-maternal-risk",
        {
            "subject": "Patient/1234",
            "trigger": "Observation/9876",
            "gestational_age": "31w4d",
            "blood_pressure": "162/108",
        },
    )
    assert out["result"]["highestRisk"] == "HIGH"
    assert out["result"]["providerDecisionRequired"] is True
    assert len(out["result"]["domains"]) == 3
    assert "Provider Decision Gate" in out["summary"]


def test_benign_event_proposes_no_change(tool_module):
    out = tool_module.AssessMaternalRiskTool().call_tool(
        "assess-maternal-risk",
        {"subject": "Patient/1", "trigger": "Observation/2", "gestational_age": "20w0d", "blood_pressure": "118/76"},
    )
    assert out["result"]["providerDecisionRequired"] is False
    assert out["result"]["proposedTransition"] is None


def test_missing_references_and_bad_enums_are_reported_not_guessed(tool_module):
    tool = tool_module.AssessMaternalRiskTool()
    assert "error" in tool.call_tool("assess-maternal-risk", {"subject": "Patient/1"})
    assert "error" in tool.call_tool(
        "assess-maternal-risk", {"subject": "Patient/1", "trigger": "Observation/2", "trigger_type": "guess"}
    )
    assert "error" in tool.call_tool(
        "assess-maternal-risk", {"subject": "Patient/1", "trigger": "Observation/2", "current_state": "MAYBE"}
    )


def test_other_tool_names_are_ignored(tool_module):
    assert tool_module.AssessMaternalRiskTool().call_tool("calc", {}) is None


def test_manifest_matches_the_implementation(tool_module):
    manifest = yaml.safe_load((TOOLS_DIR / "assess-maternal-risk.tool.yaml").read_text())
    declared = {p["name"] for p in manifest["spec"]["parameters"]}
    advertised = tool_module.AssessMaternalRiskTool().list_tools()[0]
    assert manifest["metadata"]["name"] == advertised["name"]
    assert declared == set(advertised["parameters"]["properties"])
    assert {p["name"] for p in manifest["spec"]["parameters"] if p.get("required")} == set(
        advertised["parameters"]["required"]
    )
