"""The defects card, driven through Streamlit's own test harness.

These tests do not need the model weights: they open the specialists page on a
temporary database and check that grouped defects show up and that a status
move really lands in storage.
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
        "bbox": {"x1": 1, "y1": 1, "x2": 50, "y2": 50},
    }


def save(lat: float, lon: float, name: str, timestamp: str) -> dict:
    return database.create_report(
        {
            "image_path": f"data/reports/images/{lat}-{lon}.jpg",
            "detections": [detection(name)],
            "latitude": lat,
            "longitude": lon,
            "is_duplicate": False,
            "timestamp": timestamp,
        }
    )


@pytest.fixture
def two_defects(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    first = save(30.0000, 31.0000, "D40-Pothole", "2026-12-01T10:00:00+00:00")
    save(30.00001, 31.0000, "D40-Pothole", "2026-12-02T10:00:00+00:00")
    save(30.0500, 31.0500, "D00-LongitudinalCrack", "2026-12-03T10:00:00+00:00")
    return first["defect_id"]


def open_specialists(lang: str = "en") -> AppTest:
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["specialists_unlocked"] = True
    app.session_state["language_choice"] = lang
    app.run()
    return app.switch_page(SPECIALISTS_PAGE).run()


def defects_table(app: AppTest):
    """The card's own table, found by its columns rather than by position."""
    for frame in app.dataframe:
        columns = list(getattr(frame.value, "columns", []))
        if "Rank" in columns:
            return frame.value
    raise AssertionError("the defects table is not on the page")


def test_the_card_lists_one_row_per_defect_with_its_report_count(two_defects):
    app = open_specialists()
    assert not app.exception
    table = defects_table(app)
    assert len(table) == 2
    assert int(table["Reports"].sum()) == 3


def test_a_defect_is_ranked_above_a_single_report_of_another_type(two_defects):
    app = open_specialists()
    labels = [expander.label for expander in app.expander]
    assert any("Pothole" in label and "2" in label for label in labels)
    assert any("Longitudinal crack" in label for label in labels)


def test_a_specialist_moves_a_defect_and_the_history_records_it(two_defects):
    app = open_specialists()
    # By the defect's own key, not by position: the card lists every defect and
    # the page carries the EN / عربي switch first.
    box = [item for item in app.selectbox if two_defects in (item.key or "")]
    assert box, f"no move box for {two_defects}: {[s.key for s in app.selectbox]}"
    box[0].select("verified").run()
    move = [
        item
        for item in app.button
        if item.label == "Save this move"
        and two_defects in str(getattr(item.proto, "form_id", ""))
    ]
    assert move, f"no move button for {two_defects}"
    move[0].click().run()

    assert not app.exception
    assert database.get_defect(two_defects)["status"] == "verified"
    history = [event["to_status"] for event in database.get_defect_events(two_defects)]
    assert history == ["new", "verified"]
    assert any("Verified" in message.value for message in app.success)


def test_a_closed_defect_shows_no_move_form(two_defects):
    database.apply_defect_transition(two_defects, "verified")
    database.apply_defect_transition(two_defects, "rejected")

    app = open_specialists()
    assert not app.exception
    labels = [expander.label for expander in app.expander]
    assert any("Rejected" in label for label in labels)
    # Only the defect that is still open keeps a move form.
    assert len(app.selectbox) == 1


def test_the_card_renders_in_arabic_too(two_defects):
    app = open_specialists(lang="ar")
    assert not app.exception
    labels = [expander.label for expander in app.expander]
    assert any("حفرة" in label for label in labels)


def test_without_reports_the_card_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "empty.db")
    app = open_specialists()
    assert not app.exception
    assert all("Rank" not in list(getattr(frame.value, "columns", [])) for frame in app.dataframe)
    # With no reports at all the page shows its empty state and no defects card.
    assert not any("No defect yet" in caption.value for caption in app.caption)
    assert not app.selectbox
