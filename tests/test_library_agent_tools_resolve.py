#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Every agent's spec.tools entries resolve to a tool implementation.

Schema validation accepts any string in spec.tools, so a reference the tool loader cannot
resolve (e.g. ``library:name`` instead of ``ref: library:tools/name.tool.yaml``) only fails
when the agent runs, and often behind an earlier missing-secret error.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
AGENTS = sorted(REPO.glob("library-*/apps/*/agents/*.yaml"))


@pytest.mark.parametrize("agent", AGENTS, ids=lambda p: str(p.relative_to(REPO)))
def test_agent_tool_entries_resolve(agent: Path):
    from mas.library.standard.plugins.tools.local import _normalize_tool_entry

    spec = (yaml.safe_load(agent.read_text(encoding="utf-8")) or {}).get("spec") or {}
    for index, raw in enumerate(spec.get("tools") or []):
        if isinstance(raw, dict) and raw.get("kind") == "system":
            continue
        tool_def, _, _ = _normalize_tool_entry(raw, agent.parent, index, containment_roots=(REPO,))
        assert tool_def.get("module_path"), f"{raw!r} resolved without a module_path"
