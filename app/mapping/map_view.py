"""Folium map rendering for the canonical Matabb report schema.

Pass a list of reports or a zero-argument report loader such as the shared
repository's ``get_all_reports`` function. Dashboard records using
``report_id``/``timestamp`` and detections using ``class_name`` are explicitly
adapted to this module's ``id``/``created_at``/``class`` names. For example:
``build_damage_map(get_all_reports)``. The loader is called every time the map
is built, so an application rerun can show newly saved records without
hard-coded map data. Missing persisted IDs are displayed as ``N/A``; the map
does not invent IDs.

Esri World Street Map and World Imagery tiles are used with provider credit in
the visible Leaflet attribution control. The services are subject to Esri's
terms: https://www.esri.com/en-us/legal/terms/web-site-service. They are not
public-domain assets: check current Esri and third-party terms before use,
especially for commercial, offline, bulk, or redistributed use. Folium must
be installed in the Python environment (``python -m pip install folium``).
Esri's published source attribution can change, so review it periodically.
"""

from html import escape
import math
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, Union

import folium
from folium.plugins import LocateControl, MarkerCluster

from app.reports.duplicates import (
    adapt_detector_report,
    get_valid_coordinates,
)


PROJECT_NAME = "Matabb"
DEFAULT_MAP_CENTER = (29.9792, 31.1342)
DEFAULT_MAP_ZOOM = 6
SINGLE_MARKER_ZOOM = 14
DEFAULT_MARKER_COLOR = "gray"
DAMAGE_COLORS = {
    "crack": "orange",
    "d00-longitudinalcrack": "orange",
    "d10-transversecrack": "orange",
    "d20-alligatorcrack": "red",
    "d40-pothole": "darkred",
    "pothole": "darkred",
}

MAP_TILES = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/"
    "MapServer/tile/{z}/{y}/{x}"
)
MAP_TILES_ATTR = (
    'Tiles &copy; Esri &mdash; Sources: Esri, DeLorme, HERE, USGS, Intermap, '
    'iPC, NRCAN, Esri Japan, METI, Esri China (Hong Kong), Esri (Thailand), '
    'MapmyIndia, and Tomtom. '
    '<a href="https://www.esri.com/en-us/legal/terms/web-site-service" '
    'target="_blank" rel="noopener">Esri service terms</a> | '
    '<a href="https://goto.arcgisonline.com/maps/World_Street_Map" '
    'target="_blank" rel="noopener">World Street Map details</a>'
)
SATELLITE_TILES = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
    "MapServer/tile/{z}/{y}/{x}"
)
SATELLITE_TILES_ATTR = (
    'Tiles &copy; Esri &mdash; Source: Esri, Vantor, Earthstar Geographics, '
    'and the GIS User Community. '
    '<a href="https://www.esri.com/en-us/legal/terms/web-site-service" '
    'target="_blank" rel="noopener">Esri service terms</a> | '
    '<a href="https://goto.arcgisonline.com/maps/World_Imagery" '
    'target="_blank" rel="noopener">World Imagery details</a>'
)


def _report_damage_labels(report: Dict[str, Any]) -> List[str]:
    """Return sorted unique damage labels from nested canonical detections."""
    adapted = adapt_detector_report(report)
    detections = adapted.get("detections")
    if not isinstance(detections, list):
        return []
    labels: Dict[str, str] = {}
    for detection in detections:
        if not isinstance(detection, dict):
            continue
        value = detection.get("class")
        values = value if isinstance(value, (list, tuple, set)) else [value]
        for item in values:
            if item is None:
                continue
            label = str(item).strip()
            if label:
                normalized = label.casefold()
                if normalized not in labels or label < labels[normalized]:
                    labels[normalized] = label
    return [labels[key] for key in sorted(labels)]


def _format_damage_text(report: Dict[str, Any]) -> Tuple[str, str]:
    """Format deterministic labels and select a stable marker color."""
    labels = _report_damage_labels(report)
    if not labels:
        return "Unknown", DEFAULT_MARKER_COLOR
    color = next(
        (
            DAMAGE_COLORS[label.casefold()]
            for label in labels
            if label.casefold() in DAMAGE_COLORS
        ),
        DEFAULT_MARKER_COLOR,
    )
    return ", ".join(labels), color


def _safe_confidence(value: Any) -> Optional[str]:
    """Validate a confidence value before formatting it for display."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (list, tuple, set, dict)):
        return None
    try:
        confidence = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        return None
    return f"{confidence * 100:.1f}%"


def _format_confidence_text(report: Dict[str, Any]) -> Optional[str]:
    """Return percentages for valid detection scores only; never echo raw input."""
    adapted = adapt_detector_report(report)
    detections = adapted.get("detections")
    if not isinstance(detections, list):
        return None
    scores = []
    for detection in detections:
        if isinstance(detection, dict):
            score = _safe_confidence(detection.get("confidence"))
            if score is not None:
                scores.append(score)
    return ", ".join(scores) or None


def _safe_text(value: Any, fallback: str = "N/A") -> str:
    """Escape any report-provided text for HTML text/attribute contexts."""
    if value is None:
        value = fallback
    try:
        return escape(str(value), quote=True)
    except Exception:
        return escape(fallback, quote=True)


def _report_id_value(value: Any) -> str:
    """Return a real scalar ID as text or N/A; never manufacture an ID."""
    if isinstance(value, bool) or value is None:
        return "N/A"
    if isinstance(value, str):
        return value if value.strip() else "N/A"
    if isinstance(value, int):
        try:
            return str(value)
        except (ValueError, OverflowError):
            return "N/A"
    return "N/A"


def _resolve_reports(
    reports: Optional[Union[Iterable[Dict[str, Any]], Callable[[], Iterable[Dict[str, Any]]]]]
) -> Iterable[Dict[str, Any]]:
    """Read current reports, calling a repository loader on every map build."""
    current = reports() if callable(reports) else reports
    return () if current is None else current


def _map_markers(map_object: folium.Map, use_cluster: bool) -> Any:
    if use_cluster:
        return MarkerCluster(name=f"{PROJECT_NAME} Reports").add_to(map_object)
    return map_object


def build_damage_map(
    reports: Optional[Union[Iterable[Dict[str, Any]], Callable[[], Iterable[Dict[str, Any]]]]] = None,
    use_cluster: bool = True,
    enable_locate: bool = True,
    *,
    popup_html: Optional[Callable[[Dict[str, Any], float, float], str]] = None,
    tooltip_text: Optional[Callable[[Dict[str, Any]], str]] = None,
    layer_names: Tuple[str, str] = ("Street Map", "Satellite Imagery"),
    satellite_first: bool = False,
    same_spot_degrees: float = 0.0,
) -> folium.Map:
    """Build a map from canonical reports or a loader for the shared data store.

    A loader (for example, ``get_all_reports`` once Issue #5 provides the
    repository function) is called on each build/rerun to pick up new reports.
    The default empty view is centered near Giza. One marker is centered at its
    coordinate; multiple markers fit the full coordinate bounds.

    ``popup_html`` and ``tooltip_text`` replace the default English texts; they
    must return HTML that is already escaped. ``layer_names`` is (street,
    satellite). Reports spread over at most ``same_spot_degrees`` open at street
    level instead of fitting bounds.
    """
    valid_points: List[Tuple[Dict[str, Any], float, float]] = []
    for report in _resolve_reports(reports):
        if not isinstance(report, dict):
            continue
        adapted = adapt_detector_report(report)
        coordinates = get_valid_coordinates(adapted)
        if coordinates is not None:
            valid_points.append((adapted, coordinates[0], coordinates[1]))

    latitudes = [point[1] for point in valid_points]
    longitudes = [point[2] for point in valid_points]
    spread = (
        max(max(latitudes) - min(latitudes), max(longitudes) - min(longitudes))
        if valid_points
        else 0.0
    )
    same_spot = len(valid_points) == 1 or (
        bool(valid_points) and spread <= same_spot_degrees
    )
    if same_spot:
        center = [valid_points[0][1], valid_points[0][2]]
        zoom = SINGLE_MARKER_ZOOM
    else:
        center = list(DEFAULT_MAP_CENTER)
        zoom = DEFAULT_MAP_ZOOM

    map_object = folium.Map(
        location=center,
        zoom_start=zoom,
        tiles=None,
        control_scale=True,
    )
    layers = [
        (MAP_TILES, MAP_TILES_ATTR, layer_names[0], not satellite_first),
        (SATELLITE_TILES, SATELLITE_TILES_ATTR, layer_names[1], satellite_first),
    ]
    for tiles, attribution, name, visible in layers:
        folium.TileLayer(
            tiles=tiles,
            attr=attribution,
            name=name,
            overlay=False,
            control=True,
            show=visible,
        ).add_to(map_object)

    marker_container = _map_markers(map_object, use_cluster)
    for report, latitude, longitude in valid_points:
        report_id = report.get("id")
        report_id_value = _report_id_value(report_id)
        report_id_text = _safe_text(report_id_value)
        damage_text, marker_color = _format_damage_text(report)
        safe_damage_text = _safe_text(damage_text)
        created_at_text = _safe_text(report.get("created_at"))
        confidence_text = _format_confidence_text(report)
        confidence_row = (
            f"<b>Confidence:</b> {_safe_text(confidence_text)}<br>"
            if confidence_text is not None
            else ""
        )
        google_maps_url = (
            "https://www.google.com/maps?q="
            f"{latitude:.6f},{longitude:.6f}"
        )
        marker_popup = f"""
        <div style="font-family: Arial, sans-serif; min-width: 200px; line-height: 1.5;">
            <b>Report ID:</b> {report_id_text}<br>
            <b>Damage Type:</b> {safe_damage_text}<br>
            {confidence_row}
            <b>Created at:</b> {created_at_text}<br>
            <b>Coordinates:</b> {latitude:.6f}, {longitude:.6f}<br>
            <a href="{google_maps_url}" target="_blank" rel="noopener noreferrer">Open in Google Maps</a>
        </div>
        """
        marker_tooltip = _safe_text(f"Report {report_id_value} - {damage_text}")
        if popup_html is not None:
            marker_popup = popup_html(report, latitude, longitude)
        if tooltip_text is not None:
            marker_tooltip = tooltip_text(report)
        folium.Marker(
            location=[latitude, longitude],
            popup=folium.Popup(marker_popup, max_width=320),
            tooltip=folium.Tooltip(marker_tooltip),
            icon=folium.Icon(color=marker_color, icon="info-sign"),
        ).add_to(marker_container)

    if len(valid_points) > 1 and not same_spot:
        bounds = [[min(latitudes), min(longitudes)], [max(latitudes), max(longitudes)]]
        if bounds[0] != bounds[1]:
            map_object.fit_bounds(bounds)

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
        ).add_to(map_object)

    folium.LayerControl(position="topright").add_to(map_object)
    return map_object


def save_map_html(
    reports: Optional[Union[Iterable[Dict[str, Any]], Callable[[], Iterable[Dict[str, Any]]]]],
    output_path: Union[str, Path] = "damage_map.html",
) -> str:
    """Save the map HTML; a supplied repository loader is called before save."""
    destination = Path(output_path)
    if destination.parent and str(destination.parent) not in (".", ""):
        destination.parent.mkdir(parents=True, exist_ok=True)
    damage_map = build_damage_map(reports)
    damage_map.save(str(destination))
    return str(destination.resolve())
