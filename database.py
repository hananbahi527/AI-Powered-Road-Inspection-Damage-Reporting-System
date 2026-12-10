"""SQLite storage for Matab road-damage reports.

Public API
----------
init_db() -> None
create_report(report_data: dict) -> dict
get_all_reports() -> list[dict]
get_report(report_id: str) -> dict | None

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

_COMMENT_LIMIT = 500


def _connect(db_path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path: str | os.PathLike[str] | None = None) -> None:
    """Create the reports table if needed; safe to call whenever the app starts."""
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(_SCHEMA)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(reports)")}
        if "comment" not in columns:  # databases created before the note existed
            connection.execute("ALTER TABLE reports ADD COLUMN comment TEXT")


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
    except sqlite3.IntegrityError as exc:
        if "reports.report_id" in str(exc) or "UNIQUE constraint failed" in str(exc):
            raise ReportValidationError(f"A report with ID {report_id!r} already exists.") from exc
        raise

    return {
        "report_id": values[0], "image_path": values[1],
        "detections": json.loads(values[2]), "latitude": values[3],
        "longitude": values[4], "timestamp": values[5],
        "is_duplicate": bool(values[6]), "comment": values[7],
    }


def get_all_reports(db_path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Return reports newest first, converting detections JSON back to Python."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            "SELECT report_id, image_path, detections, latitude, longitude, timestamp, "
            "is_duplicate, comment FROM reports ORDER BY timestamp DESC, report_id"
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
            "is_duplicate, comment FROM reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
    return _report_dict(row) if row is not None else None


if __name__ == "__main__":
    init_db()
    print(f"Matab reports database initialized at: {DB_PATH}")
