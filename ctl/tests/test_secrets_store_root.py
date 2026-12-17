#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Where the file store lives when no workspace config.yaml is found."""

from __future__ import annotations

from pathlib import Path

import pytest
from mas.ctl.secrets.store import secrets_dir_from_workspace
from mas.ctl.workspace.config import WorkspaceConfig


def test_workspace_root_env_names_the_store_without_a_config_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    job_dir = tmp_path / "elsewhere" / "library"
    workspace.mkdir()
    job_dir.mkdir(parents=True)
    monkeypatch.setenv("MAS_WORKSPACE_ROOT", str(workspace))
    monkeypatch.chdir(job_dir)
    ws = WorkspaceConfig.load()
    assert not ws.found
    assert secrets_dir_from_workspace(ws) == (workspace / ".mas" / "secrets").resolve()


def test_without_workspace_root_the_store_is_under_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MAS_WORKSPACE_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)
    assert secrets_dir_from_workspace(WorkspaceConfig({})) == (tmp_path / ".mas" / "secrets").resolve()


def test_a_found_config_wins_over_the_env_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAS_WORKSPACE_ROOT", str(tmp_path / "unused"))
    ws = WorkspaceConfig({}, tmp_path, tmp_path / "config.yaml")
    assert secrets_dir_from_workspace(ws) == (tmp_path / ".mas" / "secrets").resolve()


def test_override_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAS_WORKSPACE_ROOT", str(tmp_path / "unused"))
    assert secrets_dir_from_workspace(WorkspaceConfig({}), override=tmp_path / "s") == (tmp_path / "s").resolve()
