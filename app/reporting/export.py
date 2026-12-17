"""CSV export: what the specialists see, in a file they can open anywhere.

Two tables leave the app: every report with its coordinates and the state of
the defect it belongs to, and every defect with its priority. The export is
plain CSV so it opens in Excel, Numbers, Google Sheets or a database, and the
column names follow the language the page is in.

The file is written with a UTF-8 byte-order mark. Without it Excel on Windows
reads Arabic notes as nonsense, which is the one place this matters most.

Nothing here imports Streamlit: the rows are built the same way in a test as in
the page.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

from app.i18n import t
from app.reporting import logic, places
from app.reports import defects as defect_rules

REPORT_KIND = "reports"
DEFECT_KIND = "defects"

REPORT_FIELDS = (
    "export.col.report",
    "export.col.date",
    "export.col.type",
    "export.col.place",
    "export.col.latitude",
    "export.col.longitude",
    "export.col.defect_status",
    "export.col.duplicate",
    "export.col.note",
    "export.col.report_id",
)

DEFECT_FIELDS = (
    "export.col.defect",
    "export.col.type",
    "export.col.status",
    "export.col.priority",
    "export.col.place",
    "export.col.latitude",
    "export.col.longitude",
    "export.col.reports",
    "export.col.age",
    "export.col.first",
    "export.col.last",
    "export.col.defect_id",
)


def _families(report: Mapping[str, Any]) -> list[str]:
    return defect_rules.report_families(report)


def _family_names(families: Sequence[str], lang: str) -> str:
    if not families:
        return "—"
    return ", ".join(t(f"defects.family.{family}", lang) for family in families)


def _place_text(place: Any, lang: str) -> str:
    """The street and area for the sheet, or nothing when nobody named the spot.

    The coordinates have their own columns next to this one, so an unnamed place
    leaves this cell empty rather than repeating them.
    """
    kept = places.clean_place(place)
    if not kept:
        return ""
    entry = kept.get(lang) or kept.get("en") or kept.get("ar")
    if isinstance(entry, Mapping):
        return str(entry.get("text") or "").strip()
    return ""


def _coordinate(value: Any) -> str:
    try:
        return f"{float(value):.5f}"
    except (TypeError, ValueError):
        return ""


def _status(status: Any, lang: str) -> str:
    if not isinstance(status, str) or not status.strip():
        return ""
    return t(f"defects.status.{status}", lang)


def filter_reports(
    reports: Iterable[Mapping[str, Any]] | None,
    *,
    families: Sequence[str] | None = None,
    statuses: Sequence[str] | None = None,
    defects: Iterable[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """The reports a specialist has narrowed to, in the shape the pages use.

    Empty or missing selections mean "no filter", which is what the page passes
    until someone touches the boxes.
    """
    wanted_families = {value for value in families or () if value}
    wanted_statuses = {value for value in statuses or () if value}
    status_by_defect = {
        str(defect.get("defect_id")): defect.get("status")
        for defect in defects or ()
        if isinstance(defect, Mapping)
    }
    kept: list[dict[str, Any]] = []
    for record in reports or ():
        if not isinstance(record, Mapping):
            continue
        report = logic.normalize_report(record)
        if wanted_families and not (set(_families(report)) & wanted_families):
            continue
        if wanted_statuses:
            status = status_by_defect.get(str(report.get("defect_id")))
            if status not in wanted_statuses:
                continue
        kept.append(report)
    return kept


def filter_defects(
    defects: Iterable[Mapping[str, Any]] | None,
    *,
    families: Sequence[str] | None = None,
    statuses: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """The defects a specialist has narrowed to."""
    wanted_families = {value for value in families or () if value}
    wanted_statuses = {value for value in statuses or () if value}
    kept: list[dict[str, Any]] = []
    for defect in defects or ():
        if not isinstance(defect, Mapping):
            continue
        if wanted_families and defect.get("damage_family") not in wanted_families:
            continue
        if wanted_statuses and defect.get("status") not in wanted_statuses:
            continue
        kept.append(dict(defect))
    return kept


def report_table(
    reports: Iterable[Mapping[str, Any]] | None,
    defects: Iterable[Mapping[str, Any]] | None,
    lang: str,
    places: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """One row per report, with the state of the defect it belongs to.

    ``places`` maps a report ID to the street and area it is at. It is passed in
    already resolved: nothing in this module asks a third party for anything, so
    a full table leaves as fast as its rows can be written.
    """
    named = places or {}
    status_by_defect = {
        str(defect.get("defect_id")): defect.get("status")
        for defect in defects or ()
        if isinstance(defect, Mapping)
    }
    rows: list[dict[str, str]] = []
    for record in reports or ():
        if not isinstance(record, Mapping):
            continue
        report = logic.normalize_report(record)
        defect_id = report.get("defect_id")
        rows.append(
            {
                t("export.col.report", lang): logic.report_label(report),
                t("export.col.date", lang): (
                    logic.format_local_time(report.get("timestamp"))
                    if report.get("timestamp")
                    else ""
                ),
                t("export.col.type", lang): _family_names(_families(report), lang),
                t("export.col.place", lang): _place_text(
                    named.get(str(report.get("report_id"))) or report.get("place"), lang
                ),
                t("export.col.latitude", lang): _coordinate(report.get("latitude")),
                t("export.col.longitude", lang): _coordinate(report.get("longitude")),
                t("export.col.defect_status", lang): _status(
                    status_by_defect.get(str(defect_id)), lang
                ),
                t("export.col.duplicate", lang): t(
                    "export.yes" if report.get("is_duplicate") else "export.no", lang
                ),
                t("export.col.note", lang): str(report.get("comment") or ""),
                t("export.col.report_id", lang): str(report.get("report_id") or ""),
            }
        )
    return rows


def defect_table(
    defects: Iterable[Mapping[str, Any]] | None,
    lang: str,
    now: datetime | None = None,
    exposure_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    places: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """One row per defect, highest priority first, with the score it earned.

    ``exposure_by_id`` carries each defect's road class and nearby sensitive
    places, so the file and the page agree on the score. ``places`` carries each
    defect's street and area, keyed by defect ID, already resolved.
    """
    named = places or {}
    ranked = defect_rules.rank_defects(list(defects or ()), now, exposure_by_id)
    rows: list[dict[str, str]] = []
    for item in ranked:
        priority = item.get("priority") or {}
        rows.append(
            {
                t("export.col.defect", lang): str(item.get("defect_id") or "")[:8],
                t("export.col.type", lang): _family_names(
                    [str(item.get("damage_family"))] if item.get("damage_family") else [], lang
                ),
                t("export.col.status", lang): _status(item.get("status"), lang),
                t("export.col.priority", lang): str(priority.get("score", "")),
                t("export.col.place", lang): _place_text(
                    named.get(str(item.get("defect_id"))), lang
                ),
                t("export.col.latitude", lang): _coordinate(item.get("latitude")),
                t("export.col.longitude", lang): _coordinate(item.get("longitude")),
                t("export.col.reports", lang): str(priority.get("report_count", "")),
                t("export.col.age", lang): str(priority.get("age_days", "")),
                t("export.col.first", lang): (
                    logic.format_local_time(item.get("first_report_at"))
                    if item.get("first_report_at")
                    else ""
                ),
                t("export.col.last", lang): (
                    logic.format_local_time(item.get("last_report_at"))
                    if item.get("last_report_at")
                    else ""
                ),
                t("export.col.defect_id", lang): str(item.get("defect_id") or ""),
            }
        )
    return rows


def to_csv(rows: Sequence[Mapping[str, str]], fields: Sequence[str], lang: str) -> bytes:
    """The rows as CSV bytes Excel reads correctly, Arabic included."""
    headers = [t(field, lang) for field in fields]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([str(row.get(header, "")) for header in headers])
    # The BOM is what makes Excel open Arabic as Arabic instead of mojibake.
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def file_name(kind: str, now: datetime | None = None) -> str:
    """matab-reports-2026-12-17.csv, dated in Cairo like everything else."""
    moment = now or datetime.now(timezone.utc)
    stamp = logic.format_local_time(moment.isoformat())
    day = stamp.split(" ")[0] if stamp else ""
    return f"matab-{kind}-{day or 'export'}.csv"


__all__ = [
    "DEFECT_FIELDS",
    "DEFECT_KIND",
    "REPORT_FIELDS",
    "REPORT_KIND",
    "defect_table",
    "file_name",
    "filter_defects",
    "filter_reports",
    "report_table",
    "to_csv",
]
