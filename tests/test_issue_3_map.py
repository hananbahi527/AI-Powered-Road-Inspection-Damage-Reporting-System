from pathlib import Path

import folium
import pytest

from app.mapping.map_view import (
    DEFAULT_MAP_CENTER,
    _format_damage_text,
    build_damage_map,
    save_map_html,
)


def report(report_id="R-1", latitude=30.0, longitude=31.0, detections=None, created_at="2026-12-08T12:00:00+02:00"):
    return {
        "id": report_id,
        "image_path": "samples/road.jpg",
        "detections": detections or [{"class": "D40-Pothole", "confidence": 0.92, "bbox": [1, 2, 3, 4]}],
        "latitude": latitude,
        "longitude": longitude,
        "created_at": created_at,
        "location_source": "user",
        "possible_duplicate_of": None,
    }


def markers(map_object):
    found = []

    def visit(element):
        if isinstance(element, folium.map.Marker):
            found.append(element)
        for child in getattr(element, "_children", {}).values():
            visit(child)

    visit(map_object)
    return found


def marker_popup_html(marker):
    popup = next(child for child in marker._children.values() if isinstance(child, folium.Popup))
    return popup.html.render()


def test_empty_map_uses_a_default_view_and_no_markers():
    map_object = build_damage_map([])
    assert markers(map_object) == []
    assert map_object.location == list(DEFAULT_MAP_CENTER)


@pytest.mark.parametrize(
    "latitude,longitude",
    [
        (None, 31),
        (True, 31),
        ("not a number", 31),
        (91, 31),
        (30, 181),
        (float("nan"), 31),
        (float("inf"), 31),
    ],
)
def test_map_skips_reports_with_invalid_coordinates(latitude, longitude):
    assert markers(build_damage_map([report(latitude=latitude, longitude=longitude)])) == []


def test_one_marker_uses_latitude_then_longitude_and_shows_report_details():
    map_object = build_damage_map([report()], enable_locate=False)
    marker = markers(map_object)[0]
    assert marker.location == [30.0, 31.0]
    popup = marker_popup_html(marker)
    assert "R-1" in popup
    assert "D40-Pothole" in popup
    assert "92.0%" in popup
    assert "2026-12-08T12:00:00+02:00" in popup


def test_multiple_markers_fit_bounds_to_all_locations():
    map_object = build_damage_map(
        [report("near", 30.0, 31.0), report("far", 40.0, 41.0)],
        enable_locate=False,
    )
    assert len(markers(map_object)) == 2
    assert "fitBounds" in map_object.get_root().render()


def test_loader_is_called_for_each_map_refresh_and_new_saved_report_appears(tmp_path):
    saved_reports = [report("saved-1")]
    calls = []

    def get_all_reports():
        calls.append(True)
        return list(saved_reports)

    assert len(markers(build_damage_map(get_all_reports))) == 1
    saved_reports.append(report("saved-2", 30.1, 31.1))
    assert len(markers(build_damage_map(get_all_reports))) == 2
    assert len(calls) == 2

    output = Path(save_map_html(get_all_reports, tmp_path / "map.html"))
    assert "saved-2" in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "value",
    [None, True, False, "bad-confidence", float("nan"), float("inf"), -0.01, 1.01, 10**10000],
    ids=["missing", "true", "false", "text", "nan", "infinity", "negative", "above-one", "overflow-int"],
)
def test_invalid_confidence_is_not_displayed_or_echoed(value):
    popup = marker_popup_html(
        markers(build_damage_map([report(detections=[{"class": "Pothole", "confidence": value}])], enable_locate=False))[0]
    )
    assert "Confidence:" not in popup
    if isinstance(value, str):
        assert value not in popup


def test_confidence_conversion_overflow_is_not_displayed():
    class OverflowsFloat:
        def __float__(self):
            raise OverflowError

    popup = marker_popup_html(
        markers(build_damage_map([report(detections=[{"class": "Pothole", "confidence": OverflowsFloat()}])], enable_locate=False))[0]
    )
    assert "Confidence:" not in popup


def test_all_report_supplied_popup_values_are_html_escaped():
    malicious = report(
        '<img src=x onerror="alert(1)">',
        detections=[
            {"class": '<script>alert("label")</script>', "confidence": "<svg/onload=alert(2)>"}
        ],
        created_at='<svg/onload="alert(3)">',
    )
    popup = marker_popup_html(markers(build_damage_map([malicious], enable_locate=False))[0])
    assert "<img src=x" not in popup
    assert "<script>" not in popup
    assert "<svg" not in popup
    assert "&lt;img" in popup
    assert "&lt;script&gt;" in popup
    assert "&lt;svg" in popup
    assert "Confidence:" not in popup


def test_detector_class_name_uses_an_explicit_schema_adapter():
    map_object = build_damage_map(
        [report(detections=[{"class_name": "D40-Pothole", "confidence": 0.8}])],
        enable_locate=False,
    )
    popup = marker_popup_html(markers(map_object)[0])
    assert "D40-Pothole" in popup
    assert "80.0%" in popup


def test_multiple_damage_types_have_stable_label_and_color_for_set_values():
    first = report(detections=[{"class": {"Pothole", "Crack"}, "confidence": 0.5}])
    second = report(detections=[{"class": {"Crack", "Pothole"}, "confidence": 0.5}])
    assert _format_damage_text(first) == _format_damage_text(second)
    assert _format_damage_text(first)[0] == "Crack, Pothole"


def test_esri_attribution_is_visible_and_names_both_tile_sources():
    html = build_damage_map([], enable_locate=False).get_root().render()
    assert "Tiles \\u0026copy; Esri" in html
    assert "World_Street_Map" in html
    assert "World_Imagery" in html
    assert "HERE" in html
    assert "Vantor" in html
    assert "Esri service terms" in html
