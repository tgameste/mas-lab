#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Publish an OASF record to an AGNTCY Directory and search it with dirctl."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import click
import yaml

_MAS_KINDS = frozenset({"mas", "app", "workflow", "agent"})
_DEFAULT_SERVER = "localhost:8888"
_DEFAULT_AUTH = "none"


def _server(ctx: click.Context) -> str:
    parent = ctx.parent
    params = parent.params if parent is not None else {}
    explicit = params.get("server_addr")
    if explicit:
        return str(explicit)
    return os.environ.get("DIRECTORY_CLIENT_SERVER_ADDRESS") or _DEFAULT_SERVER


def _auth_mode(ctx: click.Context) -> str:
    parent = ctx.parent
    params = parent.params if parent is not None else {}
    explicit = params.get("auth_mode")
    return str(explicit) if explicit else _DEFAULT_AUTH


def _dirctl(ctx: click.Context, *args: str) -> int:
    binary = shutil.which("dirctl")
    if binary is None:
        raise click.ClickException("dirctl is not on PATH")
    argv = [binary, "--server-addr", _server(ctx), "--auth-mode", _auth_mode(ctx), *args]
    completed = subprocess.run(argv, check=False)
    return completed.returncode


def _load_record(path: Path) -> dict:
    try:
        text = path.read_text()
    except OSError as exc:
        raise click.ClickException(f"{path}: {exc.strerror or exc}") from None
    try:
        documents = [document for document in yaml.safe_load_all(text) if document is not None]
    except yaml.YAMLError as exc:
        raise click.ClickException(f"{path}: {exc}") from None
    if len(documents) != 1 or not isinstance(documents[0], dict):
        raise click.ClickException(f"{path}: expected one YAML or JSON mapping")
    return documents[0]


@click.group("directory")
@click.option("--server-addr", default=None, help="Directory gRPC address (default localhost:8888).")
@click.option("--auth-mode", default=None, help="dirctl auth mode (default none).")
def directory_group(server_addr: str | None, auth_mode: str | None) -> None:
    """Publish an OASF record to an AGNTCY Directory and search it with dirctl."""
    del server_addr, auth_mode


@directory_group.command("publish")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.pass_context
def publish_cmd(ctx: click.Context, path: Path) -> None:
    """Push one OASF record file. A mas-lab manifest is refused."""
    record = _load_record(path)
    kind = str(record.get("kind", "")).strip().lower()
    if kind in _MAS_KINDS:
        raise click.ClickException(f"{path}: kind {kind!r} is a mas-lab manifest; pass an OASF record")
    raise SystemExit(_dirctl(ctx, "push", str(path)))


@directory_group.command(
    "search",
    context_settings={"ignore_unknown_options": True, "allow_interspersed_args": False},
)
@click.argument("query", nargs=-1, type=click.UNPROCESSED)
@click.pass_context
def search_cmd(ctx: click.Context, query: tuple[str, ...]) -> None:
    """Run dirctl search. Arguments after the command are forwarded."""
    raise SystemExit(_dirctl(ctx, "search", *query))
