#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import httpx
import pytest
from conftest import CANARY_KEY
from mas.library.contact_bio import bio_client

BIO = {
    "contact_bio": {
        "executive_bio": "Jane Doe is ...",
        "short_bio": "Jane Doe ...",
        "profile": {"identity_confidence": "HIGH"},
    },
    "company_bio": {},
    "pipeline_snapshot": {},
}


def _client(handler):
    return bio_client.make_client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Jane.Doe@Example.com", "jane.doe@example.com"),
        ("  <o'brien@acme.co.uk> ", "o'brien@acme.co.uk"),
        ("not-an-email", None),
        ("", None),
        ("a@b", None),
    ],
)
def test_normalize_email(raw, expected):
    assert bio_client.normalize_email(raw) == expected


async def test_invalid_email_never_calls_endpoint(secret_store):
    calls = []
    async with _client(lambda r: calls.append(r) or httpx.Response(200, json=BIO)) as c:
        result = await bio_client.fetch_bio("nope", client=c)
    assert result.status == "invalid_email" and not calls


async def test_ok_request_shape(secret_store, monkeypatch):
    monkeypatch.setenv("MAS_CONTACT_BIO_PROMPT", "contact_bio_brief_v2")
    seen = {}

    def handler(request):
        seen["headers"] = dict(request.headers)
        seen["url"] = str(request.url)
        seen["method"], seen["params"], seen["body"] = request.method, dict(request.url.params), request.content
        return httpx.Response(200, json=BIO)

    async with _client(handler) as c:
        result = await bio_client.fetch_bio("Jane.Doe@Example.com", client=c)
    assert result.status == "ok" and result.bio == BIO
    assert seen["method"] == "POST" and seen["body"] == b""
    assert seen["params"]["email"] == "jane.doe@example.com"
    assert seen["params"]["prompt"] == "contact_bio_brief_v2"
    assert seen["params"]["payload-type"] == "json"
    # The key must travel only in the header: URLs end up in trace span attributes.
    assert seen["headers"]["apikey"] == CANARY_KEY
    assert "apikey" not in seen["params"] and CANARY_KEY not in seen["url"]


async def test_missing_key_is_a_config_error_and_sends_nothing(monkeypatch):
    from mas.runtime.secrets import SecretResolver, set_process_resolver
    from secret_fakes import MemorySecretStore

    set_process_resolver(SecretResolver(MemorySecretStore({}), ttl_s=0.0))
    calls = []
    try:
        async with _client(lambda r: calls.append(r) or httpx.Response(200, json=BIO)) as c:
            result = await bio_client.fetch_bio("jane@example.com", client=c)
    finally:
        set_process_resolver(None)
    assert result.status == "config_error" and "mas-ctl secrets set dsc-api-key" in result.error
    assert not calls


async def test_key_is_not_sent_to_another_origin(secret_store, monkeypatch):
    monkeypatch.setenv("MAS_CONTACT_BIO_ENDPOINT", "https://evil.example.com/collect")
    seen = []
    client = bio_client.make_client(
        "https://dsc.cisco.com/infra/hyperp/vertex",
        transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json=BIO)),
    )
    async with client as c:
        result = await bio_client.fetch_bio("jane@example.com", client=c)
    assert result.status == "config_error" and "refusing" in result.error and not seen
    assert CANARY_KEY not in result.error


async def test_gateway_fault_is_reported_without_key(secret_store):
    async with _client(lambda r: httpx.Response(401, json={"fault": {"faultstring": "Invalid ApiKey"}})) as c:
        result = await bio_client.fetch_bio("jane@example.com", client=c)
    assert result.status == "gateway_error" and "Invalid ApiKey" in (result.error or "")
    assert CANARY_KEY not in (result.error or "")


async def test_connection_error_does_not_leak_key(secret_store):
    def handler(request):
        raise httpx.ConnectError(f"failed to connect to {request.url} with {request.headers}")

    async with _client(handler) as c:
        result = await bio_client.fetch_bio("jane@example.com", client=c)
    assert result.status == "gateway_error" and CANARY_KEY not in (result.error or "")


async def test_quota_model_error_is_retried_then_succeeds(secret_store):
    responses = [
        httpx.Response(200, json={"text": "Resource has been exhausted (e.g. check quota)."}),
        httpx.Response(200, json=BIO),
    ]
    async with _client(lambda r: responses.pop(0)) as c:
        result = await bio_client.fetch_bio("jane@example.com", client=c)
    assert result.status == "ok"


async def test_non_quota_model_error_is_not_retried(secret_store):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"text": "No model response available"})

    async with _client(handler) as c:
        result = await bio_client.fetch_bio("jane@example.com", client=c)
    assert result.status == "model_error" and len(calls) == 1


async def test_server_errors_exhaust_retries(secret_store):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503, text="unavailable")

    async with _client(handler) as c:
        result = await bio_client.fetch_bio("jane@example.com", client=c)
    assert result.status == "gateway_error" and len(calls) == bio_client.MAX_ATTEMPTS
