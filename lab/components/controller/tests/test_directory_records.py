#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""The control panel reads AGNTCY Directory records through the controller."""

from __future__ import annotations

import grpc
from fastapi.testclient import TestClient
from google.protobuf.json_format import ParseDict
from google.protobuf.struct_pb2 import Struct

from mas.lab.controller.fastapi_app import create_app
from mas.lab.controller.routes.directory import (
    _length,
    fetch_directory_records,
    record_from_response,
)


class _Stream:
    def __init__(self, frames: list[bytes]) -> None:
        self._frames = frames

    def __iter__(self):
        return iter(self._frames)


class _Channel:
    def __init__(self, frames: list[bytes]) -> None:
        self.frames = frames

    def unary_stream(self, method, request_serializer, response_deserializer):
        assert method.endswith("SearchRecords")

        def call(request, timeout):
            assert request
            assert timeout == 5
            return _Stream(self.frames)

        return call

    def close(self) -> None:
        return None


def _frame(document: dict) -> bytes:
    data = ParseDict(document, Struct())
    return _length(1, _length(1, data.SerializeToString()))


def test_record_from_response_reads_the_oasf_document():
    frame = _frame(
        {
            "name": "maternal-risk-preeclampsia",
            "version": "v0.2.0",
            "schema_version": "1.1.0",
            "description": "Proposes HIGH only with a second input.",
            "authors": ["Cisco"],
            "created_at": "2026-12-11T21:00:00Z",
            "skills": [
                {
                    "id": 140202,
                    "name": "science_specialized/healthcare_clinical/clinical_decision_support",
                }
            ],
            "locators": [
                {
                    "type": "container_image",
                    "urls": ["https://containers.cisco.com/tgameste/healthcare-ai:mas-lab-backend"],
                }
            ],
        }
    )
    row = record_from_response(frame)
    assert row is not None
    assert row["name"] == "maternal-risk-preeclampsia"
    assert row["version"] == "v0.2.0"
    assert row["identifier"] == "maternal-risk-preeclampsia@v0.2.0"
    assert row["tags"] == ["science_specialized/healthcare_clinical/clinical_decision_support"]
    assert row["metadata"]["schema_version"] == "1.1.0"
    assert row["metadata"]["authors"] == ["Cisco"]
    assert row["metadata"]["skills"][0]["id"] == 140202
    assert row["metadata"]["locators"][0]["type"] == "container_image"


def test_fetch_lists_indexed_records(monkeypatch):
    frame = _frame({"name": "maternal-risk-hypertension", "version": "v0.2.0"})
    monkeypatch.setattr(
        "mas.lab.controller.routes.directory.grpc.insecure_channel",
        lambda _target: _Channel([frame]),
    )
    payload = fetch_directory_records("dir-release-apiserver:8888")
    assert payload["available"] is True
    assert payload["total"] == 1
    assert payload["records"][0]["name"] == "maternal-risk-hypertension"


def test_fetch_reports_a_down_directory(monkeypatch):
    class _Down(grpc.RpcError):
        pass

    def down(_target):
        raise _Down()

    monkeypatch.setattr("mas.lab.controller.routes.directory.grpc.insecure_channel", down)
    payload = fetch_directory_records("127.0.0.1:1")
    assert payload["available"] is False
    assert payload["records"] == []


def test_enable_is_remembered(monkeypatch, tmp_path):
    monkeypatch.setenv("MAS_DATA_ROOT", str(tmp_path))
    frame = _frame({"name": "maternal-risk-hypertension", "version": "v0.2.0"})
    monkeypatch.setattr(
        "mas.lab.controller.routes.directory.grpc.insecure_channel",
        lambda _target: _Channel([frame]),
    )
    client = TestClient(create_app())
    listed = client.get("/api/directory/records")
    assert listed.json()["records"][0]["enabled"] is False
    saved = client.put(
        "/api/directory/enabled",
        json={"identifier": "maternal-risk-hypertension@v0.2.0", "enabled": True},
    )
    assert saved.status_code == 200
    again = client.get("/api/directory/records")
    assert again.json()["records"][0]["enabled"] is True


def test_route_is_registered(monkeypatch):
    monkeypatch.setenv("DIRECTORY_GRPC_TARGET", "127.0.0.1:1")

    def down(_target):
        raise OSError("refused")

    monkeypatch.setattr("mas.lab.controller.routes.directory.grpc.insecure_channel", down)
    client = TestClient(create_app())
    response = client.get("/api/directory/records")
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["records"] == []
