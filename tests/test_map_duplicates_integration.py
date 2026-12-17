"""Stored reports through the dashboard's duplicate check and map.

Uses the real SQLite storage and the functions app.py calls, so it proves that
app/reports/duplicates.py and app/mapping/map_view.py are what the app runs.
"""

import folium
import pytest

import database
from app.i18n import t
from app.mapping import map_view
from app.reporting import logic
from app.reports import duplicates


@pytest.fixture(autouse=True)
def temporary_database(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")


def report(latitude=30.0444, longitude=31.2357, damage="D40-Pothole", **extra):
    return {
        "image_path": "missing.jpg",
        "detections": [{"class_name": damage, "confidence": 0.91}],
        "latitude": latitude,
        "longitude": longitude,
        **extra,
    }


def save(**fields):
    return database.create_report(report(**fields))


def markers(element):
    found = []
    for child in element._children.values():
        if isinstance(child, folium.Marker):
            found.append(child)
        found.extend(markers(child))
    return found


def test_the_app_uses_the_shared_duplicate_rule_and_map(monkeypatch):
    calls = []
    real_rule = duplicates.find_possible_duplicates
    real_map = map_view.build_damage_map
    monkeypatch.setattr(
        duplicates,
        "find_possible_duplicates",
        lambda *args, **kwargs: calls.append("rule") or real_rule(*args, **kwargs),
    )
    monkeypatch.setattr(
        map_view,
        "build_damage_map",
        lambda *args, **kwargs: calls.append("map") or real_map(*args, **kwargs),
    )
    logic.find_possible_duplicates(report(), [])
    logic.map_html([])
    assert calls == ["rule", "map"]


def test_a_stored_report_nearby_with_the_same_damage_is_a_possible_duplicate():
    stored = save(report_id="stored", timestamp="2026-12-10T14:30:00+00:00")
    matches = logic.find_possible_duplicates(report(latitude=30.0445), database.get_all_reports())
    assert len(matches) == 1
    assert matches[0]["report_id"] == "stored"
    assert matches[0]["distance_meters"] == pytest.approx(11.1, abs=0.1)
    assert matches[0]["shared_families"] == ["D40"]
    assert matches[0]["timestamp"] == stored["timestamp"]


@pytest.mark.parametrize(
    "new_report",
    [
        report(latitude=30.0454),
        report(damage="D20-AlligatorCrack"),
        report(latitude=None),
        report(latitude=95.0),
    ],
    ids=["too-far", "other-damage", "missing-location", "invalid-location"],
)
def test_a_stored_report_is_not_matched(new_report):
    save()
    assert logic.find_possible_duplicates(new_report, database.get_all_reports()) == []


def test_checking_for_duplicates_never_changes_or_removes_stored_reports():
    save(report_id="first")
    save(report_id="second")
    before = database.get_all_reports()
    assert len(logic.find_possible_duplicates(report(), database.get_all_reports())) == 2
    assert database.get_all_reports() == before


def test_every_stored_report_is_on_the_map_at_its_location():
    save(latitude=30.0444, longitude=31.2357)
    save(latitude=27.18, longitude=31.18)
    damage_map = logic.build_damage_map(database.get_all_reports())
    assert sorted(marker.location for marker in markers(damage_map)) == [
        [27.18, 31.18],
        [30.0444, 31.2357],
    ]


def test_a_report_saved_later_appears_when_the_map_is_built_again():
    save(comment="early-report")
    assert "later-report" not in logic.map_html(database.get_all_reports())
    save(comment="later-report")
    html = logic.map_html(database.get_all_reports())
    assert "early-report" in html
    assert "later-report" in html


def test_reports_without_a_usable_location_do_not_break_the_map():
    usable = {**report(), "report_id": "usable"}
    broken = [
        {**report(latitude=None), "report_id": "no-latitude"},
        {**report(longitude="unknown"), "report_id": "text-longitude"},
        {**report(latitude=95.0), "report_id": "out-of-range"},
    ]
    assert len(markers(logic.build_damage_map([*broken, usable]))) == 1
    assert markers(logic.build_damage_map(broken)) == []


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_popup_shows_the_duplicate_flag_and_comment_in_the_page_language(lang):
    save(is_duplicate=True, comment="Near the <b>school</b>")
    html = logic.map_html(database.get_all_reports(), lang)
    assert t("map.popup.duplicate", lang) in html
    assert "Near the &lt;b&gt;school&lt;/b&gt;" in html


def test_a_comment_cannot_run_javascript_in_the_specialists_browser():
    save(comment="${alert(1)}")
    html = logic.map_html(database.get_all_reports())
    assert "${alert" not in html
    assert "&#36;{alert(1)}" in html
