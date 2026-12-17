"""Areas: reports chained into clusters, so one visit covers a whole group."""

from __future__ import annotations

import pytest

from app.reporting.clusters import (
    DEFAULT_AREA_RADIUS_METERS,
    cluster_for_report,
    cluster_reports,
)


def report(report_id: str, latitude: float, longitude: float, **extra) -> dict:
    data = {
        "report_id": report_id,
        "latitude": latitude,
        "longitude": longitude,
        "timestamp": extra.pop("timestamp", "2026-12-01T10:00:00+00:00"),
        "detections": extra.pop("detections", [{"class_name": "D40-Pothole"}]),
        "defect_id": extra.pop("defect_id", None),
    }
    data.update(extra)
    return data


def test_two_reports_on_one_corner_are_one_area():
    clusters = cluster_reports([
        report("a", 30.0000, 31.0000),
        report("b", 30.0002, 31.0000),  # about 22 m away
    ])
    assert len(clusters) == 1
    assert clusters[0]["report_count"] == 2
    assert clusters[0]["report_ids"] == ["a", "b"]


def test_reports_far_apart_stay_separate():
    clusters = cluster_reports([
        report("a", 30.0000, 31.0000),
        report("b", 30.5000, 31.0000),  # about 55 km away
    ])
    assert [item["report_count"] for item in clusters] == [1, 1]


def test_a_chain_of_reports_becomes_one_area():
    """a-b and b-c are close; a-c is not, and they still form one place to visit."""
    clusters = cluster_reports([
        report("a", 30.0000, 31.0000),
        report("b", 30.0010, 31.0000),
        report("c", 30.0020, 31.0000),
    ], radius_meters=150)
    assert len(clusters) == 1
    assert clusters[0]["report_count"] == 3


def test_the_radius_is_respected():
    # 0.001 degrees of latitude is about 111 m.
    close = cluster_reports([
        report("a", 30.0000, 31.0000),
        report("b", 30.0010, 31.0000),
    ], radius_meters=150)
    far = cluster_reports([
        report("a", 30.0000, 31.0000),
        report("b", 30.0010, 31.0000),
    ], radius_meters=50)
    assert len(close) == 1
    assert len(far) == 2


def test_reports_without_a_location_are_left_out():
    clusters = cluster_reports([
        report("a", 30.0, 31.0),
        {"report_id": "b", "latitude": None, "longitude": None, "detections": []},
    ])
    assert [item["report_ids"] for item in clusters] == [["a"]]


def test_open_defects_are_counted_and_closed_ones_are_not():
    defects = [
        {"defect_id": "d1", "status": "new"},
        {"defect_id": "d2", "status": "confirmed"},
    ]
    clusters = cluster_reports(
        [
            report("a", 30.0, 31.0, defect_id="d1"),
            report("b", 30.0001, 31.0, defect_id="d2"),
        ],
        defects,
    )
    assert clusters[0]["defect_ids"] == ["d1", "d2"]
    assert clusters[0]["open_defect_ids"] == ["d1"]


def test_the_area_carries_every_damage_type_in_it():
    clusters = cluster_reports([
        report("a", 30.0, 31.0, detections=[{"class_name": "D40-Pothole"}]),
        report("b", 30.0001, 31.0, detections=[{"class_name": "D00-LongitudinalCrack"}]),
    ])
    assert clusters[0]["families"] == ["D00", "D40"]


def test_the_biggest_area_comes_first():
    clusters = cluster_reports([
        report("a", 30.0, 31.0),
        report("b", 30.0001, 31.0),
        report("c", 31.0, 30.0),
    ])
    assert clusters[0]["report_count"] == 2


def test_the_center_and_spread_describe_the_area():
    clusters = cluster_reports([
        report("a", 30.0000, 31.0000),
        report("b", 30.0020, 31.0000),
    ], radius_meters=400)
    assert clusters[0]["center"][0] == pytest.approx(30.0010, abs=1e-6)
    assert 100 < clusters[0]["radius_meters"] < 130


def test_no_reports_means_no_areas():
    assert cluster_reports([]) == []
    assert cluster_reports(None) == []


def test_the_default_radius_is_a_walkable_distance():
    assert DEFAULT_AREA_RADIUS_METERS == 150.0


def test_a_report_is_found_in_its_area():
    clusters = cluster_reports([
        report("a", 30.0, 31.0),
        report("b", 30.0001, 31.0),
        report("c", 31.0, 30.0),
    ])
    assert cluster_for_report(clusters, "a")["report_count"] == 2
    assert cluster_for_report(clusters, "c")["report_count"] == 1
    assert cluster_for_report(clusters, "missing") is None
