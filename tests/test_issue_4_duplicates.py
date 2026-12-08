import math

import pytest

from app.reports.duplicates import (
    DUPLICATE_DISTANCE_THRESHOLD_METERS,
    EARTH_RADIUS_METERS,
    _parse_float,
    find_possible_duplicates,
    get_valid_coordinates,
    haversine_distance_meters,
)


def report(report_id, latitude, longitude, *classes):
    return {
        "id": report_id,
        "image_path": "samples/road.jpg",
        "detections": [{"class": label, "confidence": 0.9, "bbox": None} for label in classes],
        "latitude": latitude,
        "longitude": longitude,
        "created_at": "2026-12-08T12:00:00+02:00",
        "location_source": "user",
        "possible_duplicate_of": None,
    }


def test_coordinate_parser_rejects_extreme_invalid_and_boolean_values():
    assert _parse_float(10**10000) is None
    assert _parse_float(True) is None
    assert _parse_float("not numeric") is None
    assert _parse_float(float("nan")) is None
    assert _parse_float(float("inf")) is None
    assert get_valid_coordinates(report("bad", 10**10000, 31, "Pothole")) is None


def test_coordinate_parser_catches_custom_float_overflow():
    class OverflowsFloat:
        def __float__(self):
            raise OverflowError

    assert _parse_float(OverflowsFloat()) is None
    assert get_valid_coordinates(report("bad", OverflowsFloat(), 31, "Pothole")) is None


def test_haversine_distance_is_in_metres_and_symmetric():
    distance = haversine_distance_meters(30.0, 31.0, 30.0, 31.001)
    reverse = haversine_distance_meters(30.0, 31.001, 30.0, 31.0)
    assert 90 < distance < 100
    assert distance == pytest.approx(reverse)


def test_same_damage_category_nearby_is_flagged_with_reason_and_summary_only():
    incoming = report("new", 30.0, 31.0, " Pothole ")
    existing = report("old", 30.00001, 31.0, "pothole")
    before = dict(existing)
    matches = find_possible_duplicates(incoming, [existing])
    assert len(matches) == 1
    assert matches[0]["id"] == "old"
    assert matches[0]["matched_damage_types"] == ["pothole"]
    assert matches[0]["reason"] == "nearby and matching damage category"
    assert "report" not in matches[0]
    assert existing == before


def test_far_and_different_damage_category_reports_are_not_flagged():
    incoming = report("new", 30.0, 31.0, "Pothole")
    far = report("far", 31.0, 32.0, "Pothole")
    different = report("different", 30.00001, 31.0, "Crack")
    assert find_possible_duplicates(incoming, [far, different]) == []


def test_missing_categories_are_not_silently_treated_as_a_match():
    incoming = report("new", 30.0, 31.0)
    known = report("known", 30.00001, 31.0, "Pothole")
    missing = report("missing", 30.0, 31.0)
    assert find_possible_duplicates(incoming, [known, missing]) == []

    proximity_only = find_possible_duplicates(
        incoming, [known, missing], require_same_damage_type=False
    )
    assert [item["id"] for item in proximity_only] == ["missing", "known"]
    assert all("category matching was not required" in item["reason"] for item in proximity_only)


def test_zero_threshold_is_allowed_and_only_matches_identical_coordinates():
    incoming = report("new", 30.0, 31.0, "Pothole")
    same = report("same", 30.0, 31.0, "Pothole")
    nearby = report("nearby", 30.0000001, 31.0, "Pothole")
    assert find_possible_duplicates(incoming, [same, nearby], threshold_meters=0) == [
        {
            "id": "same",
            "distance_meters": 0.0,
            "matched_damage_types": ["pothole"],
            "reason": "nearby and matching damage category",
        }
    ]


def test_default_threshold_is_documented_project_value():
    assert DUPLICATE_DISTANCE_THRESHOLD_METERS == 25.0
    assert EARTH_RADIUS_METERS == 6_371_000.0


@pytest.mark.parametrize(
    "threshold",
    [True, False, "25", None, float("nan"), float("inf"), -1, 10**10000],
    ids=["true", "false", "text", "missing", "nan", "infinity", "negative", "overflow-int"],
)
def test_invalid_threshold_values_are_rejected(threshold):
    with pytest.raises(ValueError, match="threshold_meters"):
        find_possible_duplicates(report("new", 30, 31, "Pothole"), [], threshold)


def test_threshold_conversion_overflow_is_rejected():
    class OverflowsFloat:
        def __float__(self):
            raise OverflowError

    with pytest.raises(ValueError, match="threshold_meters"):
        find_possible_duplicates(report("new", 30, 31, "Pothole"), [], OverflowsFloat())


def test_exact_threshold_boundary_includes_the_report_but_just_below_does_not():
    incoming = report("new", 0.0, 0.0, "Pothole")
    boundary_longitude = math.degrees(25.0 / EARTH_RADIUS_METERS)
    existing = report("edge", 0.0, boundary_longitude, "Pothole")
    exact_distance = haversine_distance_meters(0.0, 0.0, 0.0, boundary_longitude)
    assert find_possible_duplicates(incoming, [existing], exact_distance)
    assert not find_possible_duplicates(incoming, [existing], exact_distance - 0.001)


def test_multiple_matches_are_sorted_by_distance_then_input_order():
    incoming = report("new", 30.0, 31.0, "Pothole")
    farther = report("farther", 30.0002, 31.0, "Pothole")
    closer = report("closer", 30.0001, 31.0, "Pothole")
    tie = report("tie", 30.0001, 31.0, "Pothole")
    results = find_possible_duplicates(incoming, [farther, closer, tie], threshold_meters=100)
    assert [item["id"] for item in results] == ["closer", "tie", "farther"]
    assert [item["distance_meters"] for item in results] == sorted(
        item["distance_meters"] for item in results
    )


def test_detector_field_name_is_supported_only_by_explicit_adapter():
    incoming = {
        "id": "new",
        "latitude": 30.0,
        "longitude": 31.0,
        "detections": [{"class_name": "Pothole"}],
    }
    existing = report("old", 30.00001, 31.0, "pothole")
    assert find_possible_duplicates(incoming, [existing])


def test_no_matches_for_empty_or_invalid_report_sets():
    assert find_possible_duplicates(report("new", 30, 31, "Pothole"), []) == []
    assert find_possible_duplicates(report("bad", 95, 31, "Pothole"), [report("old", 30, 31, "Pothole")]) == []
