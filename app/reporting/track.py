"""Looking up one report by the number a citizen was given.

The thank-you page shows a number (MTB-0007) and nothing else: no account, no
login. This module turns whatever the citizen types into that number and finds
the report and the defect it belongs to, so the same page can say where the
repair stands.

Nothing here needs Streamlit, and nothing here decides what a citizen may see:
the page does that, from the fields this returns.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

from app.reporting import logic
from app.reports import defects as defect_rules

_NUMBER = re.compile(r"(\d+)")


def parse_report_number(raw: Any) -> int | None:
    """Read "MTB-0007", "mtb 7", "#7" or "7" as the number 7.

    Returns None when there is no number in what was typed.
    """
    text = logic.normalize_number_text(raw)
    if not text:
        return None
    match = _NUMBER.search(text)
    if match is None:
        return None
    try:
        number = int(match.group(1))
    except (TypeError, ValueError):  # pragma: no cover - the regex guarantees digits
        return None
    return number if number > 0 else None


def find_report(reports: Iterable[Mapping[str, Any]] | None, number: int) -> dict[str, Any] | None:
    """The report with that short number, in the shape the pages use."""
    for record in reports or []:
        if not isinstance(record, Mapping):
            continue
        report = logic.normalize_report(record)
        try:
            stored = int(report.get("report_no"))
        except (TypeError, ValueError):
            continue
        if stored == int(number):
            return report
    return None


def find_defect(
    defects: Iterable[Mapping[str, Any]] | None, defect_id: Any
) -> dict[str, Any] | None:
    """The defect a report belongs to, or None when it has none yet."""
    if not isinstance(defect_id, str) or not defect_id.strip():
        return None
    for defect in defects or []:
        if isinstance(defect, Mapping) and defect.get("defect_id") == defect_id:
            return dict(defect)
    return None


def status_of(defect: Mapping[str, Any] | None) -> str:
    """The status a citizen reads: the defect's, or "waiting" when there is none.

    A report the detector could not tie to a damage family has no defect, so
    nobody has started on it yet. That is "waiting", not an error.
    """
    if not isinstance(defect, Mapping):
        return "waiting"
    status = defect.get("status")
    return status if isinstance(status, str) and status in defect_rules.STATUSES else "waiting"


def family_of(report: Mapping[str, Any]) -> str | None:
    """The damage family of a report, so the page can name what was reported."""
    return defect_rules.report_family(report)


def timeline(events: Sequence[Mapping[str, Any]] | None) -> list[dict[str, str]]:
    """The defect's history, oldest first, as (from, to, at) strings.

    Status keys stay untranslated here; the page turns them into words.
    """
    rows: list[dict[str, str]] = []
    for event in events or []:
        if not isinstance(event, Mapping):
            continue
        target = event.get("to_status")
        if not isinstance(target, str) or not target.strip():
            continue
        source = event.get("from_status")
        rows.append(
            {
                "from": source if isinstance(source, str) else "",
                "to": target,
                "at": str(event.get("at") or ""),
            }
        )
    return rows


def place_text(report: Mapping[str, Any]) -> str:
    """The coordinates as a citizen can read them, or "—"."""
    latitude = report.get("latitude")
    longitude = report.get("longitude")
    try:
        return f"{float(latitude):.5f}, {float(longitude):.5f}"
    except (TypeError, ValueError):
        return "—"


def maps_url(report: Mapping[str, Any]) -> str | None:
    """A link to the spot on a map, so the citizen can check it is theirs."""
    if not logic.has_valid_coordinates(report):
        return None
    return (
        "https://www.google.com/maps/search/?api=1&query="
        f"{float(report['latitude']):.5f},{float(report['longitude']):.5f}"
    )


__all__ = [
    "family_of",
    "find_defect",
    "find_report",
    "maps_url",
    "parse_report_number",
    "place_text",
    "status_of",
    "timeline",
]
