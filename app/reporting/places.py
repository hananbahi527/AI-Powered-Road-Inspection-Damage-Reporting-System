"""The place a report is at, written out: the street and the area it runs through.

``30.04440, 31.23570`` is exact and unreadable. A printed sheet handed to a
maintenance crew needs "El Gomhoria St, Downtown" next to it, so this module
asks OpenStreetMap's Nominatim for the reverse-geocoded address at a point and
keeps the two parts a person reads: the road, and the area or district it is in.

Rules that keep it usable
-------------------------
* **One lookup per place, then never again.** Nominatim allows about one
  request a second and blocks clients that ignore it, so every answer is cached
  by the rounded coordinates (four decimals, about 11 m) and stored with the
  record. A second report from the same street costs nothing.
* **Both languages from one place.** The names are asked for twice, English and
  Arabic, and both are kept, so the page and the CSV follow the language the
  reader picked instead of showing Arabic on an English sheet.
* **A failure is never a failure of the report.** A refusal, a timeout or a
  point OpenStreetMap has no name for comes back as None, and the caller shows
  the coordinates alone. Nothing here raises into the page.
* **A budget, not a queue.** Everything takes a deadline: the callers are
  holding a citizen's save or an export, and neither may hang on a third party.
  Work that does not fit is left for the next run and shown as coordinates.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence

from app.reporting import osm_exposure

# Nominatim's zoom 18 is the building or the street segment at the point, which
# is what a crew needs; 17 returns the street, 19 the house number.
PLACE_ZOOM = 18
# The cache key: four decimals is about 11 m, so two reports of one pothole from
# two phones share an answer.
CACHE_DECIMALS = 4
CACHE_SECONDS = float(os.environ.get("MATAB_PLACE_CACHE_SECONDS", str(30 * 24 * 3600)))
# How long one point may spend getting both languages, and how long a whole
# page or export may spend on places before the rest falls back to coordinates.
POINT_BUDGET_SECONDS = float(os.environ.get("MATAB_PLACE_BUDGET", "4"))
BATCH_BUDGET_SECONDS = float(os.environ.get("MATAB_PLACES_BUDGET", "6"))
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("MATAB_PLACE_TIMEOUT", "4"))

LANGUAGES: tuple[str, ...] = ("en", "ar")
# The address fields that name a road, in the order they are worth trying.
ROAD_FIELDS: tuple[str, ...] = (
    "road",
    "pedestrian",
    "footway",
    "path",
    "square",
    "residential",
)
# The address fields that name the area around it, smallest first.
AREA_FIELDS: tuple[str, ...] = (
    "neighbourhood",
    "suburb",
    "quarter",
    "city_district",
    "district",
    "village",
    "town",
    "city",
    "county",
    "state",
)


class PlaceError(RuntimeError):
    """A lookup could not produce a name for this point."""


# --- what a place looks like ---------------------------------------------
def coordinates(lat: Any, lon: Any) -> str:
    """The coordinates as the app prints them, or "" when they are not numbers."""
    try:
        return f"{float(lat):.5f}, {float(lon):.5f}"
    except (TypeError, ValueError):
        return ""


def clean_place(value: Any) -> dict[str, Any] | None:
    """A stored place as a dict with the two languages, or None when unusable.

    Stored rows are read back through here so a hand-edited or half-written
    value cannot break a table or an export.
    """
    if isinstance(value, Mapping):
        place = dict(value)
    elif isinstance(value, str) and value.strip():
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return None
        if not isinstance(decoded, Mapping):
            return None
        place = dict(decoded)
    else:
        return None
    if not any(isinstance(place.get(lang), Mapping) for lang in LANGUAGES):
        return None
    return place


def label(place: Any, lang: str, lat: Any = None, lon: Any = None) -> str:
    """The place in the reader's language, with the coordinates kept beside it.

    A point OpenStreetMap has no name for, or one nobody has looked up yet,
    reads as the coordinates alone: exact, if not friendly.
    """
    kept = clean_place(place)
    text = ""
    if kept:
        entry = kept.get(lang) or kept.get("en") or kept.get("ar")
        if isinstance(entry, Mapping):
            text = str(entry.get("text") or "").strip()
    where = coordinates(lat, lon) if lat is not None or lon is not None else ""
    if text and where:
        return f"{text} · {where}"
    return text or where


def for_defects(reports: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each defect's place: the one its earliest report carries.

    A defect is several reports of one piece of damage, so the first report is
    the one whose pin the defect was created at, and its place is the defect's
    place. Nothing is looked up here: this reads what the reports already hold.
    """
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for report in reports or ():
        if not isinstance(report, Mapping):
            continue
        defect_id = report.get("defect_id")
        if defect_id:
            grouped.setdefault(str(defect_id), []).append(report)
    places: dict[str, dict[str, Any]] = {}
    for defect_id, rows in grouped.items():
        rows.sort(key=lambda row: str(row.get("timestamp") or ""))
        for row in rows:
            kept = clean_place(row.get("place"))
            if kept:
                places[defect_id] = kept
                break
    return places


# --- the lookup -----------------------------------------------------------
def _point(lat: Any, lon: Any) -> tuple[float, float] | None:
    try:
        latitude = float(lat)
        longitude = float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None
    return latitude, longitude


def request_url(lat: float, lon: float, lang: str) -> str:
    """Nominatim's reverse-geocoding address for one point, in one language."""
    query = urllib.parse.urlencode(
        {
            "format": "jsonv2",
            "lat": f"{lat:.6f}",
            "lon": f"{lon:.6f}",
            "zoom": PLACE_ZOOM,
            "addressdetails": 1,
            "accept-language": lang,
        }
    )
    return f"{osm_exposure.NOMINATIM_URL}?{query}"


def parse_place(payload: Mapping[str, Any]) -> dict[str, Any] | None:
    """The road and the area out of one Nominatim answer, or None.

    A point OpenStreetMap has nothing at comes back as None rather than as a
    guessed name: the caller then shows the coordinates, which are always true.
    """
    if not isinstance(payload, Mapping):
        return None
    address = payload.get("address")
    if not isinstance(address, Mapping):
        address = {}

    def first(fields: Sequence[str]) -> str:
        for field in fields:
            value = address.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    road = first(ROAD_FIELDS)
    area = first(AREA_FIELDS)
    if not road and not area:
        # No address parts: the display name is the last resort, cut to the two
        # most specific pieces so a CSV cell stays readable.
        display = str(payload.get("display_name") or "").strip()
        if not display:
            return None
        parts = [part.strip() for part in display.split(",") if part.strip()]
        road = parts[0] if parts else ""
        area = parts[1] if len(parts) > 1 else ""
    text = ", ".join(part for part in (road, area) if part)
    if not text:
        return None
    return {"road": road or None, "area": area or None, "text": text}


def lookup(
    lat: Any,
    lon: Any,
    lang: str,
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float | None = None,
) -> dict[str, Any] | None:
    """Ask Nominatim for the place at one point, in one language.

    Raises :class:`PlaceError` when the service cannot be reached, so the caller
    can tell "nobody could look" from "nothing is mapped here".
    """
    point = _point(lat, lon)
    if point is None:
        return None
    request = urllib.request.Request(
        request_url(point[0], point[1], lang),
        headers={"User-Agent": osm_exposure.USER_AGENT, "Accept": "application/json"},
    )
    open_url = opener or urllib.request.urlopen
    # One request a second, shared with the road-class lookup in osm_exposure.
    osm_exposure.wait_for_nominatim()
    try:
        with open_url(request, timeout=timeout or REQUEST_TIMEOUT_SECONDS) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise PlaceError(f"Nominatim answered {status}")
            raw = response.read()
    except PlaceError:
        raise
    except Exception as error:  # network, DNS, TLS, timeout
        raise PlaceError(f"Nominatim request failed: {error}") from error
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PlaceError("Nominatim did not answer with JSON") from error
    if not isinstance(payload, Mapping):
        raise PlaceError("Nominatim answered with something other than an object")
    if payload.get("error"):
        return None
    return parse_place(payload)


# --- the cache ------------------------------------------------------------
_CACHE: dict[tuple[float, float, str], tuple[float, dict[str, Any] | None]] = {}
_CACHE_LOCK = threading.Lock()


def _key(lat: float, lon: float, lang: str) -> tuple[float, float, str]:
    return (round(lat, CACHE_DECIMALS), round(lon, CACHE_DECIMALS), lang)


def clear_cache() -> None:
    """Forget every cached name. Used by the tests."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _cached(lat: float, lon: float, lang: str) -> tuple[bool, dict[str, Any] | None]:
    key = _key(lat, lon, lang)
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
    if entry is None:
        return False, None
    expires_at, value = entry
    if time.monotonic() >= expires_at:
        with _CACHE_LOCK:
            _CACHE.pop(key, None)
        return False, None
    return True, value


def _remember(lat: float, lon: float, lang: str, value: dict[str, Any] | None) -> None:
    with _CACHE_LOCK:
        _CACHE[_key(lat, lon, lang)] = (time.monotonic() + CACHE_SECONDS, value)


def for_point(
    lat: Any,
    lon: Any,
    *,
    budget: float | None = None,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any] | None:
    """Both languages for one point, or None when nothing could be found.

    Never raises. ``budget`` bounds the two requests together; a language that
    does not fit or does not answer is simply absent, and the page falls back to
    the other language and then to the coordinates.
    """
    point = _point(lat, lon)
    if point is None:
        return None
    deadline = time.monotonic() + (budget if budget is not None else POINT_BUDGET_SECONDS)
    place: dict[str, Any] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    found = False
    for lang in LANGUAGES:
        cached, value = _cached(point[0], point[1], lang)
        if cached:
            if value:
                place[lang] = value
                found = True
            continue
        if time.monotonic() >= deadline:
            continue
        try:
            value = lookup(point[0], point[1], lang, opener=opener)
        except PlaceError:
            continue
        _remember(point[0], point[1], lang, value)
        if value:
            place[lang] = value
            found = True
    return place if found else None


def for_points(
    points: Sequence[Any],
    *,
    budget: float | None = None,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any] | None]:
    """Both languages for several points, in order, inside one budget.

    Points that do not fit in the budget come back as None, which the caller
    shows as coordinates. This is the only place a page or an export may spend
    time on places, and it is bounded on purpose: Nominatim's rate limit is per
    second, so a long table cannot be resolved in one render without waiting
    far longer than anyone will.
    """
    deadline = time.monotonic() + (budget if budget is not None else BATCH_BUDGET_SECONDS)
    answers: list[dict[str, Any] | None] = []
    for point in points:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            answers.append(None)
            continue
        answers.append(for_point(*_point_pair(point), budget=remaining, opener=opener))
    return answers


def _point_pair(point: Any) -> tuple[Any, Any]:
    """(lat, lon) out of a pair, a mapping or anything else."""
    if isinstance(point, Mapping):
        return point.get("latitude"), point.get("longitude")
    try:
        return point[0], point[1]
    except (TypeError, IndexError, KeyError):
        return None, None


__all__ = [
    "AREA_FIELDS",
    "BATCH_BUDGET_SECONDS",
    "CACHE_DECIMALS",
    "CACHE_SECONDS",
    "LANGUAGES",
    "PLACE_ZOOM",
    "POINT_BUDGET_SECONDS",
    "PlaceError",
    "ROAD_FIELDS",
    "clean_place",
    "clear_cache",
    "coordinates",
    "for_defects",
    "for_point",
    "for_points",
    "label",
    "lookup",
    "parse_place",
    "request_url",
]
