# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Output attestation and the single attestable multi-party trace (spec §12).

Every agent result is attested over its payload, agent identity, version,
timestamp and trace id, and the attestations chain into one end-to-end trace.

NOTE ON SCOPE: this milestone produces a **content-integrity digest**
(SHA-256 over the canonical payload) — it proves *integrity*, not *authenticity*.
Production must upgrade ``sign`` to a real detached signature (JWS / EdDSA with
keys held in a KMS/HSM). The digest is deliberately not called a "signature".
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

# Marks the attestation algorithm so a verifier never mistakes the integrity
# digest for a cryptographic signature.
ATTESTATION_ALG = "sha256-digest+v1 (stub; production: JWS/EdDSA)"


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True)
class Attestation:
    """An integrity attestation over one agent output."""

    agent_id: str
    agent_version: str
    trace_id: str
    assessment_id: str
    timestamp: str
    alg: str
    digest: str  # "sha256:<hex>"

    def to_wire(self) -> dict:
        return {
            "agentId": self.agent_id,
            "agentVersion": self.agent_version,
            "traceId": self.trace_id,
            "assessmentId": self.assessment_id,
            "timestamp": self.timestamp,
            "alg": self.alg,
            "digest": self.digest,
        }


def sign(
    payload: dict,
    *,
    agent_id: str,
    agent_version: str,
    trace_id: str,
    assessment_id: str,
) -> Attestation:
    """Attest a payload. The digest binds payload + identity + trace + time."""
    ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    envelope = {
        "payload": payload,
        "agentId": agent_id,
        "agentVersion": agent_version,
        "traceId": trace_id,
        "assessmentId": assessment_id,
        "timestamp": ts,
    }
    digest = "sha256:" + hashlib.sha256(_canonical(envelope)).hexdigest()
    return Attestation(
        agent_id=agent_id,
        agent_version=agent_version,
        trace_id=trace_id,
        assessment_id=assessment_id,
        timestamp=ts,
        alg=ATTESTATION_ALG,
        digest=digest,
    )


def verify(payload: dict, att: Attestation) -> bool:
    """Recompute the digest and compare (constant-time)."""
    envelope = {
        "payload": payload,
        "agentId": att.agent_id,
        "agentVersion": att.agent_version,
        "traceId": att.trace_id,
        "assessmentId": att.assessment_id,
        "timestamp": att.timestamp,
    }
    expected = "sha256:" + hashlib.sha256(_canonical(envelope)).hexdigest()
    # hmac.compare_digest gives a constant-time comparison.
    import hmac

    return hmac.compare_digest(expected, att.digest)


@dataclass
class TraceLedger:
    """An append-only chain of attested events for one end-to-end trace (§12)."""

    trace_id: str
    events: list[Attestation] = field(default_factory=list)

    def record(self, att: Attestation) -> None:
        if att.trace_id != self.trace_id:
            raise ValueError(
                f"attestation trace {att.trace_id!r} != ledger trace "
                f"{self.trace_id!r}"
            )
        self.events.append(att)

    def to_wire(self) -> dict:
        return {
            "traceId": self.trace_id,
            "events": [e.to_wire() for e in self.events],
        }


__all__ = [
    "ATTESTATION_ALG",
    "Attestation",
    "TraceLedger",
    "sign",
    "verify",
]
