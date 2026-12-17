"""Fake report detection, rule by rule.

Every test here is named for the rule it pins down: a clean report stays
clean, a re-used photo is caught even after a re-save, a burst from one device
is caught and a burst from two devices is not, a point off every road is
caught, and a flagged report still gets its number. The rules are plain
functions, so none of this needs a page, a model or a network.
"""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image, ImageDraw

import database
from app.reports import credibility

# Two photos of different things, and the same photo saved again at a lower
# quality, which is what a re-send through a phone or a screenshot looks like.
def photo(pattern: str = "a", *, quality: int | None = None) -> bytes:
    image = Image.new("RGB", (320, 240), "white")
    draw = ImageDraw.Draw(image)
    if pattern == "a":
        draw.rectangle([20, 30, 140, 190], fill="black")
        draw.rectangle([200, 20, 300, 120], fill="black")
    elif pattern == "b":
        draw.ellipse([60, 40, 260, 200], fill="black")
        draw.rectangle([0, 205, 320, 240], fill="black")
    else:
        draw.polygon([(10, 220), (160, 20), (310, 220)], fill="black")
    buffer = io.BytesIO()
    if quality is None:
        image.save(buffer, format="PNG")
    else:
        image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def report(**overrides):
    """One report as the rules see it: what the citizen sent, and how."""
    base = {
        "report_id": "report-new",
        "report_no": 9,
        "photo_hash": None,
        "device_key": "device-a",
        "latitude": 30.0444,
        "longitude": 31.2357,
        "comment": "",
        "detections": [{"class_name": "D40-Pothole", "confidence": 0.9}],
        "timestamp": NOW.isoformat(timespec="seconds"),
    }
    base.update(overrides)
    return base


def keys(read):
    return [signal["key"] for signal in read["signals"]]


# --- a clean report -------------------------------------------------------
def test_a_clean_report_stays_clear():
    read = credibility.assess(
        report(photo_hash=credibility.perceptual_hash(photo("a"))), [], on_a_road=True
    )
    assert read["level"] == credibility.CLEAR
    assert read["signals"] == []
    assert read["checked"]["road"] is True


def test_a_report_with_nothing_to_compare_is_still_read():
    """No photo hash, no device key, no note: nothing fires, nothing breaks."""
    read = credibility.assess(report(device_key=None), [], on_a_road=True)
    assert read["level"] == credibility.CLEAR
    assert read["checked"]["photo"] is False
    assert read["checked"]["burst"] is False
    assert read["checked"]["note"] is False


# --- the photo ------------------------------------------------------------
def test_a_re_used_photo_is_caught_across_a_re_save():
    original = credibility.perceptual_hash(photo("a"))
    resaved = credibility.perceptual_hash(photo("a", quality=60))
    assert original and resaved
    # A re-save changes the bytes, and must not change the fingerprint much.
    assert photo("a", quality=60) != photo("a")
    assert credibility.hamming(original, resaved) <= credibility.PHOTO_HASH_DISTANCE

    earlier = report(
        report_id="report-old",
        report_no=7,
        photo_hash=original,
        latitude=30.1000,
        longitude=31.3000,
    )
    read = credibility.assess(report(photo_hash=resaved), [earlier], on_a_road=True)

    assert credibility.PHOTO_REUSE in keys(read)
    signal = next(item for item in read["signals"] if item["key"] == credibility.PHOTO_REUSE)
    assert signal["report_no"] == 7
    assert signal["meters"] > 1000
    assert read["level"] == credibility.HIGH


def test_two_different_photos_are_not_a_re_use():
    earlier = report(
        report_id="report-old",
        photo_hash=credibility.perceptual_hash(photo("a")),
        latitude=30.1000,
        longitude=31.3000,
    )
    read = credibility.assess(
        report(photo_hash=credibility.perceptual_hash(photo("b"))), [earlier], on_a_road=True
    )
    assert credibility.PHOTO_REUSE not in keys(read)


def test_the_same_photo_at_the_same_place_is_a_duplicate_not_a_fake():
    """Two neighbours photographing one pothole is a duplicate report, not a copy."""
    shared = credibility.perceptual_hash(photo("a"))
    earlier = report(
        report_id="report-old",
        report_no=7,
        photo_hash=shared,
        latitude=30.0444,
        longitude=31.2360,
    )
    read = credibility.assess(report(photo_hash=shared), [earlier], on_a_road=True)
    assert credibility.PHOTO_REUSE not in keys(read)
    assert read["level"] == credibility.CLEAR


def test_a_photo_that_cannot_be_read_is_unknown_not_a_match():
    assert credibility.perceptual_hash(b"not an image") is None
    read = credibility.assess(report(photo_hash=None), [], on_a_road=True)
    assert read["checked"]["photo"] is False
    assert read["signals"] == []


# --- the sender -----------------------------------------------------------
def test_a_burst_of_reports_from_one_device_is_caught():
    earlier = [
        report(
            report_id=f"report-{index}",
            report_no=index,
            device_key="device-a",
            timestamp=(NOW - timedelta(minutes=3 * index)).isoformat(timespec="seconds"),
        )
        for index in range(1, credibility.BURST_LIMIT)
    ]
    read = credibility.assess(report(device_key="device-a"), earlier, on_a_road=True)

    assert credibility.BURST in keys(read)
    signal = next(item for item in read["signals"] if item["key"] == credibility.BURST)
    assert signal["count"] == credibility.BURST_LIMIT
    assert signal["minutes"] == int(credibility.BURST_WINDOW_MINUTES)


def test_reports_from_different_devices_are_not_a_burst():
    earlier = [
        report(
            report_id=f"report-{index}",
            device_key=f"device-{index}",
            timestamp=(NOW - timedelta(minutes=index)).isoformat(timespec="seconds"),
        )
        for index in range(1, 6)
    ]
    read = credibility.assess(report(device_key="device-a"), earlier, on_a_road=True)
    assert credibility.BURST not in keys(read)


def test_a_slow_sender_is_not_a_burst():
    earlier = [
        report(
            report_id=f"report-{index}",
            device_key="device-a",
            timestamp=(
                NOW - timedelta(minutes=int(credibility.BURST_WINDOW_MINUTES) * (index + 1))
            ).isoformat(timespec="seconds"),
        )
        for index in range(1, 6)
    ]
    read = credibility.assess(report(device_key="device-a"), earlier, on_a_road=True)
    assert credibility.BURST not in keys(read)


# --- the place ------------------------------------------------------------
def test_a_point_off_any_road_is_caught():
    read = credibility.assess(report(), [], on_a_road=False)
    assert keys(read) == [credibility.OFF_ROAD]
    assert read["level"] == credibility.CHECK


def test_a_road_lookup_that_failed_is_unknown_not_a_flag():
    """An outage must never read as "no road there"."""
    read = credibility.assess(report(), [], on_a_road=None)
    assert read["signals"] == []
    assert read["checked"]["road"] is None


def test_a_point_outside_egypt_is_caught():
    read = credibility.assess(report(latitude=48.8566, longitude=2.3522), [], on_a_road=True)
    assert keys(read) == [credibility.FAR_AWAY]


def test_a_point_inside_egypt_is_not_far_away():
    assert credibility.far_away((30.0444, 31.2357)) is None
    assert credibility.far_away((24.09, 32.90)) is None  # Aswan


# --- the note -------------------------------------------------------------
def test_a_note_that_contradicts_the_photo_is_caught():
    read = credibility.assess(
        report(comment="a long crack in the asphalt", detections=[{"class_name": "D40-Pothole"}]),
        [],
        on_a_road=True,
    )
    signal = next(item for item in read["signals"] if item["key"] == credibility.NOTE_CONTRADICTION)
    assert signal["said"] == "crack"
    assert signal["found"] == "D40"


def test_an_arabic_note_that_contradicts_the_photo_is_caught():
    read = credibility.assess(
        report(comment="فيه شرخ طويل في الطريق", detections=[{"class_name": "D40-Pothole"}]),
        [],
        on_a_road=True,
    )
    assert credibility.NOTE_CONTRADICTION in keys(read)


def test_a_note_that_matches_the_photo_is_clean():
    for note in ("deep pothole here", "حفرة كبيرة في نص الطريق", "الحفرة عميقة"):
        read = credibility.assess(
            report(comment=note, detections=[{"class_name": "D40-Pothole"}]), [], on_a_road=True
        )
        assert credibility.NOTE_CONTRADICTION not in keys(read), note


def test_a_note_saying_the_road_is_fine_against_damage_is_caught():
    read = credibility.assess(
        report(comment="the road is fine here", detections=[{"class_name": "D00-LongitudinalCrack"}]),
        [],
        on_a_road=True,
    )
    signal = next(item for item in read["signals"] if item["key"] == credibility.NOTE_CONTRADICTION)
    assert signal["said"] == "none"


def test_a_photo_with_no_detection_is_never_contradicted():
    """The detector missing a pothole is the likelier explanation."""
    read = credibility.assess(
        report(comment="a big crack", detections=[]), [], on_a_road=True
    )
    assert credibility.NOTE_CONTRADICTION not in keys(read)


def test_a_note_about_another_kind_of_damage_that_is_also_in_the_photo_is_clean():
    detections = [{"class_name": "D40-Pothole"}, {"class_name": "D10-TransverseCrack"}]
    read = credibility.assess(
        report(comment="crack next to the pothole", detections=detections), [], on_a_road=True
    )
    assert credibility.NOTE_CONTRADICTION not in keys(read)


# --- the level ------------------------------------------------------------
def test_one_signal_is_a_look_and_two_are_a_check_first():
    one = [{"key": credibility.OFF_ROAD}]
    two = [{"key": credibility.OFF_ROAD}, {"key": credibility.FAR_AWAY}]
    assert credibility.level_for(one) == credibility.CHECK
    assert credibility.level_for(two) == credibility.HIGH
    assert credibility.level_for([]) == credibility.CLEAR


def test_a_re_used_photo_alone_is_check_first():
    assert credibility.level_for([{"key": credibility.PHOTO_REUSE}]) == credibility.HIGH


# --- what the board shows -------------------------------------------------
def test_the_worst_report_is_the_one_a_defect_is_shown_with():
    clear = {"level": credibility.CLEAR, "signals": []}
    check = {"level": credibility.CHECK, "signals": [{"key": credibility.OFF_ROAD}]}
    high = {"level": credibility.HIGH, "signals": [{"key": credibility.PHOTO_REUSE}]}
    assert credibility.worst([clear, check]) == check
    assert credibility.worst([clear, high, check]) == high
    assert credibility.worst([None, clear]) == clear
    assert credibility.worst([]) is None


# --- storage --------------------------------------------------------------
def test_a_flagged_report_still_gets_its_number(tmp_path):
    """The whole point: a flag is a question, so the report is still saved."""
    db = tmp_path / "matab.db"
    read = credibility.assess(report(), [], on_a_road=False)
    assert read["level"] == credibility.CHECK

    saved = database.create_report(
        {
            "image_path": "data/reports/images/one.jpg",
            "detections": [{"class_name": "D40-Pothole", "confidence": 0.8}],
            "latitude": 30.0444,
            "longitude": 31.2357,
            "comment": "",
            "photo_hash": "0123456789abcdef",
            "device_key": "device-a",
            "credibility": read,
        },
        db_path=db,
    )
    assert saved["report_no"] == 1
    assert saved["credibility"]["level"] == credibility.CHECK
    assert [signal["key"] for signal in saved["credibility"]["signals"]] == [
        credibility.OFF_ROAD
    ]

    stored = database.get_report(saved["report_id"], db_path=db)
    assert stored is not None
    assert stored["report_no"] == 1
    assert stored["photo_hash"] == "0123456789abcdef"
    assert stored["device_key"] == "device-a"
    assert stored["credibility"]["signals"][0]["key"] == credibility.OFF_ROAD


def test_a_report_saved_without_a_read_reads_as_not_assessed(tmp_path):
    db = tmp_path / "matab.db"
    saved = database.create_report(
        {
            "image_path": "data/reports/images/two.jpg",
            "detections": [],
            "latitude": 30.0444,
            "longitude": 31.2357,
        },
        db_path=db,
    )
    assert saved["credibility"] is None
    assert database.get_report(saved["report_id"], db_path=db)["credibility"] is None


def test_the_read_must_be_a_dictionary(tmp_path):
    db = tmp_path / "matab.db"
    with pytest.raises(database.ReportValidationError):
        database.create_report(
            {
                "image_path": "data/reports/images/three.jpg",
                "detections": [],
                "latitude": 30.0444,
                "longitude": 31.2357,
                "credibility": "clear",
            },
            db_path=db,
        )
