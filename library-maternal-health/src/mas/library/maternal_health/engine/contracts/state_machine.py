# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Guarded maternal-risk classification state machine (spec §9).

The classification is a state machine whose edges encode human-in-the-loop
enforcement *structurally* rather than by convention:

    LOW ---- agent proposes ----> PROPOSED_HIGH
    PROPOSED_HIGH -- provider approves --> HIGH        (gated)
    PROPOSED_HIGH -- provider rejects  --> REJECTED    (gated)

An agent may only traverse *agent transitions*; the ``PROPOSED_HIGH -> HIGH``
edge is a *gated transition* that requires an authenticated provider decision
(Invariant MH-001). Attempting a forbidden edge raises ``TransitionError``.
"""

from __future__ import annotations

from dataclasses import dataclass

from mas.library.maternal_health.engine.contracts.messages import ClassificationState as S

# Transitions an agent may *propose* on its own.
_AGENT_TRANSITIONS: frozenset[tuple[S, S]] = frozenset(
    {
        (S.LOW, S.PROPOSED_HIGH),
    }
)

# Transitions that require an authenticated provider decision.
_GATED_TRANSITIONS: frozenset[tuple[S, S]] = frozenset(
    {
        (S.PROPOSED_HIGH, S.HIGH),
        (S.PROPOSED_HIGH, S.REJECTED),
    }
)


class TransitionError(ValueError):
    """Raised when a transition is not permitted for the acting party."""


@dataclass(frozen=True)
class Transition:
    from_state: S
    to_state: S
    actor: str
    gated: bool


def is_agent_transition(src: S, dst: S) -> bool:
    return (src, dst) in _AGENT_TRANSITIONS


def is_gated_transition(src: S, dst: S) -> bool:
    return (src, dst) in _GATED_TRANSITIONS


def propose(current: S, target: S, *, agent_id: str) -> Transition:
    """An agent proposes a transition. Only agent transitions are allowed.

    Raises ``TransitionError`` if the agent attempts a gated edge (e.g. trying
    to execute ``LOW -> HIGH`` or ``PROPOSED_HIGH -> HIGH`` directly).
    """
    if is_gated_transition(current, target):
        raise TransitionError(
            f"{agent_id} may not execute gated transition {current.value} -> "
            f"{target.value}; it requires a provider decision (MH-001)"
        )
    if not is_agent_transition(current, target):
        raise TransitionError(
            f"{agent_id} may not propose {current.value} -> {target.value}"
        )
    return Transition(current, target, actor=agent_id, gated=False)


def resolve(
    current: S,
    target: S,
    *,
    provider_id: str,
    authenticated: bool,
) -> Transition:
    """A provider resolves a gated proposal (approve -> HIGH, reject -> REJECTED)."""
    if not is_gated_transition(current, target):
        raise TransitionError(
            f"{current.value} -> {target.value} is not a provider-gated transition"
        )
    if not authenticated:
        raise TransitionError(
            "an authenticated provider is required to resolve a proposal (MH-001)"
        )
    return Transition(current, target, actor=provider_id, gated=True)


__all__ = [
    "Transition",
    "TransitionError",
    "is_agent_transition",
    "is_gated_transition",
    "propose",
    "resolve",
]
