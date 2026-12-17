# Copyright 2026 Cisco Systems, Inc.
"""Guarded classification state machine (§9)."""

from __future__ import annotations

import pytest
from mas.library.maternal_health.engine.contracts.messages import ClassificationState as S
from mas.library.maternal_health.engine.contracts.state_machine import TransitionError, propose, resolve


def test_agent_may_propose_low_to_proposed_high():
    t = propose(S.LOW, S.PROPOSED_HIGH, agent_id="pe")
    assert t.to_state is S.PROPOSED_HIGH
    assert not t.gated


def test_agent_cannot_jump_low_to_high():
    with pytest.raises(TransitionError):
        propose(S.LOW, S.HIGH, agent_id="pe")


def test_agent_cannot_execute_gated_edge():
    with pytest.raises(TransitionError):
        propose(S.PROPOSED_HIGH, S.HIGH, agent_id="pe")


def test_provider_resolves_gated_edge_when_authenticated():
    t = resolve(S.PROPOSED_HIGH, S.HIGH, provider_id="dr-a", authenticated=True)
    assert t.gated and t.actor == "dr-a"


def test_provider_must_be_authenticated():
    with pytest.raises(TransitionError):
        resolve(S.PROPOSED_HIGH, S.HIGH, provider_id="dr-a", authenticated=False)


def test_provider_reject_path():
    t = resolve(S.PROPOSED_HIGH, S.REJECTED, provider_id="dr-a", authenticated=True)
    assert t.to_state is S.REJECTED
