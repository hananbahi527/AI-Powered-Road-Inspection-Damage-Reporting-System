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

    score = severity x reports x age x status

* severity: pothole and alligator crack 3, transverse crack 2, longitudinal
  crack 1;
* reports: ``1 + log2(count)``, capped at 8 reports (so 1..4);
* age: ``1 + min(days open, 30) / 30 * 0.5`` (so 1..1.5): damage that has been
  waiting longer is more urgent;
* status: verified 1.1, new 1.0, assigned 0.7, fixed 0.2, confirmed and
  rejected 0.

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


def priority_breakdown(
    defect: Mapping[str, Any], now: datetime | None = None
) -> dict[str, Any]:
    """Score one defect and return every component the score came from.

    ``components`` is a list of ``{"key", "factor", "value"}`` dicts, in the
    order they multiply, so the page can explain the ranking without knowing
    the formula.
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

    score = severity * reports_factor * age_factor * status_factor
    return {
        "score": round(score, 2),
        "severity": severity,
        "report_count": count,
        "age_days": round(days, 1),
        "status": status,
        "components": [
            {"key": "severity", "factor": round(severity, 2), "value": family or "unknown"},
            {"key": "reports", "factor": round(reports_factor, 2), "value": count},
            {"key": "age", "factor": round(age_factor, 2), "value": round(days, 1)},
            {"key": "status", "factor": round(status_factor, 2), "value": status},
        ],
    }


def rank_defects(
    defects: Sequence[Mapping[str, Any]], now: datetime | None = None
) -> list[dict[str, Any]]:
    """Return defects as copies with a ``priority`` dict, highest score first.

    Closed defects keep their score (0 for ``confirmed`` and ``rejected``) so
    the page can still list them; the caller decides whether to show them.
    """
    ranked: list[dict[str, Any]] = []
    for defect in defects:
        if not isinstance(defect, Mapping):
            continue
        item = dict(defect)
        item["priority"] = priority_breakdown(item, now)
        ranked.append(item)
    ranked.sort(
        key=lambda item: (
            -float(item["priority"]["score"]),
            -int(item["priority"]["report_count"]),
            str(item.get("defect_id") or ""),
        )
    )
    return ranked
