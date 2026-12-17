#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""API key settings list names only and store a value without returning it."""

from __future__ import annotations

from fastapi.testclient import TestClient

from mas.lab.controller.fastapi_app import create_app
from mas.lab.controller.routes import settings


def test_api_key_round_trip_hides_the_value(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "secrets_directory", lambda: tmp_path)
    client = TestClient(create_app())
    listed = client.get("/api/settings/api-keys")
    assert listed.status_code == 200
    openai = next(row for row in listed.json()["keys"] if row["name"] == "openai")
    assert openai["configured"] is False
    saved = client.put("/api/settings/api-keys", json={"name": "openai", "value": "sk-test-value"})
    assert saved.status_code == 200
    assert saved.json() == {"name": "openai", "configured": True}
    assert "sk-test-value" not in saved.text
    again = client.get("/api/settings/api-keys")
    openai = next(row for row in again.json()["keys"] if row["name"] == "openai")
    assert openai["configured"] is True
    assert "sk-test-value" not in again.text
    refused = client.put("/api/settings/api-keys", json={"name": "../openai", "value": "nope"})
    assert refused.status_code == 422 or refused.status_code == 400
