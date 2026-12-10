#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""The contact-bio agent can see and follow the Cisco directory skill."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from mas.library.contact_bio.bio_client import fetch_bio
from mas.library.skills.lib.resolver import resolve_skill_path
from mas.library.skills.plugins.sk_catalog import SkillCatalogPlugin

LIBRARY = Path(__file__).resolve().parents[1]
APP = LIBRARY / "apps" / "contact-bio-agent"
AGENT = APP / "agents" / "contact-bio-agent.yaml"
SKILL = LIBRARY / "skills" / "cisco-eng-cisco-directory" / "SKILL.md"
SCRIPT = LIBRARY / "skills" / "cisco-eng-cisco-directory" / "scripts" / "directory.py"


def _agent() -> dict:
    return yaml.safe_load(AGENT.read_text(encoding="utf-8"))


def test_agent_declares_bio_tools_and_directory_skill():
    spec = _agent()["spec"]
    assert spec["tools"] == [
        {"ref": "contact-bio:tools/generate-contact-bio.tool.yaml"},
        {"ref": "contact-bio:tools/generate-contact-bios.tool.yaml"},
    ]
    assert spec["skills"] == ["cisco-eng-cisco-directory"]
    role = spec["context"]["role"]
    assert "activate `cisco-eng-cisco-directory`" in role
    assert "Never guess or construct an email address." in role


def test_directory_skill_resolves_from_the_agent_directory():
    found = resolve_skill_path("cisco-eng-cisco-directory", base_dir=AGENT.parent)
    assert found == SKILL.resolve()
    text = SKILL.read_text(encoding="utf-8")
    assert text.startswith("---\nname: cisco-eng-cisco-directory\n")


def test_catalog_shows_the_directory_skill_to_the_agent():
    plugin = SkillCatalogPlugin(manifest=_agent(), base_dir=AGENT.parent)
    names = [record.name for record in plugin.registry.all()]
    assert names == ["cisco-eng-cisco-directory"]
    parts = plugin.collect_context()
    assert len(parts) == 1
    assert "cisco-eng-cisco-directory" in parts[0].content
    assert "Find Cisco people" in parts[0].content


def test_directory_script_runs_and_does_not_print_a_credential():
    missing = Path("/tmp/mas-contact-bio-missing-directory-credential.json")
    if missing.exists():
        missing.unlink()
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--credential-file", str(missing), "doctor"],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert "credential" in payload["error"].lower() or "login" in payload["error"].lower()
    assert "eyJ" not in proc.stdout
    assert proc.stderr == ""


@pytest.mark.asyncio
async def test_bio_tool_rejects_a_non_email_without_calling_the_service():
    result = await fetch_bio("not-an-email")
    assert result.status == "invalid_email"
    assert result.bio is None
