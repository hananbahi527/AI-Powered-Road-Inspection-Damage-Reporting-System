from pathlib import Path

import folium
import pytest

from app.mapping.map_view import (
    ACCENT_COLORS,
    DAMAGE_COLORS,
    DEFAULT_MAP_CENTER,
    SINGLE_MARKER_ZOOM,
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


def test_database_shaped_report_preserves_id_timestamp_and_multiple_detections():
    saved_report = {
        "report_id": "db-RR-1042",
        "timestamp": "2026-12-10T14:30:00+00:00",
        "latitude": 30.0444,
        "longitude": 31.2357,
        "image_path": "reports/RR-1042.jpg",
        "is_duplicate": False,
        "detections": [
            {"class_name": "D40-Pothole", "confidence": 0.91, "bbox": {"x1": 1, "y1": 2, "x2": 3, "y2": 4}},
            {"class_name": "D00-LongitudinalCrack", "confidence": 0.78, "bbox": {"x1": 4, "y1": 5, "x2": 6, "y2": 7}},
        ],
    }
    popup = marker_popup_html(
        markers(build_damage_map([saved_report], enable_locate=False))[0]
    )
    assert "db-RR-1042" in popup
    assert "2026-12-10T14:30:00+00:00" in popup
    assert "D40-Pothole" in popup
    assert "D00-LongitudinalCrack" in popup
    assert "91.0%" in popup
    assert "78.0%" in popup


@pytest.mark.parametrize(
    "report_id",
    [None, "", True, {"unexpected": "id"}, 10**10000],
    ids=["missing", "empty", "boolean", "object", "extremely-large-integer"],
)
def test_missing_or_invalid_application_id_is_not_replaced_with_a_generated_id(report_id):
    saved_report = {
        "report_id": report_id,
        "timestamp": "2026-12-10T14:30:00Z",
        "latitude": 30,
        "longitude": 31,
        "detections": [],
    }
    popup = marker_popup_html(
        markers(build_damage_map([saved_report], enable_locate=False))[0]
    )
    assert "Report ID:</b> N/A" in popup
    assert "#1" not in popup


def test_missing_optional_application_metadata_has_safe_popup_fallbacks():
    saved_report = {
        "report_id": "RR-no-optional-fields",
        "latitude": 30,
        "longitude": 31,
        "detections": [],
    }
    popup = marker_popup_html(
        markers(build_damage_map([saved_report], enable_locate=False))[0]
    )
    assert "RR-no-optional-fields" in popup
    assert "Created at:</b> N/A" in popup


def test_application_timestamp_is_preserved_and_escaped_in_popup():
    saved_report = {
        "report_id": "RR-timestamp-check",
        "timestamp": '<img src=x onerror="alert(1)">',
        "latitude": 30,
        "longitude": 31,
        "detections": [],
    }
    popup = marker_popup_html(
        markers(build_damage_map([saved_report], enable_locate=False))[0]
    )
    assert '<img src=x onerror="alert(1)">' not in popup
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in popup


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


def marker_tooltip_text(marker):
    tooltip = next(child for child in marker._children.values() if isinstance(child, folium.Tooltip))
    return tooltip.text


def test_default_tooltip_shows_damage_confidence_and_report_id():
    tooltip = marker_tooltip_text(markers(build_damage_map([report()], enable_locate=False))[0])
    assert "<b>D40-Pothole</b> (92.0%)" in tooltip
    assert "Report R-1" in tooltip
    assert "Click for details" in tooltip
    assert ACCENT_COLORS["darkred"] in tooltip


def test_default_tooltip_omits_missing_confidence_and_handles_missing_details():
    item = {"latitude": 30, "longitude": 31, "detections": []}
    tooltip = marker_tooltip_text(markers(build_damage_map([item], enable_locate=False))[0])
    assert "<b>Unknown</b><br>" in tooltip
    assert "Report N/A" in tooltip


def test_default_popup_has_a_colored_badge_for_each_damage_type():
    item = report(
        detections=[
            {"class": "D40-Pothole", "confidence": 0.9},
            {"class": "D00-LongitudinalCrack", "confidence": 0.8},
            {"class": "Something else", "confidence": 0.7},
        ]
    )
    popup = marker_popup_html(markers(build_damage_map([item], enable_locate=False))[0])
    for label, color in [
        ("D40-Pothole", "darkred"),
        ("D00-LongitudinalCrack", "orange"),
        ("Something else", "gray"),
    ]:
        badge = popup[: popup.index(f">{label}</span>")].rsplit("<span", 1)[1]
        assert f"background:{ACCENT_COLORS[color]}" in badge


def test_every_marker_color_has_a_popup_color():
    assert set(DAMAGE_COLORS.values()) <= set(ACCENT_COLORS)


@pytest.mark.parametrize(
    "extra,expected",
    [
        ({}, False),
        ({"is_duplicate": False}, False),
        ({"is_duplicate": True}, True),
        ({"possible_duplicate_of": "R-0"}, True),
    ],
)
def test_default_popup_warns_only_about_possible_duplicates(extra, expected):
    popup = marker_popup_html(
        markers(build_damage_map([{**report(), **extra}], enable_locate=False))[0]
    )
    assert ("Possible duplicate report" in popup) is expected


def test_default_popup_shows_an_escaped_comment_only_when_there_is_one():
    def popup_for(comment):
        item = {**report(), "comment": comment}
        return marker_popup_html(markers(build_damage_map([item], enable_locate=False))[0])

    assert "Comment:</b> Near the &lt;b&gt;school" in popup_for("Near the <b>school")
    assert "Comment:" not in popup_for(None)
    assert "Comment:" not in popup_for("   ")


def test_report_text_cannot_run_or_break_the_map_javascript():
    text = r"${alert(1)} `x` C:\users"
    item = {
        **report(text, detections=[{"class": text, "confidence": 0.5}], created_at=text),
        "comment": text,
    }
    html = build_damage_map([item], enable_locate=False).get_root().render()
    assert "${alert" not in html
    assert r"C:\users" not in html
    assert html.count("&#36;{alert(1)} &#96;x&#96; C:&#92;users") == 6


def test_default_tooltip_escapes_report_values():
    malicious = report(
        "<img src=x>",
        detections=[{"class": "<script>alert(1)</script>", "confidence": 0.5}],
    )
    tooltip = marker_tooltip_text(markers(build_damage_map([malicious], enable_locate=False))[0])
    assert "<img" not in tooltip
    assert "<script" not in tooltip
    assert "&lt;img src=x&gt;" in tooltip
    assert "&lt;script&gt;" in tooltip


def test_custom_popup_replaces_the_default_and_keeps_the_default_tooltip():
    map_object = build_damage_map(
        [report()],
        enable_locate=False,
        popup_html=lambda item, latitude, longitude: f"<b>بلاغ {item['id']}</b>",
    )
    marker = markers(map_object)[0]
    popup = marker_popup_html(marker)
    assert "<b>بلاغ R-1</b>" in popup
    assert "Report ID:" not in popup
    assert "Open in Google Maps" not in popup
    assert "Click for details" in marker_tooltip_text(marker)


def test_custom_tooltip_replaces_the_default_and_keeps_the_default_popup():
    map_object = build_damage_map(
        [report()],
        enable_locate=False,
        tooltip_text=lambda item: f"بلاغ {item['id']}",
    )
    marker = markers(map_object)[0]
    assert marker_tooltip_text(marker) == "بلاغ R-1"
    assert "Report ID:</b> R-1" in marker_popup_html(marker)


@pytest.mark.parametrize("use_cluster", [True, False], ids=["clustered", "unclustered"])
def test_custom_popup_and_tooltip_use_each_markers_own_report(use_cluster):
    map_object = build_damage_map(
        [report("first", 30.0, 31.0), report("second", 40.0, 41.0)],
        use_cluster=use_cluster,
        enable_locate=False,
        popup_html=lambda item, latitude, longitude: f"popup {item['id']} at {latitude},{longitude}",
        tooltip_text=lambda item: f"tooltip {item['id']}",
    )
    first, second = markers(map_object)
    assert first.location == [30.0, 31.0]
    assert "popup first at 30.0,31.0" in marker_popup_html(first)
    assert marker_tooltip_text(first) == "tooltip first"
    assert second.location == [40.0, 41.0]
    assert "popup second at 40.0,41.0" in marker_popup_html(second)
    assert marker_tooltip_text(second) == "tooltip second"


def test_custom_popup_and_tooltip_receive_database_reports_with_adapted_names():
    saved_report = {
        "report_id": "RR-1042",
        "timestamp": "2026-12-10T14:30:00+00:00",
        "latitude": "30.0444",
        "longitude": "31.2357",
        "detections": [{"class_name": "D40-Pothole", "confidence": 0.91}],
    }
    popup_calls = []
    tooltip_calls = []

    def popup_html(item, latitude, longitude):
        popup_calls.append((item, latitude, longitude))
        return "popup"

    def tooltip_text(item):
        tooltip_calls.append(item)
        return "tooltip"

    build_damage_map(
        [saved_report], enable_locate=False, popup_html=popup_html, tooltip_text=tooltip_text
    )
    assert len(popup_calls) == len(tooltip_calls) == 1
    item, latitude, longitude = popup_calls[0]
    assert (latitude, longitude) == (30.0444, 31.2357)
    for received in (item, tooltip_calls[0]):
        assert received["id"] == "RR-1042"
        assert received["created_at"] == "2026-12-10T14:30:00+00:00"
        assert received["detections"][0]["class"] == "D40-Pothole"


def test_custom_popup_and_tooltip_are_not_called_for_reports_without_a_location():
    def must_not_be_called(*args):
        raise AssertionError("called for a report that has no marker")

    map_object = build_damage_map(
        [report(latitude=None)],
        enable_locate=False,
        popup_html=must_not_be_called,
        tooltip_text=must_not_be_called,
    )
    assert markers(map_object) == []


def test_custom_popup_and_tooltip_appear_in_the_rendered_map():
    html = build_damage_map(
        [report()],
        enable_locate=False,
        popup_html=lambda item, latitude, longitude: "<b>my-custom-popup</b>",
        tooltip_text=lambda item: "my-custom-tooltip",
    ).get_root().render()
    assert "<b>my-custom-popup</b>" in html
    assert "my-custom-tooltip" in html


def tile_layers(map_object):
    return {
        child.tile_name: child.show
        for child in map_object._children.values()
        if isinstance(child, folium.TileLayer)
    }


def test_layer_names_and_first_visible_layer_can_be_changed():
    assert tile_layers(build_damage_map([])) == {"Street Map": True, "Satellite Imagery": False}
    assert tile_layers(
        build_damage_map([], layer_names=("شوارع", "قمر صناعي"), satellite_first=True)
    ) == {"شوارع": False, "قمر صناعي": True}


def test_nearby_reports_open_at_street_level_only_within_same_spot_degrees():
    nearby = [report("a", 30.0, 31.0), report("b", 30.0001, 31.0001)]
    default_map = build_damage_map(nearby, enable_locate=False)
    assert "fitBounds" in default_map.get_root().render()

    same_spot_map = build_damage_map(nearby, enable_locate=False, same_spot_degrees=0.001)
    assert same_spot_map.location == [30.0, 31.0]
    assert same_spot_map.options["zoom"] == SINGLE_MARKER_ZOOM
    assert "fitBounds" not in same_spot_map.get_root().render()


def test_several_confidences_are_shown_next_to_their_own_damage_type():
    item = report(
        detections=[
            {"class": "D40-Pothole", "confidence": 0.91},
            {"class": "D00-LongitudinalCrack", "confidence": 0.78},
        ]
    )
    marker = markers(build_damage_map([item], enable_locate=False))[0]
    popup = marker_popup_html(marker)
    assert "Confidence:</b> D40-Pothole 91.0%, D00-LongitudinalCrack 78.0%<br>" in popup
    tooltip = marker_tooltip_text(marker)
    assert "<b>D00-LongitudinalCrack, D40-Pothole</b><br>" in tooltip


@pytest.mark.parametrize("detections", [None, 5, "text", {"class": "Pothole"}, [None]])
def test_malformed_detections_still_get_a_marker_with_unknown_damage(detections):
    item = {**report(), "detections": detections}
    marker = markers(build_damage_map([item], enable_locate=False))[0]
    assert "Unknown" in marker_popup_html(marker)
    assert "<b>Unknown</b><br>" in marker_tooltip_text(marker)


def test_custom_popup_and_tooltip_cannot_run_javascript_expressions():
    html = build_damage_map(
        [report()],
        enable_locate=False,
        popup_html=lambda item, latitude, longitude: "popup ${alert(1)}",
        tooltip_text=lambda item: "tooltip ${alert(1)}",
    ).get_root().render()
    assert "${alert" not in html
    assert "popup &#36;{alert(1)}" in html
    assert "tooltip &#36;{alert(1)}" in html
