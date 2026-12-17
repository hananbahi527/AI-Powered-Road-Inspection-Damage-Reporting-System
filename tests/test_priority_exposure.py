"""The cost half of the priority score: road class, nearby places, fallbacks.

Two of the score's factors come from OpenStreetMap rather than from our own
data, so these tests pin down four things: how a class or a count turns into a
factor, how each service's answer is read, what happens when a service cannot
answer, and that a lookup is kept on the defect so it is not repeated.

The conftest fixture makes both network calls refuse, so no test here reaches
the network; the tests that need a real answer call the saved originals with a
fake HTTP opener.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

import pytest

import database
from app.reporting import osm_exposure
from app.reports import defects

# The conftest fixture replaces the two network calls; these are the real ones.
REAL_ROAD_CLASS_AT = osm_exposure.road_class_at
REAL_SENSITIVE_SITES = osm_exposure.sensitive_sites

NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)
# 30.045 / 31.235 is Cairo; a degree of latitude is ~111 km, so 0.0009 is about
# 100 m and 0.009 about 1 km. Tests lean on that to place things.
POINT = (30.04500, 31.23500)


@pytest.fixture(autouse=True)
def fast_nominatim(monkeypatch):
    """Do not make the suite wait out Nominatim's one-request-a-second rule."""
    monkeypatch.setattr(osm_exposure, "NOMINATIM_MIN_INTERVAL", 0.0)


def defect_row(**overrides) -> dict:
    row = {
        "defect_id": "d1",
        "damage_family": "D40",
        "latitude": POINT[0],
        "longitude": POINT[1],
        "status": "new",
        "report_count": 2,
        "first_report_at": "2026-12-05T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def facts(road="primary", places=0, road_known=True, people_known=True) -> dict:
    return {
        "road_class": road,
        "road_known": road_known,
        "sensitive_sites": places,
        "people_known": people_known,
    }


def road(class_name: str, nodes, way_id: int = 1) -> dict:
    return {
        "type": "way",
        "id": way_id,
        "tags": {"highway": class_name},
        "geometry": [{"lat": lat, "lon": lon} for lat, lon in nodes],
    }


def place(amenity: str, lat: float, lon: float, node_id: int = 1) -> dict:
    return {"type": "node", "id": node_id, "tags": {"amenity": amenity}, "lat": lat, "lon": lon}


class FakeResponse:
    """Just enough of an ``http.client`` response for the calls to read."""

    def __init__(self, payload, status: int = 200) -> None:
        if isinstance(payload, bytes):
            self._body = payload
        else:
            self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_exception) -> bool:
        return False


def opener_for(payload, status: int = 200, calls: list | None = None):
    def opener(request, timeout=None):
        if calls is not None:
            calls.append({"url": request.full_url, "data": request.data, "timeout": timeout})
        return FakeResponse(payload, status)

    return opener


# --- the factors ----------------------------------------------------------
@pytest.mark.parametrize(
    "road_class,expected",
    [
        ("motorway", 1.6),
        ("motorway_link", 1.6),
        ("trunk", 1.5),
        ("primary", 1.35),
        ("secondary", 1.2),
        ("tertiary", 1.1),
        ("residential", 0.9),
        ("service", 0.8),
        ("PRIMARY", 1.35),
        (" primary ", 1.35),
    ],
)
def test_each_road_class_has_its_factor(road_class, expected):
    assert defects.road_factor(road_class) == expected


@pytest.mark.parametrize("unknown", [None, "", "footway", "cycleway", 12])
def test_a_road_we_cannot_rank_is_neutral(unknown):
    assert defects.road_factor(unknown) == defects.NEUTRAL_COST_FACTOR == 1.0


@pytest.mark.parametrize("count,expected", [(0, 1.0), (1, 1.15), (2, 1.3), (3, 1.45), (9, 1.45)])
def test_each_sensitive_place_adds_fifteen_percent_up_to_three(count, expected):
    assert defects.sensitive_factor(count) == pytest.approx(expected)


@pytest.mark.parametrize("unknown", [None, "two", object()])
def test_a_count_nobody_made_is_neutral(unknown):
    assert defects.sensitive_factor(unknown) == 1.0


# --- the score ------------------------------------------------------------
def test_the_two_cost_factors_multiply_the_rest_of_the_score():
    base = defects.priority_breakdown(defect_row(), NOW)
    expensive = defects.priority_breakdown(defect_row(), NOW, facts("motorway", 2))
    assert expensive["score"] == pytest.approx(round(base["score"] * 1.6 * 1.3, 2))
    assert expensive["road_class"] == "motorway"
    assert expensive["sensitive_sites"] == 2
    assert expensive["road_known"] and expensive["people_known"]


def test_without_a_lookup_the_score_is_the_damage_alone():
    plain = defects.priority_breakdown(defect_row(), NOW)
    neutral = defects.priority_breakdown(defect_row(), NOW, facts(None, None, False, False))
    assert plain["score"] == neutral["score"]
    assert [item["factor"] for item in neutral["components"][-2:]] == [1.0, 1.0]
    assert not neutral["road_known"]
    assert not neutral["people_known"]


def test_the_breakdown_explains_all_six_factors_in_order():
    breakdown = defects.priority_breakdown(defect_row(), NOW, facts("primary", 1))
    assert [item["key"] for item in breakdown["components"]] == [
        "severity",
        "reports",
        "age",
        "status",
        "road",
        "people",
    ]
    road_component, people_component = breakdown["components"][-2:]
    assert road_component["value"] == "primary"
    assert road_component["factor"] == 1.35
    assert people_component["value"] == 1
    assert people_component["factor"] == 1.15


def test_a_pothole_on_a_motorway_outranks_the_same_pothole_on_a_side_street():
    quiet = defect_row(defect_id="quiet", latitude=30.1000)
    busy = defect_row(defect_id="busy", latitude=30.2000)
    ranked = defects.rank_defects(
        [quiet, busy],
        NOW,
        {
            "quiet": facts("residential", 0),
            "busy": facts("motorway", 2),
        },
    )
    assert [item["defect_id"] for item in ranked] == ["busy", "quiet"]


def test_a_defect_missing_from_the_lookup_is_scored_neutral():
    rows = [defect_row(defect_id="known"), defect_row(defect_id="missing", latitude=30.3)]
    ranked = defects.rank_defects(rows, NOW, {"known": facts("motorway", 0)})
    by_id = {item["defect_id"]: item["priority"] for item in ranked}
    assert by_id["known"]["road_class"] == "motorway"
    assert by_id["missing"]["road_class"] is None
    assert not by_id["missing"]["road_known"]


def test_rank_defects_still_works_without_any_lookup():
    ranked = defects.rank_defects([defect_row()], NOW)
    assert ranked[0]["priority"]["road_class"] is None
    assert ranked[0]["priority"]["score"] > 0


# --- the road class, from Nominatim --------------------------------------
def test_the_reverse_lookup_address_asks_for_street_level():
    url = osm_exposure.nominatim_url(30.045, 31.235)
    assert url.startswith(osm_exposure.NOMINATIM_URL)
    assert "format=jsonv2" in url
    assert f"zoom={osm_exposure.NOMINATIM_ZOOM}" in url
    assert "lat=30.045000" in url
    assert "lon=31.235000" in url


@pytest.mark.parametrize(
    "payload,expected",
    [
        ({"category": "highway", "type": "primary"}, "primary"),
        ({"category": "Highway", "type": "Motorway"}, "motorway"),
        ({"category": "highway", "type": "residential"}, "residential"),
        ({"category": "amenity", "type": "school"}, None),
        ({"category": "building", "type": "yes"}, None),
        ({"category": "highway"}, None),
        ({}, None),
    ],
)
def test_nominatim_answers_are_read_as_a_road_class(payload, expected):
    assert osm_exposure.parse_road(payload) == expected


def test_the_road_class_is_read_from_a_real_style_answer():
    calls: list = []
    payload = {"category": "highway", "type": "trunk", "name": "شارع صلاح سالم"}
    assert REAL_ROAD_CLASS_AT(*POINT, opener=opener_for(payload, calls=calls)) == "trunk"
    assert calls[0]["url"].startswith(osm_exposure.NOMINATIM_URL)


def test_nothing_mapped_at_the_point_is_an_answer_not_a_failure():
    payload = {"error": "Unable to geocode"}
    assert REAL_ROAD_CLASS_AT(*POINT, opener=opener_for(payload)) is None


def test_a_refused_reverse_lookup_is_an_error_not_a_class():
    with pytest.raises(osm_exposure.ExposureError):
        REAL_ROAD_CLASS_AT(*POINT, opener=opener_for({}, status=429))


def test_a_reverse_lookup_that_is_not_json_is_an_error():
    with pytest.raises(osm_exposure.ExposureError):
        REAL_ROAD_CLASS_AT(*POINT, opener=opener_for(b"<html>busy</html>"))


def test_a_reverse_lookup_that_cannot_connect_is_an_error():
    def broken(request, timeout=None):
        raise OSError("no route to host")

    with pytest.raises(osm_exposure.ExposureError):
        REAL_ROAD_CLASS_AT(*POINT, opener=broken)


def test_the_reverse_lookup_waits_between_two_calls(monkeypatch):
    monkeypatch.setattr(osm_exposure, "NOMINATIM_MIN_INTERVAL", 0.2)
    opener = opener_for({"category": "highway", "type": "primary"})
    start = time.monotonic()
    REAL_ROAD_CLASS_AT(*POINT, opener=opener)
    REAL_ROAD_CLASS_AT(30.046, 31.236, opener=opener)
    assert time.monotonic() - start >= 0.18


# --- the sensitive places, from Overpass ---------------------------------
def test_the_query_asks_about_every_point_in_one_request():
    query = osm_exposure.build_query([(30.04500, 31.23500), (30.10000, 31.30000)])
    assert query.count("[amenity~") == 2
    assert "around:300," in query
    assert "30.04500,31.23500" in query
    assert "out tags center;" in query


def test_the_query_lists_only_the_amenities_we_count():
    query = osm_exposure.build_query([POINT])
    assert "school" in query
    assert "hospital" in query
    assert "clinic" in query
    assert "restaurant" not in query


def test_the_nearest_ranked_road_wins():
    payload = {
        "elements": [
            road("residential", [(30.04505, 31.23500)], way_id=1),
            road("primary", [(30.04525, 31.23500)], way_id=2),
        ]
    }
    assert osm_exposure.parse_elements(payload, [POINT])["roads"] == ["residential"]


def test_a_footpath_is_not_mistaken_for_the_road():
    payload = {
        "elements": [
            road("footway", [(30.04502, 31.23500)], way_id=1),
            road("secondary", [(30.04520, 31.23500)], way_id=2),
        ]
    }
    assert osm_exposure.parse_elements(payload, [POINT])["roads"] == ["secondary"]


def test_only_a_footpath_nearby_means_no_road_identified():
    payload = {"elements": [road("footway", [(30.04501, 31.23500)])]}
    assert osm_exposure.parse_elements(payload, [POINT])["roads"] == [None]


def test_a_road_further_than_the_search_radius_is_ignored():
    payload = {"elements": [road("primary", [(30.04540, 31.23500)])]}  # ~45 m away
    assert osm_exposure.parse_elements(payload, [POINT])["roads"] == [None]


def test_the_distance_is_measured_to_the_road_not_to_its_middle():
    payload = {
        "elements": [
            road("motorway", [(30.036, 31.235), (30.04505, 31.235), (30.054, 31.235)])
        ]
    }
    assert osm_exposure.parse_elements(payload, [POINT])["roads"] == ["motorway"]


def test_two_roads_the_same_distance_apart_resolve_to_the_busier_one():
    payload = {
        "elements": [
            road("service", [(30.04505, 31.23500)], way_id=1),
            road("trunk", [(30.04495, 31.23500)], way_id=2),
        ]
    }
    assert osm_exposure.parse_elements(payload, [POINT])["roads"] == ["trunk"]


def test_places_are_counted_only_inside_the_walking_radius():
    payload = {
        "elements": [
            place("school", 30.0459, 31.2350, node_id=1),  # ~100 m
            place("hospital", 30.0441, 31.2350, node_id=2),  # ~100 m
            place("clinic", 30.0540, 31.2350, node_id=3),  # ~1 km
        ]
    }
    assert osm_exposure.parse_elements(payload, [POINT])["places"] == [2]


def test_a_place_we_do_not_count_is_not_a_sensitive_site():
    payload = {"elements": [place("restaurant", 30.0455, 31.2350)]}
    assert osm_exposure.parse_elements(payload, [POINT])["places"] == [0]


def test_looking_and_finding_nothing_is_zero_not_unknown():
    assert osm_exposure.parse_elements({"elements": []}, [POINT])["places"] == [0]


def test_the_same_element_returned_twice_is_counted_once():
    school = place("school", 30.0455, 31.2350, node_id=7)
    payload = {"elements": [school, dict(school)]}
    assert osm_exposure.parse_elements(payload, [POINT])["places"] == [1]


def test_each_point_gets_its_own_answer():
    payload = {
        "elements": [
            road("primary", [(30.04505, 31.23500)], way_id=1),
            place("school", 30.04550, 31.23500, node_id=2),
        ]
    }
    answered = osm_exposure.parse_elements(payload, [POINT, (30.30000, 31.40000)])
    assert answered["roads"] == ["primary", None]
    assert answered["places"] == [1, 0]


def test_an_answer_without_elements_is_an_error():
    with pytest.raises(osm_exposure.ExposureError):
        osm_exposure.parse_elements({"remark": "runtime error"}, [POINT])


def test_the_places_call_reads_the_counts_out_of_a_real_style_answer():
    payload = {"elements": [place("school", 30.0455, 31.2350)]}
    assert REAL_SENSITIVE_SITES([POINT], opener=opener_for(payload)) == [1]


def test_a_busy_instance_is_skipped_for_the_next_one():
    calls: list = []
    payload = {"elements": [place("school", 30.0455, 31.2350)]}
    good = opener_for(payload, calls=calls)
    attempts: list = []

    def opener(request, timeout=None):
        attempts.append(request.full_url)
        if len(attempts) == 1:
            return FakeResponse(b"<html>502</html>", status=502)
        return good(request, timeout=timeout)

    counts = REAL_SENSITIVE_SITES(
        [POINT], opener=opener, urls=("https://first.example/api", "https://second.example/api")
    )
    assert counts == [1]
    assert attempts == ["https://first.example/api", "https://second.example/api"]


MAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <node id="1" lat="30.04590" lon="31.23500"><tag k="amenity" v="school"/></node>
  <node id="2" lat="30.04410" lon="31.23500"><tag k="amenity" v="hospital"/></node>
  <node id="3" lat="30.05400" lon="31.23500"><tag k="amenity" v="clinic"/></node>
  <node id="4" lat="30.04550" lon="31.23500"><tag k="amenity" v="restaurant"/></node>
  <node id="10" lat="30.04520" lon="31.23500"/>
  <node id="11" lat="30.04520" lon="31.23580"/>
  <node id="12" lat="30.04480" lon="31.23580"/>
  <node id="13" lat="30.04480" lon="31.23500"/>
  <way id="20"><nd ref="10"/><nd ref="11"/><nd ref="12"/><nd ref="13"/><tag k="amenity" v="doctors"/></way>
</osm>
"""


def test_the_map_api_answer_counts_only_places_inside_the_walking_radius():
    # A school 100 m away, a hospital 100 m away, a clinic 1 km away, a
    # restaurant (not counted) and a doctors' surgery drawn as a building.
    assert osm_exposure.parse_map_xml(MAP_XML, POINT) == 3


def test_a_map_api_answer_that_is_not_xml_is_an_error():
    with pytest.raises(osm_exposure.ExposureError):
        osm_exposure.parse_map_xml("<html>busy</html", POINT)


def test_the_map_api_box_is_a_few_hundred_metres_around_the_point():
    left, bottom, right, top = osm_exposure.bbox_around(*POINT)
    assert abs((top - bottom) * 111_320 - 600) < 5
    assert left < POINT[1] < right
    assert bottom < POINT[0] < top
    assert osm_exposure.map_url(*POINT).startswith(osm_exposure.OSM_MAP_URL)


def test_when_every_overpass_instance_is_down_the_map_api_answers():
    asked: list = []

    def opener(request, timeout=None):
        asked.append(request.full_url)
        if "overpass" in request.full_url or ".example" in request.full_url:
            return FakeResponse(b"<html>502</html>", status=502)
        return FakeResponse(MAP_XML.encode("utf-8"))

    counts = REAL_SENSITIVE_SITES(
        [POINT], opener=opener, urls=("https://first.example/api", "https://second.example/api")
    )
    assert counts == [3]
    assert asked[-1].startswith(osm_exposure.OSM_MAP_URL)


def test_when_the_map_api_fails_too_the_count_is_unknown_not_zero():
    def opener(request, timeout=None):
        return FakeResponse(b"<html>502</html>", status=502)

    counts = REAL_SENSITIVE_SITES(
        [POINT], opener=opener, urls=("https://first.example/api",)
    )
    assert counts == [None]


def test_no_points_means_no_request():
    def opener(request, timeout=None):  # pragma: no cover - must not be called
        raise AssertionError("no request should be made")

    assert REAL_SENSITIVE_SITES([], opener=opener) == []


# --- the lookup that joins the two ---------------------------------------
def test_both_halves_are_joined_into_one_set_of_facts(monkeypatch):
    monkeypatch.setattr(osm_exposure, "road_class_at", lambda *a, **k: "trunk")
    monkeypatch.setattr(osm_exposure, "sensitive_sites", lambda points, **k: [2 for _ in points])
    assert osm_exposure.lookup_points([POINT]) == [facts("trunk", 2)]


def test_a_failed_road_lookup_leaves_the_places_known(monkeypatch):
    def down(*_args, **_kwargs):
        raise osm_exposure.ExposureError("nominatim down")

    monkeypatch.setattr(osm_exposure, "road_class_at", down)
    monkeypatch.setattr(osm_exposure, "sensitive_sites", lambda points, **k: [1 for _ in points])
    assert osm_exposure.lookup_points([POINT]) == [facts(None, 1, road_known=False)]


def test_a_failed_places_lookup_leaves_the_road_known(monkeypatch):
    def down(*_args, **_kwargs):
        raise osm_exposure.ExposureError("overpass down")

    monkeypatch.setattr(osm_exposure, "road_class_at", lambda *a, **k: "primary")
    monkeypatch.setattr(osm_exposure, "sensitive_sites", down)
    assert osm_exposure.lookup_points([POINT]) == [facts("primary", None, people_known=False)]


def test_everything_down_is_unknown_but_does_not_raise():
    assert osm_exposure.lookup_points([POINT]) == [dict(osm_exposure.UNAVAILABLE)]


def test_a_half_that_is_already_known_is_not_asked_again(monkeypatch):
    asked: list = []

    def road(*_args, **_kwargs):
        asked.append("road")
        return "primary"

    def places(points, **_kwargs):
        asked.append("places")
        return [0 for _ in points]

    monkeypatch.setattr(osm_exposure, "road_class_at", road)
    monkeypatch.setattr(osm_exposure, "sensitive_sites", places)
    osm_exposure.lookup_points([POINT], want_people=False)
    assert asked == ["road"]
    osm_exposure.clear_cache()
    asked.clear()
    osm_exposure.lookup_points([POINT], want_road=False)
    assert asked == ["places"]


def test_a_complete_answer_is_asked_once_and_handed_out_as_copies(monkeypatch):
    calls: list = []

    def road(*_args, **_kwargs):
        calls.append("road")
        return "primary"

    def places(points, **_kwargs):
        calls.append("places")
        return [0 for _ in points]

    monkeypatch.setattr(osm_exposure, "road_class_at", road)
    monkeypatch.setattr(osm_exposure, "sensitive_sites", places)
    first = osm_exposure.lookup_points([POINT])
    first[0]["road_class"] = "tampered"
    second = osm_exposure.lookup_points([POINT])
    assert second == [facts("primary", 0)]
    assert calls == ["road", "places"]


@pytest.mark.parametrize("bad", [(None, None), ("x", "y"), (999.0, 999.0), (None,)])
def test_unusable_coordinates_are_not_asked_about(monkeypatch, bad):
    asked: list = []
    monkeypatch.setattr(osm_exposure, "road_class_at", lambda *a, **k: asked.append("road"))
    monkeypatch.setattr(osm_exposure, "sensitive_sites", lambda *a, **k: asked.append("places"))
    assert osm_exposure.lookup_points([bad]) == [dict(osm_exposure.UNAVAILABLE)]
    assert asked == []


def test_one_bad_point_does_not_spoil_the_good_ones(monkeypatch):
    monkeypatch.setattr(osm_exposure, "road_class_at", lambda *a, **k: "motorway")
    monkeypatch.setattr(osm_exposure, "sensitive_sites", lambda points, **k: [0 for _ in points])
    good, missing = osm_exposure.lookup_points([POINT, (None, None)])
    assert good["road_class"] == "motorway"
    assert missing == dict(osm_exposure.UNAVAILABLE)


# --- what is kept on the defect -----------------------------------------
@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    database.init_db()
    report = database.create_report(
        {
            "image_path": "data/reports/images/a.jpg",
            "detections": [
                {
                    "class_id": 3,
                    "class_name": "D40-Pothole",
                    "confidence": 0.9,
                    "bbox": {"x1": 1, "y1": 1, "x2": 9, "y2": 9},
                }
            ],
            "latitude": POINT[0],
            "longitude": POINT[1],
            "is_duplicate": False,
            "timestamp": "2026-12-10T09:00:00+00:00",
        }
    )
    return report["defect_id"]


def test_place_facts_are_kept_on_the_defect(fresh_db):
    stored = {"road_class": "primary", "road_at": "2026-12-11T10:00:00+00:00",
              "sensitive_sites": 2, "people_at": "2026-12-11T10:00:00+00:00"}
    database.save_defect_exposure(fresh_db, stored)
    assert database.get_defect(fresh_db)["exposure"] == stored
    assert database.get_defects()[0]["exposure"] == stored


def test_a_defect_without_stored_facts_reads_as_none(fresh_db):
    assert database.get_defect(fresh_db)["exposure"] is None


def test_damaged_stored_facts_read_as_none_instead_of_crashing(fresh_db):
    with database.closing(database._connect()) as connection, connection:
        connection.execute(
            "UPDATE defects SET exposure = ? WHERE defect_id = ?", ("{not json", fresh_db)
        )
    assert database.get_defect(fresh_db)["exposure"] is None
