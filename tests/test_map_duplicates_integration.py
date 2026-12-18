"""Stored reports through the dashboard's duplicate check and map.

Most tests call the app/reporting/logic.py functions that app.py uses, on the
real SQLite storage. The two ``test_app_...`` tests run app.py itself through
Streamlit's test harness. They start from a finished detection result, so they
need no model weights; the YOLO model is not part of these tests.
"""

import hashlib
import io
from pathlib import Path

import folium
import pytest
from folium.plugins import MarkerCluster
from PIL import Image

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


def spy(monkeypatch, module, name):
    """Record every result of a module's function while still running it."""
    results = []
    real = getattr(module, name)

    def recorder(*args, **kwargs):
        results.append(real(*args, **kwargs))
        return results[-1]

    monkeypatch.setattr(module, name, recorder)
    return results


@pytest.fixture
def open_app(monkeypatch, tmp_path):
    """Start app.py on the temporary database, with outside notifications off."""
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("MATAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MATAB_CHANNEL_TELEGRAM", "0")
    monkeypatch.setenv("MATAB_CHANNEL_EMAIL", "0")

    def start(**session_state):
        app_file = Path(__file__).resolve().parent.parent / "app.py"
        app = testing.AppTest.from_file(str(app_file), default_timeout=60)
        for key, value in session_state.items():
            app.session_state[key] = value
        app.run()
        assert not app.exception
        return app

    return start


def test_app_submission_checks_stored_reports_with_the_shared_rule(
    monkeypatch, tmp_path, open_app
):
    save(report_id="stored")
    rule_results = spy(monkeypatch, duplicates, "find_possible_duplicates")
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "gray").save(buffer, "JPEG")
    photo = buffer.getvalue()
    source = tmp_path / "road.jpg"
    source.write_bytes(photo)

    # The app reuses a detection that belongs to the uploaded photo.
    app = open_app(
        detection={
            "digest": hashlib.sha256(photo).hexdigest(),
            "payload": {
                "image_width": 40,
                "image_height": 30,
                "detections": report()["detections"],
            },
            "annotated": None,
            "source": str(source),
            "name": "road.jpg",
        },
        picked_point=(30.0445, 31.2357),
    )
    app.file_uploader[0].set_value(("road.jpg", photo, "image/jpeg")).run()
    next(item for item in app.button if item.label == t("report.submit", "en")).click().run()
    assert not app.exception

    assert [[match["report_id"] for match in result] for result in rule_results] == [["stored"]]
    assert any("stored" in item.value for item in app.warning)
    flags = {row["report_id"]: row["is_duplicate"] for row in database.get_all_reports()}
    assert len(flags) == 2
    assert flags.pop("stored") is False
    assert list(flags.values()) == [True]


def test_app_specialists_page_draws_stored_reports_with_the_shared_map(monkeypatch, open_app):
    save(latitude=30.0444, longitude=31.2357)
    save(latitude=27.18, longitude=31.18)
    maps = spy(monkeypatch, map_view, "build_damage_map")

    open_app(specialists_unlocked=True, page_choice="specialists")

    assert len(maps) == 1
    assert sorted(marker.location for marker in markers(maps[0])) == [
        [27.18, 31.18],
        [30.0444, 31.2357],
    ]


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


def test_the_dashboard_map_groups_its_markers_in_a_cluster():
    save(latitude=30.0444, longitude=31.2357)
    save(latitude=30.0445, longitude=31.2357)
    damage_map = logic.build_damage_map(database.get_all_reports())
    clusters = [c for c in damage_map._children.values() if isinstance(c, MarkerCluster)]
    assert len(clusters) == 1
    assert len(markers(clusters[0])) == 2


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


@pytest.mark.parametrize("lang,direction", [("en", "ltr"), ("ar", "rtl")])
def test_the_popup_shows_flag_and_comment_in_the_page_language_and_direction(lang, direction):
    save(is_duplicate=True, comment="Near the <b>school</b>")
    html = logic.map_html(database.get_all_reports(), lang)
    assert t("map.popup.duplicate", lang) in html
    assert f'<div dir="{direction}"' in html
    assert "Near the &lt;b&gt;school&lt;/b&gt;" in html


def test_a_comment_cannot_run_javascript_in_the_specialists_browser():
    save(comment="${alert(1)}")
    html = logic.map_html(database.get_all_reports())
    assert "${alert" not in html
    assert "&#36;{alert(1)}" in html
