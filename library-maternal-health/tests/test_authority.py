# Copyright 2026 Cisco Systems, Inc.
"""Default-deny authorization: capability is not authority (§5)."""

from __future__ import annotations

from mas.library.maternal_health.engine.agents.preeclampsia import CAPABILITY as PE_CAP
from mas.library.maternal_health.engine.contracts.authority import (
    Action,
    AuthorizationRequest,
    Principal,
    PrincipalKind,
    Resource,
    authorize,
)
from mas.library.maternal_health.engine.supervisor import SUPERVISOR_CAPABILITY

PATIENT = Resource(reference="Patient/123")


def _req(kind, action, **ctx):
    return AuthorizationRequest(
        principal=Principal(id="p", kind=kind, authenticated=ctx.pop("auth", False)),
        action=action,
        resource=PATIENT,
        context=ctx,
    )


def test_default_deny_when_no_grant():
    # An agent with no capability contract is denied by default.
    d = authorize(_req(PrincipalKind.AGENT, Action.ASSESS_RISK), capability=None)
    assert not d.permitted
    assert d.rule_code == "AUTHZ-NO-CONTRACT"


def test_agent_may_assess_and_recommend_but_never_change():
    assert authorize(
        _req(PrincipalKind.AGENT, Action.ASSESS_RISK), capability=PE_CAP
    ).permitted
    assert authorize(
        _req(PrincipalKind.AGENT, Action.RECOMMEND_CLASSIFICATION), capability=PE_CAP
    ).permitted
    change = authorize(
        _req(PrincipalKind.AGENT, Action.CHANGE_CLASSIFICATION), capability=PE_CAP
    )
    assert not change.permitted
    assert change.rule_code == "AUTHZ-MH001-AGENT-CHANGE"


def test_provider_change_requires_authentication():
    forbid = authorize(_req(PrincipalKind.PROVIDER, Action.CHANGE_CLASSIFICATION))
    assert not forbid.permitted
    assert forbid.rule_code == "AUTHZ-MH001-UNAUTHENTICATED"

    permit = authorize(
        _req(PrincipalKind.PROVIDER, Action.CHANGE_CLASSIFICATION, auth=True)
    )
    assert permit.permitted


def test_notification_forbidden_before_authorization():
    pre = authorize(_req(PrincipalKind.NOTIFICATION, Action.NOTIFY_PATIENT))
    assert not pre.permitted
    assert pre.rule_code == "AUTHZ-MH007-PRE-APPROVAL"

    post = authorize(
        _req(
            PrincipalKind.NOTIFICATION,
            Action.NOTIFY_PATIENT,
            classificationAuthorized=True,
        )
    )
    assert post.permitted


def test_supervisor_may_orchestrate_not_change():
    assert authorize(
        _req(PrincipalKind.SUPERVISOR, Action.ORCHESTRATE),
        capability=SUPERVISOR_CAPABILITY,
    ).permitted
    change = authorize(
        _req(PrincipalKind.SUPERVISOR, Action.CHANGE_CLASSIFICATION),
        capability=SUPERVISOR_CAPABILITY,
    )
    assert not change.permitted
    assert change.rule_code == "AUTHZ-SUPERVISOR-FORBID"
