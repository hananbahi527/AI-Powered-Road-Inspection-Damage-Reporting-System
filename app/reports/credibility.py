"""Fake report detection: what about this report looks wrong, and why.

The citizen page has no accounts, so anyone can send anything, and a fake or
copied report costs a maintenance crew a wasted trip. This module does not
decide that a report is fake, and it never drops one: the citizen still gets a
report number, the report still reaches the specialists, and what they get
alongside it is a short list of reasons to look closer.

Five signals, hardest to fake first
-----------------------------------
``photo_reuse``
    The same photo, or a near-identical one, was already sent for a different
    place. Compared with a perceptual hash (``perceptual_hash``), so a copy
    that was re-saved, re-compressed or screenshotted still matches: the byte
    hash of two such copies differs, their perceptual hash does not.
``burst``
    Several reports from one device inside a few minutes. "One device" is the
    hash ``app/reporting/throttle.py`` already counts with, so the two rules
    agree on what one sender is.
``off_road``
    OpenStreetMap shows no drivable road within 30 m of the spot that was
    marked. A pin dropped in the middle of a block, in the desert or in the sea
    looks exactly like that.
``far_away``
    The spot is outside Egypt, the only area this app covers.
``note_contradiction``
    The note names a kind of damage the photo does not show, or says the road
    is fine while the photo shows damage.

A flag is a question, not a verdict
-----------------------------------
Every signal here is something a person can explain away in a second: a
volunteer photographing one street sends several reports in minutes, a photo
can be sent twice by two neighbours, a pin can land in a courtyard behind a
building. So the page states what fired and what it means, in the specialist's
own words, and leaves the judgement with them. Nothing here changes a defect's
status, hides a report, or refuses a submission.

Unknown is not a flag
---------------------
A check that could not run (OpenStreetMap down, a report saved before this
module existed, a photo whose bytes are gone) comes back as unknown and is
reported as unknown. Only a check that ran and found something raises a
signal, so an outage never turns into an accusation.
"""

from __future__ import annotations

import io
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

from app.reports import defects as defect_rules

# --- levels ---------------------------------------------------------------
CLEAR = "clear"
CHECK = "check"
HIGH = "high"
LEVELS: tuple[str, ...] = (CLEAR, CHECK, HIGH)
# Worst first, for picking the read a defect is shown with.
LEVEL_ORDER: dict[str, int] = {HIGH: 3, CHECK: 2, CLEAR: 1}

# --- the signals ----------------------------------------------------------
PHOTO_REUSE = "photo_reuse"
BURST = "burst"
OFF_ROAD = "off_road"
FAR_AWAY = "far_away"
NOTE_CONTRADICTION = "note_contradiction"
SIGNALS: tuple[str, ...] = (PHOTO_REUSE, BURST, OFF_ROAD, FAR_AWAY, NOTE_CONTRADICTION)
# The signals that are hard to explain away, in the order the page lists them.
SIGNAL_ORDER: dict[str, int] = {key: index for index, key in enumerate(SIGNALS)}
HARD_SIGNALS: frozenset[str] = frozenset({PHOTO_REUSE})

# Two photos of the same thing differ in a few of these bits after a re-save;
# two photos of different things differ in about half of them.
PHOTO_HASH_BITS = 64
PHOTO_HASH_DISTANCE = 10
# The same photo sent for the same place is a duplicate report, not a copy:
# that is what app/reports/duplicates.py is for. Only a photo that turns up
# somewhere else is worth a question.
PHOTO_MIN_SEPARATION_METERS = 150.0

# A person photographing one street takes a couple of minutes per report, so
# four sends from one device inside twenty minutes is faster than that.
BURST_WINDOW_MINUTES = 20.0
BURST_LIMIT = 4

# Egypt: the area this app covers. A spot outside it is not a road this team
# maintains, whatever the photo shows.
EGYPT_BOUNDS: dict[str, float] = {
    "south": 22.0,
    "north": 31.75,
    "west": 24.65,
    "east": 36.95,
}


# --- the photo ------------------------------------------------------------
def perceptual_hash(image_bytes: bytes | None) -> str | None:
    """A 64-bit fingerprint of what a photo looks like, as 16 hex characters.

    The photo is reduced to a 9x8 grey grid and each pixel is compared with the
    one to its right, which leaves 64 bits of "which side is brighter". That
    survives a re-save, a re-compression and a screenshot, which a byte hash
    does not, and it is cheap enough to run on every upload.

    None when the bytes are not an image this process can read: the caller
    treats that as "not checked", never as "no match".
    """
    if not image_bytes:
        return None
    try:
        from PIL import Image

        with Image.open(io.BytesIO(image_bytes)) as image:
            small = image.convert("L").resize((9, 8), Image.LANCZOS)
            # One byte per pixel in mode "L", so this is the grid itself.
            pixels = small.tobytes()
    except Exception:
        return None
    if len(pixels) < 9 * 8:
        return None
    bits = 0
    for row in range(8):
        for column in range(8):
            left = pixels[row * 9 + column]
            right = pixels[row * 9 + column + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming(first: str | None, second: str | None) -> int | None:
    """How many of the 64 bits two perceptual hashes disagree on.

    None when either hash is missing or is not a hash, which the caller reads
    as "these two cannot be compared".
    """
    try:
        left = int(str(first), 16)
        right = int(str(second), 16)
    except (TypeError, ValueError):
        return None
    if left < 0 or right < 0 or left >= 1 << PHOTO_HASH_BITS or right >= 1 << PHOTO_HASH_BITS:
        return None
    return bin(left ^ right).count("1")


def _meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * 6_371_000.0 * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def _point(record: Mapping[str, Any]) -> tuple[float, float] | None:
    """A usable (lat, lon) pair from a report row, or None."""
    try:
        latitude = float(record.get("latitude"))
        longitude = float(record.get("longitude"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None
    return latitude, longitude


def photo_reuse(
    photo_hash: str | None,
    point: tuple[float, float] | None,
    others: Iterable[Mapping[str, Any]],
    *,
    max_distance: int = PHOTO_HASH_DISTANCE,
    min_separation_meters: float = PHOTO_MIN_SEPARATION_METERS,
) -> dict[str, Any] | None:
    """The earlier report this photo was already sent with, if there is one.

    ``others`` are the reports already stored, each with ``photo_hash``,
    ``latitude``, ``longitude`` and ``report_no``. A report whose hash is
    missing, or that sits within ``min_separation_meters`` of this one, cannot
    be a re-use: the first cannot be compared, and the second is the same
    pothole reported twice.

    Returns ``{"key", "report_no", "bits", "meters"}`` for the closest match,
    or None when no earlier report is close enough to this photo.
    """
    if not photo_hash or point is None:
        return None
    best: tuple[int, float, str, Any] | None = None
    for other in others or ():
        if not isinstance(other, Mapping):
            continue
        distance = hamming(photo_hash, other.get("photo_hash"))
        if distance is None or distance > max_distance:
            continue
        other_point = _point(other)
        if other_point is None:
            continue
        apart = _meters(point[0], point[1], other_point[0], other_point[1])
        if apart < min_separation_meters:
            continue
        # The report number only breaks a tie, so it is compared as text: a
        # row saved before the short numbers existed has none.
        candidate = (distance, round(apart, 1), str(other.get("report_no")), other.get("report_no"))
        if best is None or candidate[:3] < best[:3]:
            best = candidate
    if best is None:
        return None
    return {
        "key": PHOTO_REUSE,
        "report_no": best[3],
        "bits": best[0],
        "meters": int(round(best[1])),
    }


# --- the sender -----------------------------------------------------------
def _moment(value: Any) -> datetime | None:
    """A stored timestamp as an aware datetime, or None when it is not one."""
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str) and value.strip():
        try:
            moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def burst(
    device_key: str | None,
    at: Any,
    others: Iterable[Mapping[str, Any]],
    *,
    minutes: float = BURST_WINDOW_MINUTES,
    limit: int = BURST_LIMIT,
) -> dict[str, Any] | None:
    """Several reports from one device inside a few minutes.

    ``others`` are the reports already stored, each with ``device_key`` and
    ``timestamp``. Only reports from the same device inside the window count,
    and the count includes this one, so the flag means "this is the fourth send
    from this phone in twenty minutes", not "this person has ever reported".

    A report saved before device keys were recorded cannot join a burst, so an
    older report is never counted against a new one.
    """
    if not device_key:
        return None
    moment = _moment(at)
    if moment is None:
        return None
    window = timedelta(minutes=minutes)
    counted = 0
    for other in others or ():
        if not isinstance(other, Mapping):
            continue
        if str(other.get("device_key") or "") != str(device_key):
            continue
        when = _moment(other.get("timestamp"))
        if when is None or when > moment or moment - when > window:
            continue
        counted += 1
    total = counted + 1
    if total < limit:
        return None
    return {"key": BURST, "count": total, "minutes": int(minutes)}


# --- the place ------------------------------------------------------------
def far_away(
    point: tuple[float, float] | None, bounds: Mapping[str, float] | None = None
) -> dict[str, Any] | None:
    """The spot is outside the area the app covers.

    None when there is no usable point: a report with no coordinates is a
    different problem, and the page already refuses those.
    """
    if point is None:
        return None
    box = bounds or EGYPT_BOUNDS
    latitude, longitude = point
    if (
        box["south"] <= latitude <= box["north"]
        and box["west"] <= longitude <= box["east"]
    ):
        return None
    return {
        "key": FAR_AWAY,
        "latitude": round(latitude, 5),
        "longitude": round(longitude, 5),
    }


def off_road(on_a_road: bool | None) -> dict[str, Any] | None:
    """OpenStreetMap found no drivable road near the marked spot.

    ``on_a_road`` is what the lookup answered: True (a road is there), False
    (looked, and there is none), or None (could not look). Only False raises a
    signal; an outage is not evidence.
    """
    if on_a_road is not False:
        return None
    return {"key": OFF_ROAD}


# --- the note -------------------------------------------------------------
# What a note can call the damage, mapped to the detector's families. Arabic
# is matched after normalisation (see ``_normalise``), so "الحفرة" matches
# "حفره" and the alef/hamza spelling people actually type does not matter.
NOTE_WORDS: dict[str, tuple[str, ...]] = {
    "D40": (
        "pothole", "pot hole", "potholes", "hole", "holes", "pit", "crater",
        "حفره", "حفر", "هبوط", "خسفه", "جوره",
    ),
    "D20": (
        "alligator", "crocodile", "spider", "web", "network",
        "تمساح", "تمساحيه", "عنكبوت", "شبكه",
    ),
    "D00": (
        "longitudinal", "lengthwise", "along the road", "along the street",
        "طولي", "طوليه", "بالطول",
    ),
    "D10": (
        "transverse", "across the road", "across the street", "crosswise",
        "عرضي", "عرضيه", "بالعرض",
    ),
    # Any crack the note names is satisfied by any of the three crack families.
    "crack": (
        "crack", "cracked", "cracking", "cracks", "fissure", "split",
        "شرخ", "شروخ", "شق", "شقوق", "تشقق", "تشققات",
    ),
    # The note says there is nothing there.
    "none": (
        "no damage", "nothing wrong", "nothing here", "no pothole", "no crack",
        "no hole", "all good", "looks fine", "looks good", "road is fine",
        "مفيش ضرر", "مفيش حاجه", "لا يوجد ضرر", "الطريق سليم", "سليم", "تمام",
        "كويسه", "مفيش مشكله",
    ),
}
# The families a note word stands for. "crack" is any crack the detector knows.
NOTE_FAMILY_SETS: dict[str, tuple[str, ...]] = {
    "D40": ("D40",),
    "D20": ("D20",),
    "D00": ("D00",),
    "D10": ("D10",),
    "crack": ("D00", "D10", "D20"),
    "none": (),
}

_ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")


def _normalise(text: str) -> str:
    """Lower-case, strip Arabic diacritics, and unify the letters people vary.

    Arabic is typed with several spellings of the same letter (أ إ آ ا, ة ه,
    ى ي), so the note and the word list are both pushed to one spelling before
    they are compared. The text itself is never changed or shown back.
    """
    folded = unicodedata.normalize("NFKC", str(text or "")).lower()
    folded = _ARABIC_DIACRITICS.sub("", folded)
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي")):
        folded = folded.replace(source, target)
    return folded


def note_families(note: str | None) -> set[str]:
    """Which kinds of damage a note names, as family codes plus ``crack``/``none``."""
    text = _normalise(note or "")
    if not text.strip():
        return set()
    found: set[str] = set()
    for key, words in NOTE_WORDS.items():
        for word in words:
            if _normalise(word) in text:
                found.add(key)
                break
    return found


def note_contradiction(
    note: str | None, detected: Sequence[str] | None
) -> dict[str, Any] | None:
    """The note names damage the photo does not show, or calls a damaged road fine.

    ``detected`` are the families the detector found (``D00``...``D40``). Only
    a real disagreement raises a signal: a note that adds detail the detector
    missed, or that says nothing about damage, is left alone. A photo with no
    detection is never contradicted, because the detector missing a pothole is
    the likelier explanation.
    """
    said = note_families(note)
    if not said:
        return None
    found = {str(family) for family in (detected or ()) if family}
    if "none" in said:
        if found:
            return {"key": NOTE_CONTRADICTION, "said": "none", "found": sorted(found)[0]}
        return None
    named: set[str] = set()
    for key in said:
        named.update(NOTE_FAMILY_SETS.get(key, ()))
    if not named or not found:
        return None
    if named & found:
        return None
    return {
        "key": NOTE_CONTRADICTION,
        "said": sorted(said)[0],
        "found": sorted(found)[0],
    }


# --- the read -------------------------------------------------------------
def detected_families(report: Mapping[str, Any]) -> list[str]:
    """The damage families a report's detections name, most severe first."""
    return defect_rules.report_families(report)


def level_for(signals: Sequence[Mapping[str, Any]]) -> str:
    """How much a specialist should look before trusting the report.

    ``high`` when a photo was re-used somewhere else, or when a burst of sends
    is also from a spot OpenStreetMap does not show a road at. Two unrelated
    signals are also ``high``: each alone is easy to explain, both together is
    not. One signal is ``check``, none is ``clear``.
    """
    keys = {str(signal.get("key")) for signal in signals or ()}
    if keys & HARD_SIGNALS:
        return HIGH
    if len(keys) >= 2:
        return HIGH
    if keys:
        return CHECK
    return CLEAR


def assess(
    report: Mapping[str, Any],
    others: Iterable[Mapping[str, Any]] = (),
    *,
    on_a_road: bool | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The credibility read for one report, with the reason for each signal.

    ``report`` carries what the citizen sent: ``photo_hash``, ``device_key``,
    ``latitude``, ``longitude``, ``comment``, ``detections`` and ``timestamp``.
    ``others`` are the reports already stored, which is what the photo and the
    burst are compared against. ``on_a_road`` is the OpenStreetMap answer for
    the marked spot: True, False, or None when nobody could look.

    The result is what the page shows and what is stored with the report:

    ``level``
        ``clear``, ``check`` or ``high``.
    ``signals``
        one dict per signal that fired, hardest first.
    ``checked``
        which checks ran. ``road`` is None when OpenStreetMap could not be
        asked, so the page can say the place was not checked instead of
        implying it was.
    """
    point = _point(report)
    families = detected_families(report)
    moment = _moment(report.get("timestamp")) or now or datetime.now(timezone.utc)

    found: list[dict[str, Any]] = []
    for signal in (
        photo_reuse(report.get("photo_hash"), point, others),
        burst(report.get("device_key"), moment, others),
        off_road(on_a_road),
        far_away(point),
        note_contradiction(report.get("comment"), families),
    ):
        if signal:
            found.append(signal)
    found.sort(key=lambda signal: SIGNAL_ORDER.get(str(signal.get("key")), len(SIGNALS)))

    return {
        "level": level_for(found),
        "signals": found,
        "checked": {
            "photo": bool(report.get("photo_hash")),
            "burst": bool(report.get("device_key")),
            "road": None if on_a_road is None else True,
            "note": bool(str(report.get("comment") or "").strip()),
        },
        "at": moment.astimezone(timezone.utc).isoformat(timespec="seconds"),
    }


def worst(assessments: Iterable[Mapping[str, Any] | None]) -> dict[str, Any] | None:
    """The read a defect is shown with: its worst report's, or None if none.

    A defect groups several reports, so the question the board asks is "does
    any report behind this defect deserve a second look", and the answer is the
    strongest one. Ties go to the read with more signals.
    """
    best: dict[str, Any] | None = None
    for assessment in assessments or ():
        if not isinstance(assessment, Mapping):
            continue
        if assessment.get("level") not in LEVEL_ORDER:
            continue
        if best is None or (
            LEVEL_ORDER[assessment["level"]],
            len(assessment.get("signals") or ()),
        ) > (
            LEVEL_ORDER[best["level"]],
            len(best.get("signals") or ()),
        ):
            best = dict(assessment)
    return best


__all__ = [
    "BURST",
    "BURST_LIMIT",
    "BURST_WINDOW_MINUTES",
    "CHECK",
    "CLEAR",
    "EGYPT_BOUNDS",
    "FAR_AWAY",
    "HIGH",
    "HARD_SIGNALS",
    "LEVELS",
    "LEVEL_ORDER",
    "NOTE_CONTRADICTION",
    "NOTE_WORDS",
    "OFF_ROAD",
    "PHOTO_HASH_BITS",
    "PHOTO_HASH_DISTANCE",
    "PHOTO_MIN_SEPARATION_METERS",
    "PHOTO_REUSE",
    "SIGNALS",
    "SIGNAL_ORDER",
    "assess",
    "burst",
    "detected_families",
    "far_away",
    "hamming",
    "level_for",
    "note_contradiction",
    "note_families",
    "off_road",
    "perceptual_hash",
    "photo_reuse",
    "worst",
]
