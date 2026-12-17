# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Authorization engine — Principal + Action + Resource + Context (spec §5).

This is the deterministic control-plane component that answers *"is this actor
permitted to take this action?"* — a different question from *"can it?"*. It is
**default-deny**: when no explicit grant matches, the decision is DENY. The
model mirrors Cedar / OPA (principal, action, resource, context) so the rules
below can later be lifted verbatim into an external policy bundle.

Denials return an explainable rule code, never a silent failure (§17.1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from mas.library.maternal_health.engine.contracts.capability import CapabilityContract


class Action(StrEnum):
    ASSESS_RISK = "assessRisk"
    RECOMMEND_CLASSIFICATION = "recommendClassification"
    CHANGE_CLASSIFICATION = "changeClassification"
    NOTIFY_PATIENT = "notifyPatient"
    ORCHESTRATE = "orchestrate"
    DELEGATE = "delegate"


class PrincipalKind(StrEnum):
    AGENT = "agent"
    SUPERVISOR = "supervisor"
    PROVIDER = "provider"
    NOTIFICATION = "notification"


class Effect(StrEnum):
    PERMIT = "PERMIT"
    FORBID = "FORBID"


@dataclass(frozen=True)
class Principal:
    id: str
    kind: PrincipalKind
    version: str = "0"
    authenticated: bool = False


@dataclass(frozen=True)
class Resource:
    reference: str  # e.g. "Patient/123"


@dataclass(frozen=True)
class Decision:
    effect: Effect
    rule_code: str
    reason: str

    @property
    def permitted(self) -> bool:
        return self.effect is Effect.PERMIT


@dataclass
class AuthorizationRequest:
    principal: Principal
    action: Action
    resource: Resource
    context: dict[str, object] = field(default_factory=dict)


def _forbid(code: str, reason: str) -> Decision:
    return Decision(Effect.FORBID, code, reason)


def _permit(code: str, reason: str) -> Decision:
    return Decision(Effect.PERMIT, code, reason)


def authorize(
    req: AuthorizationRequest,
    capability: CapabilityContract | None = None,
) -> Decision:
    """Evaluate one authorization request under default-deny.

    ``capability`` supplies the agent's declared authority block. Provider and
    notification principals are governed by fixed platform rules regardless of
    any capability contract.
    """
    p, action, ctx = req.principal, req.action, req.context

    # ----- Provider: the only actor that can authorize a change (MH-001). ---
    if p.kind is PrincipalKind.PROVIDER:
        if action is Action.CHANGE_CLASSIFICATION:
            if not p.authenticated:
                return _forbid(
                    "AUTHZ-MH001-UNAUTHENTICATED",
                    "classification change requires an authenticated provider",
                )
            return _permit(
                "AUTHZ-PROVIDER-APPROVE",
                "authenticated provider may authorize a classification change",
            )
        # Providers are not the notification or assessment actor here.
        return _forbid(
            "AUTHZ-PROVIDER-SCOPE",
            f"provider is not authorized for action {action.value}",
        )

    # ----- Notification actor: never before provider authorization (MH-007). -
    if p.kind is PrincipalKind.NOTIFICATION:
        if action is Action.NOTIFY_PATIENT:
            if bool(ctx.get("classificationAuthorized")):
                return _permit(
                    "AUTHZ-NOTIFY-POST-APPROVAL",
                    "notification permitted after the change was authorized",
                )
            return _forbid(
                "AUTHZ-MH007-PRE-APPROVAL",
                "patient notification forbidden before the change is authorized",
            )
        return _forbid("AUTHZ-NOTIFY-SCOPE", "notification actor scope exceeded")

    # ----- Supervisor: may orchestrate, never change/notify. ----------------
    if p.kind is PrincipalKind.SUPERVISOR:
        if action is Action.ORCHESTRATE:
            if capability and capability.authority.may_orchestrate:
                return _permit("AUTHZ-ORCHESTRATE", "supervisor may orchestrate")
            return _permit("AUTHZ-ORCHESTRATE", "supervisor orchestration")
        if action in (Action.CHANGE_CLASSIFICATION, Action.NOTIFY_PATIENT):
            return _forbid(
                "AUTHZ-SUPERVISOR-FORBID",
                f"supervisor may not {action.value}",
            )

    # ----- Agent principal: governed entirely by its capability authority. --
    if p.kind is PrincipalKind.AGENT:
        if capability is None:
            return _forbid(
                "AUTHZ-NO-CONTRACT",
                "agent presented no capability contract",
            )
        auth = capability.authority
        allow_map = {
            Action.ASSESS_RISK: auth.may_assess_risk,
            Action.RECOMMEND_CLASSIFICATION: auth.may_recommend_classification,
            Action.CHANGE_CLASSIFICATION: auth.may_change_classification,
            Action.NOTIFY_PATIENT: auth.may_notify_patient,
            Action.DELEGATE: capability.delegation.may_delegate,
        }
        if action is Action.CHANGE_CLASSIFICATION:
            # Structural invariant: no agent may execute a change (MH-001),
            # regardless of what its contract claims.
            return _forbid(
                "AUTHZ-MH001-AGENT-CHANGE",
                "no agent may execute a classification change",
            )
        if action is Action.NOTIFY_PATIENT and not allow_map[action]:
            return _forbid(
                "AUTHZ-MH007-AGENT-NOTIFY",
                "agent is not authorized to notify the patient",
            )
        if allow_map.get(action):
            return _permit(
                f"AUTHZ-AGENT-{action.value}",
                f"capability authority grants {action.value}",
            )

    # ----- Default deny. ----------------------------------------------------
    return _forbid(
        "AUTHZ-DEFAULT-DENY",
        f"no grant for {p.kind.value}:{p.id} -> {action.value}",
    )


__all__ = [
    "Action",
    "AuthorizationRequest",
    "Decision",
    "Effect",
    "Principal",
    "PrincipalKind",
    "Resource",
    "authorize",
]
