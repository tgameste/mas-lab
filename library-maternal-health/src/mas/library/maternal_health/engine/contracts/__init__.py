# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Deterministic contract control plane for the Maternal Health MAS.

This package is the machine-verifiable spine of the Belmont Agent Spec: message
schemas (§§3, 6, 8, 10), capability & authority contracts (§§4, 5), executable
invariants (§7), the guarded state machine (§9), delegation bounds (§11),
attestation (§12), the layered validator (§3) and the Contract Enforcement Point
(§13). It imports no agent framework so it can be validated in isolation.
"""

from mas.library.maternal_health.engine.contracts.attestation import Attestation, TraceLedger, sign, verify
from mas.library.maternal_health.engine.contracts.authority import (
    Action,
    AuthorizationRequest,
    Decision,
    Effect,
    Principal,
    PrincipalKind,
    Resource,
    authorize,
)
from mas.library.maternal_health.engine.contracts.capability import (
    Applicability,
    Authority,
    CapabilityContract,
    Delegation,
    GestationalWindow,
)
from mas.library.maternal_health.engine.contracts.enforcement import (
    Admission,
    ContractBoundAgent,
    ContractEnforcementPoint,
)
from mas.library.maternal_health.engine.contracts.invariants import INVARIANTS, Violation
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    AssessmentStatus,
    ClassificationState,
    DataQuality,
    EvidenceItem,
    EvidenceRole,
    ModelApplicability,
    ModelProvenance,
    ProtocolMessage,
    ProtocolMessageType,
    Recommendation,
    Reference,
    RequiredOutput,
    RiskAssessment,
    RiskLevel,
    Trigger,
)
from mas.library.maternal_health.engine.contracts.state_machine import (
    Transition,
    TransitionError,
    propose,
    resolve,
)
from mas.library.maternal_health.engine.contracts.validation import Issue, Layer, ValidationResult, validate

__all__ = [
    "INVARIANTS",
    "Action",
    "Admission",
    "Applicability",
    "AssessmentRequest",
    "AssessmentResponse",
    "AssessmentStatus",
    "Attestation",
    "Authority",
    "AuthorizationRequest",
    "CapabilityContract",
    "ClassificationState",
    "ContractBoundAgent",
    "ContractEnforcementPoint",
    "DataQuality",
    "Decision",
    "Delegation",
    "Effect",
    "EvidenceItem",
    "EvidenceRole",
    "GestationalWindow",
    "Issue",
    "Layer",
    "ModelApplicability",
    "ModelProvenance",
    "Principal",
    "PrincipalKind",
    "ProtocolMessage",
    "ProtocolMessageType",
    "Recommendation",
    "Reference",
    "RequiredOutput",
    "Resource",
    "RiskAssessment",
    "RiskLevel",
    "TraceLedger",
    "Transition",
    "TransitionError",
    "Trigger",
    "ValidationResult",
    "Violation",
    "authorize",
    "propose",
    "resolve",
    "sign",
    "validate",
    "verify",
]
