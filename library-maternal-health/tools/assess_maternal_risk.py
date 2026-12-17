#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""Maternal-health tool: assess-maternal-risk

Runs one clinical event through the deterministic Risk Supervisor. The calling
agent only supplies the event; which domains run, which results are admitted and
whether a Provider Decision Gate opens are all decided by the engine.
"""

from __future__ import annotations

from typing import Any, Dict, List

from mas.library.maternal_health.engine.contracts.messages import ClassificationState
from mas.library.maternal_health.engine.supervisor import ClinicalEvent, RiskSupervisor
from mas.runtime.contracts import ToolContract

TOOL_NAME = "assess-maternal-risk"

TRIGGER_TYPES = ["new-clinical-evidence", "blood-pressure", "biomarker"]

# Tool argument name -> engine clinical-context key.
CONTEXT_FIELDS = {
    "gestational_age": "gestationalAge",
    "blood_pressure": "bloodPressure",
    "heart_rate": "heartRate",
    "plgf": "plgf",
    "uta_pi": "utaPI",
}


def _parameters() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "subject": {"type": "string", "description": "FHIR patient reference, e.g. 'Patient/1234'."},
            "trigger": {
                "type": "string",
                "description": "FHIR reference to the triggering resource, e.g. 'Observation/9876'.",
            },
            "trigger_type": {"type": "string", "enum": TRIGGER_TYPES},
            "gestational_age": {"type": "string", "description": "Gestational age, e.g. '31w4d'."},
            "blood_pressure": {"type": "string", "description": "Blood pressure, e.g. '162/108'."},
            "heart_rate": {"type": "string", "description": "Heart rate in bpm, if known."},
            "plgf": {"type": "string", "description": "PlGF result, if known."},
            "uta_pi": {"type": "string", "description": "Uterine artery pulsatility index, if known."},
            "current_state": {
                "type": "string",
                "enum": [s.value for s in ClassificationState],
                "description": "Current governed classification. Defaults to LOW.",
            },
        },
        "required": ["subject", "trigger"],
    }


def event_from_arguments(arguments: Dict[str, Any]) -> ClinicalEvent:
    """Build a ``ClinicalEvent`` from tool arguments, dropping empty context values."""
    subject = str(arguments.get("subject") or "").strip()
    trigger = str(arguments.get("trigger") or "").strip()
    if not subject or not trigger:
        raise ValueError("subject and trigger are required")
    trigger_type = str(arguments.get("trigger_type") or "new-clinical-evidence")
    if trigger_type not in TRIGGER_TYPES:
        raise ValueError(f"trigger_type must be one of {', '.join(TRIGGER_TYPES)}")
    try:
        state = ClassificationState(str(arguments.get("current_state") or "LOW"))
    except ValueError as exc:
        raise ValueError(f"current_state must be one of {', '.join(s.value for s in ClassificationState)}") from exc
    context = {
        key: str(arguments[arg]).strip()
        for arg, key in CONTEXT_FIELDS.items()
        if arguments.get(arg) not in (None, "")
    }
    return ClinicalEvent(
        subject_ref=subject,
        trigger_ref=trigger,
        trigger_type=trigger_type,
        clinical_context=context,
        current_state=state,
    )


class AssessMaternalRiskTool(ToolContract):
    """Run a clinical event through the contract-orchestrated Risk Supervisor."""

    def list_tools(self, **_: Any) -> List[Dict[str, Any]]:
        return [
            {
                "name": TOOL_NAME,
                "description": (
                    "Assess maternal risk for one clinical event. Runs the pre-eclampsia, "
                    "hypertension and cardiovascular risk agents through the Contract "
                    "Enforcement Point and returns the admitted results, the highest risk "
                    "and whether a provider decision is required."
                ),
                "parameters": _parameters(),
            }
        ]

    def call_tool(self, tool_name: str, arguments: Dict[str, Any], **_: Any) -> Any:
        if tool_name != TOOL_NAME:
            return None
        try:
            event = event_from_arguments(arguments or {})
        except ValueError as exc:
            return {"error": str(exc)}
        result = RiskSupervisor().handle(event)
        return {"summary": result.render(), "result": result.to_wire()}
