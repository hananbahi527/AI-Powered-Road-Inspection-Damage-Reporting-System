"""The citizen's lookup: a number in, the state of that repair out."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

from app.reporting import logic, track  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def save(db, lat=30.0444, lon=31.2357, name="D40-Pothole", comment=None, when=None):
    payload = {
        "image_path": f"data/reports/images/{lat}-{lon}.jpg",
        "detections": [detection(name)],
        "latitude": lat,
        "longitude": lon,
        "is_duplicate": False,
        "comment": comment,
    }
    if when:
        payload["timestamp"] = when
    return database.create_report(payload, db_path=db)


# --- reading the number ---------------------------------------------------
@pytest.mark.parametrize(
    "typed, expected",
    [
        ("MTB-0007", 7),
        ("mtb 7", 7),
        ("  MTB-0007  ", 7),
        ("#12", 12),
        ("12", 12),
        ("٣", 3),
        ("MTB-0000", None),
        ("", None),
        (None, None),
        ("my report", None),
    ],
)
def test_the_number_is_read_the_way_a_citizen_types_it(typed, expected):
    assert track.parse_report_number(typed) == expected


# --- finding the report ---------------------------------------------------
def test_a_report_is_found_by_its_short_number(tmp_path):
    db = tmp_path / "matab.db"
    first = save(db)
    second = save(db, lat=31.2, lon=29.9)
    reports = [logic.normalize_report(row) for row in database.get_all_reports(db)]

    found = track.find_report(reports, int(second["report_no"]))

    assert found is not None
    assert found["report_id"] == second["report_id"]
    assert first["report_no"] != second["report_no"]


def test_an_unknown_number_finds_nothing():
    assert track.find_report([], 7) is None
    assert track.find_report([{"report_no": 3}], 7) is None


# --- what the page says ---------------------------------------------------
def test_a_report_no_specialist_has_touched_is_waiting():
    assert track.status_of(None) == "waiting"
    assert track.status_of({"status": "assigned"}) == "assigned"
    assert track.status_of({"status": "nonsense"}) == "waiting"


def test_the_family_of_a_report_is_the_family_the_specialists_group_by():
    report = {"detections": [detection("D40-Pothole")]}
    assert track.family_of(report) == "D40"
    assert track.family_of({"detections": []}) is None


def test_the_history_keeps_the_moves_in_order_and_drops_empty_rows():
    events = [
        {"from_status": None, "to_status": "new", "at": "2026-12-01T10:00:00+00:00"},
        {"from_status": "new", "to_status": "verified", "at": "2026-12-02T10:00:00+00:00"},
        {"from_status": "verified", "to_status": "", "at": "2026-12-03T10:00:00+00:00"},
        "not a row",
    ]

    rows = track.timeline(events)

    assert [row["to"] for row in rows] == ["new", "verified"]
    assert rows[1]["from"] == "new"


def test_the_place_and_its_map_link_come_from_the_coordinates():
    report = {"latitude": 30.0444, "longitude": 31.2357}
    assert track.place_text(report) == "30.04440, 31.23570"
    assert "30.04440,31.23570" in track.maps_url(report)
    assert track.maps_url({"latitude": None, "longitude": None}) is None
    assert track.place_text({}) == "—"


# --- the page -------------------------------------------------------------
def open_track(tmp_path, monkeypatch) -> AppTest:
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["language_choice"] = "en"
    app.session_state["page_choice"] = "track"
    app.run()
    return app


def look_up(app: AppTest, typed: str) -> AppTest:
    app.text_input[0].set_value(typed)
    button = [item for item in app.button if item.label == "Show my report"][0]
    button.click().run()
    return app


def test_the_page_asks_for_the_number_and_nothing_else(tmp_path, monkeypatch):
    app = open_track(tmp_path, monkeypatch)

    assert not app.exception
    assert app.title[0].value == "Track your report"
    assert app.text_input[0].label == "Report number"


def test_a_citizen_sees_where_their_report_stands(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    db = tmp_path / "matab.db"
    report = save(db, comment="deep hole by the school")
    defect_id = database.get_report(report["report_id"], db_path=db)["defect_id"]
    database.apply_defect_transition(defect_id, "verified", db_path=db)
    database.apply_defect_transition(defect_id, "assigned", db_path=db)

    app = open_track(tmp_path, monkeypatch)
    look_up(app, f"MTB-{int(report['report_no']):04d}")

    assert not app.exception
    text = " ".join(str(item.value) for item in app.markdown)
    assert f"MTB-{int(report['report_no']):04d}" in text
    assert "Assigned to maintenance" in text
    assert "deep hole by the school" in text
    assert "Pothole" in text
    # the history table names the moves the specialist made
    history = " ".join(str(frame.value) for frame in app.dataframe)
    assert "Verified" in history
    assert "Assigned to maintenance" in history


def test_a_report_nobody_has_picked_up_says_it_is_waiting(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    db = tmp_path / "matab.db"
    # no known damage family, so no defect was created for it
    report = save(db, name="")

    app = open_track(tmp_path, monkeypatch)
    look_up(app, str(report["report_no"]))

    assert not app.exception
    assert any("Waiting for a specialist" in str(item.value) for item in app.markdown)


def test_an_unknown_number_says_so_and_shows_nothing_else(tmp_path, monkeypatch):
    app = open_track(tmp_path, monkeypatch)

    look_up(app, "MTB-0404")

    assert not app.exception
    assert any("MTB-0404" in str(item.value) for item in app.warning)
    assert not any("What was found" in str(item.value) for item in app.markdown)


def test_a_number_that_is_not_a_number_is_refused(tmp_path, monkeypatch):
    app = open_track(tmp_path, monkeypatch)

    look_up(app, "my report")

    assert not app.exception
    assert app.error


def test_the_page_speaks_arabic_too(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["language_choice"] = "ar"
    app.session_state["page_choice"] = "track"
    app.run()

    assert not app.exception
    assert app.text_input[0].label == "رقم البلاغ"
