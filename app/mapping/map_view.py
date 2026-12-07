from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import folium
from folium.plugins import LocateControl, MarkerCluster

from app.config import (
    CLASS_KEYS,
    CONF_KEYS,
    DAMAGE_COLORS,
    DEFAULT_MAP_CENTER,
    DEFAULT_MAP_ZOOM,
    DEFAULT_MARKER_COLOR,
    ID_KEYS,
    MAP_TILES,
    MAP_TILES_ATTR,
    PROJECT_NAME,
    SATELLITE_TILES,
    SATELLITE_TILES_ATTR,
    TIME_KEYS,
)
from app.reports.duplicates import _get_first_value, get_valid_coordinates


def _format_damage_text(report: Dict[str, Any]) -> Tuple[str, str]:
    """Return (display damage label, marker color) for a report."""
    raw_damage = _get_first_value(report, CLASS_KEYS)
    if raw_damage is None:
        return "Unknown", DEFAULT_MARKER_COLOR

    if isinstance(raw_damage, (list, tuple, set)):
        cleaned = [
            str(item).strip()
            for item in raw_damage
            if item is not None and str(item).strip()
        ]
        text = ", ".join(cleaned) if cleaned else "Unknown"
        primary_key = cleaned[0].lower() if cleaned else ""
    else:
        text = str(raw_damage).strip() or "Unknown"
        primary_key = text.lower()

    color = DAMAGE_COLORS.get(primary_key, DEFAULT_MARKER_COLOR)
    return text, color


def _format_confidence_text(report: Dict[str, Any]) -> Optional[str]:
    """Format confidence score as a percentage string if available."""
    raw_conf = _get_first_value(report, CONF_KEYS)
    if raw_conf is None or isinstance(raw_conf, bool):
        return None
    try:
        val = float(raw_conf)
    except (TypeError, ValueError):
        return str(raw_conf)
    if 0.0 <= val <= 1.0:
        return f"{val * 100:.1f}%"
    return f"{val:.1f}%"


def build_damage_map(
    reports: Optional[List[Dict[str, Any]]] = None,
    use_cluster: bool = True,
    enable_locate: bool = True,
) -> folium.Map:
    """Build a Folium map with markers for reports that contain valid coordinates."""
    safe_reports = reports or []
    valid_points: List[Tuple[Dict[str, Any], float, float]] = []

    # Filter out reports with missing or invalid coordinates safely
    for rep in safe_reports:
        if not isinstance(rep, dict):
            continue
        coords = get_valid_coordinates(rep)
        if coords is not None:
            valid_points.append((rep, coords[0], coords[1]))

    if valid_points:
        center_lat = sum(p[1] for p in valid_points) / len(valid_points)
        center_lon = sum(p[2] for p in valid_points) / len(valid_points)
        center = [center_lat, center_lon]
    else:
        center = list(DEFAULT_MAP_CENTER)

    m = folium.Map(
        location=center,
        zoom_start=DEFAULT_MAP_ZOOM,
        tiles=MAP_TILES,
        attr=MAP_TILES_ATTR,
        control_scale=True,
    )

    folium.TileLayer(
        tiles=SATELLITE_TILES,
        attr=SATELLITE_TILES_ATTR,
        name="Satellite Imagery",
        overlay=False,
        control=True,
    ).add_to(m)

    target_container: Any = (
        MarkerCluster(name=f"{PROJECT_NAME} Reports").add_to(m) if use_cluster else m
    )

    for idx, (report, lat, lon) in enumerate(valid_points, start=1):
        rep_id = _get_first_value(report, ID_KEYS)
        rep_id_text = str(rep_id) if rep_id is not None else f"#{idx}"

        damage_text, marker_color = _format_damage_text(report)
        timestamp_val = _get_first_value(report, TIME_KEYS)
        timestamp_text = str(timestamp_val) if timestamp_val is not None else "N/A"
        confidence_text = _format_confidence_text(report)

        gmaps_url = f"https://www.google.com/maps?q={lat},{lon}"
        conf_row = f"<b>Confidence:</b> {confidence_text}<br>" if confidence_text else ""

        popup_html = f"""
        <div style="font-family: Arial, sans-serif; min-width: 200px; line-height: 1.5;">
            <b>Report ID:</b> {rep_id_text}<br>
            <b>Damage Type:</b> {damage_text}<br>
            {conf_row}
            <b>Timestamp:</b> {timestamp_text}<br>
            <b>Coordinates:</b> {lat:.6f}, {lon:.6f}<br>
            <a href="{gmaps_url}" target="_blank" rel="noopener noreferrer">Open in Google Maps</a>
        </div>
        """

        tooltip_text = f"Report {rep_id_text} - {damage_text}"

        folium.Marker(
            location=[lat, lon],
            popup=folium.Popup(popup_html, max_width=280),
            tooltip=tooltip_text,
            icon=folium.Icon(color=marker_color, icon="info-sign"),
        ).add_to(target_container)

    # Automatic user location: one button that locates and keeps tracking the user
    if enable_locate:
        LocateControl(
            auto_start=False,
            position="topleft",
            keepCurrentZoomLevel=False,
            drawCircle=True,
            locateOptions={"enableHighAccuracy": True, "watch": True},
            strings={
                "title": "Show my location",
                "popup": "You are within {distance} {unit} from this point",
            },
        ).add_to(m)

    folium.LayerControl(position="topright").add_to(m)
    return m


def save_map_html(
    reports: Optional[List[Dict[str, Any]]],
    output_path: Union[str, Path] = "damage_map.html",
) -> str:
    """Save the rendered Folium map to an HTML file and return its resolved path."""
    destination = Path(output_path)
    if destination.parent and str(destination.parent) not in (".", ""):
        destination.parent.mkdir(parents=True, exist_ok=True)

    damage_map = build_damage_map(reports)
    damage_map.save(str(destination))
    return str(destination.resolve())