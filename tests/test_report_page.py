"""The specialists' pages: one report with its analysis, and the areas card.

These run without the model weights: they open the specialists page on a
temporary database and check what a specialist sees and can do there.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS_PAGE = "views/specialists.py"


def detection(name: str) -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def save(lat, lon, name, timestamp, comment=None) -> dict:
    return database.create_report(
        {
            "image_path": f"data/reports/images/{lat}-{lon}.jpg",
            "detections": [detection(name)],
            "latitude": lat,
            "longitude": lon,
            "is_duplicate": False,
            "timestamp": timestamp,
            "comment": comment,
        }
    )


@pytest.fixture
def three_reports(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    first = save(30.0000, 31.0000, "D40-Pothole", "2026-12-01T10:00:00+00:00", "deep hole")
    second = save(30.00005, 31.0000, "D40-Pothole", "2026-12-02T10:00:00+00:00")
    third = save(31.0000, 30.0000, "D00-LongitudinalCrack", "2026-12-03T10:00:00+00:00")
    return first, second, third


def picked(widget_key: str, row: int) -> dict:
    """The state a selectable dataframe reports once a specialist ticks a row."""
    return {widget_key: {"selection": {"rows": [row], "columns": [], "cells": []}}}


def label_of(report: dict) -> str:
    return f"MTB-{int(report['report_no']):04d}"


def title_text(app: AppTest) -> str:
    return " ".join(str(item.value) for item in app.title)


def open_specialists(open_report: str | None = None, **state) -> AppTest:
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["specialists_unlocked"] = True
    app.session_state["language_choice"] = "en"
    if open_report:
        app.session_state["open_report"] = open_report
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    return app.switch_page(SPECIALISTS_PAGE).run()


def button(app: AppTest, label: str):
    matches = [item for item in app.button if item.label == label]
    assert matches, f"button {label!r} not found in {[b.label for b in app.button]}"
    return matches[0]


def test_the_report_page_shows_the_analysis_the_citizen_never_sees(three_reports):
    first, _, _ = three_reports
    app = open_specialists(first["report_id"])
    assert not app.exception
    assert app.title[0].value.startswith("Report ")
    assert any("top confidence" in item.value for item in app.markdown)
    assert any("D40-Pothole" in item.value for item in app.markdown)
    assert any("deep hole" in caption.value for caption in app.caption)


def test_the_report_page_offers_the_defect_actions(three_reports):
    first, _, _ = three_reports
    app = open_specialists(first["report_id"])
    labels = [item.label for item in app.button]
    assert "Back to all reports" in labels
    assert "Save this move" in labels
    # nothing has happened to this defect yet, so there is nothing to undo
    assert "Undo this move" not in labels
    assert any("No move yet" in caption.value for caption in app.caption)
    # the defect's own move form is there, with the next statuses
    assert app.selectbox[0].options == ["Verified", "Rejected"]


def test_the_back_button_returns_to_the_list(three_reports):
    first, _, _ = three_reports
    app = open_specialists(first["report_id"])
    button(app, "Back to all reports").click()
    app.run()
    assert not app.exception
    assert not app.session_state.get("open_report")
    assert app.metric[0].value == "3"


def test_undo_from_the_report_page_puts_the_status_back(three_reports):
    first, _, _ = three_reports
    database.apply_defect_transition(first["defect_id"], "verified", note="looked")

    app = open_specialists(first["report_id"])
    button(app, "Undo this move").click()
    app.run()

    assert not app.exception
    assert database.get_defect(first["defect_id"])["status"] == "new"


def test_a_report_without_known_damage_says_it_has_no_defect(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    saved = database.create_report(
        {
            "image_path": "data/reports/images/none.jpg",
            "detections": [],
            "latitude": 30.0,
            "longitude": 31.0,
            "is_duplicate": False,
            "timestamp": "2026-12-04T10:00:00+00:00",
        }
    )
    app = open_specialists(saved["report_id"])
    assert not app.exception
    assert any("not grouped into a defect" in item.value for item in app.markdown)


def test_the_areas_card_groups_reports_on_one_corner(three_reports):
    app = open_specialists()
    assert not app.exception
    labels = [expander.label for expander in app.expander]
    assert any(label.startswith("Area 1") for label in labels), labels
    areas = [frame.value for frame in app.dataframe if "Open defects" in list(getattr(frame.value, "columns", []))]
    assert areas and len(areas[0]) == 1


def test_one_click_verifies_every_defect_in_an_area(three_reports):
    first, second, third = three_reports
    app = open_specialists()
    button(app, "Verify every new defect here").click()
    app.run()

    assert not app.exception
    assert database.get_defect(first["defect_id"])["status"] == "verified"
    assert database.get_defect(third["defect_id"])["status"] == "new", (
        "only the area that was clicked moves"
    )


def test_the_storage_card_says_where_reports_are_kept(three_reports, monkeypatch):
    monkeypatch.delenv("MATAB_DATABASE_URL", raising=False)
    app = open_specialists()
    assert any("cleared whenever the app restarts" in caption.value for caption in app.caption)


def test_the_page_does_not_claim_remote_reports_are_cleared(three_reports, monkeypatch):
    """With a remote database the old "temporary store" banner would be a lie."""
    monkeypatch.setattr(database, "storage_backend", lambda: "postgres")
    app = open_specialists()
    assert not app.exception, [str(item.value) for item in app.exception]
    captions = " ".join(caption.value for caption in app.caption)
    assert "temporary store" not in captions
    assert "cleared when the app restarts" not in captions


def test_a_row_picked_in_all_reports_opens_that_report(three_reports):
    """The table shows MTB-0007; picking a row must open that report anyway."""
    first, second, third = three_reports
    app = open_specialists(**picked("reports-table", 0))
    assert not app.exception, [str(item.value) for item in app.exception]
    assert label_of(third) in title_text(app), title_text(app)
    button(app, "Back to all reports")
    assert app.session_state["open_report"] == third["report_id"]


def test_the_row_picked_is_the_report_opened(three_reports):
    first, second, third = three_reports
    app = open_specialists(**picked("reports-table", 2))
    assert not app.exception, [str(item.value) for item in app.exception]
    assert label_of(first) in title_text(app), title_text(app)


def test_a_row_picked_in_an_area_opens_that_report(three_reports):
    first, second, third = three_reports
    area_ids = sorted([first["report_id"], second["report_id"]])
    app = open_specialists(**picked(f"cluster-table-{area_ids[0][:8]}", 1))
    assert not app.exception, [str(item.value) for item in app.exception]
    expected = first if first["report_id"] == area_ids[1] else second
    assert label_of(expected) in title_text(app), title_text(app)


def test_back_from_a_report_leaves_the_list_on_screen(three_reports):
    """Coming back must not reopen the report the tick is still sitting on."""
    first, second, third = three_reports
    app = open_specialists(**picked("reports-table", 0))
    button(app, "Back to all reports").click().run()
    assert not app.exception, [str(item.value) for item in app.exception]
    assert "Specialists" in title_text(app), title_text(app)
    assert "open_report" not in app.session_state
