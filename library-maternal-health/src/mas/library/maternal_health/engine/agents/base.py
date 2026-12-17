# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Base class for contract-bound risk agents.

Each agent supplies only its (probabilistic) clinical reasoning via
``classify``; this base assembles a **contract-correct** ``AssessmentResponse``:

* it never emits a recommendation the agent lacks *authority* to make
  (capability ≠ authority, §5) — a hypertension agent with
  ``mayRecommendClassification=false`` cannot recommend, no matter what it finds;
* it only ever proposes ``LOW -> PROPOSED_HIGH`` (the guarded state machine, §9);
* it surfaces missing required inputs and marks the result ``PROVISIONAL`` rather
  than fabricating certainty (§8, Invariant MH-005).

The clinical reasoning here is a deliberate placeholder — this milestone proves
the *message and contract* plumbing, not the clinical models.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from mas.library.maternal_health.engine.contracts.capability import CapabilityContract
from mas.library.maternal_health.engine.contracts.invariants import parse_gestational_weeks
from mas.library.maternal_health.engine.contracts.messages import (
    AssessmentRequest,
    AssessmentResponse,
    AssessmentStatus,
    ClassificationState,
    DataQuality,
    EvidenceItem,
    ModelApplicability,
    ModelProvenance,
    Recommendation,
    RiskAssessment,
    RiskLevel,
)

# A date like 3/11/24 contains a slash pair (11/24). Blank dates before search.
_DATE_RE = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}")
_SLASH_RE = re.compile(r"(?<!\d)(\d{2,3})\s*/\s*(\d{2,3})(?!\d)")
_OVER_RE = re.compile(r"(?<!\d)(\d{2,3})\s+over\s+(\d{2,3})(?!\d)", re.I)
_ONES = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

# Declared rule set. Changing a threshold or a parser bumps this.
ENGINE_RULESET = "0.2"


def _plausible_pressure(systolic: int, diastolic: int) -> bool:
    """A pair a cuff can produce. Dates and ratios fail this."""
    return 70 <= systolic <= 250 and 40 <= diastolic <= 150 and diastolic < systolic


def _spoken_number(text: str) -> int | None:
    """``140``, ``ninety``, ``one forty``, or ``one hundred and eight``."""
    words = re.sub(r"[^a-z0-9\s]", " ", text.lower()).split()
    if not words:
        return None
    if len(words) == 1 and words[0].isdigit():
        return int(words[0])
    base = 0
    rest = words
    if len(words) >= 2 and words[0] in ("one", "two") and words[1] == "hundred":
        base = 100 if words[0] == "one" else 200
        rest = words[2:]
        if rest and rest[0] == "and":
            rest = rest[1:]
    elif len(words) >= 2 and words[0] in ("one", "two") and words[1] in _TENS:
        base = 100 if words[0] == "one" else 200
        rest = words[1:]
    if not rest:
        return base or None
    if rest[0] in _TENS:
        value = base + _TENS[rest[0]]
        if len(rest) == 1:
            return value
        if len(rest) == 2 and rest[1] in _ONES:
            return value + _ONES[rest[1]]
        return None
    if len(rest) == 1 and rest[0] in _ONES and base:
        return base + _ONES[rest[0]]
    return None


def _edge_number(words: list[str], *, trailing: bool) -> int | None:
    limit = min(4, len(words))
    for size in range(limit, 0, -1):
        chunk = words[-size:] if trailing else words[:size]
        parsed = _spoken_number(" ".join(chunk))
        if parsed is not None:
            return parsed
    return None


def parse_blood_pressures(value: str | None) -> list[tuple[int, int]]:
    """Every plausible reading in *value*, in the order written.

    Accepts ``162/108`` and ``140 over 90``, including a spoken pair such as
    ``one forty over ninety``. A date is not a reading. The last pair is the
    latest one.
    """
    if not value:
        return []
    scrubbed = _DATE_RE.sub(" ", value)
    found: list[tuple[int, tuple[int, int]]] = []
    for pattern in (_SLASH_RE, _OVER_RE):
        for match in pattern.finditer(scrubbed):
            pair = (int(match.group(1)), int(match.group(2)))
            if _plausible_pressure(*pair):
                found.append((match.start(), pair))
    for match in re.finditer(r"\bover\b", scrubbed, re.I):
        left = re.sub(r"[^A-Za-z0-9\s]", " ", scrubbed[: match.start()]).split()
        right = re.sub(r"[^A-Za-z0-9\s]", " ", scrubbed[match.end() :]).split()
        systolic = _edge_number(left, trailing=True)
        diastolic = _edge_number(right, trailing=False)
        if (
            systolic is not None
            and diastolic is not None
            and _plausible_pressure(systolic, diastolic)
        ):
            found.append((match.start(), (systolic, diastolic)))
    found.sort(key=lambda item: item[0])
    readings: list[tuple[int, int]] = []
    for _, pair in found:
        if pair not in readings:
            readings.append(pair)
    return readings


def parse_blood_pressure(value: str | None) -> tuple[int, int] | None:
    """The latest plausible reading in *value*, or ``None``."""
    readings = parse_blood_pressures(value)
    return readings[-1] if readings else None


@dataclass
class ClinicalFinding:
    """The output of an agent's own reasoning, before contract assembly."""

    risk: RiskLevel
    probability: float
    confidence: float
    evidence: list[EvidenceItem] = field(default_factory=list)
    model: ModelProvenance | None = None
    propose_high: bool = False
    limitations: list[str] = field(default_factory=list)
    rationale: str | None = None
    # The agent saw the required fields but will not call the result finished.
    provisional: bool = False


class ContractBoundRiskAgent(ABC):
    """A risk agent whose every output is assembled to satisfy its contract."""

    def __init__(self, capability: CapabilityContract) -> None:
        self.capability = capability
        self.agent_id = capability.id

    @abstractmethod
    def classify(
        self, request: AssessmentRequest, missing_required: list[str]
    ) -> ClinicalFinding:
        """Agent-specific reasoning. May assume applicability was pre-checked."""

    # -- contract-correct assembly (shared, not overridden) --------------- #
    def _missing_required(self, request: AssessmentRequest) -> list[str]:
        provided = set(request.clinical_context.keys())
        return [name for name in self.capability.required_inputs() if name not in provided]

    def _applicable(self, request: AssessmentRequest) -> bool:
        window = self.capability.applicability.gestational_age
        if window is None:
            return True
        weeks = parse_gestational_weeks(request.clinical_context.get("gestationalAge"))
        return weeks is not None and window.contains(weeks)

    def assess(self, request: AssessmentRequest) -> AssessmentResponse:
        missing = self._missing_required(request)
        finding = self.classify(request, missing)

        required = self.capability.required_inputs()
        completeness = 1.0 if not required else 1.0 - len(missing) / len(required)
        applicable = self._applicable(request)

        # An agent may recommend only if its *authority* allows it (§5), and only
        # the guarded LOW -> PROPOSED_HIGH edge (§9). It never executes a change.
        recommendation: Recommendation | None = None
        if (
            finding.propose_high
            and self.capability.authority.may_recommend_classification
        ):
            recommendation = Recommendation(
                fromState=ClassificationState.LOW,
                toState=ClassificationState.PROPOSED_HIGH,
                rationale=finding.rationale
                or f"{self.capability.name}: {finding.risk.value} risk detected",
            )

        # Missing required inputs, a window miss, or an agent that refuses to
        # finish on what it saw => never FINAL (§8).
        status = (
            AssessmentStatus.FINAL
            if not missing and applicable and not finding.provisional
            else AssessmentStatus.PROVISIONAL
        )

        limitations = list(finding.limitations)
        if missing:
            limitations.append(f"missing required inputs: {', '.join(missing)}")

        return AssessmentResponse(
            traceId=request.trace_id,
            assessmentId=request.assessment_id,
            riskDomain=self.capability.name,
            agentId=self.agent_id,
            risk=RiskAssessment(
                classification=finding.risk, probability=finding.probability
            ),
            evidence=finding.evidence,
            model=finding.model,
            recommendation=recommendation,
            confidence=finding.confidence,
            dataQuality=DataQuality(completeness=completeness, missing=missing),
            modelApplicability=ModelApplicability(
                applicable=applicable, limitations=limitations
            ),
            status=status,
        )


__all__ = [
    "ClinicalFinding",
    "ContractBoundRiskAgent",
    "ENGINE_RULESET",
    "parse_blood_pressure",
    "parse_blood_pressures",
]
