"""Group reports into areas so one specialist can work a cluster, not one row.

The defects module already answers "which reports describe the same pothole"
(25 m, same damage family). This module answers the question above it: which
reports are close enough together that one visit, one crew or one phone call
covers them all. A cluster is a group of reports within ``radius`` metres of
each other, chained: report A joins B when they are close, and C joins A when
it is close to A, even if C is far from B.

Nothing here writes anything. A cluster is a view over the reports and defects
that already exist, recomputed on each page load, so it can never drift out of
date and never needs a migration.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

from app.reports import defects as defect_rules

DEFAULT_AREA_RADIUS_METERS = 150.0
EARTH_RADIUS_METERS = 6_371_000.0


def _distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    a = min(1.0, max(0.0, a))
    return 2.0 * EARTH_RADIUS_METERS * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _coordinates(record: Mapping[str, Any]) -> tuple[float, float] | None:
    try:
        latitude = float(record["latitude"])
        longitude = float(record["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return latitude, longitude


def _family_of(record: Mapping[str, Any]) -> str | None:
    return defect_rules.report_family(record)


class _Union:
    """Tiny union-find: one set per cluster, no graph library needed."""

    def __init__(self, size: int) -> None:
        self._parent = list(range(size))

    def find(self, index: int) -> int:
        while self._parent[index] != index:
            self._parent[index] = self._parent[self._parent[index]]
            index = self._parent[index]
        return index

    def union(self, first: int, second: int) -> None:
        a, b = self.find(first), self.find(second)
        if a != b:
            self._parent[max(a, b)] = min(a, b)


def cluster_reports(
    reports: Iterable[Mapping[str, Any]] | None,
    defects: Sequence[Mapping[str, Any]] | None = None,
    radius_meters: float = DEFAULT_AREA_RADIUS_METERS,
) -> list[dict[str, Any]]:
    """Reports grouped into areas, biggest cluster first.

    ``defects`` is what ``database.get_defects()`` returns; it is used to say
    how many defects in the area are still open and to attach their IDs. A
    cluster keeps every report it contains, including ones whose damage type
    differs: a broken stretch of road is one place to send a crew to, whatever
    the model called each photo.
    """
    points: list[dict[str, Any]] = []
    for record in reports or []:
        if not isinstance(record, Mapping):
            continue
        coordinates = _coordinates(record)
        if coordinates is None:
            continue
        points.append({"record": dict(record), "lat": coordinates[0], "lon": coordinates[1]})

    if not points:
        return []

    radius = float(radius_meters)
    union = _Union(len(points))
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            distance = _distance_meters(points[i]["lat"], points[i]["lon"],
                                        points[j]["lat"], points[j]["lon"])
            if distance <= radius:
                union.union(i, j)

    groups: dict[int, list[dict[str, Any]]] = {}
    for index, point in enumerate(points):
        groups.setdefault(union.find(index), []).append(point)

    statuses = {
        str(defect.get("defect_id")): str(defect.get("status") or "")
        for defect in defects or []
        if isinstance(defect, Mapping)
    }

    clusters: list[dict[str, Any]] = []
    for members in groups.values():
        latitudes = [member["lat"] for member in members]
        longitudes = [member["lon"] for member in members]
        center = (sum(latitudes) / len(latitudes), sum(longitudes) / len(longitudes))
        spread = max(
            (
                _distance_meters(center[0], center[1], member["lat"], member["lon"])
                for member in members
            ),
            default=0.0,
        )
        report_ids = sorted(
            str(member["record"].get("report_id") or member["record"].get("id") or "")
            for member in members
        )
        defect_ids = sorted(
            {
                str(member["record"].get("defect_id"))
                for member in members
                if member["record"].get("defect_id")
            }
        )
        open_defect_ids = [
            defect_id
            for defect_id in defect_ids
            if statuses.get(defect_id, "new") not in defect_rules.CLOSED_STATUSES
        ]
        timestamps = [str(member["record"].get("timestamp") or "") for member in members]
        families = sorted(
            {
                family
                for family in (_family_of(member["record"]) for member in members)
                if family
            }
        )
        clusters.append(
            {
                "cluster_id": min(report_ids) if report_ids else "",
                "center": center,
                "radius_meters": round(spread, 1),
                "report_count": len(members),
                "report_ids": report_ids,
                "families": families,
                "defect_ids": defect_ids,
                "open_defect_ids": open_defect_ids,
                "first_seen": min(timestamps) if timestamps else "",
                "last_seen": max(timestamps) if timestamps else "",
            }
        )

    # Areas are numbered by age, so "Area 1" is the first place that appeared
    # and keeps its number however many areas come later.
    for number, cluster in enumerate(
        sorted(clusters, key=lambda item: (item["first_seen"], item["cluster_id"])), start=1
    ):
        cluster["area_no"] = number

    clusters.sort(
        key=lambda item: (-item["report_count"], item["first_seen"], item["cluster_id"])
    )
    return clusters


def cluster_for_report(
    clusters: Sequence[Mapping[str, Any]], report_id: str
) -> Mapping[str, Any] | None:
    """The cluster holding one report, or None when it has no valid location."""
    for cluster in clusters or []:
        if report_id in cluster.get("report_ids", []):
            return cluster
    return None


__all__ = ["DEFAULT_AREA_RADIUS_METERS", "cluster_for_report", "cluster_reports"]
