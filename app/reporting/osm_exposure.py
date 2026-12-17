"""What a defect's place costs: the road it sits on and who is close by.

The priority score (``app/reports/defects.py``) needs two facts the app does
not own: how much traffic the road carries, and who is near enough to be
affected. Neither is in our data and there is no traffic feed, so both come
from OpenStreetMap - the same open map data a navigation app draws from, free
and checkable.

* **Road class** comes from Nominatim's reverse geocoding, asked at street
  level: the road class at the point (``highway=primary``, ``highway=trunk``).
  The class is the traffic proxy - a motorway carries more cars than a
  residential street. Nominatim allows one request a second, so points are
  asked one at a time, and the answer is kept in the database
  (``defects.exposure``) so a page does not ask again.
* **Sensitive places** - schools, kindergartens, colleges, universities,
  hospitals, clinics and doctors within :data:`SENSITIVE_RADIUS_METERS` (300 m,
  a few minutes on foot) - come from the Overpass API, which answers every
  defect on the page in one query.

Both are approximations, and the page says so: OpenStreetMap knows what class a
road is, not how many cars use it, and "near a school" is a distance test, not
a count of children. They are used because they are free, checkable and
outside our own data, which is what makes the ranking defensible.

The two halves fail independently. A class we could not find - the service is
down, the point is not on a mapped road, the class is one we do not rank -
leaves the road factor at the neutral 1.0 and the page names the defects it
happened to. A failed places lookup leaves the "people" factor neutral the
same way. Nothing is ever ranked up on a guess.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree
from typing import Any, Callable, Mapping, Sequence

from app.reports import defects as defect_rules

# --- the two services -----------------------------------------------------
NOMINATIM_URL = os.environ.get(
    "MATAB_NOMINATIM_URL", "https://nominatim.openstreetmap.org/reverse"
)
# Nominatim's usage policy: identify yourself, and never more than one request
# a second. A handful of defects a week is well inside it; this keeps it there.
USER_AGENT = os.environ.get(
    "MATAB_OSM_USER_AGENT",
    "Matab/1.0 (road-damage priority scoring; https://matabb.streamlit.app)",
)
NOMINATIM_MIN_INTERVAL = float(os.environ.get("MATAB_NOMINATIM_INTERVAL", "1.0"))
# Nominatim's zoom: 17 is street level. 18 would return the building at the
# point, which is not what "the road this pothole is on" means.
NOMINATIM_ZOOM = 17

# Overpass instances, tried in order until one answers. The public ones are
# run by volunteers and do go down, so the list is the reliability plan.
DEFAULT_OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_URLS: tuple[str, ...] = tuple(
    item.strip()
    for item in os.environ.get(
        "MATAB_OVERPASS_URLS", ",".join(DEFAULT_OVERPASS_URLS)
    ).split(",")
    if item.strip()
)

# A defect is on a road if a mapped road is this close. 30 m covers the width
# of a wide road plus GPS error, and is small enough not to grab the next one.
ROAD_SEARCH_METERS = 30.0
# Walking distance: what counts as "next to a school or a hospital".
SENSITIVE_RADIUS_METERS = 300.0
# The amenities that make a spot matter to people on foot, not only to cars.
SENSITIVE_AMENITIES: tuple[str, ...] = (
    "school",
    "kindergarten",
    "college",
    "university",
    "hospital",
    "clinic",
    "doctors",
)
SENSITIVE_PATTERN = "^(" + "|".join(SENSITIVE_AMENITIES) + ")$"

# The main OpenStreetMap API, used only when every Overpass instance is down:
# one small bounding box around one point, which is all a 300 m count needs.
OSM_MAP_URL = os.environ.get("MATAB_OSM_MAP_URL", "https://api.openstreetmap.org/api/0.6/map")

QUERY_TIMEOUT_SECONDS = int(os.environ.get("MATAB_OSM_QUERY_TIMEOUT", "10"))
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("MATAB_OSM_TIMEOUT", "5"))
# Everything one page render may spend on Overpass, across all its instances.
BUDGET_SECONDS = float(os.environ.get("MATAB_OSM_BUDGET", "8"))
# The per-point map API fallback is only worth a bounded number of requests.
MAX_MAP_LOOKUPS = int(os.environ.get("MATAB_OSM_MAX_MAP_LOOKUPS", "12"))
CACHE_SECONDS = float(os.environ.get("MATAB_OSM_CACHE_SECONDS", str(6 * 3600)))
# An incomplete answer is remembered briefly, so a service that is down is
# asked once every few minutes instead of on every rerun of the page.
RETRY_SECONDS = float(os.environ.get("MATAB_OSM_RETRY_SECONDS", "300"))
# One request carries every defect on the page; this bounds its size.
MAX_POINTS = 40

# What a point looks like when nothing could be found out about it. Every
# caller gets its own copy, so the constant itself is never written to.
UNAVAILABLE: dict[str, Any] = {
    "road_class": None,
    "road_known": False,
    "sensitive_sites": None,
    "people_known": False,
}

# The factors for the road classes we rank live with the score, in defects.py.


class ExposureError(RuntimeError):
    """A lookup could not produce facts about these points."""


# --- geometry -------------------------------------------------------------
def _meters_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    a = min(1.0, max(0.0, a))
    return 2.0 * 6_371_000.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _segment_meters(
    lat: float, lon: float, lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Distance from a point to a straight segment, in metres.

    A road segment here is tens of metres long, so a local flat projection
    around the point is accurate to centimetres and far cheaper to read than
    spherical trigonometry.
    """
    scale_x = math.cos(math.radians(lat)) * 111_320.0
    scale_y = 110_540.0
    px = (lon1 - lon) * scale_x
    py = (lat1 - lat) * scale_y
    qx = (lon2 - lon) * scale_x
    qy = (lat2 - lat) * scale_y
    dx, dy = qx - px, qy - py
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px, py)
    t = max(0.0, min(1.0, -(px * dx + py * dy) / (dx * dx + dy * dy)))
    return math.hypot(px + t * dx, py + t * dy)


def _distance_to_path(
    path: Sequence[tuple[float, float]], lat: float, lon: float
) -> float:
    """Distance from a point to a polyline: its nearest node or segment."""
    if not path:
        return math.inf
    if len(path) == 1:
        return _meters_between(lat, lon, path[0][0], path[0][1])
    best = math.inf
    for (lat1, lon1), (lat2, lon2) in zip(path, path[1:]):
        best = min(best, _segment_meters(lat, lon, lat1, lon1, lat2, lon2))
    return best


def _clean_point(point: Any) -> tuple[float, float] | None:
    """A usable ``(lat, lon)`` pair, or None when the coordinates are not."""
    try:
        latitude, longitude = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None
    return latitude, longitude


# --- road class, from Nominatim -------------------------------------------
_LAST_NOMINATIM_CALL = 0.0
_NOMINATIM_LOCK = threading.Lock()


def _wait_for_nominatim() -> None:
    """Keep at least ``NOMINATIM_MIN_INTERVAL`` seconds between two calls."""
    global _LAST_NOMINATIM_CALL
    with _NOMINATIM_LOCK:
        wait = NOMINATIM_MIN_INTERVAL - (time.monotonic() - _LAST_NOMINATIM_CALL)
        if wait > 0:
            time.sleep(wait)
        _LAST_NOMINATIM_CALL = time.monotonic()


def wait_for_nominatim() -> None:
    """Wait until another Nominatim request is allowed, then book the slot.

    Nominatim's usage policy is about one request a second per client, and every
    lookup in the app shares this gate, so two features asking about two places
    at the same moment still stay inside the policy.
    """
    _wait_for_nominatim()


def nominatim_url(lat: float, lon: float) -> str:
    """The reverse-geocoding address for one point, at street level."""
    query = urllib.parse.urlencode(
        {
            "format": "jsonv2",
            "lat": f"{lat:.6f}",
            "lon": f"{lon:.6f}",
            "zoom": NOMINATIM_ZOOM,
            "addressdetails": 0,
        }
    )
    return f"{NOMINATIM_URL}?{query}"


def parse_road(payload: Mapping[str, Any]) -> str | None:
    """The road class in a Nominatim answer, or None when the point is not on one.

    Nominatim describes a road as ``category="highway"`` plus ``type`` set to
    the OpenStreetMap class. A building, a square or a park at the point is not
    a road, so it comes back as None rather than as a guessed class.
    """
    if not isinstance(payload, Mapping):
        return None
    if str(payload.get("category") or "").strip().lower() != "highway":
        return None
    road_class = payload.get("type")
    if not isinstance(road_class, str):
        return None
    road_class = road_class.strip().lower()
    return road_class or None


def road_class_at(
    lat: float,
    lon: float,
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float | None = None,
) -> str | None:
    """Ask Nominatim for the road class at one point; raise on a failed call."""
    request = urllib.request.Request(
        nominatim_url(lat, lon),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    open_url = opener or urllib.request.urlopen
    _wait_for_nominatim()
    try:
        with open_url(request, timeout=timeout or REQUEST_TIMEOUT_SECONDS) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise ExposureError(f"Nominatim answered {status}")
            raw = response.read()
    except ExposureError:
        raise
    except Exception as error:  # network, DNS, TLS, timeout
        raise ExposureError(f"Nominatim request failed: {error}") from error
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ExposureError("Nominatim did not answer with JSON") from error
    if not isinstance(payload, Mapping):
        raise ExposureError("Nominatim answered with something other than an object")
    if payload.get("error"):
        # "Unable to geocode" is an answer, not a failure: nothing is mapped there.
        return None
    return parse_road(payload)


# --- sensitive places, from Overpass --------------------------------------
def build_query(points: Sequence[tuple[float, float]]) -> str:
    """One Overpass query asking about every point at once.

    Places come back with their tags and a centre, which is all a 300 m radius
    needs. Roads come back with their geometry too, because the nearest road
    has to be measured rather than guessed from a way's centre point.
    """
    roads = "\n".join(
        f"  way(around:{ROAD_SEARCH_METERS:g},{lat:.5f},{lon:.5f})[highway];"
        for lat, lon in points
    )
    places = "\n".join(
        f'  nwr(around:{SENSITIVE_RADIUS_METERS:g},{lat:.5f},{lon:.5f})'
        f'[amenity~"{SENSITIVE_PATTERN}"];'
        for lat, lon in points
    )
    return (
        f"[out:json][timeout:{QUERY_TIMEOUT_SECONDS}];\n"
        f"(\n{roads}\n);\n"
        "out tags geom;\n"
        f"(\n{places}\n);\n"
        "out tags center;\n"
    )


def _element_path(element: Mapping[str, Any]) -> list[tuple[float, float]]:
    """The coordinates of one Overpass element: geometry, centre, or a node."""
    geometry = element.get("geometry")
    if isinstance(geometry, list) and geometry:
        path: list[tuple[float, float]] = []
        for node in geometry:
            if isinstance(node, Mapping):
                cleaned = _clean_point((node.get("lat"), node.get("lon")))
                if cleaned is not None:
                    path.append(cleaned)
        if path:
            return path
    for source in (element.get("center"), element):
        if isinstance(source, Mapping):
            cleaned = _clean_point((source.get("lat"), source.get("lon")))
            if cleaned is not None:
                return [cleaned]
    return []


def parse_elements(
    payload: Mapping[str, Any], points: Sequence[tuple[float, float]]
) -> dict[str, list[Any]]:
    """Read an Overpass answer into road classes and place counts.

    Returns ``{"roads": [...], "places": [...]}``, one entry per point and in
    the same order. A road class is the nearest ranked road within the search
    radius, or None; a place count is how many sensitive places are inside the
    walking radius, so 0 means "looked, none there" - real information.
    """
    elements = payload.get("elements") if isinstance(payload, Mapping) else None
    if not isinstance(elements, list):
        raise ExposureError("the Overpass answer has no elements list")

    roads: list[tuple[str, list[tuple[float, float]]]] = []
    places: list[list[tuple[float, float]]] = []
    seen: set[tuple[Any, Any]] = set()
    for element in elements:
        if not isinstance(element, Mapping):
            continue
        identifier = (element.get("type"), element.get("id"))
        if identifier in seen:
            continue
        tags = element.get("tags")
        if not isinstance(tags, Mapping):
            continue
        path = _element_path(element)
        if not path:
            continue
        highway = tags.get("highway")
        if isinstance(highway, str) and highway.strip().lower() in defect_rules.ROAD_FACTORS:
            seen.add(identifier)
            roads.append((highway.strip().lower(), path))
        amenity = tags.get("amenity")
        if isinstance(amenity, str) and amenity.strip().lower() in SENSITIVE_AMENITIES:
            seen.add(identifier)
            places.append(path)

    return {
        "roads": [_nearest_road(roads, lat, lon) for lat, lon in points],
        "places": [
            sum(1 for path in places if _distance_to_path(path, lat, lon) <= SENSITIVE_RADIUS_METERS)
            for lat, lon in points
        ],
    }


def _nearest_road(
    roads: Sequence[tuple[str, list[tuple[float, float]]]], lat: float, lon: float
) -> str | None:
    nearest: tuple[float, float, str] | None = None
    for road_class, path in roads:
        distance = _distance_to_path(path, lat, lon)
        if distance > ROAD_SEARCH_METERS:
            continue
        # Ties on distance go to the busier road, so the answer does not depend
        # on the order Overpass happened to return the ways in.
        candidate = (round(distance, 1), -defect_rules.road_factor(road_class), road_class)
        if nearest is None or candidate < nearest:
            nearest = candidate
    return nearest[2] if nearest is not None else None


def _overpass_counts(
    points: Sequence[tuple[float, float]],
    *,
    opener: Callable[..., Any] | None,
    timeout: float | None,
    urls: Sequence[str] | None,
) -> list[int]:
    """Every point's count from Overpass, or raise when no instance answers.

    The whole call fails together rather than per point: a partial answer here
    would look like "no school nearby" when the truth is "nobody could look".
    """
    body = urllib.parse.urlencode({"data": build_query(points)}).encode("utf-8")
    open_url = opener or urllib.request.urlopen
    deadline = time.monotonic() + BUDGET_SECONDS
    last_error: Exception | None = None
    for endpoint in (urls or OVERPASS_URLS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            with open_url(
                request, timeout=min(timeout or REQUEST_TIMEOUT_SECONDS, remaining)
            ) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    raise ExposureError(f"Overpass answered {status}")
                raw = response.read()
            payload = json.loads(raw.decode("utf-8"))
            return parse_elements(payload, points)["places"]
        except Exception as error:  # try the next instance
            last_error = error
            continue
    raise ExposureError(f"no Overpass instance answered: {last_error}")


def bbox_around(
    lat: float, lon: float, radius_meters: float = SENSITIVE_RADIUS_METERS
) -> tuple[float, float, float, float]:
    """The ``(left, bottom, right, top)`` box around a point, in degrees."""
    d_lat = radius_meters / 111_320.0
    d_lon = radius_meters / (111_320.0 * max(0.01, math.cos(math.radians(lat))))
    return lon - d_lon, lat - d_lat, lon + d_lon, lat + d_lat


def map_url(lat: float, lon: float, radius_meters: float = SENSITIVE_RADIUS_METERS) -> str:
    """The OpenStreetMap API address for the box around one point."""
    left, bottom, right, top = bbox_around(lat, lon, radius_meters)
    return f"{OSM_MAP_URL}?bbox={left:.6f},{bottom:.6f},{right:.6f},{top:.6f}"


def _map_element_path(
    element: ElementTree.Element, nodes: Mapping[str, tuple[float, float]]
) -> list[tuple[float, float]]:
    """Where one element of the map API's XML is: a node's point or a way's line."""
    if element.tag == "node":
        cleaned = _clean_point((element.get("lat"), element.get("lon")))
        return [cleaned] if cleaned is not None else []
    path = []
    for reference in element.findall("nd"):
        point = nodes.get(str(reference.get("ref")))
        if point is not None:
            path.append(point)
    return path


def parse_map_xml(text: str | bytes, point: tuple[float, float]) -> int:
    """Count the sensitive places inside the walking radius of one point.

    Reads the OpenStreetMap API's own XML: nodes carry their coordinates, ways
    carry the node ids they are drawn from, and the answer always includes
    every node a returned way uses, so a building's outline can be placed even
    when part of it is outside the box.
    """
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise ExposureError(f"OpenStreetMap did not answer with XML: {error}") from error
    nodes: dict[str, tuple[float, float]] = {}
    for node in root.iter("node"):
        cleaned = _clean_point((node.get("lat"), node.get("lon")))
        if cleaned is not None and node.get("id"):
            nodes[str(node.get("id"))] = cleaned

    found: set[tuple[str, str]] = set()
    for element in root.iter():
        if element.tag not in ("node", "way", "relation"):
            continue
        tags = {
            str(tag.get("k")): str(tag.get("v"))
            for tag in element.findall("tag")
            if tag.get("k") is not None
        }
        amenity = (tags.get("amenity") or "").strip().lower()
        if amenity not in SENSITIVE_AMENITIES:
            continue
        path = _map_element_path(element, nodes)
        if not path:
            continue
        if _distance_to_path(path, point[0], point[1]) <= SENSITIVE_RADIUS_METERS:
            found.add((element.tag, str(element.get("id"))))
    return len(found)


def map_sensitive_sites(
    point: tuple[float, float],
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float | None = None,
) -> int:
    """Count sensitive places around one point through the OpenStreetMap API."""
    request = urllib.request.Request(
        map_url(*point), headers={"User-Agent": USER_AGENT, "Accept": "application/xml"}
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=timeout or REQUEST_TIMEOUT_SECONDS) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise ExposureError(f"OpenStreetMap answered {status}")
            raw = response.read()
    except ExposureError:
        raise
    except Exception as error:
        raise ExposureError(f"OpenStreetMap request failed: {error}") from error
    return parse_map_xml(raw, point)


def sensitive_sites(
    points: Sequence[tuple[float, float]],
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float | None = None,
    urls: Sequence[str] | None = None,
) -> list[int | None]:
    """How many sensitive places are near each point, in order.

    Overpass answers every point in one request, so it is tried first. If no
    Overpass instance answers, each point is asked of the main OpenStreetMap
    API instead; a point that fails there too comes back as None, which the
    score reads as "nobody could look", never as "no school nearby".
    """
    clean = [point for point in (_clean_point(item) for item in points) if point is not None]
    if not clean:
        return []
    try:
        return list(_overpass_counts(clean, opener=opener, timeout=timeout, urls=urls))
    except ExposureError:
        pass
    counts: list[int | None] = []
    for point in clean[:MAX_MAP_LOOKUPS]:
        try:
            counts.append(map_sensitive_sites(point, opener=opener, timeout=timeout))
        except ExposureError:
            counts.append(None)
    counts.extend([None] * (len(clean) - len(counts)))
    return counts


# --- is there a road there at all? ----------------------------------------
# What counts as a road a maintenance crew would go out for. A footway, a
# cycleway or a flight of steps is mapped as a highway too, and a pothole on
# one of those is not a road defect, so those classes do not count here.
DRIVABLE_HIGHWAY: frozenset[str] = frozenset(
    {
        "motorway", "motorway_link", "trunk", "trunk_link", "primary",
        "primary_link", "secondary", "secondary_link", "tertiary",
        "tertiary_link", "unclassified", "residential", "living_street",
        "service", "track", "road",
    }
)


def build_presence_query(points: Sequence[tuple[float, float]]) -> str:
    """One Overpass query asking whether a road is drawn near each point."""
    roads = "\n".join(
        f"  way(around:{ROAD_SEARCH_METERS:g},{lat:.5f},{lon:.5f})[highway];"
        for lat, lon in points
    )
    return (
        f"[out:json][timeout:{QUERY_TIMEOUT_SECONDS}];\n"
        f"(\n{roads}\n);\n"
        "out tags geom;\n"
    )


def parse_road_presence(
    payload: Mapping[str, Any], points: Sequence[tuple[float, float]]
) -> list[bool]:
    """Whether a drivable road is drawn within the search radius of each point.

    False is an answer, not a failure: Overpass was asked, and there is no road
    mapped there. Ways are measured, not guessed from a centre point, so a road
    that ends short of the spot does not count as being there.
    """
    elements = payload.get("elements") if isinstance(payload, Mapping) else None
    if not isinstance(elements, list):
        raise ExposureError("the Overpass answer has no elements list")
    ways: list[list[tuple[float, float]]] = []
    for element in elements:
        if not isinstance(element, Mapping):
            continue
        tags = element.get("tags")
        if not isinstance(tags, Mapping):
            continue
        highway = tags.get("highway")
        if not isinstance(highway, str) or highway.strip().lower() not in DRIVABLE_HIGHWAY:
            continue
        path = _element_path(element)
        if path:
            ways.append(path)
    return [
        any(_distance_to_path(path, lat, lon) <= ROAD_SEARCH_METERS for path in ways)
        for lat, lon in points
    ]


_PRESENCE_CACHE: dict[tuple[Any, ...], tuple[float, list[bool | None]]] = {}
_PRESENCE_LOCK = threading.Lock()


def _presence_cache_get(key: tuple[Any, ...]) -> list[bool | None] | None:
    with _PRESENCE_LOCK:
        entry = _PRESENCE_CACHE.get(key)
    if entry is None:
        return None
    expires_at, answer = entry
    if time.monotonic() >= expires_at:
        with _PRESENCE_LOCK:
            _PRESENCE_CACHE.pop(key, None)
        return None
    return list(answer)


def _presence_cache_put(
    key: tuple[Any, ...], answer: Sequence[bool | None], seconds: float
) -> None:
    with _PRESENCE_LOCK:
        _PRESENCE_CACHE[key] = (time.monotonic() + seconds, list(answer))


def road_presence(
    points: Sequence[Any],
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float | None = None,
    urls: Sequence[str] | None = None,
    budget: float | None = None,
) -> list[bool | None]:
    """Is a drivable road drawn near each point? One answer per point, in order.

    True when a road is mapped within ``ROAD_SEARCH_METERS``, False when
    Overpass was asked and there is none, and None when no instance answered:
    the caller must not read a failed lookup as "no road there".

    ``budget`` bounds the whole call in seconds, for a page that is holding a
    citizen's report until it answers.
    """
    clean = [_clean_point(point) for point in points]
    if not clean:
        return []
    key = tuple(clean)
    cached = _presence_cache_get(key)
    if cached is not None:
        return cached

    body = urllib.parse.urlencode({"data": build_presence_query(clean)}).encode("utf-8")
    open_url = opener or urllib.request.urlopen
    deadline = time.monotonic() + (budget if budget is not None else BUDGET_SECONDS)
    for endpoint in (urls or OVERPASS_URLS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            with open_url(
                request, timeout=min(timeout or REQUEST_TIMEOUT_SECONDS, remaining)
            ) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    raise ExposureError(f"Overpass answered {status}")
                raw = response.read()
            payload = json.loads(raw.decode("utf-8"))
            answer = parse_road_presence(payload, clean)
        except Exception:  # try the next instance
            continue
        _presence_cache_put(key, answer, CACHE_SECONDS)
        return list(answer)
    # Nobody answered. Remembered briefly, so a service that is down is not
    # asked again on every rerun of the page.
    _presence_cache_put(key, [None] * len(clean), RETRY_SECONDS)
    return [None] * len(clean)


# --- cache ----------------------------------------------------------------
_CACHE: dict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = {}
_CACHE_LOCK = threading.Lock()


def _cache_get(key: tuple[Any, ...]) -> list[dict[str, Any]] | None:
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
    if entry is None:
        return None
    expires_at, facts = entry
    if time.monotonic() >= expires_at:
        with _CACHE_LOCK:
            _CACHE.pop(key, None)
        return None
    return facts


def _cache_put(
    key: tuple[Any, ...], facts: Sequence[Mapping[str, Any]], seconds: float
) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic() + seconds, [dict(fact) for fact in facts])


def clear_cache() -> None:
    """Forget every cached answer. Used by the tests."""
    with _CACHE_LOCK:
        _CACHE.clear()
    with _PRESENCE_LOCK:
        _PRESENCE_CACHE.clear()


def lookup_points(
    points: Sequence[Any], *, want_road: bool = True, want_people: bool = True
) -> list[dict[str, Any]]:
    """Facts for each point, in order, never raising.

    ``want_road`` and ``want_people`` skip a service when the database already
    holds a fresh answer for that half. A point with unusable coordinates, a
    service that is down, or a page with more defects than one query carries
    comes back with that half marked unknown, which the score treats as the
    neutral factor.
    """
    clean = [_clean_point(point) for point in points]
    key = (tuple(clean), bool(want_road), bool(want_people))
    cached = _cache_get(key)
    if cached is not None:
        return [dict(fact) for fact in cached]

    unique = list(dict.fromkeys(point for point in clean if point is not None))[:MAX_POINTS]
    roads: dict[tuple[float, float], str | None] = {}
    places: dict[tuple[float, float], int] = {}
    if unique and want_road:
        for point in unique:
            try:
                roads[point] = road_class_at(*point)
            except ExposureError:
                roads = {}
                break
    if unique and want_people:
        try:
            answered = sensitive_sites(unique)
        except ExposureError:
            answered = []
        places = {
            point: count
            for point, count in zip(unique, answered)
            if isinstance(count, int) and not isinstance(count, bool)
        }

    facts = [
        {
            "road_class": roads.get(point) if point is not None else None,
            "road_known": point in roads,
            "sensitive_sites": places.get(point),
            "people_known": point in places,
        }
        for point in clean
    ]
    complete = all(fact["road_known"] and fact["people_known"] for fact in facts)
    _cache_put(key, facts, CACHE_SECONDS if complete else RETRY_SECONDS)
    return [dict(fact) for fact in facts]


__all__ = [
    "UNAVAILABLE",
    "ExposureError",
    "NOMINATIM_URL",
    "OVERPASS_URLS",
    "ROAD_SEARCH_METERS",
    "SENSITIVE_AMENITIES",
    "SENSITIVE_RADIUS_METERS",
    "DRIVABLE_HIGHWAY",
    "bbox_around",
    "build_presence_query",
    "build_query",
    "clear_cache",
    "map_sensitive_sites",
    "map_url",
    "lookup_points",
    "nominatim_url",
    "parse_elements",
    "parse_map_xml",
    "parse_road",
    "parse_road_presence",
    "road_class_at",
    "road_presence",
    "wait_for_nominatim",
    "sensitive_sites",
]
