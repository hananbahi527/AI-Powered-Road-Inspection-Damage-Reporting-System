"""The street and area a report is at, and the rules that keep them cheap.

The lookup itself is a third party, so every test here uses a fake opener: what
is being pinned down is the parsing, the cache, the fallback to coordinates,
and the promise that a table or an export never waits on OpenStreetMap.
"""

from __future__ import annotations

import json

import pytest

import database
from app.reporting import places, places_view

CAIRO = (30.0444, 31.2357)
# The suite refuses every network call by default (tests/conftest.py), so the
# tests that want a real lookup put this one back for their own duration.
REAL_LOOKUP = places.lookup

ANSWER = {
    "place_id": 1,
    "category": "highway",
    "type": "residential",
    "display_name": "El Gomhoria Street, Downtown, Cairo, Egypt",
    "address": {
        "road": "El Gomhoria Street",
        "suburb": "Downtown",
        "city": "Cairo",
        "country": "Egypt",
    },
}


class FakeResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = 200

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def fake_opener(payload=ANSWER, calls=None):
    def open_url(request, timeout=None):
        if calls is not None:
            calls.append(request.full_url)
        return FakeResponse(payload)

    return open_url


@pytest.fixture(autouse=True)
def fast_nominatim(monkeypatch):
    """Do not spend a real second per request inside a test run."""
    monkeypatch.setattr(places.osm_exposure, "_wait_for_nominatim", lambda: None)


def test_the_road_and_the_area_are_read_out_of_an_answer():
    place = places.parse_place(ANSWER)
    assert place == {
        "road": "El Gomhoria Street",
        "area": "Downtown",
        "text": "El Gomhoria Street, Downtown",
    }


def test_an_answer_with_no_address_falls_back_to_the_display_name():
    place = places.parse_place({"display_name": "Somewhere, Elsewhere, Egypt"})
    assert place["text"] == "Somewhere, Elsewhere"


def test_a_point_with_nothing_mapped_has_no_place():
    assert places.parse_place({"error": "Unable to geocode"}) is None
    assert places.parse_place({}) is None


def test_the_label_puts_the_place_beside_the_coordinates():
    place = {"en": {"text": "El Gomhoria Street, Downtown"}}
    assert places.label(place, "en", *CAIRO) == "El Gomhoria Street, Downtown · 30.04440, 31.23570"


def test_a_report_nobody_named_shows_its_coordinates_alone():
    assert places.label(None, "en", *CAIRO) == "30.04440, 31.23570"
    assert places.label({"at": "2026-12-17T10:00:00+00:00"}, "en", *CAIRO) == "30.04440, 31.23570"


def test_the_arabic_page_reads_the_arabic_name():
    place = {"en": {"text": "El Gomhoria Street"}, "ar": {"text": "شارع الجمهورية"}}
    assert places.label(place, "ar", *CAIRO).startswith("شارع الجمهورية")
    assert places.label(place, "en", *CAIRO).startswith("El Gomhoria Street")


def test_both_languages_come_back_from_one_point(monkeypatch):
    monkeypatch.setattr(places, "lookup", REAL_LOOKUP)
    calls: list[str] = []
    place = places.for_point(*CAIRO, opener=fake_opener(calls=calls))
    assert place is not None
    assert set(place) >= {"en", "ar"}
    assert len(calls) == 2
    assert "accept-language=en" in calls[0]
    assert "accept-language=ar" in calls[1]


def test_the_second_report_from_the_same_street_costs_nothing(monkeypatch):
    monkeypatch.setattr(places, "lookup", REAL_LOOKUP)
    calls: list[str] = []
    places.for_point(*CAIRO, opener=fake_opener(calls=calls))
    before = len(calls)
    places.for_point(CAIRO[0] + 0.00001, CAIRO[1] - 0.00001, opener=fake_opener(calls=calls))
    assert len(calls) == before


def test_a_refusal_is_no_place_rather_than_an_error(monkeypatch):
    monkeypatch.setattr(places, "lookup", REAL_LOOKUP)

    def refuse(*_args, **_kwargs):
        raise places.PlaceError("down")

    assert places.for_point(*CAIRO, opener=refuse) is None


def test_a_point_outside_the_world_is_not_looked_up():
    calls: list[str] = []
    assert places.for_point(91.0, 200.0, opener=fake_opener(calls=calls)) is None
    assert calls == []


# --- storage --------------------------------------------------------------
def test_a_report_keeps_the_place_it_was_saved_with(tmp_path):
    db = tmp_path / "matab.db"
    saved = database.create_report(
        {
            "image_path": "data/reports/images/one.jpg",
            "detections": [],
            "latitude": CAIRO[0],
            "longitude": CAIRO[1],
            "place": {"en": {"text": "El Gomhoria Street"}, "ar": {"text": "شارع الجمهورية"}},
        },
        db_path=db,
    )
    stored = database.get_report(saved["report_id"], db_path=db)
    assert stored["place"]["en"]["text"] == "El Gomhoria Street"


def test_a_place_found_later_is_kept_on_the_report(tmp_path):
    db = tmp_path / "matab.db"
    saved = database.create_report(
        {
            "image_path": "data/reports/images/two.jpg",
            "detections": [],
            "latitude": CAIRO[0],
            "longitude": CAIRO[1],
        },
        db_path=db,
    )
    assert saved["place"] is None
    database.save_report_place(saved["report_id"], {"en": {"text": "Named later"}}, db_path=db)
    assert database.get_report(saved["report_id"], db_path=db)["place"]["en"]["text"] == "Named later"


# --- naming what is missing, without holding the page --------------------
def test_an_unnamed_report_is_named_once_and_stored(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    saved = database.create_report(
        {
            "image_path": "data/reports/images/three.jpg",
            "detections": [],
            "latitude": CAIRO[0],
            "longitude": CAIRO[1],
        }
    )
    monkeypatch.setattr(places, "lookup", lambda lat, lon, lang, **kw: {"text": "El Gomhoria Street"})

    named = places_view.ensure([saved])
    assert named[saved["report_id"]]["en"]["text"] == "El Gomhoria Street"
    assert database.get_report(saved["report_id"])["place"]["en"]["text"] == "El Gomhoria Street"


def test_only_a_couple_of_places_are_named_per_render(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    rows = [
        database.create_report(
            {
                "image_path": f"data/reports/images/{index}.jpg",
                "detections": [],
                "latitude": 30.0 + index / 100.0,
                "longitude": 31.0,
            }
        )
        for index in range(5)
    ]
    monkeypatch.setattr(places, "lookup", lambda lat, lon, lang, **kw: {"text": "Somewhere"})
    named = places_view.ensure(rows, limit=2)
    assert len(named) == 2
    # The two are stored, so the next render reads them without asking again;
    # the other three still have no name and show their coordinates.
    fresh = database.get_all_reports()
    assert len(places_view.ensure(fresh, limit=0)) == 2
    assert sum(1 for row in fresh if row["place"]) == 2


def test_the_export_never_looks_a_place_up(tmp_path, monkeypatch):
    """A download button rebuilds its file on every rerun; it must not wait."""
    from app.reporting import export

    def refuse(*_args, **_kwargs):
        raise AssertionError("the export must not ask OpenStreetMap for anything")

    monkeypatch.setattr(places, "lookup", refuse)
    report = {
        "report_id": "r1",
        "report_no": 1,
        "timestamp": "2026-12-17T10:00:00+00:00",
        "detections": [{"class_name": "D40-Pothole", "confidence": 0.9}],
        "latitude": CAIRO[0],
        "longitude": CAIRO[1],
        "place": {"en": {"text": "El Gomhoria Street, Downtown"}},
    }
    rows = export.report_table([report], [], "en")
    assert rows[0]["Place"] == "El Gomhoria Street, Downtown"
    assert rows[0]["Latitude"] == "30.04440"


def test_an_unnamed_row_leaves_the_place_column_empty_not_guessed():
    from app.reporting import export

    report = {
        "report_id": "r1",
        "report_no": 1,
        "timestamp": "2026-12-17T10:00:00+00:00",
        "detections": [],
        "latitude": CAIRO[0],
        "longitude": CAIRO[1],
    }
    rows = export.report_table([report], [], "en")
    assert rows[0]["Place"] == ""
    assert rows[0]["Latitude"] == "30.04440"


def test_a_defect_takes_the_place_of_its_first_report():
    reports = [
        {"report_id": "b", "defect_id": "d1", "timestamp": "2026-12-17T12:00:00+00:00"},
        {
            "report_id": "a",
            "defect_id": "d1",
            "timestamp": "2026-12-17T10:00:00+00:00",
            "place": {"en": {"text": "First place"}},
        },
    ]
    assert places.for_defects(reports)["d1"]["en"]["text"] == "First place"
