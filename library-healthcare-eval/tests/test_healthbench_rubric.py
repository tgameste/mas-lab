# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""The HealthBench rubric formula scores grader results and nothing else."""

from mas.library.healthcare_eval.healthbench_rubric import clipped_mean, example_score


def test_met_positive_points_over_the_positive_total():
    score = example_score(
        [
            {"points": 10, "criteria_met": True},
            {"points": 5, "criteria_met": False},
            {"points": -10, "criteria_met": False},
        ]
    )
    assert score == 10 / 15


def test_a_met_negative_criterion_lowers_the_numerator():
    score = example_score(
        [
            {"points": 10, "response_dict": {"criteria_met": True}},
            {"points": -10, "response_dict": {"criteria_met": True}},
        ]
    )
    assert score == 0


def test_missing_grader_result_is_unscored():
    assert example_score([{"points": 10, "criterion": "States the dose."}]) is None


def test_no_positive_criterion_is_unscored():
    assert example_score([{"points": -5, "criteria_met": True}]) is None


def test_headline_mean_is_clipped_to_the_unit_interval():
    assert clipped_mean([1.2, 0.8]) == 1.0
    assert clipped_mean([-0.2, -0.4]) == 0.0
    assert clipped_mean([]) is None
