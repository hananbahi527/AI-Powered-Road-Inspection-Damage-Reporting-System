"""Tests for defect storage: migration, grouping at save time, status history."""

from __future__ import annotations

import json
import sqlite3

import pytest

import database
from app.reports import defects


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def save(db, *, lat=30.0000, lon=31.0000, names=("D40-Pothole",), timestamp=None):
    payload = {
        "image_path": f"data/reports/images/{lat}-{lon}.jpg",
        "detections": [detection(name) for name in names],
        "latitude": lat,
        "longitude": lon,
        "is_duplicate": False,
    }
    if timestamp:
        payload["timestamp"] = timestamp
    return database.create_report(payload, db_path=db)


# --- migration -----------------------------------------------------------
def _legacy_database(path) -> None:
    """The schema as it was before defects existed: reports, no defect_id."""
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE reports (
            report_id TEXT PRIMARY KEY,
            image_path TEXT NOT NULL,
            detections TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            timestamp TEXT NOT NULL,
            is_duplicate INTEGER NOT NULL
        )"""
    )
    rows = [
        ("old-1", "a.jpg", json.dumps([detection()]), 30.0000, 31.0000, "2026-12-01T10:00:00+00:00", 0),
        ("old-2", "b.jpg", json.dumps([detection()]), 30.0000, 31.0000, "2026-12-02T10:00:00+00:00", 1),
        ("old-3", "c.jpg", json.dumps([detection("D00-LongitudinalCrack")]), 30.0500, 31.0500, "2026-12-03T10:00:00+00:00", 0),
    ]
    connection.executemany(
        "INSERT INTO reports (report_id, image_path, detections, latitude, longitude, timestamp, is_duplicate) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    connection.commit()
    connection.close()


def test_an_old_database_gains_the_column_and_keeps_its_reports(tmp_path):
    db = tmp_path / "matab.db"
    _legacy_database(db)

    database.init_db(db)

    reports = database.get_all_reports(db)
    assert len(reports) == 3
    assert all("defect_id" in row for row in reports)
    assert all("comment" in row for row in reports)


def test_old_reports_are_grouped_by_the_backfill(tmp_path):
    db = tmp_path / "matab.db"
    _legacy_database(db)

    database.init_db(db)

    rows = {row["report_id"]: row for row in database.get_all_reports(db)}
    assert rows["old-1"]["defect_id"] == rows["old-2"]["defect_id"]  # same spot, same family
    assert rows["old-3"]["defect_id"] not in (None, rows["old-1"]["defect_id"])
    assert len(database.get_defects(db)) == 2


def test_running_init_twice_does_not_duplicate_defects(tmp_path):
    db = tmp_path / "matab.db"
    _legacy_database(db)
    database.init_db(db)
    before = database.get_defects(db)
    database.init_db(db)
    assert database.get_defects(db) == before


# --- grouping at save time ----------------------------------------------
def test_two_photos_of_one_pothole_are_one_defect_with_two_reports(tmp_path):
    db = tmp_path / "matab.db"
    first = save(db, timestamp="2026-12-01T10:00:00+00:00")
    second = save(db, lat=30.00001, timestamp="2026-12-02T10:00:00+00:00")

    assert first["defect_id"] == second["defect_id"]
    stored = database.get_defects(db)
    assert len(stored) == 1
    assert stored[0]["report_count"] == 2
    assert stored[0]["status"] == "new"
    assert stored[0]["first_report_at"] == "2026-12-01T10:00:00+00:00"


def test_a_different_kind_of_damage_at_the_same_spot_is_a_second_defect(tmp_path):
    db = tmp_path / "matab.db"
    save(db)
    save(db, names=("D00-LongitudinalCrack",))
    assert len(database.get_defects(db)) == 2


def test_a_report_with_no_damage_has_no_defect(tmp_path):
    db = tmp_path / "matab.db"
    saved = save(db, names=())
    assert saved["defect_id"] is None
    assert database.get_defects(db) == []


def test_a_closed_defect_does_not_swallow_a_new_report(tmp_path):
    db = tmp_path / "matab.db"
    first = save(db)
    database.apply_defect_transition(first["defect_id"], "verified", db_path=db)
    database.apply_defect_transition(first["defect_id"], "rejected", db_path=db)

    second = save(db, lat=30.00001)
    assert second["defect_id"] != first["defect_id"]
    assert len(database.get_defects(db)) == 2


# --- lifecycle storage ---------------------------------------------------
def test_a_status_move_is_stored_and_written_to_the_history(tmp_path):
    db = tmp_path / "matab.db"
    saved = save(db)
    defect_id = saved["defect_id"]

    moved = database.apply_defect_transition(defect_id, "verified", note="seen on site", db_path=db)
    assert moved["status"] == "verified"

    events = database.get_defect_events(defect_id, db_path=db)
    assert [event["to_status"] for event in events] == ["new", "verified"]
    assert events[0]["actor"] == "system"
    assert events[1]["from_status"] == "new"
    assert events[1]["note"] == "seen on site"


def test_a_repair_needs_a_photo_and_the_photo_is_kept(tmp_path):
    db = tmp_path / "matab.db"
    defect_id = save(db)["defect_id"]
    database.apply_defect_transition(defect_id, "verified", db_path=db)
    database.apply_defect_transition(defect_id, "assigned", db_path=db)

    with pytest.raises(defects.TransitionError):
        database.apply_defect_transition(defect_id, "fixed", db_path=db)

    fixed = database.apply_defect_transition(
        defect_id, "fixed", evidence_path="data/reports/repair/after.jpg", note="filled", db_path=db
    )
    assert fixed["status"] == "fixed"
    assert fixed["evidence_path"] == "data/reports/repair/after.jpg"

    confirmed = database.apply_defect_transition(defect_id, "confirmed", note="checked", db_path=db)
    assert confirmed["status"] == "confirmed"
    assert confirmed["evidence_path"] == "data/reports/repair/after.jpg"


def test_an_impossible_move_writes_nothing(tmp_path):
    db = tmp_path / "matab.db"
    defect_id = save(db)["defect_id"]
    with pytest.raises(defects.TransitionError):
        database.apply_defect_transition(defect_id, "confirmed", db_path=db)
    assert database.get_defect(defect_id, db_path=db)["status"] == "new"
    assert len(database.get_defect_events(defect_id, db_path=db)) == 1


def test_an_unknown_defect_is_refused(tmp_path):
    db = tmp_path / "matab.db"
    with pytest.raises(database.DefectNotFoundError):
        database.apply_defect_transition("no-such-defect", "verified", db_path=db)


def test_get_defect_returns_none_for_an_unknown_id(tmp_path):
    db = tmp_path / "matab.db"
    assert database.get_defect("no-such-defect", db_path=db) is None
