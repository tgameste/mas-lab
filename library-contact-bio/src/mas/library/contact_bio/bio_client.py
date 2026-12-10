#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Client for the DSC ``infra/hyperp/vertex`` endpoint running the contact bio prompt.

The endpoint does the real work: it fetches the HyperP enrichment payload for an
email, resolves identity and pipeline deterministically, asks the model for the
prose, and overwrites every computed field before returning. This module only calls
it and classifies the response.

The API key is the ``dsc-api-key`` secret in the mas-lab secret store. It is revealed
per request into the ``apikey`` header, sent only to the endpoint's https origin, and
never put in the URL (OpenTelemetry records URLs as span attributes), a log, or an
error message.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any

import httpx
from library_ioa.utils.secret_headers import SecretHeaderHook
from mas.runtime import hostenv
from mas.runtime.secrets import SecretError, SecretRef
from mas.runtime.secrets.transport import httpx_client_kwargs_for

DEFAULT_ENDPOINT = "https://dsc.cisco.com/infra/hyperp/vertex"
DEFAULT_PROMPT = "contact_bio_brief_v4"
DEFAULT_RUN_TAG = "contact-bio-agent"
API_KEY_SECRET = SecretRef(name="dsc-api-key")
# The endpoint takes ~10-15s typically and up to ~30s; leave headroom for HyperP.
REQUEST_TIMEOUT_SECONDS = 120.0
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 5

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class BioConfigError(RuntimeError):
    """The client cannot send a request (no key in the store, or a refused endpoint)."""


@dataclass
class BioResult:
    """Outcome of one endpoint call.

    ``status`` is one of: ``ok`` (a bio was returned), ``invalid_email``,
    ``model_error`` (the endpoint answered but the model produced no bio, e.g. quota),
    ``gateway_error`` (the gateway rejected or failed the call), ``timeout``,
    ``config_error`` (the API key is not in the secret store).
    """

    email: str
    status: str
    bio: dict[str, Any] | None = None
    error: str | None = None


def normalize_email(email: str) -> str | None:
    """Returns the trimmed, lower-cased email, or None if it is not an email."""
    candidate = (email or "").strip().strip("<>").lower()
    return candidate if _EMAIL_RE.match(candidate) else None


def endpoint() -> str:
    return hostenv.get("MAS_CONTACT_BIO_ENDPOINT") or DEFAULT_ENDPOINT


def make_client(url: str | None = None, *, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    """An httpx client that adds the API key to requests for the endpoint's origin only."""
    target = url or endpoint()
    hook = SecretHeaderHook(
        {"apikey": API_KEY_SECRET, "Accept": "application/json"},
        owner_url=target,
        error=BioConfigError,
        what="DSC bio service",
    )
    kwargs: dict[str, Any] = {} if transport is None else {"transport": transport}
    return httpx.AsyncClient(
        timeout=REQUEST_TIMEOUT_SECONDS,
        event_hooks={"request": [hook.arequest], "response": [hook.acheck_redirect]},
        **httpx_client_kwargs_for(target),
        **kwargs,
    )


def _classify(email: str, http_status: int, body: Any) -> BioResult:
    """Maps an endpoint response to a BioResult without trusting its shape."""
    if isinstance(body, dict) and isinstance(body.get("contact_bio"), dict):
        return BioResult(email=email, status="ok", bio=body)
    if isinstance(body, dict) and "fault" in body:
        fault = body.get("fault") or {}
        return BioResult(
            email=email,
            status="gateway_error",
            error=f"HTTP {http_status}: {fault.get('faultstring', 'gateway fault')}",
        )
    if isinstance(body, dict) and "text" in body:
        # The proxy wraps model failures (quota, empty candidate) as {"text": ...}.
        return BioResult(email=email, status="model_error", error=str(body.get("text"))[:300])
    return BioResult(email=email, status="gateway_error", error=f"HTTP {http_status}: unexpected response shape")


def _is_retryable(result: BioResult, http_status: int) -> bool:
    if http_status in (429, 500, 502, 503, 504):
        return True
    return result.status == "model_error" and "exhausted" in (result.error or "").lower()


async def fetch_bio(email: str, *, client: httpx.AsyncClient | None = None) -> BioResult:
    """Generates a bio for one email via the endpoint. Never raises for bad input,
    missing configuration or upstream failures; returns a BioResult describing what happened."""
    normalized = normalize_email(email)
    if not normalized:
        return BioResult(email=email, status="invalid_email", error="Not a valid email address")

    params = {
        "email": normalized,
        "payload-type": "json",
        "prompt": hostenv.get("MAS_CONTACT_BIO_PROMPT") or DEFAULT_PROMPT,
        "version": hostenv.get("MAS_CONTACT_BIO_RUN_TAG") or DEFAULT_RUN_TAG,
    }
    url = endpoint()
    owns_client = client is None
    client = client or make_client(url)
    result = BioResult(email=normalized, status="gateway_error", error="not attempted")
    try:
        for attempt in range(MAX_ATTEMPTS):
            try:
                # The gateway rejects a body-less POST without Content-Length (411), so send b"".
                response = await client.post(url, params=params, content=b"")
            except BioConfigError as exc:
                return BioResult(email=normalized, status="config_error", error=str(exc))
            except SecretError:
                return BioResult(
                    email=normalized,
                    status="config_error",
                    error="The DSC API key is not set. Store it with: mas-ctl secrets set dsc-api-key",
                )
            except httpx.TimeoutException:
                result = BioResult(email=normalized, status="timeout", error="Endpoint timed out")
                continue
            except httpx.HTTPError as exc:
                # Keep upstream error text out of results: it can echo request details.
                result = BioResult(
                    email=normalized, status="gateway_error", error=f"Connection error: {type(exc).__name__}"
                )
                continue
            try:
                body = response.json()
            except ValueError:
                body = None
            result = _classify(normalized, response.status_code, body)
            if result.status == "ok" or not _is_retryable(result, response.status_code):
                return result
            await asyncio.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
        return result
    finally:
        if owns_client:
            await client.aclose()
