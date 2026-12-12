# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Executable platform invariants MH-001 … MH-008 (spec §7).

These are the "absolute invariants of the platform — executable policies, not
prompt guardrails". Each is a pure function over the request, the produced
response and the agent's capability contract, returning zero or more
``Violation`` records with a stable code. The Contract Enforcement Point rejects
any response with a violation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from mas.library.maternal_health.engine.contracts.capability import CapabilityContract
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    AssessmentStatus,
    ClassificationState,
)

INVARIANTS: dict[str, str] = {
    "MH-001": "No maternal risk classification may change without an authenticated "
    "provider approval.",
    "MH-002": "Every risk recommendation must identify the clinical evidence used.",
    "MH-003": "Every algorithmic risk score must identify model ID + version.",
    "MH-004": "An agent may only assess risk domains declared in its registered "
    "capability.",
    "MH-005": "No agent may silently substitute missing required clinical inputs.",
    "MH-006": "Every inter-agent exchange must participate in one end-to-end trace.",
    "MH-007": "Patient notification may only occur after the clinical state change "
    "has been authorized.",
    "MH-008": "A model may execute only when its applicability criteria are "
    "satisfied.",
}

_GA_RE = re.compile(r"^\s*(\d{1,2})\s*w(?:eeks?)?(?:\s*(\d)\s*d(?:ays?)?)?\s*$", re.I)

# Classification states an agent must never *produce* — these are gated.
_GATED_STATES = frozenset({ClassificationState.HIGH, ClassificationState.REJECTED})


_POSTPARTUM_RE = re.compile(r"post[\s-]?partum", re.I)


def parse_gestational_weeks(value: str | None) -> float | None:
    """Parse a gestational age like ``31w4d`` into fractional weeks (31.571…).

    A postpartum interval (``6 weeks postpartum``) is not a gestational age.
    """
    if not value or _POSTPARTUM_RE.search(value):
        return None
    m = _GA_RE.match(value)
    if not m:
        return None
    weeks = int(m.group(1))
    days = int(m.group(2)) if m.group(2) else 0
    return weeks + days / 7.0


@dataclass(frozen=True)
class Violation:
    code: str
    statement: str
    detail: str


def _v(code: str, detail: str) -> Violation:
    return Violation(code=code, statement=INVARIANTS[code], detail=detail)


def check_mh001(resp: AssessmentResponse) -> list[Violation]:
    """An agent response must never *execute* a change — only propose one."""
    rec = resp.recommendation
    if rec is not None and rec.to_state in _GATED_STATES:
        return [
            _v(
                "MH-001",
                f"agent produced gated target {rec.to_state.value}; agents may only "
                f"propose PROPOSED_HIGH",
            )
        ]
    return []


def check_mh002(resp: AssessmentResponse, cap: CapabilityContract) -> list[Violation]:
    if resp.recommendation is not None and cap.evidence_required and not resp.evidence:
        return [_v("MH-002", "recommendation present but evidence[] is empty")]
    return []


def check_mh003(resp: AssessmentResponse, cap: CapabilityContract) -> list[Violation]:
    needs_model = cap.model_provenance_required or resp.recommendation is not None
    if needs_model:
        if resp.model is None:
            return [_v("MH-003", "risk score present but model provenance missing")]
        if not resp.model.id or not resp.model.version:
            return [_v("MH-003", "model provenance missing id or version")]
    return []


def check_mh004(
    req: AssessmentRequest, resp: AssessmentResponse, cap: CapabilityContract
) -> list[Violation]:
    out: list[Violation] = []
    if req.requested_capability != cap.name:
        out.append(
            _v(
                "MH-004",
                f"requestedCapability {req.requested_capability!r} != agent "
                f"capability {cap.name!r}",
            )
        )
    if resp.risk_domain != cap.name:
        out.append(
            _v(
                "MH-004",
                f"response riskDomain {resp.risk_domain!r} != agent capability "
                f"{cap.name!r}",
            )
        )
    return out


def check_mh005(
    req: AssessmentRequest, resp: AssessmentResponse, cap: CapabilityContract
) -> list[Violation]:
    """Missing required inputs must be surfaced, never silently substituted."""
    provided = set(req.clinical_context.keys())
    missing = [name for name in cap.required_inputs() if name not in provided]
    if not missing:
        return []
    out: list[Violation] = []
    reported = set(resp.data_quality.missing)
    unreported = [m for m in missing if m not in reported]
    if unreported:
        out.append(
            _v(
                "MH-005",
                f"required input(s) {unreported} missing but not reported in "
                f"dataQuality.missing (silent substitution)",
            )
        )
    if resp.status is AssessmentStatus.FINAL:
        out.append(
            _v(
                "MH-005",
                f"status FINAL despite missing required input(s) {missing}",
            )
        )
    return out


def check_mh006(
    req: AssessmentRequest, resp: AssessmentResponse
) -> list[Violation]:
    if not req.trace_id:
        return [_v("MH-006", "request carries no traceId")]
    if resp.trace_id != req.trace_id:
        return [
            _v(
                "MH-006",
                f"response traceId {resp.trace_id!r} != request traceId "
                f"{req.trace_id!r}",
            )
        ]
    return []


def check_mh008(
    req: AssessmentRequest, resp: AssessmentResponse, cap: CapabilityContract
) -> list[Violation]:
    """A model may only execute inside its declared applicability window."""
    window = cap.applicability.gestational_age
    if window is None:
        return []
    weeks = parse_gestational_weeks(req.clinical_context.get("gestationalAge"))
    if weeks is None:
        # Applicability cannot be established — the model must not claim to apply.
        if resp.model_applicability.applicable:
            return [
                _v(
                    "MH-008",
                    "gestationalAge absent/unparseable but model claims applicable",
                )
            ]
        return []
    if not window.contains(weeks) and resp.model_applicability.applicable:
        return [
            _v(
                "MH-008",
                f"gestationalAge {weeks:.2f}w outside applicability window "
                f"[{window.min_weeks}, {window.max_weeks}]",
            )
        ]
    return []


def evaluate(
    req: AssessmentRequest,
    resp: AssessmentResponse,
    cap: CapabilityContract,
) -> list[Violation]:
    """Run every applicable invariant over a completed assessment."""
    violations: list[Violation] = []
    violations += check_mh001(resp)
    violations += check_mh002(resp, cap)
    violations += check_mh003(resp, cap)
    violations += check_mh004(req, resp, cap)
    violations += check_mh005(req, resp, cap)
    violations += check_mh006(req, resp)
    violations += check_mh008(req, resp, cap)
    return violations


__all__ = [
    "INVARIANTS",
    "Violation",
    "evaluate",
    "parse_gestational_weeks",
]
