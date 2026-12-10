#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""The controller operations a workflow step may call.

Each action goes through the controller's own HTTP routes in-process, so it gets the same
validation and secret refusal as a call from the UI. ``writes`` actions run or change
something; the engine holds every one of them for a person's approval.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
from mas.lab.controller.constants import RUN_EVENTS_DIR_PREFIX

TERMINAL_JOB_STATES = {"completed", "failed", "cancelled", "timeout", "interrupted"}
JOB_POLL_SECONDS = 1.0
MAX_TEXT = 8_000
MAX_TOOL_OUTPUT = 200_000
MAX_TOOL_RESULTS = 10


class ActionError(RuntimeError):
    """An action could not be carried out; the message is safe to show."""


class ControllerApi:
    """Calls the controller's routes in-process. Path segments are always quoted."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    @staticmethod
    def path(template: str, **segments: str) -> str:
        # Dot segments survive quoting and the client collapses them, reaching other routes in-process.
        for name, value in segments.items():
            if str(value) in ("", ".", ".."):
                raise ActionError(f"{name!r} must be a name, got {str(value)!r}")
        return template.format(**{k: quote(str(v), safe="") for k, v in segments.items()})

    async def call(self, method: str, path: str, body: dict | None = None) -> Any:
        response = await self._client.request(method, path, json=body)
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = response.text[:300]
            raise ActionError(f"{method} {path} failed ({response.status_code}): {detail}")
        return response.json() if response.content else None

    async def wait_for_job(self, job_id: str, timeout_s: float) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_s
        while True:
            job = await self.call("GET", self.path("/api/jobs/{job_id}", job_id=job_id))
            status = str(job.get("status", ""))
            if status in TERMINAL_JOB_STATES:
                return _job_view(job)
            if time.monotonic() > deadline:
                return {**_job_view(job), "status": "still-running", "note": f"not finished after {int(timeout_s)}s"}
            await asyncio.sleep(JOB_POLL_SECONDS)


async def _finished(api: ControllerApi, job_id: str, timeout_s: float) -> dict[str, Any]:
    """Wait for a job the workflow started; a job that did not complete fails the step."""
    view = await api.wait_for_job(job_id, timeout_s)
    if view["status"] != "completed":
        job = await api.call("GET", api.path("/api/jobs/{job_id}", job_id=job_id))
        last_line = next((ln for ln in reversed((job.get("stderr") or "").splitlines()) if ln.strip()), "")
        detail = "; ".join(p for p in (view["error"], last_line.strip()[:500]) if p)
        raise ActionError(f"job {job_id} {view['status']}" + (f": {detail}" if detail else ""))
    return view


def _job_view(job: dict[str, Any]) -> dict[str, Any]:
    view = {
        "job_id": job.get("id") or job.get("job_id"),
        "status": job.get("status"),
        "response": (job.get("response") or "")[-MAX_TEXT:],
        "error": job.get("error_message") or job.get("error") or "",
    }
    output = (job.get("stdout") or "").strip()
    if output and not view["response"]:
        view["output_tail"] = output[-MAX_TEXT:]
    return view


Handler = Callable[[ControllerApi, dict[str, Any]], Awaitable[Any]]


@dataclass(frozen=True)
class Action:
    name: str
    description: str
    handler: Handler
    params: tuple[str, ...] = ()
    optional: tuple[str, ...] = field(default=())
    writes: bool = False

    def check_args(self, args: dict[str, Any]) -> dict[str, Any]:
        unknown = set(args) - set(self.params) - set(self.optional)
        if unknown:
            raise ActionError(f"{self.name}: unknown argument(s) {', '.join(sorted(unknown))}")
        missing = [p for p in self.params if args.get(p) in (None, "")]
        if missing:
            raise ActionError(f"{self.name}: missing {', '.join(missing)}")
        return args

    async def invoke(self, api: ControllerApi, args: dict[str, Any]) -> Any:
        if args.get("library"):
            args = {**args, "library": await _library_id(api, str(args["library"]))}
        return await self.handler(api, args)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "params": list(self.params),
            "optional": list(self.optional),
            "writes": self.writes,
        }


def _slug(text: str) -> str:
    return "-".join(text.lower().replace("_", " ").replace("-", " ").split())


async def _scopes(api: ControllerApi) -> list[dict[str, Any]]:
    return [lib for lib in (await api.call("GET", "/api/libraries")).get("libraries", []) if lib.get("dir")]


async def _library_entries(api: ControllerApi) -> list[dict[str, Any]]:
    """One entry per library or lab: ``library`` is the id routes take; ``title`` is the display name.

    The controller also lists each installed library under its folder name (``library-<id>``) and single apps as
    scopes of their own; those are dropped, since the app is listed in its library.
    """
    libs = await _scopes(api)
    ids = {lib["dir"] for lib in libs}
    return [
        {
            "library": lib["dir"],
            "title": lib.get("name") or lib["dir"],
            "kind": lib.get("kind", "library"),
            "description": lib.get("description", ""),
        }
        for lib in libs
        if lib.get("kind") != "app"
        and not (lib["dir"].startswith("library-") and lib["dir"].removeprefix("library-") in ids)
    ]


async def _library_id(api: ControllerApi, given: str) -> str:
    """Accept a library's id or its display name ("Contact Bio" -> "contact-bio"); libraries win over app scopes."""
    libs = await _scopes(api)
    if any(lib["dir"] == given for lib in libs):
        return given
    wanted = _slug(given)
    matches = [lib for lib in libs if wanted in (_slug(lib["dir"]), _slug(lib.get("name") or ""))]
    matches.sort(key=lambda lib: lib.get("kind") == "app")
    return matches[0]["dir"] if matches else given


async def _list_libraries(api: ControllerApi, args: dict[str, Any]) -> Any:
    return await _library_entries(api)


async def _app_entries(api: ControllerApi, library: str) -> dict[str, Any]:
    body = await api.call("GET", api.path("/api/libraries/{library}/apps", library=library))
    return body.get("mas_resources") or {}


async def _app_entry(api: ControllerApi, library: str, app: str) -> dict[str, Any]:
    """The app's entry; an unknown name fails with the library's real app names, so the caller can correct it."""
    entries = await _app_entries(api, library)
    if app not in entries:
        names = ", ".join(sorted(entries)) or "none"
        raise ActionError(f"no app {app!r} in library {library!r}; its apps are: {names}")
    return entries[app]


async def _list_apps(api: ControllerApi, args: dict[str, Any]) -> Any:
    entries = await _app_entries(api, args["library"])
    return [
        {"name": name, "path": entry.get("path"), "agents": sorted((entry.get("agents") or {}).keys())}
        for name, entry in sorted(entries.items())
    ]


async def _get_app(api: ControllerApi, args: dict[str, Any]) -> Any:
    await _app_entry(api, args["library"], args["app"])
    body = await api.call(
        "GET", api.path("/api/libraries/{library}/apps/{app}", library=args["library"], app=args["app"])
    )
    return {"app": body.get("mas_name"), "mas_yaml": body.get("mas_yaml", ""), "agents": body.get("agents") or {}}


async def _list_tools(api: ControllerApi, args: dict[str, Any]) -> Any:
    body = await api.call("GET", api.path("/api/libraries/{library}/tools", library=args["library"]))
    tools = body.get("tools", body) if isinstance(body, dict) else body
    return [{"name": t.get("name"), "description": (t.get("description") or "")[:300]} for t in tools or []]


async def _list_experiments(api: ControllerApi, args: dict[str, Any]) -> Any:
    if args.get("library"):
        return await api.call("GET", api.path("/api/libraries/{library}/experiments", library=args["library"]))
    found = {}
    for entry in await _library_entries(api):
        path = api.path("/api/libraries/{library}/experiments", library=entry["library"])
        experiments = (await api.call("GET", path)).get("experiments") or []
        if experiments:
            found[entry["library"]] = {"kind": entry["kind"], "experiments": [e.get("name") for e in experiments]}
    return found


async def _validate_app(api: ControllerApi, args: dict[str, Any]) -> Any:
    app = await _get_app(api, args)
    path = api.path("/api/libraries/{library}/validate", library=args["library"])
    results = {"mas.yaml": await api.call("POST", path, {"manifest_yaml": app["mas_yaml"]})}
    for name, text in sorted(app["agents"].items()):
        results[name] = await api.call("POST", path, {"manifest_yaml": text})
    return {"valid": all(r.get("valid") for r in results.values()), "files": results}


async def _run_app(api: ControllerApi, args: dict[str, Any]) -> Any:
    entry = await _app_entry(api, args["library"], args["app"])
    timeout = int(args.get("timeout") or 300)
    job = await api.call(
        "POST",
        api.path("/api/libraries/{library}/run-mas", library=args["library"]),
        {"mas_path": entry.get("path") or f"apps/{args['app']}/mas.yaml", "query": args["query"], "timeout": timeout},
    )
    view = await _finished(api, job["job_id"], timeout + 30)
    results = _tool_results(job.get("events_path"))
    if results:
        view["tool_results"] = results
    return view


def _drop_records(value: Any) -> Any:
    # A tool's `record` is its raw payload for machine consumers; the UI never shows it.
    if isinstance(value, dict):
        return {k: _drop_records(v) for k, v in value.items() if k != "record"}
    if isinstance(value, list):
        return [_drop_records(v) for v in value]
    return value


def _tool_results(events_path: str | None) -> list[dict[str, Any]]:
    """The JSON object each tool call returned during a run, oldest first, so the UI can render it."""
    if not events_path:
        return []
    path = Path(events_path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    finally:
        run_dir = path.parent.parent
        if run_dir.name.startswith(RUN_EVENTS_DIR_PREFIX):
            shutil.rmtree(run_dir, ignore_errors=True)
    results: list[dict[str, Any]] = []
    for line in lines:
        try:
            event = json.loads(line)
            if event.get("kind") != "tool_call_end":
                continue
            output = event.get("output")
            if isinstance(output, str) and len(output) <= MAX_TOOL_OUTPUT:
                output = json.loads(output)
        except (ValueError, AttributeError):
            continue
        if isinstance(output, dict):
            results.append({"tool": str(event.get("tool_name") or ""), "output": _drop_records(output)})
    return results[-MAX_TOOL_RESULTS:]


async def _run_experiment(api: ControllerApi, args: dict[str, Any]) -> Any:
    job = await api.call(
        "POST",
        api.path("/api/libraries/{library}/experiment/run", library=args["library"]),
        {"experiment_yaml": args["experiment"]},
    )
    return await _finished(api, job["job_id"], float(args.get("timeout") or 1800))


async def _get_job(api: ControllerApi, args: dict[str, Any]) -> Any:
    return _job_view(await api.call("GET", api.path("/api/jobs/{job_id}", job_id=args["job_id"])))


ACTIONS: dict[str, Action] = {
    a.name: a
    for a in (
        Action("list-libraries", "List the libraries in the project", _list_libraries),
        Action("list-apps", "List the apps in a library", _list_apps, ("library",)),
        Action("get-app", "Read an app's manifest and agent files", _get_app, ("library", "app")),
        Action("list-tools", "List the tools a library provides", _list_tools, ("library",)),
        Action(
            "list-experiments",
            "List a library's experiments; without a library, every library and lab that has experiments",
            _list_experiments,
            (),
            ("library",),
        ),
        Action("validate-app", "Validate an app's manifest and agents", _validate_app, ("library", "app")),
        Action("get-job", "Read the status and output of a job", _get_job, ("job_id",)),
        Action(
            "run-app",
            "Run an app with one query and wait for its answer",
            _run_app,
            ("library", "app", "query"),
            ("timeout",),
            writes=True,
        ),
        Action(
            "run-experiment",
            "Run an experiment and wait for it to finish",
            _run_experiment,
            ("library", "experiment"),
            ("timeout",),
            writes=True,
        ),
    )
}
