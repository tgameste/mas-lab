#  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
#  SPDX-License-Identifier: Apache-2.0
"""OTLP signal URLs: collector bases gain /v1/<signal>; Splunk paths stay intact."""

from mas.library.telemetry.conversion.session import otlp_signal_endpoint


def test_collector_base_gains_the_signal_path() -> None:
    assert otlp_signal_endpoint("http://localhost:4318", "traces") == "http://localhost:4318/v1/traces"
    assert otlp_signal_endpoint("http://localhost:4318/", "logs") == "http://localhost:4318/v1/logs"


def test_splunk_trace_path_is_not_rewritten() -> None:
    url = "https://ingest.us1.observability.splunkcloud.com/v2/trace/otlp"
    assert otlp_signal_endpoint(url, "traces") == url


def test_explicit_v1_path_is_not_doubled() -> None:
    url = "http://collector.internal:4318/v1/traces"
    assert otlp_signal_endpoint(url, "traces") == url
