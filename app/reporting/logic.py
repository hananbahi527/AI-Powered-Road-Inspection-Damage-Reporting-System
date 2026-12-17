"""Reporting rules for the Matab dashboard: coordinates, duplicates, map, weights.

This module holds the parts of the MVP that are easy to get wrong and easy to
test: coordinate validation (issue #2), the duplicate rule (issue #4), the
Folium map (issue #3) and fetching the detector weights for a fresh machine.

It works on plain dictionaries that follow the report shape agreed in the
task split:

    report_id    str or int    unique id
    image_path   str           where the uploaded photo was stored
    detections   str or list   JSON text in the database, parsed list in memory
    latitude     float         -90 .. 90
    longitude    float         -180 .. 180
    timestamp    str           ISO-8601 UTC, e.g. 2026-12-09T18:05:00Z
    is_duplicate bool          1 when the duplicate rule matched at save time

Every user-facing phrase comes from app/i18n.py, so the same rules render in
English or Arabic. Damage class names stay exactly as the model outputs them.

Nothing here writes to the database. Saving is database.create_report().
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import folium

from app.i18n import DEFAULT_LANGUAGE, is_rtl, t
from app.reporting.photos import thumbnail_data_uri
from app.reporting.places import label as place_label

# --- Duplicate rule (issue #4) -------------------------------------------
# Two reports are a possible duplicate when their coordinates are at most
# 25 metres apart AND they share at least one damage category. 25 m is a
# screening threshold for human review, not proof: phone GPS error, wide
# roads, divided carriageways and two separate defects close together all
# produce false matches or misses. A match is only a warning; reports are
# never deleted, edited or merged automatically.
DUPLICATE_DISTANCE_THRESHOLD_METERS = 25.0
EARTH_RADIUS_METERS = 6_371_000.0

# --- Map (issue #3) ------------------------------------------------------
DEFAULT_MAP_CENTER = (30.0444, 31.2357)  # Cairo
DEFAULT_MAP_ZOOM = 6
SINGLE_MARKER_ZOOM = 15

# Satellite imagery as the base layer: at the places citizens report from, the
# OpenStreetMap base has almost no detail (Zewail City itself is not mapped),
# while the imagery shows the actual road. The street layer stays one click away.
IMAGERY_TILES = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
)
IMAGERY_ATTRIBUTION = (
    "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, "
    "and the GIS User Community"
)
STREET_TILES = "OpenStreetMap"
# The tile attribution is required and stays exactly as the provider wrote it,
# only quieter: smaller type, muted sand, tight leading, dark backing.
ATTRIBUTION_CSS = """
<style>
.leaflet-control-attribution{
  font:9px/1.3 system-ui,-apple-system,"Segoe UI",sans-serif !important;
  color:#BFAB8A !important; background:rgba(32,33,43,.82) !important;
  padding:1px 6px !important; border-radius:4px 0 0 0; letter-spacing:.01em;
}
.leaflet-control-attribution a{ color:#E2C499 !important; text-decoration:none; }
.leaflet-control-attribution a:hover{ text-decoration:underline; }
</style>
"""


def quiet_attribution(damage_map: "folium.Map") -> "folium.Map":
    """Style the map's attribution strip down without touching its text."""
    damage_map.get_root().html.add_child(folium.Element(ATTRIBUTION_CSS))
    return damage_map
# Below this many degrees of spread the reports sit on the same spot, so the
# map keeps the street-level view instead of fitting to bounds.
CLUSTER_SPREAD_DEGREES = 0.005

# --- Model weights -------------------------------------------------------
# Same pinned checkpoint the README documents (Hugging Face Space revision
# 46f34ae). The size and SHA-256 are checked so a truncated download or an
# HTML error page can never be loaded as a model.
MODEL_FILENAME = "road_damage_yolov8s.pt"
MODEL_URL = (
    "https://huggingface.co/spaces/ProjectRoadDamageDetection/"
    "Automated-Road-Damage-Detection/resolve/46f34ae/yolov8s_best.pt"
)
MODEL_SIZE_BYTES = 22_523_114
MODEL_SHA256 = "467779780996cddd6632c318c47f21003de76a2cba2c7f7489f1372f04ff5fa2"

# Damage families, keyed by the model's class-name prefix. The checkpoint
# labels carry a suffix (D40-Pothole), so match on the prefix.
DAMAGE_FAMILIES = ("D00", "D10", "D20", "D40")

# Coordinate validation error codes. The wording lives in app/i18n.py.
COORDINATE_MISSING = "missing"
COORDINATE_NOT_NUMBER = "not_number"
COORDINATE_OUT_OF_RANGE = "out_of_range"

_ARABIC_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"
)


# --- Coordinate validation (issue #2) ------------------------------------
def normalize_number_text(raw: Any) -> str:
    """Clean user input before parsing: Arabic digits, Arabic separators.

    Egyptians often type on an Arabic keyboard, so "٣٠٫٠٤" should mean 30.04
    instead of failing validation.
    """
    if raw is None:
        return ""
    text = str(raw).translate(_ARABIC_DIGITS)
    text = text.replace("٫", ".").replace("٬", "").replace("،", ".")
    text = text.replace(" ", "").replace("\u200f", "").replace("\u200e", "")
    return text.strip()


def parse_coordinate(raw: Any, kind: str) -> tuple[float | None, str | None]:
    """Parse one coordinate. Returns (value, error code or None)."""
    if kind == "latitude":
        low, high = -90.0, 90.0
    elif kind == "longitude":
        low, high = -180.0, 180.0
    else:  # pragma: no cover - programming error, not user input
        raise ValueError("kind must be 'latitude' or 'longitude'")

    text = normalize_number_text(raw)
    if not text:
        return None, COORDINATE_MISSING
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None, COORDINATE_NOT_NUMBER
    if not math.isfinite(value):
        return None, COORDINATE_NOT_NUMBER
    if not low <= value <= high:
        return None, COORDINATE_OUT_OF_RANGE
    return value, None


def validate_coordinates(
    latitude_raw: Any, longitude_raw: Any
) -> tuple[float | None, float | None, dict[str, str]]:
    """Validate a submitted pair. Returns (lat, lon, error codes by field)."""
    latitude, lat_error = parse_coordinate(latitude_raw, "latitude")
    longitude, lon_error = parse_coordinate(longitude_raw, "longitude")
    errors: dict[str, str] = {}
    if lat_error:
        errors["latitude"] = lat_error
    if lon_error:
        errors["longitude"] = lon_error
    if errors:
        return None, None, errors
    return latitude, longitude, {}


def coordinate_error_text(field: str, code: str, lang: str = DEFAULT_LANGUAGE) -> str:
    """The sentence shown under a rejected coordinate field."""
    return t(f"error.{field}.{code}", lang)


def has_valid_coordinates(report: Mapping[str, Any]) -> bool:
    """True when a stored report carries a usable location."""
    latitude = report.get("latitude")
    longitude = report.get("longitude")
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        return False
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return False
    return math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180


def haversine_distance_meters(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Great-circle distance in metres between two valid coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    a = min(1.0, max(0.0, a))
    return 2.0 * EARTH_RADIUS_METERS * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


# --- Report normalization ------------------------------------------------
def report_label(report: Any) -> str:
    """The short number a person reads: MTB-0007.

    The UUID stays the identity everywhere in storage; this is only what the
    screen shows, and it never changes once the report exists. A row saved
    before the numbers existed falls back to a short piece of its ID.
    """
    number = report.get("report_no") if isinstance(report, Mapping) else report
    try:
        value = int(number)
    except (TypeError, ValueError):
        if isinstance(report, Mapping):
            return str(report.get("report_id") or "")[:8]
        return ""
    return f"MTB-{value:04d}"


def report_ids(reports: Iterable[Mapping[str, Any]] | None) -> list[str]:
    """The report_id behind each row ``report_rows`` produces, in the same order.

    The table shows the short number a person reads (MTB-0007); opening a
    report needs the id storage uses. Keeping the two lists the same length is
    what lets a picked row open the report it names.
    """
    return [
        str(record.get("report_id") or record.get("id") or "")
        for record in reports or []
        if isinstance(record, Mapping)
    ]


def parse_detections(value: Any) -> list[dict[str, Any]]:
    """Accept JSON text (as stored) or an already-parsed list."""
    if isinstance(value, (list, tuple)):
        return [item for item in value if isinstance(item, Mapping)]
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "replace")
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return []
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, Mapping)]
    return []


def normalize_report(record: Mapping[str, Any]) -> dict[str, Any]:
    """Read a stored row into the canonical shape, tolerating field aliases.

    ``database.py`` uses report_id / timestamp; the modules on the map branch
    use id / created_at. Both are accepted so the app keeps working whichever
    one is merged first.
    """
    report_id = record.get("report_id")
    if report_id is None:
        report_id = record.get("id")
    timestamp = record.get("timestamp")
    if timestamp is None:
        timestamp = record.get("created_at")
    is_duplicate = record.get("is_duplicate")
    if isinstance(is_duplicate, str):
        is_duplicate = is_duplicate.strip().lower() in {"1", "true", "yes"}
    return {
        "report_id": report_id,
        "image_path": record.get("image_path"),
        "detections": parse_detections(record.get("detections")),
        "latitude": record.get("latitude"),
        "longitude": record.get("longitude"),
        "timestamp": timestamp,
        "is_duplicate": bool(is_duplicate),
        "comment": record.get("comment"),
        "defect_id": record.get("defect_id"),
        "image_width": record.get("image_width"),
        "image_height": record.get("image_height"),
        "report_no": record.get("report_no"),
        # What the report is worth a second look for (app/reports/credibility.py):
        # the photo's fingerprint, the hashed device it came from, and the read
        # itself. Absent on rows saved before the check existed.
        "photo_hash": record.get("photo_hash"),
        "device_key": record.get("device_key"),
        "credibility": record.get("credibility"),
        # The street and area the report is at, in both languages
        # (app/reporting/places.py). Absent until somebody names the point.
        "place": record.get("place"),
    }


def damage_labels(detections: Sequence[Mapping[str, Any]]) -> list[str]:
    """Sorted unique class names from a detection list (never translated)."""
    labels = set()
    for detection in detections:
        name = detection.get("class_name") or detection.get("class")
        if isinstance(name, str) and name.strip():
            labels.add(name.strip())
    return sorted(labels)


def damage_family(class_name: str) -> str | None:
    """Return the family key (D00/D10/D20/D40) for a model class name."""
    for key in DAMAGE_FAMILIES:
        if str(class_name).upper().startswith(key):
            return key
    return None


def _confidence_text(detections: Sequence[Mapping[str, Any]]) -> str:
    values = []
    for detection in detections:
        confidence = detection.get("confidence")
        if isinstance(confidence, bool) or confidence is None:
            continue
        try:
            value = float(confidence)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and 0.0 <= value <= 1.0:
            values.append(f"{value * 100:.0f}%")
    return " / ".join(values)


# --- Duplicate rule (issue #4) -------------------------------------------
def find_possible_duplicates(
    new_report: Mapping[str, Any],
    existing_reports: Iterable[Mapping[str, Any]] | None,
    threshold_meters: float = DUPLICATE_DISTANCE_THRESHOLD_METERS,
    require_same_category: bool = True,
) -> list[dict[str, Any]]:
    """Return nearby reports that share a damage category, nearest first.

    Pure function: the new report is not saved, and nothing is modified.
    """
    if not has_valid_coordinates(new_report):
        return []
    threshold = float(threshold_meters)
    if not math.isfinite(threshold) or threshold < 0:
        raise ValueError("threshold_meters must be a finite non-negative number")

    new_labels = damage_labels(parse_detections(new_report.get("detections")))
    new_families = {damage_family(label) for label in new_labels} - {None}
    new_lat = float(new_report["latitude"])
    new_lon = float(new_report["longitude"])

    matches: list[dict[str, Any]] = []
    for record in existing_reports or []:
        if not isinstance(record, Mapping):
            continue
        candidate = normalize_report(record)
        if not has_valid_coordinates(candidate):
            continue
        distance = haversine_distance_meters(
            new_lat, new_lon, float(candidate["latitude"]), float(candidate["longitude"])
        )
        if distance > threshold:
            continue
        candidate_labels = damage_labels(candidate["detections"])
        candidate_families = {damage_family(label) for label in candidate_labels} - {None}
        shared = sorted(new_families & candidate_families)
        if require_same_category and not shared:
            continue
        matches.append(
            {
                "report_id": candidate["report_id"],
                "report_no": candidate.get("report_no"),
                "label": report_label(candidate),
                "distance_meters": round(distance, 1),
                "shared_families": shared,
                "shared_labels": sorted(set(new_labels) & set(candidate_labels)),
                "timestamp": candidate["timestamp"],
                "image_path": candidate["image_path"],
            }
        )
    matches.sort(key=lambda item: item["distance_meters"])
    return matches


# --- Readable summary of a detection result ------------------------------
def _counted(n: int, family: str, lang: str) -> str:
    """Counted noun: English plural rule, Arabic singular/dual/plural rule."""
    if lang == "ar":
        if n == 1:
            key = f"family.{family}.one"
        elif n == 2:
            key = f"family.{family}.two"
        elif 3 <= n <= 10:
            key = f"family.{family}.few"
        else:
            key = f"family.{family}.many"
    else:
        key = f"family.{family}.one" if n == 1 else f"family.{family}.other"
    return t(key, lang, n=n)


def _position_key(box: Mapping[str, Any], width: int, height: int) -> str:
    try:
        x1, y1 = float(box["x1"]), float(box["y1"])
        x2, y2 = float(box["x2"]), float(box["y2"])
    except (KeyError, TypeError, ValueError):
        return "pos.unknown"
    if width <= 0 or height <= 0:
        return "pos.unknown"
    centre_x = (x1 + x2) / 2.0 / width
    centre_y = (y1 + y2) / 2.0 / height
    horizontal = "left" if centre_x < 1 / 3 else ("right" if centre_x > 2 / 3 else "middle")
    vertical = "top" if centre_y < 1 / 3 else ("bottom" if centre_y > 2 / 3 else "middle")
    if horizontal == "middle" and vertical == "middle":
        return "pos.center"
    if horizontal == "middle":
        return f"pos.{vertical}"
    if vertical == "middle":
        return f"pos.{horizontal}"
    return f"pos.{vertical}_{horizontal}"


def position_text(
    box: Mapping[str, Any],
    width: int,
    height: int,
    lang: str = DEFAULT_LANGUAGE,
    short: bool = False,
) -> str:
    """Where one detection sits in the photo, in plain words.

    ``short`` returns the two-word form ("lower right") for a table column,
    while the sentence form ("in the lower right of the photo") stays the
    default for running text.
    """
    if not box:
        return "—" if short else t("pos.unknown", lang)
    key = _position_key(box, width, height)
    if short:
        key = "pos.short." + key.split(".", 1)[1]
    return t(key, lang)


def _join_items(items: Sequence[str], lang: str) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return t("list.join2", lang, a=items[0], b=items[1])
    separator = t("list.separator", lang)
    return separator.join(items[:-1]) + t("list.join_last", lang) + items[-1]


def summarize_detections(
    detections: Sequence[Mapping[str, Any]],
    width: int,
    height: int,
    lang: str = DEFAULT_LANGUAGE,
) -> str:
    """One plain sentence describing what was found, in the chosen language."""
    if not detections:
        return t("summary.nothing", lang)

    counts: dict[str, int] = {}
    unknown = 0
    for detection in detections:
        family = damage_family(detection.get("class_name") or detection.get("class") or "")
        if family is None:
            unknown += 1
        else:
            counts[family] = counts.get(family, 0) + 1

    items = [_counted(count, family, lang) for family, count in counts.items()]
    if unknown:
        items.append(_counted(unknown, "unknown", lang))

    best = None
    for detection in detections:
        confidence = detection.get("confidence")
        if isinstance(confidence, bool) or confidence is None:
            continue
        try:
            value = float(confidence)
        except (TypeError, ValueError):
            continue
        if best is None or value > best[0]:
            best = (value, detection)

    sentence = t("summary.found", lang, items=_join_items(items, lang))
    if best is not None and isinstance(best[1].get("bbox"), Mapping):
        where = t(_position_key(best[1]["bbox"], width, height), lang)
        key = "summary.only" if len(detections) == 1 else "summary.worst"
        sentence += t(key, lang, position=where, confidence=f"{best[0] * 100:.0f}")
    else:
        sentence += t("summary.end", lang)
    return sentence


# --- Map (issue #3) ------------------------------------------------------
def _thumbnail_data_uri(image_path: Any, width: int = 180) -> str | None:
    """Small inline JPEG for the marker popup; None when the file is gone."""
    try:
        from PIL import Image

        path = Path(str(image_path))
        if not path.is_file():
            return None
        with Image.open(path) as source:
            image = source.convert("RGB")
        ratio = width / float(image.width)
        image = image.resize((width, max(1, int(image.height * ratio))))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return None


def _popup_html(
    report: Mapping[str, Any],
    latitude: float,
    longitude: float,
    lang: str = DEFAULT_LANGUAGE,
    image_bytes: bytes | None = None,
) -> str:
    from html import escape

    labels = damage_labels(report["detections"])
    damage_text = (
        escape(", ".join(labels)) if labels else escape(t("common.unknown_damage", lang))
    )
    confidence = _confidence_text(report["detections"])
    thumbnail = (
        thumbnail_data_uri(image_bytes)
        if image_bytes
        else _thumbnail_data_uri(report.get("image_path"))
    )
    maps_url = f"https://www.google.com/maps?q={latitude:.6f},{longitude:.6f}"
    image_html = (
        f'<img src="{thumbnail}" alt="report photo" '
        'style="width:100%;border-radius:6px;margin-bottom:6px;">'
        if thumbnail
        else ""
    )
    duplicate_row = (
        "<br><b style='color:#b45309;'>" + escape(t("map.popup.duplicate", lang)) + "</b>"
        if report.get("is_duplicate")
        else ""
    )
    note = str(report.get("comment") or "").strip()
    note_row = (
        "<br><b>" + escape(t("map.popup.comment", lang)) + ":</b> " + escape(note)
        if note
        else ""
    )
    direction = "rtl" if is_rtl(lang) else "ltr"
    return f"""
    <div dir="{direction}" style="font-family: system-ui, sans-serif; min-width: 200px; line-height: 1.6;">
        {image_html}
        <b>{escape(t("map.popup.report", lang))}:</b> {escape(report_label(report))}<br>
        <b>{escape(t("map.popup.type", lang))}:</b> {damage_text}<br>
        <b>{escape(t("map.popup.confidence", lang))}:</b> {escape(confidence) if confidence else "—"}<br>
        <b>{escape(t("map.popup.date", lang))}:</b> {escape(format_local_time(report.get("timestamp")))}<br>
        <b>{escape(t("map.popup.location", lang))}:</b> {latitude:.5f}, {longitude:.5f}{duplicate_row}{note_row}<br>
        <a href="{maps_url}" target="_blank" rel="noopener noreferrer">{escape(t("map.popup.open_maps", lang))}</a>
    </div>
    """


def build_damage_map(
    reports: Iterable[Mapping[str, Any]] | None,
    lang: str = DEFAULT_LANGUAGE,
    center: tuple[float, float] = DEFAULT_MAP_CENTER,
    zoom: int = DEFAULT_MAP_ZOOM,
    images: Mapping[str, bytes] | None = None,
) -> folium.Map:
    """Build a Folium map with one marker per report that has valid coordinates.

    ``images`` maps report ID to the stored photo bytes, for the popup
    thumbnail; when it is missing, the photo is read from ``image_path``.
    """
    points: list[tuple[dict[str, Any], float, float]] = []
    for record in reports or []:
        if not isinstance(record, Mapping):
            continue
        report = normalize_report(record)
        if has_valid_coordinates(report):
            points.append((report, float(report["latitude"]), float(report["longitude"])))

    latitudes = [point[1] for point in points]
    longitudes = [point[2] for point in points]
    spread = (
        max(max(latitudes) - min(latitudes), max(longitudes) - min(longitudes))
        if points
        else 0.0
    )
    if len(points) == 1:
        location = [points[0][1], points[0][2]]
        zoom_start = SINGLE_MARKER_ZOOM
    elif points and spread <= CLUSTER_SPREAD_DEGREES:
        # Reports on the same corner: stay at street level instead of letting
        # fit_bounds zoom out to the whole country.
        location = [points[-1][1], points[-1][2]]
        zoom_start = SINGLE_MARKER_ZOOM
    else:
        location = [center[0], center[1]]
        zoom_start = zoom

    damage_map = folium.Map(
        location=location,
        zoom_start=zoom_start,
        control_scale=True,
        tiles=IMAGERY_TILES,
        attr=IMAGERY_ATTRIBUTION,
        name=t("map.layer.imagery", lang),
    )
    folium.TileLayer(
        STREET_TILES, name=t("map.layer.street", lang), show=False
    ).add_to(damage_map)
    folium.LayerControl(collapsed=True).add_to(damage_map)

    for report, latitude, longitude in points:
        families = {damage_family(label) for label in damage_labels(report["detections"])}
        colour = "red" if "D40" in families else "orange"
        folium.Marker(
            location=[latitude, longitude],
            popup=folium.Popup(
                _popup_html(
                    report,
                    latitude,
                    longitude,
                    lang,
                    (images or {}).get(str(report.get("report_id"))),
                ),
                max_width=300,
            ),
            tooltip=t("map.tooltip", lang, id=report_label(report)),
            icon=folium.Icon(color=colour, icon="info-sign"),
        ).add_to(damage_map)

    if len(points) > 1 and spread > CLUSTER_SPREAD_DEGREES:
        damage_map.fit_bounds(
            [[min(latitudes), min(longitudes)], [max(latitudes), max(longitudes)]]
        )
    return quiet_attribution(damage_map)


def map_html(
    reports: Iterable[Mapping[str, Any]] | None,
    lang: str = DEFAULT_LANGUAGE,
    images: Mapping[str, bytes] | None = None,
) -> str:
    """Rendered HTML for st.iframe (no extra Streamlit plugin needed)."""
    return build_damage_map(reports, lang, images=images).get_root().render()


# --- Time and table rows -------------------------------------------------
DISPLAY_TIMEZONE = "Africa/Cairo"


def format_local_time(value: Any, tz: str = DISPLAY_TIMEZONE) -> str:
    """Show a stored UTC timestamp in Cairo local time (storage stays UTC)."""
    if value in (None, ""):
        return "—"
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo

        parsed = parsed.astimezone(ZoneInfo(tz))
    except Exception:
        parsed = parsed.astimezone()
    return parsed.strftime("%Y-%m-%d %H:%M")


def ltr(text: Any) -> str:
    """Wrap a code-like value (id, date) so Arabic text cannot reorder it."""
    return "\u2066" + str(text) + "\u2069"


def report_rows(
    reports: Iterable[Mapping[str, Any]] | None,
    lang: str = DEFAULT_LANGUAGE,
    label: Callable[[str], str] | None = None,
    places: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Rows for the saved-reports table, newest first.

    ``label`` turns a raw model class name (``D40-Pothole``) into the plain name
    the rest of the app shows. Storage keeps the raw name either way.

    ``places`` maps a report ID to the street and area it is at, so the location
    column reads "El Gomhoria St, Downtown · 30.04440, 31.23570" instead of two
    numbers nobody can act on. A report missing from it shows the coordinates
    alone, which is what the column held before.
    """
    named = places or {}
    rows = []
    for record in reports or []:
        if not isinstance(record, Mapping):
            continue
        report = normalize_report(record)
        labels = damage_labels(report["detections"])
        if label is not None:
            labels = sorted({label(name) for name in labels})
        if has_valid_coordinates(report):
            place = named.get(str(report.get("report_id"))) or report.get("place")
            location = place_label(place, lang, report["latitude"], report["longitude"])
        else:
            location = "—"
        rows.append(
            {
                t("spec.table.id", lang): report_label(report),
                t("spec.table.date", lang): format_local_time(report["timestamp"]),
                t("spec.table.type", lang): ", ".join(labels) if labels else "—",
                t("spec.table.location", lang): location,
                t("spec.table.duplicate", lang): t(
                    "common.yes" if report["is_duplicate"] else "common.no", lang
                ),
                t("spec.table.comment", lang): str(report.get("comment") or "").strip()
                or "—",
                "_sort": str(report["timestamp"] or ""),
            }
        )
    rows.sort(key=lambda row: row["_sort"], reverse=True)
    for row in rows:
        row.pop("_sort")
    return rows


# --- Board figures (reports today, damage-type mix) ----------------------
def _local_moment(value: Any, tz: str = DISPLAY_TIMEZONE) -> datetime | None:
    """Parse a stored UTC timestamp into the display timezone, or None."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo

        return parsed.astimezone(ZoneInfo(tz))
    except Exception:
        return parsed


def reports_today(
    reports: Iterable[Mapping[str, Any]] | None,
    now: datetime | None = None,
    tz: str = DISPLAY_TIMEZONE,
) -> int:
    """How many reports were recorded on the current local day.

    The day is the display timezone's day (Cairo), so a report filed at 23:30
    UTC counts on the day the specialists saw it, not the UTC day.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    local_now = _local_moment(reference.isoformat(), tz)
    if local_now is None:
        return 0
    today = local_now.date()
    count = 0
    for record in reports or []:
        if not isinstance(record, Mapping):
            continue
        moment = _local_moment(normalize_report(record).get("timestamp"), tz)
        if moment is not None and moment.date() == today:
            count += 1
    return count


def damage_type_breakdown(
    reports: Iterable[Mapping[str, Any]] | None,
) -> list[tuple[str, int]]:
    """Reports per damage family, biggest first.

    A report counts once for each family it contains (a photo with a pothole
    and an alligator crack adds one to both), so the numbers can add up to more
    than the number of reports. Anything the model reports outside the known
    families lands in "unknown".
    """
    counts: dict[str, int] = {}
    for record in reports or []:
        if not isinstance(record, Mapping):
            continue
        families: set[str] = set()
        unknown = False
        for detection in normalize_report(record)["detections"]:
            family = damage_family(detection.get("class_name") or detection.get("class") or "")
            if family is None:
                unknown = True
            else:
                families.add(family)
        for family in families:
            counts[family] = counts.get(family, 0) + 1
        if unknown:
            counts["unknown"] = counts.get("unknown", 0) + 1
    order = {key: index for index, key in enumerate(DAMAGE_FAMILIES)}
    return sorted(counts.items(), key=lambda item: (-item[1], order.get(item[0], len(order))))


# --- Model weights -------------------------------------------------------
def sha256_of_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_model_weights(
    models_dir: str | os.PathLike[str],
    url: str = MODEL_URL,
    expected_size: int = MODEL_SIZE_BYTES,
    expected_sha256: str = MODEL_SHA256,
) -> Path:
    """Return a verified weights path, downloading the pinned checkpoint once.

    Streamlit Community Cloud does not keep the gitignored weights between
    builds, so the app fetches them on first use. The download is checked by
    size and SHA-256 before it is moved into place.
    """
    models_path = Path(models_dir)
    target = models_path / MODEL_FILENAME

    def verified(path: Path) -> bool:
        return (
            path.is_file()
            and path.stat().st_size == expected_size
            and sha256_of_file(path) == expected_sha256
        )

    if verified(target):
        return target

    if models_path.exists() and not os.access(models_path, os.W_OK):
        models_path = Path(tempfile.mkdtemp(prefix="matab-models-"))
        target = models_path / MODEL_FILENAME

    models_path.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "matab-dashboard"})
    with urllib.request.urlopen(request, timeout=180) as response, open(partial, "wb") as handle:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            handle.write(chunk)
    size = partial.stat().st_size
    if size != expected_size:
        partial.unlink(missing_ok=True)
        raise RuntimeError(
            f"weights download was {size} bytes, expected {expected_size}; try again"
        )
    if sha256_of_file(partial) != expected_sha256:
        partial.unlink(missing_ok=True)
        raise RuntimeError("weights download did not match the pinned SHA-256; try again")
    partial.replace(target)
    return target
