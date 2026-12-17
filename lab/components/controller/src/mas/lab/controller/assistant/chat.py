#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""The assistant's agents (from the ``assistant`` library) and the engine's wiring to the controller."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from mas.lab.controller.assistant.actions import ActionError
from mas.lab.controller.assistant.engine import RunManager, WorkflowRun, get_manager, set_manager
from mas.lab.controller.assistant.objects import ObjectSource, load_sources
from mas.lab.controller.assistant.workflows import Workflow, load_catalog
from mas.runtime.spec.yaml_errors import safe_yaml_load

ASSISTANT_LIBRARY = "assistant"
ASSISTANT_APP = "lab-assistant"
CHAT_AGENT = "lab-assistant"
SUMMARY_AGENT = "summarizer"
ASK_TIMEOUT_SECONDS = 180


def library_root() -> Path:
    from mas.lab.controller import deps

    return deps.get_library_path(ASSISTANT_LIBRARY)


def agent_manifest(agent: str) -> tuple[str, Path]:
    """The agent's YAML text and the directory its references resolve from."""
    folder = library_root() / "apps" / ASSISTANT_APP / "agents"
    return (folder / f"{agent}.yaml").read_text(encoding="utf-8"), folder


def library_roots() -> dict[str, Path]:
    from mas.lab.controller import deps

    store = deps.get_manifest_store()
    roots: dict[str, Path] = {}
    for lib in store.libraries():
        for key in dict.fromkeys(k for k in (lib.get("name"), lib.get("dir")) if k):
            try:
                root = store.library_root(key)
            except KeyError:
                continue
            # The store lists one library under several aliases; load each directory once.
            if root.resolve() not in {r.resolve() for r in roots.values()}:
                roots[key] = root
            break
    return roots


def catalog() -> tuple[dict[str, Workflow], list[str]]:
    return load_catalog(library_roots())


def object_sources() -> list[ObjectSource]:
    return load_sources(library_roots())[0]


def with_context(message: str, context: dict[str, Any]) -> str:
    """Prefix a chat message with what the person is looking at, so "this app" has a referent."""
    shown = {k: v for k, v in context.items() if v}
    if not shown:
        return message
    where = ", ".join(f"{k}={v}" for k, v in sorted(shown.items()))
    return f"[UI context: {where}]\n{message}"


HISTORY_TURNS = 20
HISTORY_CHARS = 2_000


def with_history(manifest_yaml: str, history: list[dict[str, str]]) -> str:
    """The agent manifest with earlier turns in its context: chat turns run single-turn, without memory."""
    if not history:
        return manifest_yaml
    import yaml

    doc = safe_yaml_load(manifest_yaml)
    lines = [
        f"{'User' if turn['role'] == 'user' else 'Assistant'}: {turn['content'][:HISTORY_CHARS]}"
        for turn in history[-HISTORY_TURNS:]
    ]
    spec = doc.setdefault("spec", {})
    spec["context"] = {
        **(spec.get("context") or {}),
        "conversation_history": "Previous conversation:\n" + "\n".join(lines),
    }
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


async def ask_summarizer(prompt: str, run: WorkflowRun) -> str:
    from mas.lab.controller.agent_chat import run_agent_turn

    text, base = agent_manifest(SUMMARY_AGENT)
    result = await asyncio.wait_for(
        asyncio.to_thread(run_agent_turn, text, prompt, base_dir=base, session_id=f"workflow:{run.id}"),
        ASK_TIMEOUT_SECONDS,
    )
    if result.status != "ok":
        raise ActionError(result.error_message or "the assistant model did not answer")
    return result.response


IN_PROCESS_SCOPE_KEY = "mas.in_process"


def in_process_client(app: FastAPI) -> httpx.AsyncClient:
    # The request that started the workflow already passed the auth middleware; the scope key tells it so.
    # Only ASGI code inside this process can set scope keys, never an HTTP client.
    async def marked_app(scope, receive, send):
        await app({**scope, IN_PROCESS_SCOPE_KEY: True}, receive, send)

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=marked_app), base_url="http://controller", timeout=None)


def install(app: FastAPI) -> RunManager:
    manager = RunManager(lambda: in_process_client(app), ask_summarizer)
    set_manager(manager)
    return manager


__all__ = ["get_manager", "install"]
