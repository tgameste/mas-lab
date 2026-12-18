# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""LLM intake: read a free-text maternal-health conversation into a clinical event.

This is the only probabilistic step. The model extracts the four inputs the
risk agents read (blood pressure, gestational age, PlGF, uterine-artery PI);
the Contract Enforcement Point and every risk decision stay deterministic.

A value reaches the supervisor only if the conversation states it: a blood
pressure reading must be one the engine's own parser finds in the text, and
any other value's numbers must appear in it. A value the text does not
support is dropped and reported, so the model cannot introduce a reading the
patient never gave.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.agents.base import parse_blood_pressures
from app.contracts.messages import ClassificationState
from app.supervisor import ClinicalEvent

logger = logging.getLogger("risk_supervisor.intake")

DEFAULT_MODEL = "gpt-6.3-astra-healthcare"
FIELDS = ("bloodPressure", "gestationalAge", "plgf", "utaPI")
TRIGGER_TYPE = "conversation-intake"

SYSTEM_PROMPT = (
    "You extract clinical values from a maternal-health conversation for a "
    "deterministic risk engine. Return JSON with the keys bloodPressure, "
    "gestationalAge, plgf and utaPI. Use only values stated in the conversation. "
    "Never infer or estimate a value; use null when it is not stated.\n"
    "- bloodPressure: every blood pressure reading reported, including "
    "postpartum readings, as 'systolic/diastolic' in mmHg, in the order given "
    "and separated by '; ', latest last, for example '162/108; 158/104'. A date "
    "is not a reading.\n"
    "- gestationalAge: the most recent gestational age stated for this "
    "pregnancy, including one given as the time of a reading or visit, as "
    "weeks and days, 'NwNd', for example '31w4d'; '31 weeks' is '31w0d'. Null "
    "when the patient is postpartum or not pregnant.\n"
    "- plgf: placental growth factor in pg/mL, as a number.\n"
    "- utaPI: uterine-artery pulsatility index, as a number."
)

_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "bloodPressure": {"type": ["string", "null"]},
        "gestationalAge": {"type": ["string", "null"]},
        "plgf": {"type": ["number", "null"]},
        "utaPI": {"type": ["number", "null"]},
    },
    "required": list(FIELDS),
    "additionalProperties": False,
}

_NUMBER = re.compile(r"\d+(?:\.\d+)?")


class IntakeError(RuntimeError):
    """The model call failed or returned something that is not the schema."""


@dataclass(frozen=True)
class IntakeConfig:
    model: str
    base_url: str
    api_key: str = field(repr=False)
    timeout_s: float = 60.0
    provider: str = "openai"
    temperature: float | None = None

    @classmethod
    def from_env(cls) -> IntakeConfig | None:
        """Read the model endpoint from the environment; None when unset.

        ``LLM_TEMPERATURE`` is sent only when set, so the server default
        applies otherwise. ``LLM_PROVIDER`` names the serving system in traces.
        """
        base_url = (os.getenv("LLM_BASE_MODEL_URL") or "").rstrip("/")
        api_key = os.getenv("LLM_API_KEY") or ""
        if not base_url or not api_key:
            return None
        return cls(
            model=os.getenv("LLM_MODEL_NAME") or DEFAULT_MODEL,
            base_url=base_url,
            api_key=api_key,
            provider=os.getenv("LLM_PROVIDER") or "openai",
            temperature=_temperature(os.getenv("LLM_TEMPERATURE")),
        )


def _temperature(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value)
    except ValueError:
        logger.warning("intake: LLM_TEMPERATURE=%r is not a number; using the server default", value)
        return None


@dataclass
class IntakeResult:
    requested_model: str
    model: str
    extracted: dict[str, str]
    dropped: dict[str, str]
    messages: list[dict[str, str]]
    completion: str
    usage: dict[str, Any]
    provider: str = "openai"
    temperature: float | None = None

    def event(self, text: str) -> ClinicalEvent:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        return ClinicalEvent(
            subject_ref="Patient/unidentified",
            trigger_ref=f"Conversation/{digest}",
            trigger_type=TRIGGER_TYPE,
            clinical_context=dict(self.extracted),
            current_state=ClassificationState.LOW,
        )

    def to_wire(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "requestedModel": self.requested_model,
            "model": self.model,
            "temperature": self.temperature,
            "extracted": self.extracted,
            "dropped": self.dropped,
            "usage": self.usage,
        }


def _numbers(value: str) -> list[str]:
    return [n.rstrip("0").rstrip(".") if "." in n else str(int(n)) for n in _NUMBER.findall(value)]


def grounded_readings(value: str, text: str) -> bool:
    """Every reading in ``value`` is one the engine's parser finds in ``text``.

    The parser reads spoken pairs such as ``one forty over ninety`` and skips
    dates, so a reading the patient said in words is grounded and a date is not.
    """
    readings = parse_blood_pressures(value)
    present = set(parse_blood_pressures(text))
    return bool(readings) and all(reading in present for reading in readings)


def grounded(value: str, text: str) -> bool:
    """Every number in ``value`` appears as a number in ``text``."""
    wanted = _numbers(value)
    if not wanted:
        return False
    present = set(_numbers(text))
    if "w" in value and value.endswith("0d"):
        wanted = wanted[:1]
    return all(n in present for n in wanted)


def ground(raw: dict[str, Any], text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Split the model's values into grounded and dropped, as strings."""
    kept: dict[str, str] = {}
    dropped: dict[str, str] = {}
    for name in FIELDS:
        value = raw.get(name)
        if value is None or value == "":
            continue
        value = str(value).strip()
        check = grounded_readings if name == "bloodPressure" else grounded
        (kept if check(value, text) else dropped)[name] = value
    return kept, dropped


async def extract(
    text: str,
    config: IntakeConfig,
    *,
    client: httpx.AsyncClient | None = None,
) -> IntakeResult:
    """Ask the model for the clinical inputs in ``text`` and ground them."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]
    body = {
        "model": config.model,
        "messages": messages,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "maternal_clinical_inputs",
                "strict": True,
                "schema": _RESPONSE_SCHEMA,
            },
        },
    }
    if config.temperature is not None:
        body["temperature"] = config.temperature
    owned = client is None
    client = client or httpx.AsyncClient(timeout=config.timeout_s)
    try:
        response = await client.post(
            f"{config.base_url}/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {config.api_key}"},
        )
    except httpx.HTTPError as exc:
        raise IntakeError(f"model call failed: {type(exc).__name__}") from exc
    finally:
        if owned:
            await client.aclose()
    if response.status_code != 200:
        raise IntakeError(f"model call returned HTTP {response.status_code}")
    try:
        payload = response.json()
        completion = payload["choices"][0]["message"]["content"] or ""
        raw = json.loads(completion)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise IntakeError("model reply is not the intake schema") from exc
    if not isinstance(raw, dict):
        raise IntakeError("model reply is not a JSON object")
    kept, dropped = ground(raw, text)
    return IntakeResult(
        requested_model=config.model,
        model=str(payload.get("model") or config.model),
        extracted=kept,
        dropped=dropped,
        messages=messages,
        completion=completion,
        usage=dict(payload.get("usage") or {}),
        provider=config.provider,
        temperature=config.temperature,
    )
