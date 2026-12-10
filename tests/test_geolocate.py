"""The browser-location helper: what we accept, what we refuse, what we say."""

from __future__ import annotations

import pytest

from app import geolocate


def test_a_normal_payload_becomes_a_point():
    point, error = geolocate.parse_result({"lat": 30.0444, "lon": 31.2357, "accuracy": 12.0})
    assert error is None
    assert point == (30.0444, 31.2357)


@pytest.mark.parametrize("code", ["denied", "unavailable", "timeout", "unsupported"])
def test_every_browser_failure_keeps_its_code(code):
    assert geolocate.parse_result({"error": code}) == (None, code)


def test_an_unknown_error_code_is_not_trusted():
    assert geolocate.parse_result({"error": "weird"}) == (None, None)


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"lat": None, "lon": None},
        {"lat": "north", "lon": 31.2},
        {"lat": 91, "lon": 31.2},
        {"lat": 30.0, "lon": 181},
        "30.0444,31.2357",
    ],
)
def test_junk_payloads_never_produce_a_point(payload):
    point, _error = geolocate.parse_result(payload)
    assert point is None


def test_out_of_range_is_reported_as_unavailable():
    assert geolocate.parse_result({"lat": 95.0, "lon": 31.0}) == (None, "unavailable")


def test_accuracy_is_read_only_when_it_is_a_real_number():
    assert geolocate.accuracy_of({"accuracy": 8}) == 8.0
    assert geolocate.accuracy_of({"accuracy": None}) is None
    assert geolocate.accuracy_of({"accuracy": True}) is None
    assert geolocate.accuracy_of({"accuracy": -3}) is None
    assert geolocate.accuracy_of("nope") is None
