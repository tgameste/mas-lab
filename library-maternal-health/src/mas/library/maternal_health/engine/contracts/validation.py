# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Layered validation pipeline (spec §3).

    LLM output
      -> schema validator      (structure / cardinality / types)
      -> FHIR / profile validator  (reference well-formedness; profile seam)
      -> semantic validator     (uncertainty consistency, §8)
      -> policy validator       (authority §5 + invariants §7)
      -> Accept / Reject

Each layer can only *reject*; the first failing layer short-circuits so the
caller learns exactly where and why a response was refused.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from mas.library.maternal_health.engine.contracts import invariants as inv
from mas.library.maternal_health.engine.contracts.authority import (
    Action,
    AuthorizationRequest,
    Principal,
    PrincipalKind,
    Resource,
    authorize,
)
from mas.library.maternal_health.engine.contracts.capability import CapabilityContract
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    AssessmentStatus,
)
from pydantic import ValidationError


class Layer(StrEnum):
    SCHEMA = "schema"
    FHIR = "fhir"
    SEMANTIC = "semantic"
    POLICY = "policy"


@dataclass
class Issue:
    layer: Layer
    code: str
    detail: str


@dataclass
class ValidationResult:
    accepted: bool
    response: AssessmentResponse | None
    issues: list[Issue] = field(default_factory=list)

    @property
    def rejected_layer(self) -> Layer | None:
        return self.issues[0].layer if self.issues else None


# --------------------------------------------------------------------------- #
# Layer 1 — schema                                                            #
# --------------------------------------------------------------------------- #
def validate_schema(raw: dict | AssessmentResponse) -> tuple[
    AssessmentResponse | None, list[Issue]
]:
    if isinstance(raw, AssessmentResponse):
        return raw, []
    try:
        return AssessmentResponse.model_validate(raw), []
    except ValidationError as exc:
        return None, [
            Issue(Layer.SCHEMA, "SCHEMA-INVALID", _summarize_pydantic(exc))
        ]


def _summarize_pydantic(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()))
        parts.append(f"{loc}: {err.get('msg')}")
    return "; ".join(parts)


# --------------------------------------------------------------------------- #
# Layer 2 — FHIR / profile (seam)                                             #
# --------------------------------------------------------------------------- #
def validate_fhir(resp: AssessmentResponse) -> list[Issue]:
    """Reference well-formedness is enforced by the schema; this is the seam
    where real FHIR profile validation (terminology, cardinality, invariants)
    would run. For now it re-checks that evidence carries resource references.
    """
    issues: list[Issue] = []
    for i, ev in enumerate(resp.evidence):
        if "/" not in ev.resource:
            issues.append(
                Issue(Layer.FHIR, "FHIR-BAD-REFERENCE", f"evidence[{i}].resource")
            )
    return issues


# --------------------------------------------------------------------------- #
# Layer 3 — semantic (uncertainty consistency, §8)                            #
# --------------------------------------------------------------------------- #
def validate_semantic(resp: AssessmentResponse) -> list[Issue]:
    issues: list[Issue] = []
    # A model that reports itself not-applicable must not also be FINAL.
    if not resp.model_applicability.applicable and resp.status is (
        AssessmentStatus.FINAL
    ):
        issues.append(
            Issue(
                Layer.SEMANTIC,
                "SEM-APPLICABILITY-FINAL",
                "modelApplicability.applicable is false but status is FINAL",
            )
        )
    # Reported missing inputs but perfect completeness is contradictory.
    if resp.data_quality.missing and resp.data_quality.completeness >= 1.0:
        issues.append(
            Issue(
                Layer.SEMANTIC,
                "SEM-COMPLETENESS",
                "dataQuality.missing non-empty but completeness == 1.0",
            )
        )
    return issues


# --------------------------------------------------------------------------- #
# Layer 4 — policy (authority §5 + invariants §7)                             #
# --------------------------------------------------------------------------- #
def validate_policy(
    req: AssessmentRequest,
    resp: AssessmentResponse,
    cap: CapabilityContract,
) -> list[Issue]:
    issues: list[Issue] = []

    # If the response recommends a change, the agent must hold recommend authority.
    if resp.recommendation is not None:
        decision = authorize(
            AuthorizationRequest(
                principal=Principal(
                    id=resp.agent_id, kind=PrincipalKind.AGENT, version=cap.version
                ),
                action=Action.RECOMMEND_CLASSIFICATION,
                resource=Resource(reference=req.subject.reference),
                context=dict(req.clinical_context),
            ),
            capability=cap,
        )
        if not decision.permitted:
            issues.append(
                Issue(Layer.POLICY, decision.rule_code, decision.reason)
            )

    # Executable invariants MH-001 … MH-008.
    for v in inv.evaluate(req, resp, cap):
        issues.append(Issue(Layer.POLICY, v.code, v.detail))
    return issues


# --------------------------------------------------------------------------- #
# Orchestrated pipeline                                                       #
# --------------------------------------------------------------------------- #
def validate(
    req: AssessmentRequest,
    raw: dict | AssessmentResponse,
    cap: CapabilityContract,
) -> ValidationResult:
    """Run the full pipeline, short-circuiting at the first failing layer."""
    resp, issues = validate_schema(raw)
    if issues or resp is None:
        return ValidationResult(False, None, issues)

    fhir_issues = validate_fhir(resp)
    if fhir_issues:
        return ValidationResult(False, resp, fhir_issues)

    sem_issues = validate_semantic(resp)
    if sem_issues:
        return ValidationResult(False, resp, sem_issues)

    pol_issues = validate_policy(req, resp, cap)
    if pol_issues:
        return ValidationResult(False, resp, pol_issues)

    return ValidationResult(True, resp, [])


__all__ = [
    "Issue",
    "Layer",
    "ValidationResult",
    "validate",
    "validate_fhir",
    "validate_policy",
    "validate_schema",
    "validate_semantic",
]
