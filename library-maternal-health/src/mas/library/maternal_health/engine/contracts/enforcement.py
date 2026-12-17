# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Agent Contract Enforcement Point — the deterministic control plane (spec §13).

Every inter-agent exchange traverses the CEP. Agents never invoke each other
directly; the supervisor hands a request and the target agent to the CEP, which:

1. **Request gate** — checks identity/capability (MH-004), authority to assess
   (§5), and applicability (MH-008) *before* dispatching. A request outside the
   agent's window is answered ``NOT_APPLICABLE`` and never reaches the agent.
2. **Dispatch** — runs the agent's (probabilistic) reasoning in a sand--boxed
   call; any exception becomes a clean rejection, not a crash.
3. **Response gate** — runs the layered validator (schema → FHIR → semantic →
   policy/invariants), then attests the admissible result and records it on the
   end-to-end trace ledger (§12).

The CEP embodies the strongest trust boundary (§16): no agent validates its own
conformance or attests its own compliance — the CEP does, independently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from mas.library.maternal_health.engine.contracts import invariants as inv
from mas.library.maternal_health.engine.contracts import validation as val
from mas.library.maternal_health.engine.contracts.attestation import Attestation, TraceLedger, sign
from mas.library.maternal_health.engine.contracts.authority import (
    Action,
    AuthorizationRequest,
    Decision,
    Principal,
    PrincipalKind,
    Resource,
    authorize,
)
from mas.library.maternal_health.engine.contracts.capability import CapabilityContract
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    ProtocolMessage,
    ProtocolMessageType,
)


@runtime_checkable
class ContractBoundAgent(Protocol):
    """Structural contract every risk agent satisfies."""

    agent_id: str
    capability: CapabilityContract

    def assess(self, request: AssessmentRequest) -> AssessmentResponse: ...


@dataclass
class Admission:
    """The CEP's verdict on one mediated exchange."""

    admitted: bool
    response: AssessmentResponse | None = None
    attestation: Attestation | None = None
    protocol: ProtocolMessage | None = None
    issues: list[val.Issue] = field(default_factory=list)
    decision: Decision | None = None

    @property
    def reason(self) -> str:
        if self.admitted:
            return "ASSESSMENT_COMPLETE"
        if self.decision is not None and not self.decision.permitted:
            return f"{self.decision.rule_code}: {self.decision.reason}"
        if self.issues:
            first = self.issues[0]
            return f"{first.layer.value}:{first.code}: {first.detail}"
        if self.protocol is not None:
            return f"{self.protocol.type.value}: {self.protocol.detail or ''}"
        return "rejected"


class ContractEnforcementPoint:
    """The named enforcement component (§13). Stateless except the trace ledger."""

    def _protocol(
        self,
        req: AssessmentRequest,
        agent_id: str,
        kind: ProtocolMessageType,
        detail: str,
    ) -> ProtocolMessage:
        return ProtocolMessage(
            type=kind,
            traceId=req.trace_id,
            assessmentId=req.assessment_id,
            agentId=agent_id,
            detail=detail,
        )

    # ---- Request gate --------------------------------------------------- #
    def admit_request(
        self, req: AssessmentRequest, agent: ContractBoundAgent
    ) -> Admission:
        cap = agent.capability

        # MH-004: capability/domain identity must match the routed request.
        if req.requested_capability != cap.name:
            return Admission(
                admitted=False,
                protocol=self._protocol(
                    req,
                    agent.agent_id,
                    ProtocolMessageType.NOT_APPLICABLE,
                    f"agent serves {cap.name!r}, not {req.requested_capability!r}",
                ),
            )

        # §5: the agent must hold authority to assess at all.
        decision = authorize(
            AuthorizationRequest(
                principal=Principal(
                    id=agent.agent_id,
                    kind=PrincipalKind.AGENT,
                    version=cap.version,
                ),
                action=Action.ASSESS_RISK,
                resource=Resource(reference=req.subject.reference),
                context=dict(req.clinical_context),
            ),
            capability=cap,
        )
        if not decision.permitted:
            return Admission(
                admitted=False,
                decision=decision,
                protocol=self._protocol(
                    req,
                    agent.agent_id,
                    ProtocolMessageType.NOT_APPLICABLE,
                    decision.reason,
                ),
            )

        # MH-008: applicability window must be satisfied before dispatch.
        window = cap.applicability.gestational_age
        if window is not None:
            weeks = inv.parse_gestational_weeks(
                req.clinical_context.get("gestationalAge")
            )
            if weeks is None or not window.contains(weeks):
                got = "absent" if weeks is None else f"{weeks:.2f}w"
                return Admission(
                    admitted=False,
                    protocol=self._protocol(
                        req,
                        agent.agent_id,
                        ProtocolMessageType.NOT_APPLICABLE,
                        f"gestationalAge {got} outside window "
                        f"[{window.min_weeks}, {window.max_weeks}]",
                    ),
                )

        return Admission(admitted=True)

    # ---- Response gate -------------------------------------------------- #
    def admit_response(
        self,
        req: AssessmentRequest,
        raw: dict | AssessmentResponse,
        agent: ContractBoundAgent,
        ledger: TraceLedger | None = None,
    ) -> Admission:
        result = val.validate(req, raw, agent.capability)
        if not result.accepted:
            return Admission(admitted=False, response=result.response, issues=result.issues)

        resp = result.response
        assert resp is not None
        attestation = sign(
            resp.to_wire(),
            agent_id=agent.agent_id,
            agent_version=agent.capability.version,
            trace_id=req.trace_id,
            assessment_id=req.assessment_id,
        )
        if ledger is not None:
            ledger.record(attestation)
        return Admission(
            admitted=True,
            response=resp,
            attestation=attestation,
            protocol=self._protocol(
                req,
                agent.agent_id,
                ProtocolMessageType.ASSESSMENT_COMPLETE,
                "admitted",
            ),
        )

    # ---- Full mediation ------------------------------------------------- #
    def mediate(
        self,
        req: AssessmentRequest,
        agent: ContractBoundAgent,
        ledger: TraceLedger | None = None,
    ) -> Admission:
        """Mediate one request → agent → response exchange end to end."""
        gate = self.admit_request(req, agent)
        if not gate.admitted:
            return gate

        try:
            raw = agent.assess(req)
        except Exception as exc:
            return Admission(
                admitted=False,
                protocol=self._protocol(
                    req,
                    agent.agent_id,
                    ProtocolMessageType.INSUFFICIENT_DATA,
                    f"agent raised {type(exc).__name__}: {exc}",
                ),
            )

        return self.admit_response(req, raw, agent, ledger=ledger)


__all__ = [
    "Admission",
    "ContractBoundAgent",
    "ContractEnforcementPoint",
]
