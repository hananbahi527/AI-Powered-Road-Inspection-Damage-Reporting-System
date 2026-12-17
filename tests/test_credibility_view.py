"""The credibility read on the specialists' board, driven through Streamlit.

The board carries one column with the word and one line per defect with the
reasons, next to the citizen check that was already there. These tests open the
specialists page on a temporary database and read what a specialist would see,
in both languages.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from PIL import Image, ImageDraw  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from app.reports import credibility  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS_PAGE = "views/specialists.py"


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def photo(pattern: str = "a") -> bytes:
    image = Image.new("RGB", (320, 240), "white")
    draw = ImageDraw.Draw(image)
    if pattern == "a":
        draw.rectangle([20, 30, 140, 190], fill="black")
        draw.rectangle([200, 20, 300, 120], fill="black")
    else:
        draw.ellipse([60, 40, 260, 200], fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def save(*, lat=30.0444, lon=31.2357, comment="", read=None, image=None, name="D40-Pothole"):
    return database.create_report(
        {
            "image_path": f"data/reports/images/{lat}-{lon}.jpg",
            "detections": [detection(name)],
            "latitude": lat,
            "longitude": lon,
            "is_duplicate": False,
            "comment": comment,
            "credibility": read,
        },
        image_bytes=image,
        image_mime="image/png" if image else None,
    )


def flagged(*signals):
    return {"level": credibility.CHECK if len(signals) < 2 else credibility.HIGH,
            "signals": list(signals), "checked": {"photo": True, "burst": True, "road": True, "note": True},
            "at": "2026-12-17T12:00:00+00:00"}


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    clean = save(lat=30.0000, lon=31.0000, read={"level": credibility.CLEAR, "signals": [], "checked": {}, "at": "2026-12-17T12:00:00+00:00"})
    flagged_report = save(
        lat=30.0500,
        lon=31.0500,
        read=flagged({"key": credibility.OFF_ROAD}),
        name="D00-LongitudinalCrack",
    )
    return {"clean": clean, "flagged": flagged_report}


def open_specialists(lang: str = "en") -> AppTest:
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["specialists_unlocked"] = True
    app.session_state["language_choice"] = lang
    app.run()
    return app.switch_page(SPECIALISTS_PAGE).run()


def defects_table(app: AppTest, heading: str = "Rank"):
    for frame in app.dataframe:
        columns = list(getattr(frame.value, "columns", []))
        if heading in columns:
            return frame.value
    raise AssertionError("the defects table is not on the page")


def captions(app: AppTest) -> list[str]:
    return [str(item.value) for item in app.caption]


def test_the_board_carries_a_credibility_column(board):
    table = defects_table(open_specialists())
    assert "Credibility" in list(table.columns)
    # One row per defect, with the word for each.
    assert sorted(table["Credibility"]) == ["Clear", "Worth a look"]


def test_a_flagged_report_is_shown_with_its_reason_and_its_number(board):
    app = open_specialists()
    assert not app.exception
    lines = [text for text in captions(app) if text.startswith("Credibility:")]
    assert any("Worth a look" in text for text in lines), lines
    line = next(text for text in lines if "Worth a look" in text)
    assert "OpenStreetMap shows no road at the marked spot" in line
    assert "MTB-" in line


def test_a_clean_defect_says_what_was_checked(board):
    app = open_specialists()
    lines = [text for text in captions(app) if text.startswith("Credibility:")]
    assert any(
        "Clear" in text and "nothing unusual" in text for text in lines
    ), lines


def test_the_board_says_a_flag_is_a_question_not_a_verdict(board):
    app = open_specialists()
    hints = [text for text in captions(app) if "question" in text]
    assert hints, captions(app)
    assert "still gets a report number" in hints[0]


def test_a_report_saved_before_the_check_is_read_from_its_own_row(tmp_path, monkeypatch):
    """Old rows are described, not edited: the same photo in two places is caught."""
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    shared = photo("a")
    first = save(lat=30.0000, lon=31.0000, image=shared)
    second = save(lat=30.0500, lon=31.0500, image=shared, name="D00-LongitudinalCrack")
    assert first["credibility"] is None and second["credibility"] is None

    app = open_specialists()
    assert not app.exception
    table = defects_table(app)
    assert "Check first" in list(table["Credibility"])
    lines = [text for text in captions(app) if text.startswith("Credibility:")]
    assert any("the same photo was already sent" in text for text in lines), lines
    # Nothing was written back to the old rows.
    assert database.get_report(first["report_id"])["credibility"] is None
    assert database.get_report(second["report_id"])["credibility"] is None


def test_the_credibility_column_speaks_arabic(board):
    app = open_specialists(lang="ar")
    assert not app.exception
    table = defects_table(app, heading="الترتيب")
    assert "مصداقية البلاغ" in list(table.columns)
    assert "محتاج نظرة" in list(table["مصداقية البلاغ"])
    lines = [text for text in captions(app) if text.startswith("مصداقية البلاغ:")]
    assert lines, captions(app)


# --- the road answer, before a specialist ever sees it --------------------
def test_a_no_road_answer_is_confirmed_before_it_is_kept(monkeypatch):
    """A map mirror that carries one country says "no road" everywhere else."""
    from app.reporting import credibility_view, osm_exposure

    monkeypatch.setattr(osm_exposure, "road_presence", lambda points, **kwargs: [False])
    monkeypatch.setattr(osm_exposure, "road_class_at", lambda lat, lon, **kwargs: "residential")

    assert credibility_view.road_presence_at([(30.0444, 31.2357)]) == [True]


def test_two_services_agreeing_there_is_no_road_is_a_flag(monkeypatch):
    from app.reporting import credibility_view, osm_exposure

    monkeypatch.setattr(osm_exposure, "road_presence", lambda points, **kwargs: [False])
    monkeypatch.setattr(osm_exposure, "road_class_at", lambda lat, lon, **kwargs: None)

    assert credibility_view.road_presence_at([(30.0000, 30.9000)]) == [False]


def test_a_second_opinion_that_cannot_be_asked_leaves_the_place_unchecked(monkeypatch):
    from app.reporting import credibility_view, osm_exposure

    def refuse(*args, **kwargs):
        raise osm_exposure.ExposureError("down")

    monkeypatch.setattr(osm_exposure, "road_presence", lambda points, **kwargs: [False])
    monkeypatch.setattr(osm_exposure, "road_class_at", refuse)

    assert credibility_view.road_presence_at([(30.0000, 30.9000)]) == [None]


def test_a_road_found_near_the_point_is_kept_as_it_is(monkeypatch):
    from app.reporting import credibility_view, osm_exposure

    monkeypatch.setattr(osm_exposure, "road_presence", lambda points, **kwargs: [True, None])

    assert credibility_view.road_presence_at([(30.0, 31.0), (30.1, 31.1)]) == [True, None]
