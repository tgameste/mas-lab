#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""mas-ctl directory shells out to dirctl and refuses mas-lab manifests."""

from __future__ import annotations

import subprocess
from pathlib import Path

from click.testing import CliRunner
from mas.ctl.cli.main import app


def _record(tmp_path: Path) -> Path:
    path = tmp_path / "record.json"
    path.write_text(
        '{"name":"https://example.com/agents/demo","version":"v1.0.0","schema_version":"1.0.0"}\n'
    )
    return path


def _install_dirctl(monkeypatch, calls: list[list[str]]) -> None:
    monkeypatch.delenv("DIRECTORY_CLIENT_SERVER_ADDRESS", raising=False)
    monkeypatch.setattr(
        "mas.ctl.cli.commands.directory.shutil.which",
        lambda name: "/usr/bin/dirctl" if name == "dirctl" else None,
    )

    def fake_run(argv, check):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr("mas.ctl.cli.commands.directory.subprocess.run", fake_run)


def test_publish_invokes_dirctl_with_the_default_server(tmp_path, monkeypatch) -> None:
    record = _record(tmp_path)
    calls: list[list[str]] = []
    _install_dirctl(monkeypatch, calls)
    result = CliRunner().invoke(app, ["directory", "publish", str(record)])
    assert result.exit_code == 0, result.output
    assert calls == [
        [
            "/usr/bin/dirctl",
            "--server-addr",
            "localhost:8888",
            "--auth-mode",
            "none",
            "push",
            str(record),
        ]
    ]


def test_publish_uses_the_server_flag_and_the_environment(tmp_path, monkeypatch) -> None:
    record = _record(tmp_path)
    calls: list[list[str]] = []
    _install_dirctl(monkeypatch, calls)
    flagged = CliRunner().invoke(
        app, ["directory", "--server-addr", "dir.internal:8888", "publish", str(record)]
    )
    assert flagged.exit_code == 0, flagged.output
    monkeypatch.setenv("DIRECTORY_CLIENT_SERVER_ADDRESS", "from-env:8888")
    from_env = CliRunner().invoke(app, ["directory", "publish", str(record)])
    assert from_env.exit_code == 0, from_env.output
    assert calls[0][2] == "dir.internal:8888"
    assert calls[1][2] == "from-env:8888"


def test_publish_refuses_a_mas_lab_manifest_without_calling_dirctl(tmp_path, monkeypatch) -> None:
    manifest = tmp_path / "agent.yaml"
    manifest.write_text("kind: Agent\nname: demo\n")
    calls: list[list[str]] = []
    _install_dirctl(monkeypatch, calls)
    result = CliRunner().invoke(app, ["directory", "publish", str(manifest)])
    assert result.exit_code != 0
    assert str(manifest) in result.output
    assert "OASF record" in result.output
    assert calls == []


def test_search_forwards_arguments(monkeypatch) -> None:
    calls: list[list[str]] = []
    _install_dirctl(monkeypatch, calls)
    result = CliRunner().invoke(app, ["directory", "search", "--name", "demo"])
    assert result.exit_code == 0, result.output
    assert calls == [
        [
            "/usr/bin/dirctl",
            "--server-addr",
            "localhost:8888",
            "--auth-mode",
            "none",
            "search",
            "--name",
            "demo",
        ]
    ]


def test_missing_dirctl_fails_before_a_subprocess(tmp_path, monkeypatch) -> None:
    record = _record(tmp_path)
    monkeypatch.setattr("mas.ctl.cli.commands.directory.shutil.which", lambda _name: None)

    def boom(*_args, **_kwargs):
        raise AssertionError("subprocess started")

    monkeypatch.setattr("mas.ctl.cli.commands.directory.subprocess.run", boom)
    published = CliRunner().invoke(app, ["directory", "publish", str(record)])
    searched = CliRunner().invoke(app, ["directory", "search"])
    assert published.exit_code != 0 and "dirctl" in published.output
    assert searched.exit_code != 0 and "dirctl" in searched.output
