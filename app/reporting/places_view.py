"""Getting the place names onto the page without ever holding it up.

``app/reporting/places.py`` knows how to ask OpenStreetMap for a street and an
area and how to read the answer. This module is the part that touches the
database and the page:

* it hands back the place every report already carries;
* for a report saved before places existed, it looks the name up once, inside a
  small budget and a small number of lookups per render, and stores it, so the
  next render (and every export) reads it for free;
* it never lets a third party's rate limit decide how long a page takes. A row
  that has not been named yet shows its coordinates, which are always true.
"""

from __future__ import annotations

import os
from typing import Any, Iterable, Mapping

import database
from app.reporting import places

# A page may spend this much of one render on names nobody has yet, and this
# many lookups. Nominatim allows about one request a second, so two points is
# the most that fits a page a specialist is waiting for; the rest are picked up
# on the next render.
RENDER_BUDGET_SECONDS = float(os.environ.get("MATAB_PLACES_RENDER_BUDGET", "3"))
MAX_RENDER_LOOKUPS = 2


def stored(reports: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The place each report already carries, keyed by report ID."""
    kept: dict[str, dict[str, Any]] = {}
    for report in reports or ():
        if not isinstance(report, Mapping):
            continue
        place = places.clean_place(report.get("place"))
        if place:
            kept[str(report.get("report_id"))] = place
    return kept


def ensure(
    reports: Iterable[Mapping[str, Any]],
    *,
    budget: float | None = None,
    limit: int = MAX_RENDER_LOOKUPS,
) -> dict[str, dict[str, Any]]:
    """The place of every report, naming the ones nobody has named yet.

    At most ``limit`` new points are looked up, inside ``budget`` seconds, and
    what comes back is written to the report so the next render is free. A
    lookup that fails or does not fit is simply left for later: the row shows
    its coordinates until then, and nothing raises.
    """
    rows = [report for report in reports or () if isinstance(report, Mapping)]
    named = stored(rows)
    missing: list[Mapping[str, Any]] = [
        report for report in rows if str(report.get("report_id")) not in named
    ]
    if not missing:
        return named

    # One lookup per distinct spot: several reports of one pothole are one name.
    seen: set[tuple[float, float]] = set()
    wanted: list[Mapping[str, Any]] = []
    for report in missing:
        if len(wanted) >= max(0, limit):
            break
        try:
            point = (round(float(report.get("latitude")), places.CACHE_DECIMALS),
                     round(float(report.get("longitude")), places.CACHE_DECIMALS))
        except (TypeError, ValueError):
            continue
        if point in seen:
            continue
        seen.add(point)
        wanted.append(report)
    if not wanted:
        return named

    answers = places.for_points(
        [(report.get("latitude"), report.get("longitude")) for report in wanted],
        budget=budget if budget is not None else RENDER_BUDGET_SECONDS,
    )
    for report, place in zip(wanted, answers):
        if not place:
            continue
        report_id = str(report.get("report_id"))
        named[report_id] = place
        try:
            database.save_report_place(report_id, place)
        except Exception:  # a read-only database must not break the page
            pass
    return named


__all__ = ["MAX_RENDER_LOOKUPS", "RENDER_BUDGET_SECONDS", "ensure", "stored"]
