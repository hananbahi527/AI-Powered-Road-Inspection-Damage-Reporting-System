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
# Popup/tooltip shades of the marker colors, dark enough for white text.
ACCENT_COLORS = {
    "orange": "#b45309",
    "red": "#c62828",
    "darkred": "#8b1e24",
    "gray": "#575757",
}
# Folium writes popups and tooltips inside JavaScript template literals, where
# these characters are special even after HTML escaping.
_TEMPLATE_LITERAL_ENTITIES = str.maketrans({"\\": "&#92;", "`": "&#96;", "$": "&#36;"})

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
    """Return valid scores only, each with its damage type when there are several."""
    adapted = adapt_detector_report(report)
    detections = adapted.get("detections")
    if not isinstance(detections, list):
        return None
    scores = []
    for detection in detections:
        if isinstance(detection, dict):
            score = _safe_confidence(detection.get("confidence"))
            if score is not None:
                label = ", ".join(_report_damage_labels({"detections": [detection]}))
                scores.append(f"{label or 'Unknown'} {score}" if len(detections) > 1 else score)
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


def _accent_color(marker_color: str) -> str:
    return ACCENT_COLORS.get(marker_color, ACCENT_COLORS[DEFAULT_MARKER_COLOR])


def _damage_badges(report: Dict[str, Any]) -> str:
    """Return one colored badge per damage type."""
    badges = []
    for label in _report_damage_labels(report) or ["Unknown"]:
        color = _accent_color(DAMAGE_COLORS.get(label.casefold(), DEFAULT_MARKER_COLOR))
        badges.append(
            f'<span style="display:inline-block;background:{color};color:#fff;'
            'border-radius:10px;padding:1px 9px;margin:2px 4px 2px 0;'
            f'font-size:12px;">{_safe_text(label)}</span>'
        )
    return "".join(badges)


def _default_popup_html(report: Dict[str, Any], latitude: float, longitude: float) -> str:
    """Build the report card shown when a marker is selected."""
    accent = _accent_color(_format_damage_text(report)[1])
    confidence = _format_confidence_text(report)
    confidence_row = (
        f"<b>Confidence:</b> {_safe_text(confidence)}<br>" if confidence is not None else ""
    )
    comment = str(report.get("comment") or "").strip()
    comment_row = f"<b>Comment:</b> {_safe_text(comment)}<br>" if comment else ""
    duplicate_row = (
        '<div style="background:#fef3c7;color:#7c2d12;border-radius:6px;'
        'padding:4px 8px;margin:6px 0;"><b>Possible duplicate report</b></div>'
        if report.get("is_duplicate") or report.get("possible_duplicate_of")
        else ""
    )
    maps_url = f"https://www.google.com/maps?q={latitude:.6f},{longitude:.6f}"
    return f"""
    <div style="font-family:Arial,sans-serif;font-size:13px;width:250px;line-height:1.6;color:#222222;overflow-wrap:anywhere;">
        <div style="background:{accent};color:#fff;border-radius:6px;padding:6px 10px;margin-bottom:8px;font-size:14px;">
            <b>Report ID:</b> {_safe_text(_report_id_value(report.get("id")))}
        </div>
        <b>Damage Type:</b><br>{_damage_badges(report)}<br>
        {confidence_row}
        <b>Created at:</b> {_safe_text(report.get("created_at"))}<br>
        <b>Coordinates:</b> {latitude:.6f}, {longitude:.6f}<br>
        {comment_row}
        {duplicate_row}
        <a href="{maps_url}" target="_blank" rel="noopener noreferrer" style="display:block;text-align:center;background:#2451c7;color:#fff;text-decoration:none;border-radius:6px;padding:6px;margin-top:8px;">Open in Google Maps</a>
    </div>
    """


def _default_tooltip_html(report: Dict[str, Any]) -> str:
    """Build the short summary shown when hovering over a marker."""
    damage_text, marker_color = _format_damage_text(report)
    # Several scores would not line up with the sorted damage types here.
    detections = report.get("detections")
    has_one_detection = isinstance(detections, list) and len(detections) == 1
    confidence = _format_confidence_text(report) if has_one_detection else None
    confidence_text = f" ({_safe_text(confidence)})" if confidence is not None else ""
    return (
        '<div style="font-family:Arial,sans-serif;font-size:12px;line-height:1.5;">'
        '<span style="display:inline-block;width:10px;height:10px;border-radius:50%;'
        f'margin-right:6px;background:{_accent_color(marker_color)};"></span>'
        f"<b>{_safe_text(damage_text)}</b>{confidence_text}<br>"
        f"Report {_safe_text(_report_id_value(report.get('id')))}<br>"
        '<span style="color:#4b5563;">Click for details</span></div>'
    )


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

    Each marker gets a styled English popup card and hover tooltip.
    ``popup_html`` and ``tooltip_text`` replace them; they must return HTML that
    is already escaped. ``layer_names`` is (street,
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
        marker_color = _format_damage_text(report)[1]
        marker_popup = (popup_html or _default_popup_html)(report, latitude, longitude)
        marker_tooltip = (tooltip_text or _default_tooltip_html)(report)
        folium.Marker(
            location=[latitude, longitude],
            popup=folium.Popup(
                marker_popup.translate(_TEMPLATE_LITERAL_ENTITIES), max_width=320
            ),
            tooltip=folium.Tooltip(marker_tooltip.translate(_TEMPLATE_LITERAL_ENTITIES)),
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
