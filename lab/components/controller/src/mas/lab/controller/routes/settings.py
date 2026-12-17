#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""API key settings. Names and whether each key is stored. Never a value."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from mas.ctl.secrets.inspect import list_secret_refs
from mas.ctl.secrets.write import write_file_secret
from mas.runtime.secrets import SecretRef
from mas.runtime.secrets.env_names import KNOWN_ENV_NAMES
from mas.runtime.secrets.errors import SecretDenied, SecretError
from mas.runtime.secrets.ref import SecretRefError

router = APIRouter()

_EXTRA = {
    "dsc-api-key": "Contact bio calls to the DSC API.",
}

_PURPOSE = {
    "openai": "Assistant and model calls. Project overview needs this key.",
    "anthropic": "Anthropic model calls.",
    "gemini": "Gemini model calls.",
    "azure": "Azure OpenAI model calls.",
    "bedrock": "Amazon Bedrock model calls.",
    "vertex": "Vertex model calls.",
    "groq": "Groq model calls.",
    "openrouter": "OpenRouter model calls.",
    "xai": "xAI model calls.",
    "litellm": "LiteLLM proxy calls.",
    "cerebras": "Cerebras model calls.",
    "mistral": "Mistral model calls.",
    "vllm": "vLLM model calls.",
    "hf": "Hugging Face token.",
    "databricks": "Databricks token.",
    "openresponses": "OpenResponses model calls.",
    "neo4j": "Neo4j password.",
    "clickhouse": "ClickHouse password.",
    **_EXTRA,
}


class ApiKeyWrite(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    value: str = Field(min_length=1, max_length=8192)


def secrets_directory() -> Path:
    from mas.ctl.secrets.store import secrets_dir_from_workspace
    from mas.ctl.workspace.config import WorkspaceConfig
    from mas.lab.secret_host import process_settings

    settings = process_settings()
    if settings is not None and settings.store == "file" and settings.directory:
        return Path(settings.directory)
    return secrets_dir_from_workspace(WorkspaceConfig.load())


def key_catalog() -> list[dict[str, str | bool]]:
    directory = secrets_directory()
    present = {ref.name for ref in list_secret_refs(directory) if ref.key == "value"}
    names = list(dict.fromkeys([*KNOWN_ENV_NAMES.values(), *_EXTRA]))
    if "openai" in names:
        names.insert(0, names.pop(names.index("openai")))
    return [
        {"name": name, "purpose": _PURPOSE.get(name, name), "configured": name in present}
        for name in names
    ]


@router.get("/api/settings/api-keys", tags=["Settings"])
async def list_api_keys():
    return {"keys": key_catalog()}


@router.put("/api/settings/api-keys", tags=["Settings"])
async def put_api_key(body: ApiKeyWrite):
    if body.name not in _PURPOSE:
        raise HTTPException(status_code=400, detail="That key name is not one of the settings.")
    try:
        SecretRef(name=body.name, key="value")
        write_file_secret(secrets_directory(), body.name, body.value)
    except (SecretDenied, SecretError, SecretRefError, PermissionError, OSError) as exc:
        raise HTTPException(status_code=400, detail="The key could not be stored.") from exc
    return {"name": body.name, "configured": True}
