"""Optional device location for the report map.

The phone already knows where it is, so the citizen can ask the browser for that
position instead of hunting for the spot on the map. It stays optional: tapping
the map keeps working exactly as before, and every failure here turns into one
plain sentence, never a broken page.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

_ASSET_DIR = Path(__file__).with_name("geolocate_asset")

LAT_MIN, LAT_MAX = -90.0, 90.0
LON_MIN, LON_MAX = -180.0, 180.0

# What the browser can tell us when it cannot produce a position.
ERROR_CODES = ("denied", "unavailable", "timeout", "unsupported")

_component = None


def _load_component():
    """Declare the button component once; None when Streamlit cannot serve it."""
    global _component
    if _component is None:
        try:
            import streamlit.components.v1 as components

            _component = components.declare_component(
                "matab_geolocate", path=str(_ASSET_DIR)
            )
        except Exception:
            return None
    return _component


def parse_result(payload: Any) -> tuple[tuple[float, float] | None, str | None]:
    """Read what the browser sent: a point, an error code, or nothing yet.

    A payload we cannot trust (missing, non-numeric, out of range) is treated as
    "no position" rather than an error, so the page simply keeps the map tap.
    """
    if not isinstance(payload, Mapping):
        return None, None
    error = payload.get("error")
    if isinstance(error, str) and error in ERROR_CODES:
        return None, error
    try:
        latitude = float(payload.get("lat"))
        longitude = float(payload.get("lon"))
    except (TypeError, ValueError):
        return None, None
    if not (LAT_MIN <= latitude <= LAT_MAX and LON_MIN <= longitude <= LON_MAX):
        return None, "unavailable"
    return (latitude, longitude), None


def accuracy_of(payload: Any) -> float | None:
    """The reported accuracy in metres, when the browser gave one."""
    if not isinstance(payload, Mapping):
        return None
    value = payload.get("accuracy")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number >= 0 else None


def use_location(lang: str = "en", label: str = "", key: str = "geolocate") -> Any:
    """Render the "use my location" button and return its last value. Never raises."""
    component = _load_component()
    if component is None:
        return None
    try:
        return component(label=label, lang=lang, key=key, default=None)
    except Exception:
        return None
