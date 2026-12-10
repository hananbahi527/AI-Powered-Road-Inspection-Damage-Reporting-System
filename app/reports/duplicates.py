"""Coordinate validation and conservative duplicate-report warnings.

Reports follow the Matabb README shape: ``id``, ``created_at``, ``image_path``,
``detections`` (each with ``class``, ``confidence``, and ``bbox``),
``latitude``, ``longitude``, ``location_source``, and
``possible_duplicate_of``. Detector output's ``class_name`` field is supported only through
``adapt_detector_report`` below. The dashboard/database shape is also supported
through that explicit adapter: ``report_id`` maps to ``id``, ``timestamp`` maps
to ``created_at``, and each detection's ``class_name`` maps to ``class``.

Call ``find_possible_duplicates(new_report, get_all_reports())`` with the
database's returned dictionaries. Results use ``report_id``, ``distance_meters``,
``matched_damage_types``, and ``reason``; optional ``timestamp`` and
``image_path`` are carried through. A report without a valid persisted ID is
not returned as a possible match. Use ``adapt_duplicate_match_for_dashboard``
when a caller specifically expects the dashboard's ``shared_families`` key.

The default duplicate radius is 25 metres. This is an MVP screening threshold,
not proof that two reports describe one defect. GPS error, road geometry,
divided roads, and separate nearby defects can cause false matches or misses.
Zero metres is allowed and only matches identical coordinates. Reports are
never changed, deleted, or merged by this module.
"""

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple


DUPLICATE_DISTANCE_THRESHOLD_METERS = 25.0
EARTH_RADIUS_METERS = 6_371_000.0

REPORT_ID_FIELD = "id"
LATITUDE_FIELD = "latitude"
LONGITUDE_FIELD = "longitude"
DETECTIONS_FIELD = "detections"
DAMAGE_CLASS_FIELD = "class"
DETECTOR_CLASS_NAME_FIELD = "class_name"


def _get_first_value(data: Dict[str, Any], keys: Tuple[str, ...]) -> Any:
    """Return the first non-empty value among explicitly supplied field names."""
    if not isinstance(data, dict):
        return None
    for key in keys:
        if key in data and data[key] is not None:
            value = data[key]
            if isinstance(value, str) and not value.strip():
                continue
            return value
    return None


def adapt_detector_report(report: Dict[str, Any]) -> Dict[str, Any]:
    """Explicitly adapt stored dashboard fields to the map/duplicate schema.

    ``report_id`` and ``timestamp`` are copied verbatim to ``id`` and
    ``created_at`` only when their canonical counterparts are absent or empty.
    Detection ``class_name`` is copied verbatim to ``class`` only when ``class``
    is absent. No ID or timestamp is generated. The input report and nested
    detections are copied, never mutated.
    """
    if not isinstance(report, dict):
        return {}
    adapted = dict(report)
    report_id = _get_first_value(report, (REPORT_ID_FIELD, "report_id"))
    if report_id is not None:
        adapted[REPORT_ID_FIELD] = report_id
    timestamp = _get_first_value(report, ("created_at", "timestamp"))
    if timestamp is not None:
        adapted["created_at"] = timestamp
    detections = report.get(DETECTIONS_FIELD)
    if isinstance(detections, (list, tuple)):
        normalized = []
        for detection in detections:
            if not isinstance(detection, dict):
                continue
            item = dict(detection)
            if DAMAGE_CLASS_FIELD not in item and DETECTOR_CLASS_NAME_FIELD in item:
                item[DAMAGE_CLASS_FIELD] = item[DETECTOR_CLASS_NAME_FIELD]
            normalized.append(item)
        adapted[DETECTIONS_FIELD] = normalized
    return adapted


def _parse_float(value: Any) -> Optional[float]:
    """Convert a finite numeric value safely, rejecting booleans and overflow."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def get_valid_coordinates(report: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """Return canonical ``(latitude, longitude)`` coordinates if valid."""
    if not isinstance(report, dict):
        return None
    latitude = _parse_float(report.get(LATITUDE_FIELD))
    longitude = _parse_float(report.get(LONGITUDE_FIELD))
    if latitude is None or longitude is None:
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None
    return latitude, longitude


def _damage_types(report: Dict[str, Any]) -> List[str]:
    """Read normalized detection classes from the canonical nested report data."""
    adapted = adapt_detector_report(report)
    detections = adapted.get(DETECTIONS_FIELD)
    if not isinstance(detections, list):
        return []
    labels = set()
    for detection in detections:
        if not isinstance(detection, dict):
            continue
        value = detection.get(DAMAGE_CLASS_FIELD)
        values = value if isinstance(value, (list, tuple, set)) else [value]
        for item in values:
            if item is not None:
                text = str(item).strip()
                if text:
                    labels.add(text.casefold())
    return sorted(labels)


def haversine_distance_meters(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Compute great-circle distance in metres between validated coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    central_angle = 2.0 * math.atan2(
        math.sqrt(min(1.0, max(0.0, a))),
        math.sqrt(max(0.0, 1.0 - min(1.0, max(0.0, a)))),
    )
    return EARTH_RADIUS_METERS * central_angle


def _validate_threshold(value: Any) -> float:
    """Validate a numeric, finite, non-negative duplicate distance."""
    if value is None or isinstance(value, (bool, str, bytes)):
        raise ValueError("threshold_meters must be a finite non-negative number")
    try:
        threshold = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            "threshold_meters must be a finite non-negative number"
        ) from exc
    if not math.isfinite(threshold) or threshold < 0:
        raise ValueError("threshold_meters must be a finite non-negative number")
    return threshold


def _valid_report_id(value: Any) -> bool:
    """Accept persisted scalar IDs without trimming, coercing, or synthesizing."""
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, int)


def _dashboard_families(labels: Iterable[str]) -> List[str]:
    """Map detector labels to the D00/D10/D20/D40 keys used by the dashboard."""
    families = set()
    for label in labels:
        upper = label.strip().upper()
        for family in ("D00", "D10", "D20", "D40"):
            if upper == family or upper.startswith(family + "-") or upper.startswith(family + "_"):
                families.add(family)
                break
    return sorted(families)


def adapt_duplicate_match_for_dashboard(match: Dict[str, Any]) -> Dict[str, Any]:
    """Adapt this module's match result to the dashboard's existing key names.

    The stable module contract remains ``report_id`` / ``matched_damage_types``.
    This adapter maps the shared categories to the dashboard's ``shared_families``
    field and passes through available timestamp/image metadata.
    """
    if not isinstance(match, dict):
        return {}
    damage_types = match.get("matched_damage_types", [])
    if not isinstance(damage_types, (list, tuple, set)):
        damage_types = []
    adapted = {
        "report_id": match.get("report_id"),
        "distance_meters": match.get("distance_meters"),
        "shared_families": _dashboard_families(damage_types),
    }
    for key in ("timestamp", "image_path"):
        if key in match:
            adapted[key] = match[key]
    return adapted


def find_possible_duplicates(
    new_report: Dict[str, Any],
    existing_reports: Iterable[Dict[str, Any]],
    threshold_meters: float = DUPLICATE_DISTANCE_THRESHOLD_METERS,
    require_same_damage_type: bool = True,
) -> List[Dict[str, Any]]:
    """Return nearby report summaries for human review; never mutate source data.

    By default both reports must have at least one matching known damage class.
    Missing/unknown classes do not count as a match. Set
    ``require_same_damage_type=False`` to use proximity alone; the result reason
    will state that no category match was required. A stored record with the
    same valid ID as the incoming report is excluded from the results.
    """
    threshold = _validate_threshold(threshold_meters)
    new_report = adapt_detector_report(new_report)
    new_coordinates = get_valid_coordinates(new_report)
    if new_coordinates is None or existing_reports is None:
        return []

    new_types = set(_damage_types(new_report))
    matches: List[Tuple[float, int, Dict[str, Any]]] = []
    for index, existing in enumerate(existing_reports):
        if not isinstance(existing, dict):
            continue
        existing = adapt_detector_report(existing)
        existing_coordinates = get_valid_coordinates(existing)
        if existing_coordinates is None:
            continue

        existing_id = existing.get(REPORT_ID_FIELD)
        if not _valid_report_id(existing_id):
            continue
        new_id = new_report.get(REPORT_ID_FIELD)
        if _valid_report_id(new_id) and existing_id == new_id:
            continue

        distance = haversine_distance_meters(
            new_coordinates[0],
            new_coordinates[1],
            existing_coordinates[0],
            existing_coordinates[1],
        )
        if distance > threshold:
            continue

        existing_types = set(_damage_types(existing))
        shared_types = sorted(new_types.intersection(existing_types))
        if require_same_damage_type and not shared_types:
            continue

        reason = (
            "nearby and matching damage category"
            if shared_types
            else "nearby; category matching was not required"
        )
        matches.append(
            (
                distance,
                index,
                {
                    "report_id": existing_id,
                    "distance_meters": round(distance, 2),
                    "matched_damage_types": shared_types,
                    "reason": reason,
                    "timestamp": existing.get("created_at"),
                    "image_path": existing.get("image_path"),
                },
            )
        )

    matches.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in matches]
