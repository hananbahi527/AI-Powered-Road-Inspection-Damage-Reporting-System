"""Tests for the reporting rules: coordinates, duplicates, summary, map."""

from __future__ import annotations

import json

import pytest
from folium import Marker

from app.reporting import logic


def detection(name="D40-Pothole", confidence=0.8, box=(10, 10, 100, 100)):
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": confidence,
        "bbox": {"x1": box[0], "y1": box[1], "x2": box[2], "y2": box[3]},
    }


def make_report(**overrides):
    report = {
        "report_id": "r1",
        "image_path": "data/reports/images/road.jpg",
        "detections": [detection()],
        "latitude": 30.0,
        "longitude": 31.0,
        "timestamp": "2026-12-09T18:00:00+00:00",
        "is_duplicate": False,
    }
    report.update(overrides)
    return report


# --- coordinates ---------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [("30.0444", 30.0444), (" 31.2357 ", 31.2357), ("-90", -90.0), ("٣٠٫٠٤", 30.04), ("+12.5", 12.5)],
)
def test_parse_coordinate_accepts_numbers_and_arabic_digits(raw, expected):
    value, error = logic.parse_coordinate(raw, "latitude")
    assert error is None
    assert value == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["", "   ", None])
def test_parse_coordinate_reports_missing(raw):
    value, error = logic.parse_coordinate(raw, "latitude")
    assert value is None
    assert error == logic.COORDINATE_MISSING


def test_parse_coordinate_reports_non_numeric():
    value, error = logic.parse_coordinate("شارع الجمهورية", "longitude")
    assert value is None
    assert error == logic.COORDINATE_NOT_NUMBER


@pytest.mark.parametrize(
    "raw,kind",
    [("91", "latitude"), ("-91", "latitude"), ("181", "longitude"), ("-181", "longitude"), ("nan", "latitude"), ("inf", "longitude")],
)
def test_parse_coordinate_rejects_out_of_range(raw, kind):
    value, error = logic.parse_coordinate(raw, kind)
    assert value is None
    assert error in {logic.COORDINATE_OUT_OF_RANGE, logic.COORDINATE_NOT_NUMBER}


def test_validate_coordinates_collects_both_errors():
    latitude, longitude, errors = logic.validate_coordinates("", "500")
    assert latitude is None and longitude is None
    assert set(errors) == {"latitude", "longitude"}


def test_validate_coordinates_accepts_a_valid_pair():
    latitude, longitude, errors = logic.validate_coordinates("30.0444", "31.2357")
    assert errors == {}
    assert (latitude, longitude) == (30.0444, 31.2357)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_coordinate_errors_are_readable_in_both_languages(lang):
    text = logic.coordinate_error_text("latitude", logic.COORDINATE_OUT_OF_RANGE, lang)
    assert text.strip()
    assert "90" in text
    assert logic.coordinate_error_text("longitude", logic.COORDINATE_MISSING, lang).strip()


def test_has_valid_coordinates_ignores_bad_stored_rows():
    assert logic.has_valid_coordinates(make_report())
    assert not logic.has_valid_coordinates(make_report(latitude=200))
    assert not logic.has_valid_coordinates(make_report(longitude="abc"))
    assert not logic.has_valid_coordinates(make_report(latitude=True))


# --- distance ------------------------------------------------------------
def test_haversine_matches_a_known_distance():
    # 0.001 degrees of longitude at 30N is about 96 metres.
    distance = logic.haversine_distance_meters(30.0, 31.0, 30.0, 31.001)
    assert distance == pytest.approx(96.5, abs=1.5)


def test_haversine_of_identical_points_is_zero():
    assert logic.haversine_distance_meters(30.0, 31.0, 30.0, 31.0) == 0.0


# --- duplicate rule ------------------------------------------------------
def test_nearby_same_category_is_a_possible_duplicate():
    new = {"detections": [detection("D40-Pothole")], "latitude": 30.0002, "longitude": 31.0}
    matches = logic.find_possible_duplicates(new, [make_report(latitude=30.0)])
    assert len(matches) == 1
    assert matches[0]["report_id"] == "r1"
    assert matches[0]["distance_meters"] == pytest.approx(22.2, abs=1.0)
    assert matches[0]["shared_families"] == ["D40"]


def test_nearby_different_category_is_not_a_duplicate():
    new = {"detections": [detection("D20-AlligatorCrack")], "latitude": 30.0002, "longitude": 31.0}
    assert logic.find_possible_duplicates(new, [make_report()]) == []


def test_category_can_be_ignored_on_request():
    new = {"detections": [detection("D20-AlligatorCrack")], "latitude": 30.0002, "longitude": 31.0}
    matches = logic.find_possible_duplicates(new, [make_report()], require_same_category=False)
    assert len(matches) == 1


def test_far_reports_are_not_duplicates():
    new = {"detections": [detection()], "latitude": 30.01, "longitude": 31.0}
    assert logic.find_possible_duplicates(new, [make_report()]) == []


def test_threshold_is_respected():
    new = {"detections": [detection()], "latitude": 30.0002, "longitude": 31.0}
    assert logic.find_possible_duplicates(new, [make_report()], threshold_meters=10) == []


def test_new_report_without_coordinates_has_no_matches():
    new = {"detections": [detection()], "latitude": None, "longitude": None}
    assert logic.find_possible_duplicates(new, [make_report()]) == []


def test_stored_report_without_valid_coordinates_is_skipped():
    broken = make_report(report_id="broken", latitude=None, longitude=None)
    new = {"detections": [detection()], "latitude": 30.0, "longitude": 31.0}
    assert logic.find_possible_duplicates(new, [broken]) == []


def test_matches_are_sorted_nearest_first():
    near = make_report(report_id="near", latitude=30.0001)
    farther = make_report(report_id="farther", latitude=30.0002)
    new = {"detections": [detection()], "latitude": 30.0, "longitude": 31.0}
    matches = logic.find_possible_duplicates(new, [farther, near])
    assert [item["report_id"] for item in matches] == ["near", "farther"]


def test_duplicate_check_does_not_mutate_reports():
    existing = make_report()
    before = json.dumps(existing, sort_keys=True)
    new = {"detections": [detection()], "latitude": 30.0, "longitude": 31.0}
    logic.find_possible_duplicates(new, [existing])
    assert json.dumps(existing, sort_keys=True) == before


def test_negative_threshold_is_rejected():
    with pytest.raises(ValueError):
        logic.find_possible_duplicates({"latitude": 30.0, "longitude": 31.0}, [], threshold_meters=-1)


# --- stored row normalization -------------------------------------------
def test_normalize_report_decodes_json_text_and_aliases():
    row = {
        "id": 7,
        "created_at": "2026-12-09T18:00:00Z",
        "detections": json.dumps([detection()]),
        "latitude": 30.0,
        "longitude": 31.0,
        "is_duplicate": 1,
    }
    report = logic.normalize_report(row)
    assert report["report_id"] == 7
    assert report["timestamp"] == "2026-12-09T18:00:00Z"
    assert report["detections"][0]["class_name"] == "D40-Pothole"
    assert report["is_duplicate"] is True


def test_normalize_report_tolerates_broken_detection_text():
    report = logic.normalize_report(make_report(detections="{not json"))
    assert report["detections"] == []


# --- the plain sentence --------------------------------------------------
def test_summary_for_a_clean_road_in_both_languages():
    assert "No clear damage" in logic.summarize_detections([], 600, 600, "en")
    assert "مفيش ضرر واضح" in logic.summarize_detections([], 600, 600, "ar")


@pytest.mark.parametrize(
    "count,english,arabic",
    [
        (1, "We found 1 pothole,", "لقينا حفرة،"),
        (2, "We found 2 potholes,", "لقينا حفرتين،"),
        (3, "We found 3 potholes,", "لقينا 3 حفر،"),
        (11, "We found 11 potholes,", "لقينا 11 حفرة،"),
    ],
)
def test_summary_counts_naturally_in_both_languages(count, english, arabic):
    detections = [detection() for _ in range(count)]
    assert logic.summarize_detections(detections, 600, 600, "en").startswith(english)
    assert logic.summarize_detections(detections, 600, 600, "ar").startswith(arabic)


def test_summary_names_the_worst_position_and_confidence():
    detections = [
        detection("D20-AlligatorCrack", 0.4, (0, 0, 100, 100)),
        detection("D40-Pothole", 0.9, (250, 250, 350, 350)),
    ]
    english = logic.summarize_detections(detections, 600, 600, "en")
    arabic = logic.summarize_detections(detections, 600, 600, "ar")
    assert "worst one" in english
    assert "in the middle of the photo" in english
    assert "90% confidence" in english
    assert "أشدهم" in arabic
    assert "في نص الصورة" in arabic
    assert "90%" in arabic


def test_summary_uses_singular_wording_for_one_detection():
    assert ", it is" in logic.summarize_detections([detection()], 600, 600, "en")
    assert "وهي" in logic.summarize_detections([detection()], 600, 600, "ar")


def test_summary_mixes_families_with_a_natural_conjunction():
    detections = [detection("D40-Pothole"), detection("D00-LongitudinalCrack")]
    assert "1 pothole and 1 longitudinal crack" in logic.summarize_detections(
        detections, 600, 600, "en"
    )
    assert "حفرة وشرخ طولي" in logic.summarize_detections(detections, 600, 600, "ar")


@pytest.mark.parametrize(
    "box,expected",
    [
        ((250, 250, 350, 350), "in the middle of the photo"),
        ((250, 500, 350, 590), "in the lower part of the photo"),
        ((250, 10, 350, 90), "in the upper part of the photo"),
        ((10, 250, 90, 350), "on the left of the photo"),
        ((510, 250, 590, 350), "on the right of the photo"),
        ((10, 500, 90, 590), "in the lower left of the photo"),
    ],
)
def test_position_wording_in_english(box, expected):
    sentence = logic.summarize_detections([detection(box=box)], 600, 600, "en")
    assert expected in sentence


def test_position_wording_in_arabic():
    sentence = logic.summarize_detections([detection(box=(250, 500, 350, 590))], 600, 600, "ar")
    assert "في أسفل الصورة" in sentence


# --- map -----------------------------------------------------------------
def test_map_has_one_marker_per_report_with_valid_coordinates():
    reports = [
        make_report(report_id="a", latitude=30.0, longitude=31.0),
        make_report(report_id="b", latitude=30.1, longitude=31.1),
        make_report(report_id="bad", latitude=None, longitude=None),
    ]
    damage_map = logic.build_damage_map(reports)
    markers = [child for child in damage_map._children.values() if isinstance(child, Marker)]
    assert len(markers) == 2


def test_map_is_empty_but_valid_without_reports():
    assert "leaflet" in logic.map_html([]).lower()


def test_map_html_contains_saved_coordinates():
    html = logic.map_html([make_report(latitude=27.18, longitude=31.18)])
    assert "27.18" in html and "31.18" in html


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_map_popup_is_written_in_the_chosen_language(lang):
    html = logic.map_html([make_report()], lang)
    expected = "Open in Google Maps" if lang == "en" else "افتح في خرائط جوجل"
    assert expected in html
    assert ('dir="rtl"' in html) is (lang == "ar")


def test_map_popup_keeps_model_class_names_untranslated():
    html = logic.map_html([make_report()], "ar")
    assert "D40-Pothole" in html


# --- time and table rows -------------------------------------------------
def test_report_rows_are_newest_first():
    reports = [
        make_report(report_id="old", timestamp="2026-12-08T10:00:00+00:00"),
        make_report(report_id="new", timestamp="2026-12-09T10:00:00+00:00"),
    ]
    rows = logic.report_rows(reports, "en")
    assert [row["Report ID"] for row in rows] == ["new", "old"]


def test_report_rows_are_translated():
    english = logic.report_rows([make_report(is_duplicate=True)], "en")[0]
    arabic = logic.report_rows([make_report(is_duplicate=True)], "ar")[0]
    assert english["Duplicate"] == "Yes"
    assert arabic["تكرار"] == "أيوه"
    assert "Date (Cairo)" in english
    assert "التاريخ (القاهرة)" in arabic


def test_report_rows_show_cairo_local_time():
    rows = logic.report_rows([make_report(timestamp="2026-12-09T17:48:00+00:00")], "en")
    assert rows[0]["Date (Cairo)"] == "2026-12-09 19:48"


def test_format_local_time_handles_bad_input():
    assert logic.format_local_time(None) == "—"
    assert logic.format_local_time("not a date") == "not a date"


# --- board figures: reports today, damage-type mix -----------------------
def test_reports_today_counts_only_the_local_day():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc)  # 22:00 in Cairo
    reports = [
        make_report(report_id="a", timestamp="2026-12-09T18:00:00+00:00"),  # today
        make_report(report_id="b", timestamp="2026-12-09T09:15:00+00:00"),  # today
        make_report(report_id="c", timestamp="2026-12-08T21:00:00+00:00"),  # yesterday in Cairo
    ]
    assert logic.reports_today(reports, now=now) == 2


def test_reports_today_uses_the_cairo_day_not_the_utc_day():
    from datetime import datetime, timezone

    # 22:30 UTC on Dec 8 is already Dec 9 in Cairo.
    now = datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc)
    reports = [make_report(timestamp="2026-12-08T22:30:00+00:00")]
    assert logic.reports_today(reports, now=now) == 1


def test_reports_today_ignores_unreadable_and_empty_input():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc)
    assert logic.reports_today([], now=now) == 0
    assert logic.reports_today(None, now=now) == 0
    assert logic.reports_today([make_report(timestamp="not a date")], now=now) == 0


def test_damage_type_breakdown_counts_reports_per_family():
    reports = [
        make_report(report_id="a", detections=[detection("D40-Pothole"), detection("D20-AlligatorCrack")]),
        make_report(report_id="b", detections=[detection("D40-Pothole")]),
        make_report(report_id="c", detections=[detection("D00-LongitudinalCrack")]),
    ]
    assert logic.damage_type_breakdown(reports) == [("D40", 2), ("D00", 1), ("D20", 1)]


def test_damage_type_breakdown_puts_unknown_classes_last():
    reports = [
        make_report(detections=[{"class_name": "something-else", "confidence": 0.4}]),
        make_report(detections=[detection("D40-Pothole")]),
    ]
    assert logic.damage_type_breakdown(reports) == [("D40", 1), ("unknown", 1)]


def test_damage_type_breakdown_handles_no_reports():
    assert logic.damage_type_breakdown([]) == []
    assert logic.damage_type_breakdown(None) == []


def test_report_ids_line_up_with_the_rows_the_table_shows():
    """Row 3 of the table and id 3 of this list are the same report."""
    reports = [
        {
            "report_id": "id-newest",
            "report_no": 3,
            "timestamp": "2026-12-03T10:00:00+00:00",
            "detections": [detection()],
            "latitude": 30.0,
            "longitude": 31.0,
        },
        {
            "report_id": "id-oldest",
            "report_no": 1,
            "timestamp": "2026-12-01T10:00:00+00:00",
            "detections": [detection()],
            "latitude": 30.0,
            "longitude": 31.0,
        },
        "not a report",
    ]
    rows = logic.report_rows(reports, "en")
    ids = logic.report_ids(reports)
    assert len(rows) == len(ids) == 2
    assert [row[logic.t("spec.table.id", "en")] for row in rows] == ["MTB-0003", "MTB-0001"]
    assert ids == ["id-newest", "id-oldest"]


def test_report_ids_accepts_the_id_alias_the_map_branch_uses():
    assert logic.report_ids([{"id": "from-the-map-branch"}]) == ["from-the-map-branch"]
    assert logic.report_ids(None) == []
