"""Proof of repair: who may answer, what each answer does, and what is stored.

Two halves, tested separately: the rules in ``app/reports/repair_check.py``
(no database, no browser) and the write path in ``database.py`` that records an
answer and moves the defect with it.
"""

from __future__ import annotations

from datetime import datetime

import pytest

import database
from app.reports import repair_check


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def save(db, *, lat=30.0000, lon=31.0000, name="D40-Pothole", when=None):
    payload = {
        "image_path": f"data/reports/images/{lat}-{lon}.jpg",
        "detections": [detection(name)],
        "latitude": lat,
        "longitude": lon,
        "is_duplicate": False,
    }
    if when:
        payload["timestamp"] = when
    return database.create_report(payload, db_path=db)


def mark_fixed(db, defect_id: str) -> dict:
    """Walk a fresh defect to ``fixed`` the way a specialist would."""
    database.apply_defect_transition(defect_id, "verified", db_path=db)
    database.apply_defect_transition(defect_id, "assigned", db_path=db)
    return database.apply_defect_transition(
        defect_id, "fixed", evidence_path="data/reports/repair/after-1.jpg", db_path=db
    )


def check(report_no: int, answer: str, at: str = "2026-12-17T10:00:00+00:00") -> dict:
    return {
        "check_id": f"check-{report_no}-{answer}",
        "defect_id": "d-1",
        "report_no": report_no,
        "answer": answer,
        "at": at,
    }


# --- the question ---------------------------------------------------------
@pytest.mark.parametrize("status", ["new", "verified", "assigned", "confirmed", "rejected"])
def test_nothing_is_asked_before_a_repair_is_marked_fixed(status):
    state = repair_check.question({"status": status}, 7, [])
    assert state == {"state": "not_marked"}


def test_a_report_without_a_defect_is_never_asked():
    assert repair_check.question(None, 7, []) == {"state": "not_marked"}


def test_a_fixed_defect_asks_the_number_that_has_not_answered():
    assert repair_check.question({"status": "fixed"}, 7, []) == {"state": "ask"}


def test_an_answer_is_repeated_to_the_number_that_gave_it():
    state = repair_check.question({"status": "confirmed"}, 7, [check(7, "confirmed")])
    assert state["state"] == "answered"
    assert state["answer"] == "confirmed"
    assert state["at"] == "2026-12-17T10:00:00+00:00"


def test_another_numbers_answer_does_not_answer_for_this_one():
    # Report 8 has not answered; the question is still theirs to answer while
    # the defect is open for checking.
    assert repair_check.question({"status": "fixed"}, 8, [check(7, "confirmed")]) == {
        "state": "ask"
    }


def test_the_newest_answer_is_the_one_reported():
    rows = [check(7, "disputed", "2026-12-16T10:00:00+00:00"), check(7, "confirmed", "2026-12-17T10:00:00+00:00")]
    assert repair_check.latest(rows)["answer"] == "confirmed"


def test_rows_that_are_not_answers_are_ignored():
    rows = [{"answer": "maybe", "at": "2026-12-17T10:00:00+00:00"}, "not a row", None]
    assert repair_check.latest(rows) is None
    assert repair_check.by_report(rows, 7) is None


# --- the gate -------------------------------------------------------------
def test_each_answer_has_the_status_it_moves_to():
    assert repair_check.status_after("confirmed") == "confirmed"
    assert repair_check.status_after("disputed") == "assigned"
    with pytest.raises(repair_check.CheckError) as caught:
        repair_check.status_after("maybe")
    assert caught.value.reason == "unknown_answer"


def test_a_defect_nobody_fixed_cannot_be_confirmed():
    with pytest.raises(repair_check.CheckError) as caught:
        repair_check.check_answer({"status": "assigned"}, 7, [], "confirmed")
    assert caught.value.reason == "not_marked"


def test_a_number_cannot_answer_the_same_defect_twice():
    with pytest.raises(repair_check.CheckError) as caught:
        repair_check.check_answer(
            {"status": "fixed"}, 7, [check(7, "disputed")], "confirmed"
        )
    assert caught.value.reason == "already_answered"


def test_an_answer_needs_a_report_number():
    with pytest.raises(repair_check.CheckError) as caught:
        repair_check.check_answer({"status": "fixed"}, None, [], "confirmed")
    assert caught.value.reason == "no_report"


def test_the_answer_that_is_allowed_writes_nothing_and_says_nothing():
    assert repair_check.check_answer({"status": "fixed"}, 7, [], "disputed") is None


# --- storage --------------------------------------------------------------
@pytest.fixture
def fixed(tmp_path):
    db = tmp_path / "matab.db"
    report = save(db)
    defect = mark_fixed(db, report["defect_id"])
    return db, report, defect


def test_a_confirmed_fix_closes_the_defect_and_keeps_the_answer(fixed):
    db, report, defect = fixed

    result = database.add_repair_check(
        defect["defect_id"], report["report_no"], "confirmed", db_path=db
    )

    assert result["defect"]["status"] == "confirmed"
    stored = database.get_repair_checks(defect["defect_id"], db_path=db)
    assert len(stored) == 1
    assert stored[0]["answer"] == "confirmed"
    assert stored[0]["report_no"] == report["report_no"]
    # the answer carries its own timestamp, in UTC like every other stored time
    moment = datetime.fromisoformat(stored[0]["at"])
    assert moment.tzinfo is not None
    assert moment.utcoffset().total_seconds() == 0


def test_a_disputed_fix_reopens_the_defect(fixed):
    db, report, defect = fixed

    result = database.add_repair_check(
        defect["defect_id"], report["report_no"], "disputed", db_path=db
    )

    assert result["defect"]["status"] == "assigned"
    assert database.get_repair_checks(defect["defect_id"], db_path=db)[0]["answer"] == "disputed"


def test_the_citizens_answer_is_in_the_defects_history_as_theirs(fixed):
    db, report, defect = fixed

    database.add_repair_check(
        defect["defect_id"], report["report_no"], "disputed", db_path=db
    )

    last = database.get_defect_events(defect["defect_id"], db_path=db)[-1]
    assert last["from_status"] == "fixed"
    assert last["to_status"] == "assigned"
    assert last["actor"] == "citizen"


def test_the_same_number_cannot_answer_twice_and_nothing_more_is_written(fixed):
    db, report, defect = fixed
    database.add_repair_check(
        defect["defect_id"], report["report_no"], "disputed", db_path=db
    )

    with pytest.raises(repair_check.CheckError) as caught:
        database.add_repair_check(
            defect["defect_id"], report["report_no"], "confirmed", db_path=db
        )

    assert caught.value.reason == "already_answered"
    assert len(database.get_repair_checks(defect["defect_id"], db_path=db)) == 1
    assert database.get_defect(defect["defect_id"], db_path=db)["status"] == "assigned"


def test_a_defect_that_was_never_marked_fixed_cannot_be_confirmed(tmp_path):
    db = tmp_path / "matab.db"
    report = save(db)
    database.apply_defect_transition(report["defect_id"], "verified", db_path=db)

    with pytest.raises(repair_check.CheckError) as caught:
        database.add_repair_check(
            report["defect_id"], report["report_no"], "confirmed", db_path=db
        )

    assert caught.value.reason == "not_marked"
    assert database.get_repair_checks(report["defect_id"], db_path=db) == []
    assert database.get_defect(report["defect_id"], db_path=db)["status"] == "verified"


def test_an_unknown_defect_is_refused(tmp_path):
    db = tmp_path / "matab.db"
    database.init_db(db)
    with pytest.raises(database.DefectNotFoundError):
        database.add_repair_check("no-such-defect", 1, "confirmed", db_path=db)


def test_a_second_report_on_the_same_defect_can_answer_after_it_is_fixed_again(tmp_path):
    # The honest case for a per-number answer: report 1 says "still broken", a
    # crew goes back, the defect is marked fixed again, and report 2 - a second
    # person at the same spot - can confirm that second repair.
    db = tmp_path / "matab.db"
    first = save(db)
    second = save(db, lat=30.00002, lon=31.0)
    assert second["defect_id"] == first["defect_id"]
    defect_id = first["defect_id"]
    mark_fixed(db, defect_id)

    database.add_repair_check(defect_id, first["report_no"], "disputed", db_path=db)
    # the dispute put it back to "assigned", so a second repair goes straight
    # from there to "fixed" again
    database.apply_defect_transition(
        defect_id, "fixed", evidence_path="data/reports/repair/after-2.jpg", db_path=db
    )
    result = database.add_repair_check(
        defect_id, second["report_no"], "confirmed", db_path=db
    )

    assert result["defect"]["status"] == "confirmed"
    answers = {row["report_no"]: row["answer"] for row in database.get_repair_checks(defect_id, db_path=db)}
    assert answers == {first["report_no"]: "disputed", second["report_no"]: "confirmed"}
