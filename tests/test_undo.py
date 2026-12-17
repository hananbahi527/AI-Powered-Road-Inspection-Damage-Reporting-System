"""Undoing a status move: the defect goes back, the history keeps both moves."""

from __future__ import annotations

import pytest

import database


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


@pytest.fixture
def defect(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)
    saved = database.create_report(
        {
            "image_path": "data/reports/images/road.jpg",
            "detections": [detection()],
            "latitude": 30.0,
            "longitude": 31.0,
            "is_duplicate": False,
        },
        db_path=db,
    )
    return saved["defect_id"]


def test_undo_puts_the_status_back_and_records_the_undo(defect):
    database.apply_defect_transition(defect, "verified", note="looked at it")
    restored = database.undo_last_defect_event(defect)

    assert restored["status"] == "new"
    events = database.get_defect_events(defect)
    assert [event["to_status"] for event in events] == ["new", "verified", "new"]
    assert events[-1]["note"].startswith("undo of ")
    assert events[-1]["actor"] == "specialist"


def test_the_undo_does_not_delete_the_move_it_undid(defect):
    database.apply_defect_transition(defect, "verified", note="looked at it")
    database.undo_last_defect_event(defect)
    notes = [event["note"] for event in database.get_defect_events(defect)]
    assert "looked at it" in notes


def test_a_second_undo_is_refused(defect):
    database.apply_defect_transition(defect, "verified")
    database.undo_last_defect_event(defect)
    with pytest.raises(database.NothingToUndo) as error:
        database.undo_last_defect_event(defect)
    assert error.value.reason == "undo_of_undo"


def test_a_new_defect_has_nothing_to_undo(defect):
    with pytest.raises(database.NothingToUndo) as error:
        database.undo_last_defect_event(defect)
    assert error.value.reason == "nothing_to_undo"


def test_only_the_last_move_is_undone(defect):
    database.apply_defect_transition(defect, "verified")
    database.apply_defect_transition(defect, "assigned", note="crew 4")
    restored = database.undo_last_defect_event(defect)
    assert restored["status"] == "verified"
    assert [event["to_status"] for event in database.get_defect_events(defect)][-1] == "verified"


def test_undo_restores_the_repair_photo_that_was_in_force_before(defect, tmp_path):
    photo = tmp_path / "after.jpg"
    photo.write_bytes(b"after photo")
    database.apply_defect_transition(defect, "verified")
    database.apply_defect_transition(defect, "assigned")
    database.apply_defect_transition(defect, "fixed", evidence_path=str(photo))

    restored = database.undo_last_defect_event(defect)
    assert restored["status"] == "assigned"
    assert restored["evidence_path"] is None, "the photo came with the move that was undone"


def test_undo_can_be_done_by_hand_after_a_wrong_undo(defect):
    database.apply_defect_transition(defect, "verified")
    database.undo_last_defect_event(defect)
    database.apply_defect_transition(defect, "verified", note="again")
    assert database.get_defect(defect)["status"] == "verified"
    assert database.undo_last_defect_event(defect)["status"] == "new"


def test_undo_of_an_unknown_defect_raises(defect):
    with pytest.raises(database.DefectNotFoundError):
        database.undo_last_defect_event("no-such-defect")
