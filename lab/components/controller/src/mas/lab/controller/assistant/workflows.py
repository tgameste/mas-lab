#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Workflow definitions: what a workflow is, where the catalog comes from, and how step templates render.

A workflow is a list of steps. Each step is one of:

* ``action``   - call a registered controller action (``assistant.actions.ACTIONS``)
* ``ask``      - ask the assistant model a question, usually to summarise earlier steps
* ``navigate`` - open a screen in the UI
* ``approval`` - wait for a person to approve before going on

Any library can ship workflows as ``workflows/*.yaml``. The assistant can also compose
an ad-hoc workflow from the same step kinds; both go through the same checks.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Literal, Optional

from mas.lab.controller.assistant.objects import TYPE_PATTERN
from mas.runtime.spec.yaml_errors import YamlLoadError, safe_yaml_load
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

logger = logging.getLogger(__name__)

WORKFLOWS_DIR = "workflows"
MAX_STEPS = 25
_ID = r"^[a-z0-9][a-z0-9-]{0,62}$"
_TEMPLATE = re.compile(r"\{\{\s*([a-zA-Z_][\w.-]*)\s*\}\}")

StepKind = Literal["action", "ask", "navigate", "approval"]
Requirement = Literal["library", "app"]


class WorkflowError(ValueError):
    """A workflow definition or a run request is not acceptable."""


class WorkflowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z_][a-z0-9_]{0,40}$")
    description: str = ""
    required: bool = False
    default: Optional[str] = None


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(pattern=_ID)
    title: str = Field(min_length=1, max_length=120)
    kind: StepKind
    action: Optional[str] = None
    args: dict[str, Any] = Field(default_factory=dict, alias="with")
    prompt: Optional[str] = None
    to: Optional[str] = None
    message: Optional[str] = None

    @model_validator(mode="after")
    def _fields_for_kind(self) -> "Step":
        from mas.lab.controller.assistant.actions import ACTIONS

        if self.kind == "action":
            if not self.action:
                raise ValueError(f"step {self.id!r}: an action step needs 'action'")
            if self.action not in ACTIONS:
                raise ValueError(
                    f"step {self.id!r}: unknown action {self.action!r}; known: {', '.join(sorted(ACTIONS))}"
                )
        elif self.kind == "ask" and not (self.prompt or "").strip():
            raise ValueError(f"step {self.id!r}: an ask step needs 'prompt'")
        elif self.kind == "navigate" and not (self.to or "").startswith("/"):
            raise ValueError(f"step {self.id!r}: a navigate step needs 'to', a UI path starting with '/'")
        return self

    @property
    def writes(self) -> bool:
        from mas.lab.controller.assistant.actions import ACTIONS

        return self.kind == "action" and ACTIONS[self.action or ""].writes


class Accepts(BaseModel):
    """The canvas objects that start this workflow: an ``object`` dropped onto an ``onto`` object, or one
    ``object`` on its own when there is no ``onto``."""

    model_config = ConfigDict(extra="forbid")

    object: str = Field(pattern=TYPE_PATTERN)
    onto: Optional[str] = Field(default=None, pattern=TYPE_PATTERN)


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=_ID)
    title: str = Field(min_length=1, max_length=120)
    description: str = ""
    command: Optional[str] = Field(default=None, pattern=r"^/[a-z0-9][a-z0-9-]{0,40}$")
    requires: list[Requirement] = Field(default_factory=list)
    accepts: Optional[Accepts] = None
    inputs: list[WorkflowInput] = Field(default_factory=list)
    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS)
    library: str = ""

    @model_validator(mode="after")
    def _unique_step_ids(self) -> "Workflow":
        seen: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"duplicate step id {step.id!r}")
            seen.add(step.id)
        return self

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "command": self.command,
            "requires": list(self.requires),
            "accepts": self.accepts.model_dump() if self.accepts else None,
            "inputs": [i.model_dump() for i in self.inputs],
            "steps": [{"id": s.id, "title": s.title, "kind": s.kind, "writes": s.writes} for s in self.steps],
            "library": self.library,
        }


def parse_workflow(data: Any, *, library: str = "") -> Workflow:
    if not isinstance(data, dict):
        raise WorkflowError("a workflow must be a mapping")
    try:
        return Workflow.model_validate({**data, "library": library})
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in exc.errors())
        raise WorkflowError(problems) from None


def load_catalog(library_roots: dict[str, Path]) -> tuple[dict[str, Workflow], list[str]]:
    """Every ``workflows/*.yaml`` in the given libraries. Bad files are reported, not fatal."""
    catalog: dict[str, Workflow] = {}
    problems: list[str] = []
    for library, root in sorted(library_roots.items()):
        folder = Path(root) / WORKFLOWS_DIR
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.yaml")):
            where = f"{library}/{WORKFLOWS_DIR}/{path.name}"
            try:
                workflow = parse_workflow(safe_yaml_load(path.read_text(encoding="utf-8")), library=library)
            except (WorkflowError, YamlLoadError, OSError) as exc:
                problems.append(f"{where}: {exc}")
                continue
            if workflow.name in catalog:
                problems.append(
                    f"{where}: workflow {workflow.name!r} is already defined in {catalog[workflow.name].library}"
                )
                continue
            catalog[workflow.name] = workflow
    for problem in problems:
        logger.warning("assistant workflow skipped: %s", problem)
    return catalog, problems


def resolve_inputs(workflow: Workflow, given: dict[str, Any], context: dict[str, Any]) -> dict[str, str]:
    """Inputs for a run: given values, then the page context, then defaults. Missing required inputs fail."""
    values: dict[str, str] = {}
    for spec in workflow.inputs:
        raw = given.get(spec.name)
        if raw in (None, ""):
            raw = context.get(spec.name)
        if raw in (None, ""):
            raw = spec.default
        if raw in (None, ""):
            if spec.required:
                raise WorkflowError(
                    f"input {spec.name!r} is required" + (f": {spec.description}" if spec.description else "")
                )
            continue
        values[spec.name] = str(raw)
    for need in workflow.requires:
        if not (values.get(need) or context.get(need)):
            raise WorkflowError(f"this workflow needs a selected {need}")
    return values


def _lookup(namespace: dict[str, Any], dotted: str) -> Any:
    value: Any = namespace
    for part in dotted.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise WorkflowError(f"template {{{{ {dotted} }}}} has no value")
    return value


def render(value: Any, namespace: dict[str, Any]) -> Any:
    """Fill ``{{ inputs.x }}`` / ``{{ context.x }}`` / ``{{ objects.subject.<path> }}`` /
    ``{{ steps.<id>.output.<path> }}`` placeholders.

    A string that is exactly one placeholder takes the value as-is (a dict stays a dict);
    otherwise placeholders are substituted as text. No expressions are evaluated.
    """
    if isinstance(value, str):
        whole = _TEMPLATE.fullmatch(value.strip())
        if whole:
            return _lookup(namespace, whole.group(1))
        return _TEMPLATE.sub(lambda m: _as_text(_lookup(namespace, m.group(1))), value)
    if isinstance(value, dict):
        return {k: render(v, namespace) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, namespace) for v in value]
    return value


def _as_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        import json

        return json.dumps(value, indent=1, default=str)[:20_000]
    return "" if value is None else str(value)
