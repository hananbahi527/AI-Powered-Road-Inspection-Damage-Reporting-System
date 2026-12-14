"""SQLite storage for Matab road-damage reports.

Public API
----------
init_db() -> None
create_report(report_data: dict) -> dict
get_all_reports() -> list[dict]
get_report(report_id: str) -> dict | None
get_defects() -> list[dict]
get_defect(defect_id: str) -> dict | None
get_defect_events(defect_id: str) -> list[dict]
apply_defect_transition(defect_id, to_status, note=..., evidence_path=...) -> dict

Two tables carry the defect workflow next to ``reports``:

* ``defects``: one row per physical piece of damage (a pothole, a crack).
  Several reports point at one defect through ``reports.defect_id``.
* ``defect_events``: every status change, with its time, note and the repair
  photo that was offered as evidence.

Grouping and the allowed status moves live in ``app/reporting/defects.py``;
this module only stores the result. Nothing here merges or deletes a report.

The schema is one ``reports`` table:

* ``report_id``: text primary key (generated UUID unless supplied).
* ``image_path``: non-empty text reference to the image file; the image bytes
  are not stored in SQLite.
* ``detections``: JSON text for the structured detector output. Read methods
  decode it to ordinary Python lists/dictionaries with ``json.loads``.
* ``latitude`` / ``longitude``: required REAL values checked against the
  geographic ranges before insert and by SQLite constraints too.
* ``timestamp``: ISO 8601 timestamp with timezone; defaults to current UTC.
* ``is_duplicate``: required boolean exposed to Python, stored as 0 or 1.

The default database is ``matab.db`` beside this file, so data survives
closing and restarting the local application. Set ``MATAB_DB_PATH`` to use a
different persistent path. (A hosted platform with ephemeral disk needs an
external persistent database for survival across redeploys.) SQLite stores ``detections`` as JSON text; this
module converts that text back to Python lists/dicts when reading reports.

Example
-------
    from database import create_report, get_all_reports, init_db

    init_db()
    saved = create_report({
        "image_path": "uploads/road.jpg",
        "detections": [
            {"class_name": "pothole", "confidence": 0.91,
             "bbox": {"x1": 10, "y1": 20, "x2": 80, "y2": 90}}
        ],
        "latitude": 27.1800,
        "longitude": 31.1837,
        "is_duplicate": False,
    })
    print(saved["report_id"], get_all_reports())

Coordinates are mandatory and manually supplied. Missing, malformed,
non-finite, or out-of-range values are rejected before any database write.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from app.reports import defects as defect_rules

DB_PATH = Path(os.environ.get("MATAB_DB_PATH", Path(__file__).with_name("matab.db")))


class ReportValidationError(ValueError):
    """A report is missing a required field or has invalid values."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    image_path TEXT NOT NULL CHECK (length(trim(image_path)) > 0),
    detections TEXT NOT NULL CHECK (json_valid(detections)),
    latitude REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    timestamp TEXT NOT NULL,
    is_duplicate INTEGER NOT NULL CHECK (is_duplicate IN (0, 1)),
    comment TEXT
)
"""

_DEFECT_SCHEMA = """
CREATE TABLE IF NOT EXISTS defects (
    defect_id TEXT PRIMARY KEY,
    damage_family TEXT NOT NULL,
    latitude REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    status TEXT NOT NULL DEFAULT 'new',
    evidence_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

_DEFECT_EVENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS defect_events (
    event_id TEXT PRIMARY KEY,
    defect_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    note TEXT,
    evidence_path TEXT,
    actor TEXT,
    at TEXT NOT NULL
)
"""

_COMMENT_LIMIT = 500


def _connect(db_path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path: str | os.PathLike[str] | None = None) -> None:
    """Create or upgrade the schema; safe to call whenever the app starts.

    Every step is additive: an older database keeps its reports and gains the
    new column and tables, and reports saved before defects existed are given
    a defect by ``_backfill_defects``.
    """
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(_SCHEMA)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(reports)")}
        if "comment" not in columns:  # databases created before the note existed
            connection.execute("ALTER TABLE reports ADD COLUMN comment TEXT")
        if "defect_id" not in columns:  # databases created before defects existed
            connection.execute("ALTER TABLE reports ADD COLUMN defect_id TEXT")
        connection.execute(_DEFECT_SCHEMA)
        connection.execute(_DEFECT_EVENTS_SCHEMA)
        _backfill_defects(connection)


def _coordinate(report: Mapping[str, Any], field: str, low: float, high: float) -> float:
    if field not in report or report[field] is None or report[field] == "":
        raise ReportValidationError(
            f"{field} is required. Enter valid latitude and longitude manually."
        )
    value = report[field]
    if isinstance(value, bool):
        raise ReportValidationError(f"{field} must be a number between {low:g} and {high:g}.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ReportValidationError(
            f"{field} must be a number between {low:g} and {high:g}."
        ) from exc
    if not math.isfinite(number) or not low <= number <= high:
        raise ReportValidationError(f"{field} must be between {low:g} and {high:g}.")
    return number


def _comment(value: Any) -> str | None:
    """The citizen's optional note: trimmed text, or None when empty."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ReportValidationError("comment must be text.")
    text = value.strip()
    if not text:
        return None
    if len(text) > _COMMENT_LIMIT:
        raise ReportValidationError(f"comment must be at most {_COMMENT_LIMIT} characters.")
    return text


def _timestamp(value: Any) -> str:
    if value is None or value == "":
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not isinstance(value, str) or not value.strip():
        raise ReportValidationError("timestamp must be a non-empty ISO 8601 string.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReportValidationError("timestamp must be a valid ISO 8601 date and time.") from exc
    if parsed.tzinfo is None:
        raise ReportValidationError("timestamp must include a timezone, such as +00:00 or Z.")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def _report_dict(row: sqlite3.Row) -> dict[str, Any]:
    report = dict(row)
    report["detections"] = json.loads(report["detections"])
    report["is_duplicate"] = bool(report["is_duplicate"])
    return report


def create_report(
    report_data: Mapping[str, Any],
    *,
    db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Validate and save one report, then return it in the public Python format.

    Required keys: image_path, detections, latitude, longitude. ``report_id``
    is generated when omitted. ``timestamp`` defaults to current UTC time and
    ``is_duplicate`` defaults to False.
    """
    if not isinstance(report_data, Mapping):
        raise ReportValidationError("report_data must be a dictionary-like object.")

    image_path = report_data.get("image_path")
    if not isinstance(image_path, str) or not image_path.strip():
        raise ReportValidationError("image_path is required and must be a non-empty string.")

    if "detections" not in report_data:
        raise ReportValidationError("detections is required; use an empty list when there are none.")
    try:
        detections_json = json.dumps(
            report_data["detections"], ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise ReportValidationError("detections must contain JSON-serializable Python data.") from exc

    latitude = _coordinate(report_data, "latitude", -90, 90)
    longitude = _coordinate(report_data, "longitude", -180, 180)

    report_id = report_data.get("report_id") or str(uuid.uuid4())
    if not isinstance(report_id, str) or not report_id.strip():
        raise ReportValidationError("report_id must be a non-empty string when provided.")
    timestamp = _timestamp(report_data.get("timestamp"))
    is_duplicate = report_data.get("is_duplicate", False)
    if not isinstance(is_duplicate, bool):
        raise ReportValidationError("is_duplicate must be True or False.")

    comment = _comment(report_data.get("comment"))

    values = (
        report_id.strip(), image_path.strip(), detections_json, latitude, longitude,
        timestamp, int(is_duplicate), comment,
    )
    init_db(db_path)
    try:
        with closing(_connect(db_path)) as connection, connection:
            connection.execute(
                """INSERT INTO reports
                   (report_id, image_path, detections, latitude, longitude, timestamp,
                    is_duplicate, comment)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                values,
            )
            defect_id = _assign_defect(
                connection,
                values[0],
                json.loads(values[2]),
                values[3],
                values[4],
                values[5],
            )
    except sqlite3.IntegrityError as exc:
        if "reports.report_id" in str(exc) or "UNIQUE constraint failed" in str(exc):
            raise ReportValidationError(f"A report with ID {report_id!r} already exists.") from exc
        raise

    return {
        "report_id": values[0], "image_path": values[1],
        "detections": json.loads(values[2]), "latitude": values[3],
        "longitude": values[4], "timestamp": values[5],
        "is_duplicate": bool(values[6]), "comment": values[7],
        "defect_id": defect_id,
    }


def get_all_reports(db_path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Return reports newest first, converting detections JSON back to Python."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            "SELECT report_id, image_path, detections, latitude, longitude, timestamp, "
            "is_duplicate, comment, defect_id FROM reports ORDER BY timestamp DESC, report_id"
        ).fetchall()
    return [_report_dict(row) for row in rows]


def get_report(
    report_id: str,
    *,
    db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any] | None:
    """Return one report by ID, or None if no such report exists."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            "SELECT report_id, image_path, detections, latitude, longitude, timestamp, "
            "is_duplicate, comment, defect_id FROM reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
    return _report_dict(row) if row is not None else None


# --- defects -------------------------------------------------------------
class DefectNotFoundError(KeyError):
    """No defect with that ID is stored."""


_DEFECT_SELECT = """
SELECT d.defect_id, d.damage_family, d.latitude, d.longitude, d.status,
       d.evidence_path, d.created_at, d.updated_at,
       COUNT(r.report_id) AS report_count,
       MIN(r.timestamp) AS first_report_at,
       MAX(r.timestamp) AS last_report_at
FROM defects d
LEFT JOIN reports r ON r.defect_id = d.defect_id
"""


def _defect_rows(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """The open/closed defect anchors, as the grouping rule expects them."""
    rows = connection.execute(
        "SELECT defect_id, damage_family, latitude, longitude, status FROM defects"
    ).fetchall()
    return [dict(row) for row in rows]


def _assign_defect(
    connection: sqlite3.Connection,
    report_id: str,
    detections: Any,
    latitude: float,
    longitude: float,
    timestamp: str,
) -> str | None:
    """Attach one report to an open defect, creating the defect when needed.

    A report that found no known damage family is left without a defect: there
    is nothing to group. Returns the defect ID, or None in that case.
    """
    report = {"detections": detections, "latitude": latitude, "longitude": longitude}
    family = defect_rules.report_family(report)
    if family is None:
        return None

    defect_id = defect_rules.assign_defect(report, _defect_rows(connection))
    if defect_id is None:
        defect_id = str(uuid.uuid4())
        connection.execute(
            "INSERT INTO defects (defect_id, damage_family, latitude, longitude, status, "
            "evidence_path, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (defect_id, family, latitude, longitude, "new", None, timestamp, timestamp),
        )
        connection.execute(
            "INSERT INTO defect_events (event_id, defect_id, from_status, to_status, note, "
            "evidence_path, actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), defect_id, None, "new", None, None, "system", timestamp),
        )
    connection.execute(
        "UPDATE reports SET defect_id = ? WHERE report_id = ?", (defect_id, report_id)
    )
    return defect_id


def _backfill_defects(connection: sqlite3.Connection) -> None:
    """Give a defect to reports saved before defects existed.

    Runs in report order, so the first report of a spot stays the anchor. A
    report with no known damage class keeps ``defect_id`` NULL and is looked at
    again on the next start; that costs one read and changes nothing.
    """
    rows = connection.execute(
        "SELECT report_id, detections, latitude, longitude, timestamp FROM reports "
        "WHERE defect_id IS NULL ORDER BY timestamp, report_id"
    ).fetchall()
    for row in rows:
        _assign_defect(
            connection,
            row["report_id"],
            json.loads(row["detections"]),
            row["latitude"],
            row["longitude"],
            row["timestamp"],
        )


def get_defects(db_path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Every defect with its report count and first/last report time."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            _DEFECT_SELECT + " GROUP BY d.defect_id ORDER BY d.created_at, d.defect_id"
        ).fetchall()
    return [dict(row) for row in rows]


def get_defect(
    defect_id: str, *, db_path: str | os.PathLike[str] | None = None
) -> dict[str, Any] | None:
    """One defect with its report count, or None when the ID is unknown."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            _DEFECT_SELECT + " WHERE d.defect_id = ? GROUP BY d.defect_id", (defect_id,)
        ).fetchone()
    return dict(row) if row is not None else None


def get_defect_events(
    defect_id: str, *, db_path: str | os.PathLike[str] | None = None
) -> list[dict[str, Any]]:
    """The status history of one defect, oldest first."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            "SELECT event_id, defect_id, from_status, to_status, note, evidence_path, "
            "actor, at FROM defect_events WHERE defect_id = ? ORDER BY at, rowid",
            (defect_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def apply_defect_transition(
    defect_id: str,
    to_status: str,
    *,
    note: Any = None,
    evidence_path: Any = None,
    actor: str = "specialist",
    db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Move a defect to a new status and record the move.

    The allowed moves and the repair-photo requirement are enforced by
    ``app.reports.defects.check_transition``, so an impossible move raises
    ``TransitionError`` and nothing is written. Returns the updated defect.
    """
    init_db(db_path)
    with closing(_connect(db_path)) as connection, connection:
        row = connection.execute(
            "SELECT defect_id, status FROM defects WHERE defect_id = ?", (defect_id,)
        ).fetchone()
        if row is None:
            raise DefectNotFoundError(defect_id)
        defect_rules.check_transition(
            row["status"], to_status, note=note, evidence_path=evidence_path
        )
        moment = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cleaned_note = note.strip() if isinstance(note, str) and note.strip() else None
        connection.execute(
            "UPDATE defects SET status = ?, evidence_path = COALESCE(?, evidence_path), "
            "updated_at = ? WHERE defect_id = ?",
            (to_status, evidence_path, moment, defect_id),
        )
        connection.execute(
            "INSERT INTO defect_events (event_id, defect_id, from_status, to_status, note, "
            "evidence_path, actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()), defect_id, row["status"], to_status,
                cleaned_note, evidence_path, actor, moment,
            ),
        )
    return get_defect(defect_id, db_path=db_path)


if __name__ == "__main__":
    init_db()
    print(f"Matab reports database initialized at: {DB_PATH}")
