#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Read OASF records from the AGNTCY Directory search API."""

from __future__ import annotations

import json
import os
from pathlib import Path

import grpc
from fastapi import APIRouter
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct
from pydantic import BaseModel, Field

router = APIRouter()

_DEFAULT_TARGET = "dir-release-apiserver:8888"
_UNREACHABLE = "The AGNTCY Directory is not reachable."
_SEARCH = "/agntcy.dir.search.v1.SearchService/SearchRecords"
_NAME_QUERY = 1


def directory_grpc_target() -> str:
    return os.environ.get("DIRECTORY_GRPC_TARGET", _DEFAULT_TARGET)


def _varint(number: int) -> bytes:
    out = bytearray()
    while True:
        bits = number & 0x7F
        number >>= 7
        out.append(bits | 0x80 if number else bits)
        if not number:
            return bytes(out)


def _field(field: int, wire: int, payload: bytes) -> bytes:
    return _varint((field << 3) | wire) + payload


def _length(field: int, payload: bytes) -> bytes:
    return _field(field, 2, _varint(len(payload)) + payload)


def search_request() -> bytes:
    """A name wildcard that matches every indexed record, capped at 100."""
    query = _field(1, 0, _varint(_NAME_QUERY)) + _length(2, b"*")
    return _length(1, query) + _field(2, 0, _varint(100))


def _read_varint(buf: bytes, index: int) -> tuple[int, int]:
    number = shift = 0
    while index < len(buf):
        byte = buf[index]
        index += 1
        number |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return number, index
        shift += 7
    raise ValueError("truncated varint")


def _fields(buf: bytes) -> dict[int, bytes]:
    found: dict[int, bytes] = {}
    index = 0
    while index < len(buf):
        tag, index = _read_varint(buf, index)
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            _, index = _read_varint(buf, index)
        elif wire == 2:
            length, index = _read_varint(buf, index)
            found[field] = buf[index : index + length]
            index += length
        else:
            raise ValueError(f"unsupported wire type {wire}")
    return found


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _whole_number(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def metadata_from_document(item: dict) -> dict:
    """The OASF fields a settings page can show."""
    skills = []
    for skill in item.get("skills") or []:
        if not isinstance(skill, dict):
            continue
        skills.append(
            {
                "id": _whole_number(skill.get("id")),
                "name": skill.get("name") if isinstance(skill.get("name"), str) else None,
            }
        )
    locators = []
    for locator in item.get("locators") or []:
        if not isinstance(locator, dict):
            continue
        locators.append(
            {
                "type": locator.get("type") if isinstance(locator.get("type"), str) else None,
                "urls": _strings(locator.get("urls")),
            }
        )
    schema_version = item.get("schema_version")
    created_at = item.get("created_at")
    return {
        "schema_version": schema_version if isinstance(schema_version, str) else None,
        "authors": _strings(item.get("authors")),
        "created_at": created_at if isinstance(created_at, str) else None,
        "skills": skills,
        "locators": locators,
    }


def record_from_response(raw: bytes) -> dict | None:
    """One SearchRecords response frame, as a catalog row."""
    record = _fields(raw).get(1)
    if record is None:
        return None
    struct_bytes = _fields(record).get(1)
    if struct_bytes is None:
        return None
    data = Struct()
    data.ParseFromString(struct_bytes)
    item = MessageToDict(data)
    name = item.get("name") if isinstance(item.get("name"), str) else ""
    version = item.get("version") if isinstance(item.get("version"), str) else None
    description = item.get("description") if isinstance(item.get("description"), str) else None
    metadata = metadata_from_document(item)
    tags = [skill["name"] for skill in metadata["skills"] if skill["name"]]
    return {
        "name": name,
        "version": version,
        "description": description,
        "identifier": f"{name}@{version}" if name and version else name or None,
        "tags": tags,
        "metadata": metadata,
    }


def enabled_path() -> Path:
    root = Path(os.environ.get("MAS_DATA_ROOT", "/tmp"))
    return root / "directory-enabled.json"


def read_enabled() -> dict[str, bool]:
    path = enabled_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {key: bool(value) for key, value in payload.items() if isinstance(key, str)}


def write_enabled(identifier: str, enabled: bool) -> None:
    current = read_enabled()
    current[identifier] = enabled
    path = enabled_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")


def fetch_directory_records(target: str | None = None) -> dict:
    """List indexed records. A down Directory is an empty available=false payload."""
    address = target or directory_grpc_target()
    channel = None
    records: list[dict] = []
    try:
        channel = grpc.insecure_channel(address)
        call = channel.unary_stream(
            _SEARCH,
            request_serializer=lambda payload: payload,
            response_deserializer=lambda payload: payload,
        )
        for raw in call(search_request(), timeout=5):
            row = record_from_response(raw)
            if row and row["name"]:
                records.append(row)
    except (grpc.RpcError, ValueError, OSError):
        return {"available": False, "detail": _UNREACHABLE, "records": []}
    finally:
        if channel is not None:
            channel.close()
    enabled = read_enabled()
    for row in records:
        row["enabled"] = bool(enabled.get(row["identifier"] or ""))
    return {
        "available": True,
        "detail": None,
        "total": len(records),
        "records": records,
    }


class DirectoryEnabledRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=200)
    enabled: bool


@router.get("/api/directory/records", tags=["Directory"])
async def list_directory_records():
    """Records published in the AGNTCY Directory."""
    return fetch_directory_records()


@router.put("/api/directory/enabled", tags=["Directory"])
async def set_directory_enabled(body: DirectoryEnabledRequest):
    """Remember whether a directory record is enabled for the studio."""
    write_enabled(body.identifier, body.enabled)
    return {"identifier": body.identifier, "enabled": body.enabled}
