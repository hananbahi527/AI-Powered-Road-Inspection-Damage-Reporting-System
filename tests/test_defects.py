"""Tests for defect grouping, the lifecycle rules and the priority score."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import pytest

from app.reports import defects


def detection(name: str = "D40-Pothole", confidence: float = 0.8) -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": confidence,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def report(*, lat: float = 30.0000, lon: float = 31.0000, names=("D40-Pothole",)) -> dict:
    return {
        "report_id": "r1",
        "detections": [detection(name) for name in names],
        "latitude": lat,
        "longitude": lon,
        "timestamp": "2026-12-09T18:00:00+00:00",
        "is_duplicate": False,
    }


def defect_row(*, defect_id="d1", family="D40", lat=30.0000, lon=31.0000, status="new") -> dict:
    return {
        "defect_id": defect_id,
        "damage_family": family,
        "latitude": lat,
        "longitude": lon,
        "status": status,
    }


# --- families ------------------------------------------------------------
@pytest.mark.parametrize(
    "name,expected",
    [
        ("D00-LongitudinalCrack", "D00"),
        ("D10-TransverseCrack", "D10"),
        ("D20-AlligatorCrack", "D20"),
        ("D40-Pothole", "D40"),
        ("d40-pothole", "D40"),
        ("D40_Pothole", "D40"),
        ("D40", "D40"),
        ("pothole", None),
        ("", None),
        (None, None),
        (12, None),
    ],
)
def test_damage_family_reads_the_detector_prefix(name, expected):
    assert defects.damage_family(name) == expected


def test_report_family_takes_the_most_severe_detection():
    assert defects.report_family(report(names=("D00-LongitudinalCrack", "D40-Pothole"))) == "D40"
    assert defects.report_family(report(names=("D00-LongitudinalCrack", "D10-TransverseCrack"))) == "D10"


def test_report_family_is_none_without_detections():
    assert defects.report_family({"detections": []}) is None
    assert defects.report_family({}) is None
    assert defects.report_family({"detections": "not a list"}) is None


# --- grouping ------------------------------------------------------------
def test_nearby_same_family_report_joins_the_defect():
    assert defects.assign_defect(report(), [defect_row()]) == "d1"


def test_one_metre_away_still_joins_and_far_away_does_not():
    # 0.00001 degrees of latitude is about 1.1 m; 0.001 is about 111 m.
    assert defects.assign_defect(report(lat=30.00001), [defect_row()]) == "d1"
    assert defects.assign_defect(report(lat=30.001), [defect_row()]) is None


def test_a_different_family_never_joins():
    assert defects.assign_defect(report(names=("D00-LongitudinalCrack",)), [defect_row()]) is None


def test_a_closed_defect_does_not_take_new_reports():
    for status in ("confirmed", "rejected"):
        assert defects.assign_defect(report(), [defect_row(status=status)]) is None


def test_the_closest_open_defect_wins():
    near = defect_row(defect_id="near", lat=30.00002)
    far = defect_row(defect_id="far", lat=30.0002)
    assert defects.assign_defect(report(), [far, near]) == "near"


def test_a_report_without_usable_coordinates_never_joins():
    assert defects.assign_defect(report(lat=None), [defect_row()]) is None
    assert defects.assign_defect(report(lat=120.0), [defect_row()]) is None


# --- lifecycle -----------------------------------------------------------
def test_the_happy_path_is_new_verified_assigned_fixed_confirmed():
    path = ["new", "verified", "assigned", "fixed", "confirmed"]
    for current, target in zip(path, path[1:]):
        assert target in defects.allowed_transitions(current)
        evidence = "data/repair/after.jpg" if target == "fixed" else None
        defects.check_transition(current, target, evidence_path=evidence)


def test_a_defect_can_be_rejected_while_open_and_a_failed_repair_goes_back():
    assert "rejected" in defects.allowed_transitions("new")
    assert "rejected" in defects.allowed_transitions("verified")
    assert "rejected" in defects.allowed_transitions("assigned")
    assert defects.allowed_transitions("fixed") == ("confirmed", "assigned")


def test_closed_defects_have_no_moves():
    assert defects.allowed_transitions("confirmed") == ()
    assert defects.allowed_transitions("rejected") == ()


def test_skipping_a_step_is_refused():
    with pytest.raises(defects.TransitionError) as error:
        defects.check_transition("new", "confirmed")
    assert error.value.reason == "not_allowed"


def test_moving_to_fixed_needs_a_repair_photo():
    with pytest.raises(defects.TransitionError) as error:
        defects.check_transition("assigned", "fixed")
    assert error.value.reason == "evidence_required"
    with pytest.raises(defects.TransitionError) as error:
        defects.check_transition("assigned", "fixed", evidence_path="   ")
    assert error.value.reason == "evidence_required"
    defects.check_transition("assigned", "fixed", evidence_path="data/repair/after.jpg")


def test_unknown_and_repeated_statuses_are_refused():
    with pytest.raises(defects.TransitionError) as error:
        defects.check_transition("lost", "fixed")
    assert error.value.reason == "unknown_status"
    with pytest.raises(defects.TransitionError) as error:
        defects.check_transition("new", "new")
    assert error.value.reason == "same_status"


# --- priority ------------------------------------------------------------
def test_priority_breaks_down_into_the_components_it_multiplied():
    defect = {
        "damage_family": "D40",
        "report_count": 5,
        "status": "new",
        "first_report_at": "2026-12-01T00:00:00+00:00",
    }
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    breakdown = defects.priority_breakdown(defect, now)
    assert [item["key"] for item in breakdown["components"]] == [
        "severity",
        "reports",
        "age",
        "status",
        "road",
        "people",
    ]
    assert breakdown["severity"] == 3.0
    assert breakdown["report_count"] == 5
    assert breakdown["age_days"] == 10.0
    reports_factor = 1 + math.log2(5)
    age_factor = 1 + 10 / 30 * 0.5
    assert breakdown["score"] == pytest.approx(round(3.0 * reports_factor * age_factor, 2))


def test_more_reports_and_a_worse_family_rank_higher():
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    one = {"damage_family": "D00", "report_count": 1, "status": "new", "first_report_at": "2026-12-10T00:00:00+00:00"}
    many = {"damage_family": "D40", "report_count": 4, "status": "new", "first_report_at": "2026-12-10T00:00:00+00:00"}
    assert defects.priority_breakdown(many, now)["score"] > defects.priority_breakdown(one, now)["score"]


def test_fixed_and_closed_defects_fall_to_the_bottom():
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    base = {"damage_family": "D40", "report_count": 3, "first_report_at": "2026-12-01T00:00:00+00:00"}
    open_score = defects.priority_breakdown({**base, "status": "verified"}, now)["score"]
    assigned = defects.priority_breakdown({**base, "status": "assigned"}, now)["score"]
    fixed = defects.priority_breakdown({**base, "status": "fixed"}, now)["score"]
    assert open_score > assigned > fixed
    for status in ("confirmed", "rejected"):
        assert defects.priority_breakdown({**base, "status": status}, now)["score"] == 0.0


def test_the_report_factor_stops_growing_at_eight():
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    base = {"damage_family": "D40", "status": "new", "first_report_at": "2026-12-10T00:00:00+00:00"}
    eight = defects.priority_breakdown({**base, "report_count": 8}, now)
    twenty = defects.priority_breakdown({**base, "report_count": 20}, now)
    assert eight["score"] == twenty["score"]


def test_age_stops_counting_after_thirty_days():
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    base = {"damage_family": "D40", "report_count": 1, "status": "new"}
    thirty = defects.priority_breakdown({**base, "first_report_at": "2026-12-01T00:00:00+00:00"}, now)
    sixty = defects.priority_breakdown({**base, "first_report_at": "2026-11-01T00:00:00+00:00"}, now)
    assert thirty["score"] == sixty["score"]


def test_rank_defects_puts_the_most_urgent_first():
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    old = timedelta(days=20)
    start = now - old
    quiet = {**defect_row(defect_id="quiet"), "report_count": 1, "first_report_at": start.isoformat()}
    loud = {**defect_row(defect_id="loud", lat=30.0010), "report_count": 6, "first_report_at": start.isoformat()}
    ranked = defects.rank_defects([quiet, loud], now)
    assert [item["defect_id"] for item in ranked] == ["loud", "quiet"]
    assert all("priority" in item for item in ranked)


def test_rank_defects_does_not_change_the_rows_it_was_given():
    rows = [{**defect_row(), "report_count": 2, "first_report_at": "2026-12-10T00:00:00+00:00"}]
    defects.rank_defects(rows)
    assert "priority" not in rows[0]
