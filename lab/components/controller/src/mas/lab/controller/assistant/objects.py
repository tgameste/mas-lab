#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Objects: the typed things a workflow brings back, such as a contact, a company or an event.

A library declares how a tool's output becomes objects in ``objects/*.yaml``::

    name: contact-from-bio
    tool: generate-contact-bio
    type: contact
    each: results            # optional: one object per item of this list
    id: email
    title: profile.full_name
    subtitle: profile.current_title
    fields: {email: email, company: profile.company}

Every value is a dotted path into the tool's output (or into the list item). An output
without the id or the title yields no object; fields it lacks are left out. Objects are
keyed ``<type>/<id>``, so the same contact found twice is one object. (Not ``<type>:<id>``:
a colon before an email reads as ``user:password@host`` to the request secret checks.)
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Any, Optional

from mas.runtime.spec.yaml_errors import YamlLoadError, safe_yaml_load
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

logger = logging.getLogger(__name__)

OBJECTS_DIR = "objects"
TYPE_PATTERN = r"^[a-z][a-z0-9-]{0,40}$"
DottedPath = Annotated[
    str, StringConstraints(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$")
]
FieldName = Annotated[str, StringConstraints(pattern=r"^[a-z_][a-z0-9_]{0,40}$")]


class ObjectSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    tool: str = Field(min_length=1, max_length=120)
    type: str = Field(pattern=TYPE_PATTERN)
    each: Optional[DottedPath] = None
    id: DottedPath
    title: DottedPath
    subtitle: Optional[DottedPath] = None
    fields: dict[FieldName, DottedPath] = Field(default_factory=dict)
    library: str = ""


def pluck(value: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def _blank(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _make(source: ObjectSource, item: Any) -> Optional[dict[str, Any]]:
    ident, title = pluck(item, source.id), pluck(item, source.title)
    if _blank(ident) or _blank(title):
        return None
    subtitle = pluck(item, source.subtitle) if source.subtitle else None
    fields = {name: v for name, path in source.fields.items() if not _blank(v := pluck(item, path))}
    return {
        "key": f"{source.type}/{ident}",
        "type": source.type,
        "id": str(ident),
        "title": str(title),
        "subtitle": "" if _blank(subtitle) else str(subtitle),
        "fields": fields,
        "source": {"library": source.library, "tool": source.tool},
    }


def extract(tool_results: list[dict[str, Any]], sources: list[ObjectSource]) -> list[dict[str, Any]]:
    """The objects a run's tool results describe, in the order they were found."""
    found: dict[str, dict[str, Any]] = {}
    for result in tool_results:
        output = result.get("output")
        for source in sources:
            if source.tool != result.get("tool"):
                continue
            items = pluck(output, source.each) if source.each else [output]
            for item in items if isinstance(items, list) else []:
                obj = _make(source, item)
                if obj is not None:
                    found[obj["key"]] = obj
    return list(found.values())


def run_objects(steps: list[dict[str, Any]], sources: list[ObjectSource]) -> list[dict[str, Any]]:
    results = [
        r
        for step in steps
        if isinstance(step.get("output"), dict)
        for r in step["output"].get("tool_results") or []
        if isinstance(r, dict)
    ]
    return extract(results, sources) if results and sources else []


def load_sources(library_roots: dict[str, Path]) -> tuple[list[ObjectSource], list[str]]:
    """Every ``objects/*.yaml`` in the given libraries. Bad files are reported, not fatal."""
    sources: list[ObjectSource] = []
    problems: list[str] = []
    seen: set[str] = set()
    for library, root in sorted(library_roots.items()):
        folder = Path(root) / OBJECTS_DIR
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.yaml")):
            where = f"{library}/{OBJECTS_DIR}/{path.name}"
            try:
                data = safe_yaml_load(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("an object source must be a mapping")
                source = ObjectSource.model_validate({**data, "library": library})
            except (ValidationError, ValueError, YamlLoadError, OSError) as exc:
                problems.append(f"{where}: {exc}")
                continue
            if source.name in seen:
                problems.append(f"{where}: object source {source.name!r} is defined twice")
                continue
            seen.add(source.name)
            sources.append(source)
    for problem in problems:
        logger.warning("assistant object source skipped: %s", problem)
    return sources, problems
