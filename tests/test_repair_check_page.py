"""Proof of repair on both pages: the citizen's question, the specialists' record.

The citizen side is the gate: the question only appears once a repair is marked
fixed, the two buttons record the answer against the defect, and the same
number is never asked twice. The specialists' side is the record: every defect
says whether the fix was confirmed, disputed, or not yet checked.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS_PAGE = "views/specialists.py"


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def save(db, *, lat=30.0444, lon=31.2357, name="D40-Pothole", comment=None):
    return database.create_report(
        {
            "image_path": f"data/reports/images/{lat}-{lon}.jpg",
            "detections": [detection(name)],
            "latitude": lat,
            "longitude": lon,
            "is_duplicate": False,
            "comment": comment,
        },
        db_path=db,
    )


def mark_fixed(db, defect_id: str) -> dict:
    database.apply_defect_transition(defect_id, "verified", db_path=db)
    database.apply_defect_transition(defect_id, "assigned", db_path=db)
    return database.apply_defect_transition(
        defect_id, "fixed", evidence_path="data/reports/repair/after-1.jpg", db_path=db
    )


def open_citizen(tmp_path, monkeypatch, lang: str = "en") -> AppTest:
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["language_choice"] = lang
    app.run()
    return app


def look_up(app: AppTest, typed: str, label: str = "Show my report") -> AppTest:
    app.text_input[0].set_value(typed)
    [item for item in app.button if item.label == label][0].click().run()
    return app


def labels(app: AppTest) -> list[str]:
    return [item.label for item in app.button]


def page_text(app: AppTest) -> str:
    return " ".join(str(item.value) for item in app.markdown)


def open_specialists(monkeypatch, tmp_path, lang: str = "en") -> AppTest:
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["specialists_unlocked"] = True
    app.session_state["language_choice"] = lang
    app.run()
    return app.switch_page(SPECIALISTS_PAGE).run()


def defects_table(app: AppTest):
    """The defects card's own table, found by its first column in either language."""
    for frame in app.dataframe:
        columns = list(getattr(frame.value, "columns", []))
        if "Rank" in columns or "الترتيب" in columns:
            return frame.value
    raise AssertionError("the defects table is not on the page")


@pytest.fixture
def fixed_report(tmp_path):
    db = tmp_path / "matab.db"
    report = save(db, comment="deep hole by the school")
    mark_fixed(db, report["defect_id"])
    return db, report


# --- the citizen side -----------------------------------------------------
def test_a_fixed_defect_asks_whether_the_repair_held(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    app = open_citizen(tmp_path, monkeypatch)

    look_up(app, f"MTB-{int(report['report_no']):04d}")

    assert not app.exception
    assert "Did the repair hold?" in page_text(app)
    assert "Yes, it is fixed" in labels(app)
    assert "No, still broken" in labels(app)


def test_confirming_the_fix_closes_the_defect_and_keeps_the_answer(
    tmp_path, monkeypatch, fixed_report
):
    db, report = fixed_report
    app = open_citizen(tmp_path, monkeypatch)
    look_up(app, f"MTB-{int(report['report_no']):04d}")

    [item for item in app.button if item.label == "Yes, it is fixed"][0].click().run()

    assert not app.exception
    assert database.get_defect(report["defect_id"], db_path=db)["status"] == "confirmed"
    stored = database.get_repair_checks(report["defect_id"], db_path=db)
    assert [row["answer"] for row in stored] == ["confirmed"]
    assert "Your answer" in page_text(app)
    assert "Confirmed fixed" in page_text(app)
    # the question is gone once it has been answered
    assert "Yes, it is fixed" not in labels(app)


def test_saying_it_is_still_broken_reopens_the_defect(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    app = open_citizen(tmp_path, monkeypatch)
    look_up(app, f"MTB-{int(report['report_no']):04d}")

    [item for item in app.button if item.label == "No, still broken"][0].click().run()

    assert not app.exception
    assert database.get_defect(report["defect_id"], db_path=db)["status"] == "assigned"
    assert database.get_repair_checks(report["defect_id"], db_path=db)[0]["answer"] == "disputed"
    assert "Still broken" in page_text(app)
    assert "went back to the maintenance team" in page_text(app)
    assert "No, still broken" not in labels(app)


def test_nothing_is_asked_before_a_repair_is_marked_fixed(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    report = save(db)
    database.apply_defect_transition(report["defect_id"], "verified", db_path=db)
    database.apply_defect_transition(report["defect_id"], "assigned", db_path=db)

    app = open_citizen(tmp_path, monkeypatch)
    look_up(app, str(report["report_no"]))

    assert not app.exception
    assert "Did the repair hold?" not in page_text(app)
    assert "Yes, it is fixed" not in labels(app)


def test_a_number_that_already_answered_is_not_asked_again(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    database.add_repair_check(report["defect_id"], report["report_no"], "disputed", db_path=db)

    app = open_citizen(tmp_path, monkeypatch)
    look_up(app, str(report["report_no"]))

    assert not app.exception
    assert "You answered on" in page_text(app)
    assert "Yes, it is fixed" not in labels(app)


def test_the_question_speaks_arabic_too(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    app = open_citizen(tmp_path, monkeypatch, lang="ar")

    look_up(app, str(report["report_no"]), label="وريني بلاغي")

    assert not app.exception
    assert "الإصلاح صمد؟" in page_text(app)
    assert "أيوه، اتصلح" in labels(app)
    assert "لأ، لسه بايظ" in labels(app)


# --- the specialists' side ------------------------------------------------
def test_the_table_says_a_repair_is_not_checked_yet(tmp_path, monkeypatch, fixed_report):
    app = open_specialists(monkeypatch, tmp_path)

    assert not app.exception
    table = defects_table(app)
    assert "Citizen check" in list(table.columns)
    assert list(table["Citizen check"]) == ["Not checked yet"]


def test_the_specialists_see_a_disputed_repair(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    database.add_repair_check(report["defect_id"], report["report_no"], "disputed", db_path=db)

    app = open_specialists(monkeypatch, tmp_path)

    assert not app.exception
    table = defects_table(app)
    assert list(table["Citizen check"]) == ["Still broken"]
    captions = " ".join(str(item.value) for item in app.caption)
    assert "Citizen check: Still broken" in captions
    assert f"MTB-{int(report['report_no']):04d}" in captions


def test_the_specialists_see_a_confirmed_repair(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    database.add_repair_check(report["defect_id"], report["report_no"], "confirmed", db_path=db)

    app = open_specialists(monkeypatch, tmp_path)

    assert not app.exception
    assert list(defects_table(app)["Citizen check"]) == ["Confirmed fixed"]


def test_the_specialists_table_speaks_arabic(tmp_path, monkeypatch, fixed_report):
    db, report = fixed_report
    database.add_repair_check(report["defect_id"], report["report_no"], "disputed", db_path=db)

    app = open_specialists(monkeypatch, tmp_path, lang="ar")

    assert not app.exception
    table = defects_table(app)
    assert "تأكيد المواطن" in list(table.columns)
    assert list(table["تأكيد المواطن"]) == ["لسه بايظ"]
