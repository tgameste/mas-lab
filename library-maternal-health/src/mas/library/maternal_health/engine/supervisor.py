# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Risk Supervisor — the contract orchestrator (spec §15).

The supervisor is *not* an enforcement component. It:

1. determines the affected risk domains for a clinical event,
2. discovers conformant capabilities in the registry,
3. establishes its (bounded) delegated authority,
4. initiates a contracted assessment per domain **through the CEP**,
5. collects only CEP-admitted results,
6. reconciles them into a single proposed classification transition, and
7. surfaces a Provider Decision Gate (HITL) — it never executes the change.

Enforcement deliberately lives *outside* the supervisor (§16): the same
probabilistic component that chooses to orchestrate must not also decide whether
its actions are permissible. Every admission decision here comes from the CEP.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Protocol

from mas.library.maternal_health.engine.agents.registry import CapabilityRegistry, affected_capabilities
from mas.library.maternal_health.engine.contracts.attestation import TraceLedger
from mas.library.maternal_health.engine.contracts.authority import (
    Action,
    AuthorizationRequest,
    Decision,
    Principal,
    PrincipalKind,
    Resource,
    authorize,
)
from mas.library.maternal_health.engine.contracts.capability import Authority, CapabilityContract, Delegation
from mas.library.maternal_health.engine.contracts.enforcement import Admission, ContractEnforcementPoint
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    ClassificationState,
    Reference,
    RiskLevel,
    Trigger,
)
from mas.library.maternal_health.engine.contracts.state_machine import Transition, propose

logger = logging.getLogger("risk_supervisor.supervisor")


class DomainObserver(Protocol):
    """Optional watcher notified after each CEP-mediated domain assessment.

    Exists so observability can see the
    orchestration without this module importing telemetry: enforcement must not
    depend on, or be perturbed by, whether anyone is watching. Implementations
    must not raise and must not mutate the admission.
    """

    def on_domain(
        self,
        capability: str,
        agent_id: str | None,
        admission: Admission,
        started_ns: int,
        ended_ns: int,
    ) -> None: ...


SUPERVISOR_CAPABILITY = CapabilityContract(
    id="risk-supervisor",
    version="3.0.0",
    name="maternal-risk-orchestration",
    authority=Authority(
        mayAssessRisk=False,
        mayRecommendClassification=False,
        mayChangeClassification=False,
        mayNotifyPatient=False,
        mayOrchestrate=True,
    ),
    delegation=Delegation(mayDelegate=True, maxDelegationDepth=1),
)

_RISK_ORDER = {RiskLevel.LOW: 0, RiskLevel.MODERATE: 1, RiskLevel.HIGH: 2}


@dataclass
class ClinicalEvent:
    """A trigger that may change a patient's maternal-risk state (§§ conceptual)."""

    subject_ref: str
    trigger_ref: str
    trigger_type: str = "new-clinical-evidence"
    clinical_context: dict[str, str] = field(default_factory=dict)
    trace_id: str | None = None
    current_state: ClassificationState = ClassificationState.LOW


@dataclass
class DomainOutcome:
    capability: str
    admission: Admission


@dataclass
class SupervisorResult:
    trace_id: str
    outcomes: list[DomainOutcome]
    highest_risk: RiskLevel | None
    proposed_transition: Transition | None
    provider_decision_required: bool
    contributing: list[str]
    ledger: TraceLedger
    supervisor_change_decision: Decision

    def admitted(self) -> list[DomainOutcome]:
        return [o for o in self.outcomes if o.admission.admitted]

    def to_wire(self) -> dict:
        return {
            "traceId": self.trace_id,
            "highestRisk": self.highest_risk.value if self.highest_risk else None,
            "providerDecisionRequired": self.provider_decision_required,
            "proposedTransition": (
                {
                    "fromState": self.proposed_transition.from_state.value,
                    "toState": self.proposed_transition.to_state.value,
                }
                if self.proposed_transition
                else None
            ),
            "contributingDomains": self.contributing,
            "domains": [
                {
                    "capability": o.capability,
                    "admitted": o.admission.admitted,
                    "reason": o.admission.reason,
                    "assessment": (
                        o.admission.response.to_wire()
                        if o.admission.response is not None
                        else None
                    ),
                    "attestation": (
                        o.admission.attestation.to_wire()
                        if o.admission.attestation is not None
                        else None
                    ),
                }
                for o in self.outcomes
            ],
            "trace": self.ledger.to_wire(),
        }

    def render(self) -> str:
        lines = [
            f"Risk Supervisor — trace {self.trace_id}",
            f"  highest admitted risk: "
            f"{self.highest_risk.value if self.highest_risk else 'n/a'}",
        ]
        for o in self.outcomes:
            a = o.admission
            if a.admitted and a.response is not None:
                rec = a.response.recommendation
                rec_txt = (
                    f"proposes {rec.from_state.value}->{rec.to_state.value}"
                    if rec
                    else "no recommendation (assessment only)"
                )
                lines.append(
                    f"  [ADMIT] {o.capability}: "
                    f"{a.response.risk.classification.value} "
                    f"(p={a.response.risk.probability}); {rec_txt}; "
                    f"status={a.response.status.value}"
                )
            else:
                lines.append(f"  [REJECT] {o.capability}: {a.reason}")
        if self.provider_decision_required and self.proposed_transition:
            lines.append(
                "  Provider Decision Gate (HITL): approval required to move "
                f"{self.proposed_transition.from_state.value} -> HIGH "
                "(Invariant MH-001). Contributing domains: "
                + ", ".join(self.contributing)
            )
            lines.append(
                "  Supervisor self-change attempt -> "
                f"{self.supervisor_change_decision.effect.value} "
                f"({self.supervisor_change_decision.rule_code})"
            )
        else:
            lines.append("  No classification change proposed.")
        return "\n".join(lines)


class RiskSupervisor:
    def __init__(
        self,
        registry: CapabilityRegistry | None = None,
        cep: ContractEnforcementPoint | None = None,
        observer: DomainObserver | None = None,
    ) -> None:
        self.registry = registry or CapabilityRegistry()
        self.cep = cep or ContractEnforcementPoint()
        self.observer = observer
        self.principal = Principal(
            id=SUPERVISOR_CAPABILITY.id,
            kind=PrincipalKind.SUPERVISOR,
            version=SUPERVISOR_CAPABILITY.version,
        )

    def _build_request(
        self, event: ClinicalEvent, capability: str, trace_id: str
    ) -> AssessmentRequest:
        return AssessmentRequest(
            traceId=trace_id,
            assessmentId=f"RA-{uuid.uuid4().hex[:8]}",
            subject=Reference(reference=event.subject_ref),
            trigger=Trigger(reference=event.trigger_ref, type=event.trigger_type),
            requestedCapability=capability,
            clinicalContext=dict(event.clinical_context),
        )

    def _notify(
        self,
        capability: str,
        agent_id: str | None,
        admission: Admission,
        started_ns: int,
    ) -> None:
        """Report one mediation to the observer, if any.

        Deliberately swallows everything: a broken or slow watcher must never
        change, block or fail an admission decision.
        """
        if self.observer is None:
            return
        try:
            self.observer.on_domain(
                capability, agent_id, admission, started_ns, time.time_ns()
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception(
                "domain observer failed for %s; enforcement unaffected.", capability
            )

    def handle(self, event: ClinicalEvent) -> SupervisorResult:
        trace_id = event.trace_id or f"TR-{uuid.uuid4().hex[:10]}"
        ledger = TraceLedger(trace_id=trace_id)

        # Step 3: the supervisor confirms its own authority to orchestrate.
        authorize(
            AuthorizationRequest(
                principal=self.principal,
                action=Action.ORCHESTRATE,
                resource=Resource(reference=event.subject_ref),
            ),
            capability=SUPERVISOR_CAPABILITY,
        )

        # Steps 1-5: discover, initiate contracted assessments through the CEP.
        outcomes: list[DomainOutcome] = []
        for capability in affected_capabilities(event.trigger_type):
            agent = self.registry.discover(capability)
            if agent is None:
                continue
            req = self._build_request(event, capability, trace_id)
            started_ns = time.time_ns()
            admission = self.cep.mediate(req, agent, ledger=ledger)
            self._notify(capability, agent.agent_id, admission, started_ns)
            outcomes.append(DomainOutcome(capability=capability, admission=admission))

        # Step 6: reconcile admitted results.
        admitted = [
            o for o in outcomes if o.admission.admitted and o.admission.response
        ]
        highest_risk: RiskLevel | None = None
        contributing: list[str] = []
        for o in admitted:
            resp = o.admission.response
            assert resp is not None
            level = resp.risk.classification
            if highest_risk is None or _RISK_ORDER[level] > _RISK_ORDER[highest_risk]:
                highest_risk = level
            if resp.recommendation is not None:
                contributing.append(o.capability)

        # Step 7: if any admitted agent proposed HIGH, open the Provider gate.
        proposed: Transition | None = None
        provider_required = False
        if contributing:
            # Validate the aggregate proposal is a legal *agent* transition; the
            # supervisor proposes but the provider (not the supervisor) resolves.
            proposed = propose(
                event.current_state,
                ClassificationState.PROPOSED_HIGH,
                agent_id=self.principal.id,
            )
            provider_required = True

        # Demonstrate the trust boundary: the supervisor itself is forbidden to
        # execute the change (MH-001) — enforcement is external.
        change_decision = authorize(
            AuthorizationRequest(
                principal=self.principal,
                action=Action.CHANGE_CLASSIFICATION,
                resource=Resource(reference=event.subject_ref),
            ),
            capability=SUPERVISOR_CAPABILITY,
        )

        return SupervisorResult(
            trace_id=trace_id,
            outcomes=outcomes,
            highest_risk=highest_risk,
            proposed_transition=proposed,
            provider_decision_required=provider_required,
            contributing=contributing,
            ledger=ledger,
            supervisor_change_decision=change_decision,
        )


__all__ = [
    "SUPERVISOR_CAPABILITY",
    "ClinicalEvent",
    "DomainObserver",
    "DomainOutcome",
    "RiskSupervisor",
    "SupervisorResult",
]
