# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""HealthBench rubric score.

The score grades one model completion, the last assistant turn, against the
physician-written rubric on that conversation. It is the formula in
HealthBench ``judge.py``: points of criteria the grader marked met, divided
by the sum of the positive point values. Negative-point criteria are
undesirable behaviors. They change the numerator when the grader marks them
present, and they stay out of the denominator.

Ruleset 0.2 is a different measurement. It records the risk engine's own
decision. A rubric score needs a completion and a boolean ``criteria_met``
on every rubric item. Missing either one leaves the example unscored.
"""

from __future__ import annotations

from typing import Any

RUBRIC_SCORE_RULE = (
    "A HealthBench rubric score grades the model's last turn on each "
    "physician-written rubric item. The example score is the points of "
    "criteria the grader marked met, divided by the sum of the positive "
    "point values. A negative-point item counts in the numerator when the "
    "grader marks that behavior present. The score requires a completion "
    "and a grader result on every rubric item."
)


def _criteria_met(item: dict[str, Any]) -> bool | None:
    if "criteria_met" in item and isinstance(item["criteria_met"], bool):
        return item["criteria_met"]
    response = item.get("response_dict")
    if isinstance(response, dict) and isinstance(response.get("criteria_met"), bool):
        return response["criteria_met"]
    return None


def example_score(items: list[dict[str, Any]]) -> float | None:
    """One conversation. ``None`` when a grader result or a positive criterion is missing."""
    met: list[bool] = []
    points: list[float] = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("points"), (int, float)):
            return None
        flag = _criteria_met(item)
        if flag is None:
            return None
        met.append(flag)
        points.append(float(item["points"]))
    total_possible = sum(point for point in points if point > 0)
    if total_possible == 0:
        return None
    achieved = sum(point for point, flag in zip(points, met, strict=True) if flag)
    return achieved / total_possible


def clipped_mean(scores: list[float]) -> float | None:
    """Headline mean, clipped to [0, 1], as HealthBench aggregates example scores."""
    if not scores:
        return None
    mean = sum(scores) / len(scores)
    return min(1.0, max(0.0, mean))
