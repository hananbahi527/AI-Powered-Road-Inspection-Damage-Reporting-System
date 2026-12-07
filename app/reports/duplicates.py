import math
from typing import Any, Dict, List, Optional, Tuple

from app.config import (
    CLASS_KEYS,
    DUPLICATE_DISTANCE_THRESHOLD_METERS,
    EARTH_RADIUS_METERS,
    ID_KEYS,
    LAT_KEYS,
    LON_KEYS,
)


def _get_first_value(data: Dict[str, Any], keys: Tuple[str, ...]) -> Any:
    """Return the first non-empty value matching any of the given keys."""
    if not isinstance(data, dict):
        return None
    for key in keys:
        if key in data and data[key] is not None:
            value = data[key]
            if isinstance(value, str) and not value.strip():
                continue
            return value
    return None


def _parse_float(value: Any) -> Optional[float]:
    """Safely convert a value to a finite float, rejecting booleans and invalid values."""
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def get_valid_coordinates(report: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """Extract and validate (latitude, longitude) coordinates from a report."""
    raw_lat = _get_first_value(report, LAT_KEYS)
    raw_lon = _get_first_value(report, LON_KEYS)

    lat = _parse_float(raw_lat)
    lon = _parse_float(raw_lon)

    if lat is None or lon is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return (lat, lon)


def haversine_distance_meters(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Compute great-circle distance in meters between two coordinates using Haversine."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(d_lambda / 2.0) ** 2)
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_METERS * c


def _normalize_damage_types(report: Dict[str, Any]) -> List[str]:
    """Extract and normalize damage type labels for case-insensitive comparison."""
    raw_classes = _get_first_value(report, CLASS_KEYS)
    if raw_classes is None:
        return []

    items: List[Any]
    if isinstance(raw_classes, (list, tuple, set)):
        items = list(raw_classes)
    else:
        items = [raw_classes]

    normalized: List[str] = []
    for item in items:
        if item is None:
            continue
        text = str(item).strip().lower()
        if text and text not in normalized:
            normalized.append(text)
    return normalized


def find_possible_duplicates(
    new_report: Dict[str, Any],
    existing_reports: List[Dict[str, Any]],
    threshold_meters: float = DUPLICATE_DISTANCE_THRESHOLD_METERS,
    require_same_damage_type: bool = True,
) -> List[Dict[str, Any]]:
    """
    Find existing reports that may be duplicates based on distance and damage type
    without modifying or deleting any report records.
    """
    new_coords = get_valid_coordinates(new_report)
    if new_coords is None or not existing_reports:
        return []

    new_lat, new_lon = new_coords
    new_types = set(_normalize_damage_types(new_report))
    matches: List[Dict[str, Any]] = []

    for index, existing in enumerate(existing_reports):
        if not isinstance(existing, dict):
            continue

        existing_coords = get_valid_coordinates(existing)
        if existing_coords is None:
            continue

        ex_lat, ex_lon = existing_coords
        distance = haversine_distance_meters(new_lat, new_lon, ex_lat, ex_lon)

        if distance > threshold_meters:
            continue

        existing_types_list = _normalize_damage_types(existing)
        existing_types_set = set(existing_types_list)

        if require_same_damage_type and new_types and existing_types_set:
            matched_types = sorted(new_types.intersection(existing_types_set))
            if not matched_types:
                continue
        else:
            matched_types = sorted(existing_types_list)

        existing_id = _get_first_value(existing, ID_KEYS)
        if existing_id is None:
            existing_id = f"index_{index}"

        matches.append(
            {
                "report_id": existing_id,
                "distance_meters": round(distance, 2),
                "matched_damage_types": matched_types,
                "report": existing,
            }
        )

    matches.sort(key=lambda item: item["distance_meters"])
    return matches