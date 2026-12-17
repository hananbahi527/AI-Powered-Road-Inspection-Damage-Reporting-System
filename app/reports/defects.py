"""Defect grouping, lifecycle and priority for Matab reports.

Vocabulary
----------
report
    One photo that one person submitted. It is a row in ``reports``.
defect
    The physical damage itself: one pothole, one crack. Several reports can
    describe the same defect, and a defect is what a maintenance crew fixes.

Why the split matters: ten people photographing the same pothole are ten
reports and one defect. Counting reports overstates how bad a road is, so the
specialists' list is a list of defects to fix, each one carrying the number of
reports behind it.

Grouping rule (MVP, deliberately simple and explainable)
-------------------------------------------------------
A new report joins an existing defect when all three hold:

* the same damage family (``D00`` longitudinal crack, ``D10`` transverse
  crack, ``D20`` alligator crack, ``D40`` pothole) - the most severe family
  the report found;
* within 25 m of the defect's anchor point, the same radius the duplicate
  warning already uses;
* the defect is still open (``rejected`` and ``confirmed`` are closed).

Otherwise the report starts a new defect. The anchor point stays where the
first report of that defect was, so a chain of reports cannot drift down the
road. This is a screening rule, not a survey: GPS error, divided roads and two
separate defects a few metres apart can group wrongly or split wrongly, which
is why the specialists can still move a defect's status by hand and why
nothing here deletes, merges or rewrites a report.

Lifecycle
---------
``new`` -> ``verified`` -> ``assigned`` -> ``fixed`` -> ``confirmed``

with ``rejected`` available while a defect is ``new`` or ``verified``, and
``assigned`` available again from ``fixed`` when a repair did not hold. A move
to ``fixed`` needs repair evidence (the after photo); a move to ``confirmed``
is a person accepting that evidence. Every move is recorded with its time,
note and photo, so the history is readable afterwards.

Priority
--------
``priority_breakdown`` returns a score and the components it came from, so the
page can show *why* one defect is above another instead of a bare number:

    score = severity x reports x age x status x road x people

The first four factors are what we know about the damage. The last two are
what the place costs: a pothole on a busy road outside a school costs the city
more than the same pothole on a quiet street, so the ranking is by cost rather
than by size alone.

* severity: pothole and alligator crack 3, transverse crack 2, longitudinal
  crack 1;
* reports: ``1 + log2(count)``, capped at 8 reports (so 1..4);
* age: ``1 + min(days open, 30) / 30 * 0.5`` (so 1..1.5): damage that has been
  waiting longer is more urgent;
* status: verified 1.1, new 1.0, assigned 0.7, fixed 0.2, confirmed and
  rejected 0;
* road: the class of the road the defect sits on, from OpenStreetMap -
  motorway 1.6, trunk 1.5, primary 1.35, secondary 1.2, tertiary 1.1,
  unclassified 0.9, residential 0.9, living street 0.85, service 0.8;
* people: ``1 + 0.15`` per school, hospital, clinic or similar place within
  300 m, capped at three (so 1..1.45).

There is no traffic feed, so ``road`` uses the road class as the traffic proxy
and ``people`` counts sensitive places nearby; both are looked up from
OpenStreetMap in ``app/reporting/osm_exposure.py``. When a fact cannot be
found - the lookup failed, no mapped road is within 30 m, the class is one we
do not rank - that factor is the neutral 1.0 and the page says which defects
were scored without it, so nothing is ranked up on a guess.

The numbers are a documented MVP choice, not a measured model.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

# The anchor radius matches the dashboard's duplicate warning, which flags two
# reports of the same damage type within 25 m of each other.
DEFAULT_ANCHOR_RADIUS_METERS = 25.0
EARTH_RADIUS_METERS = 6_371_000.0

# --- damage families ------------------------------------------------------
FAMILY_SEVERITY: dict[str, float] = {"D40": 3.0, "D20": 3.0, "D10": 2.0, "D00": 1.0}
FAMILY_PREFERENCE: tuple[str, ...] = ("D40", "D20", "D10", "D00")
KNOWN_FAMILIES: tuple[str, ...] = FAMILY_PREFERENCE

# --- lifecycle ------------------------------------------------------------
STATUSES: tuple[str, ...] = ("new", "verified", "assigned", "fixed", "confirmed", "rejected")
OPEN_STATUSES: tuple[str, ...] = ("new", "verified", "assigned", "fixed")
CLOSED_STATUSES: tuple[str, ...] = ("confirmed", "rejected")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "new": ("verified", "rejected"),
    "verified": ("assigned", "rejected"),
    "assigned": ("fixed", "rejected"),
    "fixed": ("confirmed", "assigned"),
    "confirmed": (),
    "rejected": (),
}
# A move into this status is only accepted with a repair photo behind it.
EVIDENCE_REQUIRED_STATUSES: tuple[str, ...] = ("fixed",)

STATUS_FACTOR: dict[str, float] = {
    "new": 1.0,
    "verified": 1.1,
    "assigned": 0.7,
    "fixed": 0.2,
    "confirmed": 0.0,
    "rejected": 0.0,
}
AGE_CAP_DAYS = 30.0
AGE_WEIGHT = 0.5
REPORT_CAP = 8

# --- cost factors (traffic and who is nearby) -----------------------------
# The factor a defect gets when we could not find out: neutral, never a guess.
NEUTRAL_COST_FACTOR = 1.0
# How much traffic a road class carries, relative to an unclassified street.
# OpenStreetMap's highway class is the proxy: there is no traffic feed, and the
# class is the one thing about a road that is both free and checkable.
ROAD_FACTORS: dict[str, float] = {
    "motorway": 1.6,
    "motorway_link": 1.6,
    "trunk": 1.5,
    "trunk_link": 1.5,
    "primary": 1.35,
    "primary_link": 1.35,
    "secondary": 1.2,
    "secondary_link": 1.2,
    "tertiary": 1.1,
    "tertiary_link": 1.1,
    "unclassified": 0.9,
    "residential": 0.9,
    "living_street": 0.85,
    "service": 0.8,
}
# Each school, hospital or clinic within walking distance adds 15%, and the
# fourth one adds nothing: past three, the spot is already "next to people".
SENSITIVE_PLACES_STEP = 0.15
SENSITIVE_PLACES_CAP = 3



class TransitionError(ValueError):
    """A requested status change is not allowed.

    ``reason`` is a stable code the page can translate: ``unknown_status``,
    ``same_status``, ``not_allowed`` or ``evidence_required``.
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


# --- damage families ------------------------------------------------------
def damage_family(class_name: Any) -> str | None:
    """Return ``D00``/``D10``/``D20``/``D40`` for a detector class, else None."""
    if not isinstance(class_name, str):
        return None
    text = class_name.strip().upper()
    for family in KNOWN_FAMILIES:
        if text == family or text.startswith(family + "-") or text.startswith(family + "_"):
            return family
    return None


def _detection_class(detection: Any) -> Any:
    if not isinstance(detection, Mapping):
        return None
    for key in ("class_name", "class"):
        value = detection.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def report_families(report: Mapping[str, Any]) -> list[str]:
    """Every damage family found in one report, in preference order."""
    detections = report.get("detections") if isinstance(report, Mapping) else None
    if not isinstance(detections, (list, tuple)):
        return []
    found = {damage_family(_detection_class(item)) for item in detections}
    return [family for family in FAMILY_PREFERENCE if family in found]


def report_family(report: Mapping[str, Any]) -> str | None:
    """The most severe damage family in a report; None when it found nothing."""
    families = report_families(report)
    return families[0] if families else None


# --- grouping -------------------------------------------------------------
def _distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres, so grouping needs no extra package."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    a = min(1.0, max(0.0, a))
    return 2.0 * EARTH_RADIUS_METERS * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _coordinates(record: Mapping[str, Any]) -> tuple[float, float] | None:
    try:
        latitude = float(record.get("latitude"))
        longitude = float(record.get("longitude"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None
    return latitude, longitude


def assign_defect(
    report: Mapping[str, Any],
    defects: Iterable[Mapping[str, Any]],
    threshold_meters: float = DEFAULT_ANCHOR_RADIUS_METERS,
) -> str | None:
    """Return the ID of the open defect this report belongs to, or None.

    ``defects`` are the rows ``database.get_defects()`` returns. Reports that
    found no known damage family, or carry unusable coordinates, never join a
    defect. Ties on distance go to the earlier defect, so the result does not
    depend on the order the rows arrived in.
    """
    family = report_family(report)
    coordinates = _coordinates(report)
    if family is None or coordinates is None:
        return None

    best: tuple[float, str] | None = None
    for defect in defects:
        if not isinstance(defect, Mapping):
            continue
        defect_id = defect.get("defect_id")
        if not isinstance(defect_id, str) or not defect_id.strip():
            continue
        if defect.get("damage_family") != family:
            continue
        if defect.get("status") in CLOSED_STATUSES:
            continue
        anchor = _coordinates(defect)
        if anchor is None:
            continue
        distance = _distance_meters(coordinates[0], coordinates[1], anchor[0], anchor[1])
        if distance > threshold_meters:
            continue
        key = (round(distance, 3), defect_id)
        if best is None or key < best:
            best = key
    return best[1] if best is not None else None


# --- lifecycle ------------------------------------------------------------
def allowed_transitions(status: Any) -> tuple[str, ...]:
    """The statuses a defect may move to from here; empty for a closed one."""
    if not isinstance(status, str):
        return ()
    return TRANSITIONS.get(status, ())


def check_transition(
    current: Any,
    target: Any,
    *,
    note: Any = None,
    evidence_path: Any = None,
) -> None:
    """Raise :class:`TransitionError` unless this move is allowed.

    Returns None when the move is fine, so callers can use it as a guard.
    """
    if current not in STATUSES:
        raise TransitionError("unknown_status", f"unknown current status {current!r}")
    if target not in STATUSES:
        raise TransitionError("unknown_status", f"unknown target status {target!r}")
    if current == target:
        raise TransitionError("same_status", f"the defect is already {target!r}")
    if target not in TRANSITIONS[current]:
        raise TransitionError(
            "not_allowed",
            f"{current!r} cannot move to {target!r}; allowed: {TRANSITIONS[current]}",
        )
    if target in EVIDENCE_REQUIRED_STATUSES:
        if not isinstance(evidence_path, str) or not evidence_path.strip():
            raise TransitionError(
                "evidence_required",
                f"moving to {target!r} needs a repair photo as evidence",
            )
    if note is not None and not isinstance(note, str):
        raise TransitionError("not_allowed", "note must be text")


# --- priority -------------------------------------------------------------
def _parse_moment(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_days(defect: Mapping[str, Any], now: datetime | None = None) -> float:
    """Days since the defect's first report, never negative."""
    first = _parse_moment(defect.get("first_report_at") or defect.get("created_at"))
    if first is None:
        return 0.0
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0.0, (moment - first).total_seconds() / 86_400.0)


def road_factor(road_class: Any) -> float:
    """The traffic factor for an OpenStreetMap road class; neutral if unknown."""
    if not isinstance(road_class, str):
        return NEUTRAL_COST_FACTOR
    return ROAD_FACTORS.get(road_class.strip().lower(), NEUTRAL_COST_FACTOR)


def sensitive_factor(count: Any) -> float:
    """The "who is affected" factor: 1 + 0.15 per nearby sensitive place.

    ``None`` means nobody counted them, which is not the same as zero places
    found; it falls back to neutral rather than pretending the area is empty.
    """
    try:
        places = int(count)
    except (TypeError, ValueError):
        return NEUTRAL_COST_FACTOR
    places = max(0, min(places, SENSITIVE_PLACES_CAP))
    return round(1.0 + SENSITIVE_PLACES_STEP * places, 4)


def priority_breakdown(
    defect: Mapping[str, Any],
    now: datetime | None = None,
    exposure: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Score one defect and return every component the score came from.

    ``components`` is a list of ``{"key", "factor", "value"}`` dicts, in the
    order they multiply, so the page can explain the ranking without knowing
    the formula.

    ``exposure`` carries what the place costs, as ``app/reporting/osm_exposure``
    reports it: ``road_class`` (an OpenStreetMap highway class or None) and
    ``sensitive_sites`` (a count, or None when nobody counted). Without it, or
    with either fact missing, that factor is the neutral 1.0.
    """
    family = defect.get("damage_family")
    severity = FAMILY_SEVERITY.get(family, 1.0)

    try:
        count = int(defect.get("report_count") or 1)
    except (TypeError, ValueError):
        count = 1
    count = max(1, count)
    reports_factor = 1.0 + math.log2(min(count, REPORT_CAP))

    days = age_days(defect, now)
    age_factor = 1.0 + min(days, AGE_CAP_DAYS) / AGE_CAP_DAYS * AGE_WEIGHT

    status = defect.get("status") if defect.get("status") in STATUS_FACTOR else "new"
    status_factor = STATUS_FACTOR[status]

    facts = exposure if isinstance(exposure, Mapping) else {}
    road_class = facts.get("road_class")
    road_class = road_class.strip().lower() if isinstance(road_class, str) else None
    road = road_factor(road_class)
    places = facts.get("sensitive_sites")
    places = places if isinstance(places, int) and not isinstance(places, bool) else None
    people = sensitive_factor(places)

    score = severity * reports_factor * age_factor * status_factor * road * people
    return {
        "score": round(score, 2),
        "severity": severity,
        "report_count": count,
        "age_days": round(days, 1),
        "status": status,
        "road_class": road_class if road_class in ROAD_FACTORS else None,
        "sensitive_sites": places,
        # Whether a lookup happened at all, so the page can say which defects
        # were scored without the road or without the places.
        "road_known": bool(facts.get("road_known")),
        "people_known": bool(facts.get("people_known")),
        "components": [
            {"key": "severity", "factor": round(severity, 2), "value": family or "unknown"},
            {"key": "reports", "factor": round(reports_factor, 2), "value": count},
            {"key": "age", "factor": round(age_factor, 2), "value": round(days, 1)},
            {"key": "status", "factor": round(status_factor, 2), "value": status},
            {
                "key": "road",
                "factor": round(road, 2),
                "value": road_class if road_class in ROAD_FACTORS else None,
            },
            {"key": "people", "factor": round(people, 2), "value": places},
        ],
    }


def rank_defects(
    defects: Sequence[Mapping[str, Any]],
    now: datetime | None = None,
    exposure_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Return defects as copies with a ``priority`` dict, highest score first.

    ``exposure_by_id`` maps a defect ID to its place facts (see
    :func:`priority_breakdown`); a defect missing from it is scored as neutral,
    which is what happens when the OpenStreetMap lookup fails.

    Closed defects keep their score (0 for ``confirmed`` and ``rejected``) so
    the page can still list them; the caller decides whether to show them.
    """
    places = exposure_by_id or {}
    ranked: list[dict[str, Any]] = []
    for defect in defects:
        if not isinstance(defect, Mapping):
            continue
        item = dict(defect)
        item["priority"] = priority_breakdown(
            item, now, places.get(str(item.get("defect_id")))
        )
        ranked.append(item)
    ranked.sort(
        key=lambda item: (
            -float(item["priority"]["score"]),
            -int(item["priority"]["report_count"]),
            str(item.get("defect_id") or ""),
        )
    )
    return ranked
