# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Canonical message contracts for the Maternal Health MAS (spec §§3, 6, 8, 10).

Every inter-agent exchange is one of these models. The wire form is the
camelCase JSON shown in the specification; the Python attributes are snake_case
and mapped via field aliases. All contract models forbid unknown fields — "if
an agent returns anything outside this schema, the platform rejects it" (§3).

These models are deliberately free of any agent-framework import so the whole
contract layer can be validated in isolation.
"""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContractModel(BaseModel):
    """Base for every contract message: strict, alias-aware, camelCase on the wire."""

    model_config = ConfigDict(
        populate_by_name=True,
        extra="forbid",
        use_enum_values=False,
        str_strip_whitespace=True,
    )

    def to_wire(self) -> dict:
        """Serialize to the canonical camelCase JSON-able dict."""
        return self.model_dump(by_alias=True, exclude_none=True, mode="json")


# --------------------------------------------------------------------------- #
# Enumerations                                                                #
# --------------------------------------------------------------------------- #
class RiskLevel(StrEnum):
    """The risk level an agent assesses for its domain."""

    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"


class ClassificationState(StrEnum):
    """States of the patient's governed maternal-risk classification (§9).

    Agents may only *propose* ``LOW -> PROPOSED_HIGH``. The provider decision
    resolves ``PROPOSED_HIGH -> HIGH`` (approve) or ``-> REJECTED`` (reject).
    """

    LOW = "LOW"
    PROPOSED_HIGH = "PROPOSED_HIGH"
    HIGH = "HIGH"
    REJECTED = "REJECTED"


class AssessmentStatus(StrEnum):
    """Whether an assessment is final or provisional (§8).

    An assessment with missing required inputs must never be ``FINAL``.
    """

    FINAL = "FINAL"
    PROVISIONAL = "PROVISIONAL"


class EvidenceRole(StrEnum):
    RISK_INCREASING = "risk-increasing"
    RISK_DECREASING = "risk-decreasing"
    NEUTRAL = "neutral"


class ProtocolMessageType(StrEnum):
    """The only messages an agent may emit in a conversation (§10)."""

    REQUEST_ASSESSMENT = "REQUEST_ASSESSMENT"
    ACCEPTED = "ACCEPTED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    ASSESSMENT_COMPLETE = "ASSESSMENT_COMPLETE"
    REQUIRES_ADDITIONAL_CAPABILITY = "REQUIRES_ADDITIONAL_CAPABILITY"


_FHIR_REFERENCE_RE = re.compile(r"^[A-Z][A-Za-z]+/[A-Za-z0-9\-.]{1,64}$")


# --------------------------------------------------------------------------- #
# Shared value objects                                                        #
# --------------------------------------------------------------------------- #
class Reference(ContractModel):
    """A FHIR-style resource reference, e.g. ``Patient/1234``."""

    reference: str

    @field_validator("reference")
    @classmethod
    def _well_formed(cls, v: str) -> str:
        if not _FHIR_REFERENCE_RE.match(v):
            raise ValueError(f"malformed FHIR reference: {v!r}")
        return v


class Trigger(ContractModel):
    reference: str
    type: str

    @field_validator("reference")
    @classmethod
    def _well_formed(cls, v: str) -> str:
        if not _FHIR_REFERENCE_RE.match(v):
            raise ValueError(f"malformed FHIR reference: {v!r}")
        return v


class RequiredOutput(ContractModel):
    """The output fields the requester requires the response to carry (§3)."""

    risk_domain: bool = Field(default=True, alias="riskDomain")
    risk_classification: bool = Field(default=True, alias="riskClassification")
    evidence: bool = Field(default=True)
    recommendation: bool = Field(default=True)
    model_provenance: bool = Field(default=True, alias="modelProvenance")


# --------------------------------------------------------------------------- #
# Request contract (§3)                                                        #
# --------------------------------------------------------------------------- #
class AssessmentRequest(ContractModel):
    """Canonical ``maternal-risk-assessment`` request (spec §3)."""

    contract: str = "maternal-risk-assessment"
    version: str = "1.2"
    trace_id: str = Field(alias="traceId")
    assessment_id: str = Field(alias="assessmentId")
    subject: Reference
    trigger: Trigger
    requested_capability: str = Field(alias="requestedCapability")
    clinical_context: dict[str, str] = Field(
        default_factory=dict, alias="clinicalContext"
    )
    required_output: RequiredOutput = Field(
        default_factory=RequiredOutput, alias="requiredOutput"
    )


# --------------------------------------------------------------------------- #
# Response contract (§§6, 8)                                                   #
# --------------------------------------------------------------------------- #
class EvidenceItem(ContractModel):
    """One piece of clinical evidence behind a conclusion (§6)."""

    resource: str
    value: str
    role: EvidenceRole

    @field_validator("resource")
    @classmethod
    def _well_formed(cls, v: str) -> str:
        if not _FHIR_REFERENCE_RE.match(v):
            raise ValueError(f"malformed FHIR reference: {v!r}")
        return v


class ModelProvenance(ContractModel):
    """The algorithmic model that produced a score (§6, Invariant MH-003)."""

    id: str
    version: str
    calibration: str | None = None


class RiskAssessment(ContractModel):
    classification: RiskLevel
    probability: float = Field(ge=0.0, le=1.0)


class DataQuality(ContractModel):
    completeness: float = Field(ge=0.0, le=1.0)
    missing: list[str] = Field(default_factory=list)


class ModelApplicability(ContractModel):
    applicable: bool
    limitations: list[str] = Field(default_factory=list)


class Recommendation(ContractModel):
    """A *proposed* classification transition. Agents propose; they never execute.

    ``from_state -> to_state`` must be an agent-permitted transition of the
    guarded state machine (§9) — an agent can propose ``LOW -> PROPOSED_HIGH``
    but not ``LOW -> HIGH``.
    """

    from_state: ClassificationState = Field(alias="fromState")
    to_state: ClassificationState = Field(alias="toState")
    rationale: str | None = None


class AssessmentResponse(ContractModel):
    """Canonical assessment response combining evidence (§6) and uncertainty (§8)."""

    contract: str = "maternal-risk-assessment"
    version: str = "1.2"
    trace_id: str = Field(alias="traceId")
    assessment_id: str = Field(alias="assessmentId")
    risk_domain: str = Field(alias="riskDomain")
    agent_id: str = Field(alias="agentId")

    risk: RiskAssessment
    evidence: list[EvidenceItem] = Field(default_factory=list)
    model: ModelProvenance | None = None
    recommendation: Recommendation | None = None

    confidence: float = Field(ge=0.0, le=1.0)
    data_quality: DataQuality = Field(alias="dataQuality")
    model_applicability: ModelApplicability = Field(alias="modelApplicability")
    status: AssessmentStatus


# --------------------------------------------------------------------------- #
# Conversation protocol (§10)                                                  #
# --------------------------------------------------------------------------- #
class ProtocolMessage(ContractModel):
    """A behavioral-protocol message (§10). Arbitrary dialogue is forbidden."""

    type: ProtocolMessageType
    trace_id: str = Field(alias="traceId")
    assessment_id: str = Field(alias="assessmentId")
    agent_id: str = Field(alias="agentId")
    detail: str | None = None
    # Only meaningful for REQUIRES_ADDITIONAL_CAPABILITY.
    required_capability: str | None = Field(default=None, alias="requiredCapability")


__all__ = [
    "AssessmentRequest",
    "AssessmentResponse",
    "AssessmentStatus",
    "ClassificationState",
    "ContractModel",
    "DataQuality",
    "EvidenceItem",
    "EvidenceRole",
    "ModelApplicability",
    "ModelProvenance",
    "ProtocolMessage",
    "ProtocolMessageType",
    "Recommendation",
    "Reference",
    "RequiredOutput",
    "RiskAssessment",
    "RiskLevel",
    "Trigger",
]
