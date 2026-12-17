#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import pytest
from mas.library.contact_bio import bio_client
from mas.runtime.secrets import SecretResolver, set_process_resolver
from secret_fakes import MemorySecretStore

CANARY_KEY = "k3y-that-must-never-leak"


@pytest.fixture
def secret_store():
    store = MemorySecretStore({"dsc-api-key": {"value": CANARY_KEY}})
    set_process_resolver(SecretResolver(store, ttl_s=0.0))
    yield store
    set_process_resolver(None)


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch):
    monkeypatch.setattr(bio_client, "RETRY_BACKOFF_SECONDS", 0)
