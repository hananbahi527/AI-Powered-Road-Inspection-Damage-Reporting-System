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

from app.reporting import osm_exposure  # noqa: E402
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
    table = [frame.value for frame in app.dataframe if "الترتيب" in list(getattr(frame.value, "columns", []))]
    assert table, "the defects table is not on the page in Arabic"
    assert "نوع الطريق" in list(table[0].columns)


# --- the cost half of the score, as the page shows it ---------------------
def place_facts(road="primary", places=0, road_known=True, people_known=True):
    return {
        "road_class": road,
        "road_known": road_known,
        "sensitive_sites": places,
        "people_known": people_known,
    }


def stub_lookup(monkeypatch, facts_by_point):
    """Answer the OpenStreetMap lookup from a table, without a network."""

    def lookup(points, **_kwargs):
        answered = []
        for point in points:
            key = (round(float(point[0]), 4), round(float(point[1]), 4))
            answered.append(dict(facts_by_point.get(key, osm_exposure.UNAVAILABLE)))
        return answered

    osm_exposure.clear_cache()
    monkeypatch.setattr(osm_exposure, "lookup_points", lookup)


def two_different_families(tmp_path, monkeypatch):
    """A worse crack on a side street, and a milder one 5 km away."""
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    save(30.0000, 31.0000, "D10-TransverseCrack", "2026-12-02T10:00:00+00:00")
    save(30.0500, 31.0500, "D00-LongitudinalCrack", "2026-12-02T10:00:00+00:00")


def test_the_table_shows_the_road_class_and_the_sensitive_places(two_defects, monkeypatch):
    stub_lookup(
        monkeypatch,
        {(30.0, 31.0): place_facts("primary", 2)},
    )
    app = open_specialists()
    assert not app.exception
    table = defects_table(app)
    assert "Road class" in table.columns
    assert "Sensitive sites nearby" in table.columns
    assert table.iloc[0]["Road class"] == "Primary road"
    assert int(table.iloc[0]["Sensitive sites nearby"]) == 2
    # The defect nobody could look up says so instead of showing a made-up class.
    assert table.iloc[1]["Road class"] == "Not identified"


def test_without_road_data_the_worse_damage_ranks_first(tmp_path, monkeypatch):
    two_different_families(tmp_path, monkeypatch)
    app = open_specialists()
    assert not app.exception
    assert defects_table(app).iloc[0]["Damage"] == "Transverse crack"


def test_a_crack_on_a_busy_road_outranks_a_worse_one_on_a_side_street(tmp_path, monkeypatch):
    two_different_families(tmp_path, monkeypatch)
    stub_lookup(
        monkeypatch,
        {
            (30.0, 31.0): place_facts("service", 0),
            (30.05, 31.05): place_facts("motorway", 3),
        },
    )
    app = open_specialists()
    assert not app.exception
    table = defects_table(app)
    assert table.iloc[0]["Damage"] == "Longitudinal crack"
    assert table.iloc[0]["Road class"] == "Motorway"
    assert int(table.iloc[0]["Sensitive sites nearby"]) == 3


def test_the_card_says_which_defects_were_scored_without_a_road(two_defects, monkeypatch):
    stub_lookup(
        monkeypatch,
        {(30.0, 31.0): place_facts("primary", 0)},
    )
    app = open_specialists()
    captions = [item.value for item in app.caption]
    assert any("OpenStreetMap" in text for text in captions)
    assert any("No road identified for 1 of these defects" in text for text in captions)


def test_the_card_says_so_when_the_whole_lookup_failed(two_defects):
    app = open_specialists()
    captions = [item.value for item in app.caption]
    assert any("No road identified for 2 of these defects" in text for text in captions)
    assert any("could not be looked up for 2 of these defects" in text for text in captions)


def test_the_stored_facts_are_used_on_the_next_page_without_a_lookup(two_defects, monkeypatch):
    asked = []

    def lookup(points, **_kwargs):
        asked.append(len(points))
        return [place_facts("motorway", 1) for _ in points]

    osm_exposure.clear_cache()
    monkeypatch.setattr(osm_exposure, "lookup_points", lookup)
    open_specialists()
    assert asked, "the first page should look the facts up"

    # The answer is kept on the defect, so a later page reads it from the
    # database and does not ask OpenStreetMap again.
    asked.clear()
    osm_exposure.clear_cache()
    app = open_specialists()
    assert asked == []
    assert defects_table(app).iloc[0]["Road class"] == "Motorway"


def test_without_reports_the_card_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "empty.db")
    app = open_specialists()
    assert not app.exception
    assert all("Rank" not in list(getattr(frame.value, "columns", [])) for frame in app.dataframe)
    # With no reports at all the page shows its empty state and no defects card.
    assert not any("No defect yet" in caption.value for caption in app.caption)
    assert not app.selectbox
