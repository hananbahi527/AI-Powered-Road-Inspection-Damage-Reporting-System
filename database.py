"""SQLite storage for Matab road-damage reports.

Public API
----------
init_db() -> None
create_report(report_data: dict, image_bytes=None) -> dict
get_all_reports() -> list[dict]
get_report(report_id: str) -> dict | None
load_report_image(report_id: str) -> bytes | None
get_defects() -> list[dict]
get_defect(defect_id: str) -> dict | None
get_defect_events(defect_id: str) -> list[dict]
apply_defect_transition(defect_id, to_status, note=..., evidence_path=...) -> dict
undo_last_defect_event(defect_id) -> dict
get_repair_checks(defect_id=None) -> list[dict]
add_repair_check(defect_id, report_no, answer) -> dict

Two tables carry the defect workflow next to ``reports``:

* ``defects``: one row per physical piece of damage (a pothole, a crack).
  Several reports point at one defect through ``reports.defect_id``.
* ``defect_events``: every status change, with its time, note and the repair
  photo that was offered as evidence.
* ``repair_checks``: the citizen's answer, when the person who reported a
  defect says whether the repair held (``app/reports/repair_check.py``). One
  row per defect per report number, with the answer and when it was given.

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

Storage
-------
The default database is ``matab.db`` beside this file, so data survives
closing and restarting the local application. Set ``MATAB_DB_PATH`` to use a
different path, or ``MATAB_DATABASE_URL`` to a Postgres connection string and
the same schema is created there instead - that is what keeps reports alive on
a hosted platform whose disk is wiped on every restart (see
``docs/STORAGE.md``). ``app/storage`` owns the choice; this module owns the
schema and the queries, and both are written to run unchanged on SQLite and on
Postgres. SQLite stores ``detections`` as JSON text; this module converts that
text back to Python lists/dicts when reading reports.

The photo of each report is kept in the ``report_images`` table next to its
row, so a report and its picture travel together to whichever server holds
them. ``image_path`` is still filled in, and is used as a fallback for rows
saved before the image table existed.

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

from app import storage
from app.reports import defects as defect_rules
from app.reports import repair_check as repair_rules

DB_PATH = Path(os.environ.get("MATAB_DB_PATH", Path(__file__).with_name("matab.db")))


class ReportValidationError(ValueError):
    """A report is missing a required field or has invalid values."""


_REPORTS_TABLE = """
CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    image_path TEXT NOT NULL CHECK (length(trim(image_path)) > 0),
    detections TEXT NOT NULL{json_check},
    latitude REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    timestamp TEXT NOT NULL,
    is_duplicate INTEGER NOT NULL CHECK (is_duplicate IN (0, 1)),
    comment TEXT,
    image_width INTEGER,
    image_height INTEGER,
    report_no INTEGER,
    photo_hash TEXT,
    device_key TEXT,
    credibility TEXT{json_check},
    place TEXT{json_check}
)
"""

_IMAGES_TABLE = """
CREATE TABLE IF NOT EXISTS report_images (
    report_id TEXT PRIMARY KEY,
    mime TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    data {blob} NOT NULL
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
    exposure TEXT,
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

_REPAIR_CHECKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS repair_checks (
    check_id TEXT PRIMARY KEY,
    defect_id TEXT NOT NULL,
    report_no INTEGER NOT NULL,
    answer TEXT NOT NULL CHECK (answer IN ('confirmed', 'disputed')),
    at TEXT NOT NULL,
    UNIQUE (defect_id, report_no)
)
"""

_COMMENT_LIMIT = 500

# Prefix of the note an undo writes, so a second undo can be refused.
_UNDO_NOTE = "undo of "


def _connect(db_path: str | os.PathLike[str] | None = None):
    """Open the configured database: the local file, or the remote server."""
    if db_path is not None:
        return storage.connect(db_path)
    if storage.is_remote():
        return storage.connect()
    return storage.connect(DB_PATH)


def _schema_statements(dialect: str) -> tuple[str, ...]:
    """The DDL for one backend. The two differ in exactly two places."""
    if dialect == "postgres":
        return (
            _REPORTS_TABLE.format(json_check=""),
            _IMAGES_TABLE.format(blob="BYTEA"),
            _DEFECT_SCHEMA,
            _DEFECT_EVENTS_SCHEMA,
            _REPAIR_CHECKS_SCHEMA,
        )
    return (
        _REPORTS_TABLE.format(json_check=" CHECK (json_valid(detections))"),
        _IMAGES_TABLE.format(blob="BLOB"),
        _DEFECT_SCHEMA,
        _DEFECT_EVENTS_SCHEMA,
        _REPAIR_CHECKS_SCHEMA,
    )


def storage_backend() -> str:
    """"sqlite" or "postgres": which server this process writes to."""
    if storage.is_remote():
        return "postgres"
    return "sqlite"


_INITIALIZED: set[tuple[str, str]] = set()


def init_db(db_path: str | os.PathLike[str] | None = None) -> None:
    """Create or upgrade the schema; safe to call whenever the app starts.

    Every step is additive: an older database keeps its reports and gains the
    new column and tables, and reports saved before defects existed are given
    a defect by ``_backfill_defects``. The work is done once per process and
    per database, because a remote server would otherwise pay for a round trip
    on every rerun of the page.
    """
    target = str(db_path) if db_path is not None else (storage.database_url() or str(DB_PATH))
    key = (storage_backend() if db_path is None else "sqlite", target)
    if key in _INITIALIZED:
        return
    with closing(_connect(db_path)) as connection, connection:
        for statement in _schema_statements(connection.dialect):
            connection.execute(statement)
        columns = connection.table_columns("reports")
        if "comment" not in columns:  # databases created before the note existed
            connection.execute("ALTER TABLE reports ADD COLUMN comment TEXT")
        if "defect_id" not in columns:  # databases created before defects existed
            connection.execute("ALTER TABLE reports ADD COLUMN defect_id TEXT")
        if "image_width" not in columns:  # the photo's size, for "where in the photo"
            connection.execute("ALTER TABLE reports ADD COLUMN image_width INTEGER")
            connection.execute("ALTER TABLE reports ADD COLUMN image_height INTEGER")
        if "report_no" not in columns:  # the short number people read (MTB-0007)
            connection.execute("ALTER TABLE reports ADD COLUMN report_no INTEGER")
            _number_reports(connection)
        if "photo_hash" not in columns:
            # What the photo looks like, so the same picture sent again for
            # another place can be recognised after a re-save (see
            # app/reports/credibility.py).
            connection.execute("ALTER TABLE reports ADD COLUMN photo_hash TEXT")
        if "device_key" not in columns:
            # The hashed address and browser the report came from, the same key
            # app/reporting/throttle.py counts with. A burst of sends from one
            # device is one of the credibility signals.
            connection.execute("ALTER TABLE reports ADD COLUMN device_key TEXT")
        if "credibility" not in columns:
            # The credibility read and the reasons it fired, as JSON, kept with
            # the report so the board never has to recompute it.
            connection.execute("ALTER TABLE reports ADD COLUMN credibility TEXT")
        if "place" not in columns:
            # The street and area the report is at, in both languages, from
            # OpenStreetMap (app/reporting/places.py). Stored so a table or an
            # export never waits on a lookup.
            connection.execute("ALTER TABLE reports ADD COLUMN place TEXT")
        if "exposure" not in connection.table_columns("defects"):
            # What the defect's place costs: road class and nearby places, from
            # OpenStreetMap. Kept here so a page render needs no lookup and an
            # outage does not erase what was already found out.
            connection.execute("ALTER TABLE defects ADD COLUMN exposure TEXT")
        _backfill_defects(connection)
    _INITIALIZED.add(key)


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


def _number_reports(connection) -> None:
    """Give every report saved before the short numbers existed one, in order."""
    rows = connection.execute(
        "SELECT report_id FROM reports WHERE report_no IS NULL ORDER BY timestamp, report_id"
    ).fetchall()
    for index, row in enumerate(rows, start=1):
        connection.execute(
            "UPDATE reports SET report_no = ? WHERE report_id = ?", (index, row["report_id"])
        )


def _next_report_no(db_path: str | os.PathLike[str] | None = None) -> int:
    """The next short number. Reading the maximum keeps it gap-free and stable."""
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            "SELECT COALESCE(MAX(report_no), 0) AS highest FROM reports"
        ).fetchone()
    return int(row["highest"] or 0) + 1


def _dimension(value: Any) -> int | None:
    """A photo's pixel width or height: a positive whole number, or None."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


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


def _stored_detections(value: Any) -> list[Any]:
    """The stored detections as a list; a damaged row reads as an empty list.

    One report whose detections text is not valid JSON - a hand edit, a bad
    import, a half-written row - must not hide every other report, so it comes
    back as an empty list instead of raising and emptying the dashboard.
    """
    if isinstance(value, list):
        return value
    if not isinstance(value, str) or not value.strip():
        return []
    try:
        decoded = json.loads(value)
    except (TypeError, ValueError):
        return []
    return decoded if isinstance(decoded, list) else []


def _report_dict(row: sqlite3.Row) -> dict[str, Any]:
    report = dict(row)
    report["detections"] = _stored_detections(report.get("detections"))
    report["is_duplicate"] = bool(report["is_duplicate"])
    report["credibility"] = _stored_credibility(report.get("credibility"))
    report["place"] = _stored_place(report.get("place"))
    return report


def _stored_place(value: Any) -> dict[str, Any] | None:
    """The stored place as a dict, or None when nobody has named this point."""
    if isinstance(value, Mapping):
        return dict(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        decoded = json.loads(value)
    except (TypeError, ValueError):
        return None
    return dict(decoded) if isinstance(decoded, Mapping) else None


def _stored_credibility(value: Any) -> dict[str, Any] | None:
    """The stored credibility read as a dict; a damaged row reads as None.

    None means "not assessed", which the page shows as not scored rather than
    as clear: a report nobody looked at is not a report that passed.
    """
    if isinstance(value, Mapping):
        return dict(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        decoded = json.loads(value)
    except (TypeError, ValueError):
        return None
    return dict(decoded) if isinstance(decoded, Mapping) else None


def _short_text(value: Any, limit: int, field: str) -> str | None:
    """Optional short text (a hash, a device key): trimmed, or None when empty."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ReportValidationError(f"{field} must be text.")
    text = value.strip()
    if not text:
        return None
    if len(text) > limit:
        raise ReportValidationError(f"{field} must be at most {limit} characters.")
    return text


def _place(value: Any) -> str | None:
    """The place as JSON text, or None when nobody has named this point."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ReportValidationError("place must be a dictionary-like object.")
    try:
        return json.dumps(dict(value), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ReportValidationError("place must contain JSON-serializable data.") from exc


def _credibility(value: Any) -> str | None:
    """The credibility read as JSON text, or None when the report was not assessed."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ReportValidationError("credibility must be a dictionary-like object.")
    try:
        return json.dumps(dict(value), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ReportValidationError("credibility must contain JSON-serializable data.") from exc


def create_report(
    report_data: Mapping[str, Any],
    *,
    image_bytes: bytes | None = None,
    image_mime: str | None = None,
    db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Validate and save one report, then return it in the public Python format.

    Required keys: image_path, detections, latitude, longitude. ``report_id``
    is generated when omitted. ``timestamp`` defaults to current UTC time and
    ``is_duplicate`` defaults to False. ``image_bytes`` stores the photo itself
    in ``report_images``, which is what keeps a report and its picture together
    on a server that has no disk of its own.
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
    image_width = _dimension(report_data.get("image_width"))
    image_height = _dimension(report_data.get("image_height"))
    # The credibility read is worked out by app/reports/credibility.py before
    # the save; this module only keeps the answer with the report.
    photo_hash = _short_text(report_data.get("photo_hash"), 32, "photo_hash")
    device_key = _short_text(report_data.get("device_key"), 64, "device_key")
    credibility_json = _credibility(report_data.get("credibility"))
    place_json = _place(report_data.get("place"))

    values = (
        report_id.strip(), image_path.strip(), detections_json, latitude, longitude,
        timestamp, int(is_duplicate), comment, image_width, image_height,
        photo_hash, device_key, credibility_json, place_json,
    )
    init_db(db_path)
    report_no = _next_report_no(db_path)
    try:
        with closing(_connect(db_path)) as connection, connection:
            connection.execute(
                """INSERT INTO reports
                   (report_id, image_path, detections, latitude, longitude, timestamp,
                    is_duplicate, comment, image_width, image_height, photo_hash,
                    device_key, credibility, place, report_no)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                values + (report_no,),
            )
            if image_bytes:
                connection.execute(
                    "INSERT INTO report_images (report_id, mime, byte_size, data) "
                    "VALUES (?, ?, ?, ?)",
                    (values[0], image_mime or "image/jpeg", len(image_bytes), image_bytes),
                )
            defect_id = _assign_defect(
                connection,
                values[0],
                json.loads(values[2]),
                values[3],
                values[4],
                values[5],
            )
    except Exception as exc:
        text = str(exc)
        if "UNIQUE constraint failed" in text or "duplicate key" in text.lower():
            raise ReportValidationError(f"A report with ID {report_id!r} already exists.") from exc
        raise

    return {
        "report_id": values[0], "image_path": values[1],
        "detections": json.loads(values[2]), "latitude": values[3],
        "longitude": values[4], "timestamp": values[5],
        "is_duplicate": bool(values[6]), "comment": values[7],
        "defect_id": defect_id, "image_width": values[8], "image_height": values[9],
        "report_no": report_no, "photo_hash": values[10],
        "device_key": values[11], "credibility": _stored_credibility(values[12]),
        "place": _stored_place(values[13]),
    }


def get_all_reports(db_path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Return reports newest first, converting detections JSON back to Python."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            "SELECT report_id, image_path, detections, latitude, longitude, timestamp, "
            "is_duplicate, comment, defect_id, image_width, image_height, report_no, "
            "photo_hash, device_key, credibility, place "
            "FROM reports ORDER BY timestamp DESC, report_id"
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
            "is_duplicate, comment, defect_id, image_width, image_height, report_no, "
            "photo_hash, device_key, credibility, place "
            "FROM reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
    return _report_dict(row) if row is not None else None


# --- photos --------------------------------------------------------------
def save_report_place(
    report_id: str,
    place: Mapping[str, Any] | None,
    *,
    db_path: str | os.PathLike[str] | None = None,
) -> None:
    """Keep the place name found for a report, so it is only ever looked up once.

    A report saved before the place was resolved gets its street and area on the
    first page that needs them, and every later table and export reads the
    stored value instead of asking OpenStreetMap again.
    """
    payload = _place(place)
    if payload is None:
        return
    init_db(db_path)
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(
            "UPDATE reports SET place = ? WHERE report_id = ?", (payload, report_id)
        )


def load_report_image(
    report_id: str, *, db_path: str | os.PathLike[str] | None = None
) -> bytes | None:
    """The report's photo, as bytes: from the database, else from its file.

    Rows saved before ``report_images`` existed only carry a path, and that
    path is still read when the file happens to be there. On a hosted platform
    it is not, which is why new reports keep their bytes in the database.
    """
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            "SELECT data FROM report_images WHERE report_id = ?", (report_id,)
        ).fetchone()
        if row is not None:
            return bytes(row["data"])
        row = connection.execute(
            "SELECT image_path FROM reports WHERE report_id = ?", (report_id,)
        ).fetchone()
    if row is None:
        return None
    path = Path(str(row["image_path"]))
    try:
        return path.read_bytes() if path.is_file() else None
    except OSError:
        return None


def load_report_images(
    report_ids: Any, *, db_path: str | os.PathLike[str] | None = None
) -> dict[str, bytes]:
    """The stored photos of several reports in one query, keyed by report ID.

    One query rather than one per marker: a map with fifty popups must not open
    fifty connections, especially against a remote database.
    """
    ids = [str(report_id) for report_id in report_ids or [] if report_id]
    if not ids:
        return {}
    init_db(db_path)
    placeholders = ",".join("?" for _ in ids)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            f"SELECT report_id, data FROM report_images WHERE report_id IN ({placeholders})",
            ids,
        ).fetchall()
    return {str(row["report_id"]): bytes(row["data"]) for row in rows}


def report_image_mime(
    report_id: str, *, db_path: str | os.PathLike[str] | None = None
) -> str:
    """The stored photo's content type; JPEG when nothing was recorded."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            "SELECT mime FROM report_images WHERE report_id = ?", (report_id,)
        ).fetchone()
    if row is not None and row["mime"]:
        return str(row["mime"])
    return "image/jpeg"


# --- defects -------------------------------------------------------------
class DefectNotFoundError(KeyError):
    """No defect with that ID is stored."""


_DEFECT_SELECT = """
SELECT d.defect_id, d.damage_family, d.latitude, d.longitude, d.status,
       d.evidence_path, d.exposure, d.created_at, d.updated_at,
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
            _stored_detections(row["detections"]),
            row["latitude"],
            row["longitude"],
            row["timestamp"],
        )


def _defect_dict(row: sqlite3.Row) -> dict[str, Any]:
    """One defect row, with its stored place facts read back as a dict."""
    defect = dict(row)
    defect["exposure"] = _stored_exposure(defect.get("exposure"))
    return defect


def _stored_exposure(value: Any) -> dict[str, Any] | None:
    """The place facts kept on a defect: a dict, or None when none are stored.

    A row written by an older version, or one whose text was damaged, reads as
    None, which sends the page to look the facts up again.
    """
    if isinstance(value, dict):
        return dict(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        decoded = json.loads(value)
    except (TypeError, ValueError):
        return None
    return decoded if isinstance(decoded, dict) else None


def get_defects(db_path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Every defect with its report count and first/last report time."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            _DEFECT_SELECT + " GROUP BY d.defect_id ORDER BY d.created_at, d.defect_id"
        ).fetchall()
    return [_defect_dict(row) for row in rows]


def get_defect(
    defect_id: str, *, db_path: str | os.PathLike[str] | None = None
) -> dict[str, Any] | None:
    """One defect with its report count, or None when the ID is unknown."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            _DEFECT_SELECT + " WHERE d.defect_id = ? GROUP BY d.defect_id", (defect_id,)
        ).fetchone()
    return _defect_dict(row) if row is not None else None


def get_defect_events(
    defect_id: str, *, db_path: str | os.PathLike[str] | None = None
) -> list[dict[str, Any]]:
    """The status history of one defect, oldest first."""
    init_db(db_path)
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(
            "SELECT event_id, defect_id, from_status, to_status, note, evidence_path, "
            "actor, at FROM defect_events WHERE defect_id = ? ORDER BY at, event_id",
            (defect_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def save_defect_exposure(
    defect_id: str,
    exposure: Mapping[str, Any],
    *,
    db_path: str | os.PathLike[str] | None = None,
) -> None:
    """Keep what was found out about a defect's place.

    Written only with facts that came from a lookup, so a failed lookup leaves
    the stored ones alone and an outage cannot erase a road class that was
    already known.
    """
    init_db(db_path)
    payload = json.dumps(dict(exposure), ensure_ascii=False, sort_keys=True)
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(
            "UPDATE defects SET exposure = ? WHERE defect_id = ?", (payload, defect_id)
        )


def _move(
    connection,
    defect_id: str,
    to_status: str,
    *,
    note: Any = None,
    evidence_path: Any = None,
    actor: str = "specialist",
) -> None:
    """Write one status move on an open connection, or raise and write nothing.

    Shared by a specialist's move and by the citizen's answer, so both go
    through the same lifecycle rules (``app.reports.defects.check_transition``)
    and land in the same history with who made them.
    """
    row = connection.execute(
        "SELECT defect_id, status FROM defects WHERE defect_id = ?", (defect_id,)
    ).fetchone()
    if row is None:
        raise DefectNotFoundError(defect_id)
    defect_rules.check_transition(
        row["status"], to_status, note=note, evidence_path=evidence_path
    )
    moment = _now()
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
        _move(
            connection,
            defect_id,
            to_status,
            note=note,
            evidence_path=evidence_path,
            actor=actor,
        )
    return get_defect(defect_id, db_path=db_path)


# --- the citizen's answer -------------------------------------------------
def get_repair_checks(
    defect_id: str | None = None, *, db_path: str | os.PathLike[str] | None = None
) -> list[dict[str, Any]]:
    """Every repair check, oldest first; only one defect's when an ID is given."""
    init_db(db_path)
    query = (
        "SELECT check_id, defect_id, report_no, answer, at FROM repair_checks"
    )
    params: tuple[Any, ...] = ()
    if defect_id is not None:
        query += " WHERE defect_id = ?"
        params = (defect_id,)
    query += " ORDER BY at, check_id"
    with closing(_connect(db_path)) as connection:
        rows = connection.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def add_repair_check(
    defect_id: str,
    report_no: int,
    answer: str,
    *,
    db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Record the citizen's answer and move the defect accordingly, in one go.

    The rules are ``app.reports.repair_check``: the defect must be marked fixed,
    the number must not have answered this defect already, and the answer must
    be one of the two. A refused answer raises ``CheckError`` and writes
    nothing. ``confirmed`` closes the defect and ``disputed`` reopens it, both
    through the same lifecycle rules as a specialist's move and both logged as
    the citizen's.

    Returns ``{"check": <the row>, "defect": <the updated defect>}``.
    """
    init_db(db_path)
    target = repair_rules.status_after(answer)
    with closing(_connect(db_path)) as connection, connection:
        row = connection.execute(
            "SELECT defect_id, status FROM defects WHERE defect_id = ?", (defect_id,)
        ).fetchone()
        if row is None:
            raise DefectNotFoundError(defect_id)
        already = connection.execute(
            "SELECT check_id, defect_id, report_no, answer, at FROM repair_checks "
            "WHERE defect_id = ? ORDER BY at, check_id",
            (defect_id,),
        ).fetchall()
        repair_rules.check_answer(
            dict(row), report_no, [dict(item) for item in already], answer
        )
        moment = _now()
        check = {
            "check_id": str(uuid.uuid4()),
            "defect_id": defect_id,
            "report_no": int(report_no),
            "answer": answer,
            "at": moment,
        }
        connection.execute(
            "INSERT INTO repair_checks (check_id, defect_id, report_no, answer, at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                check["check_id"], check["defect_id"], check["report_no"],
                check["answer"], check["at"],
            ),
        )
        _move(connection, defect_id, target, actor="citizen")
    return {"check": check, "defect": get_defect(defect_id, db_path=db_path)}


def _now() -> str:
    """UTC now, to the microsecond, so two moves in the same second keep order."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class NothingToUndo(ValueError):
    """There is no status change to undo, or the last one is itself an undo."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def undo_last_defect_event(
    defect_id: str,
    *,
    actor: str = "specialist",
    db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Undo the most recent status move of one defect, keeping the history.

    Nothing is deleted: the undo is written as a new event whose target is the
    status the defect had before, so the log still shows what happened and who
    put it back. The repair photo in force before the undone move is restored
    with the status.

    Refused (``NothingToUndo``) when the defect has only its creation event, or
    when the last event is itself an undo - undoing an undo would be a second
    way to say "redo", and the page offers the normal moves for that.
    """
    init_db(db_path)
    with closing(_connect(db_path)) as connection, connection:
        row = connection.execute(
            "SELECT defect_id, status, evidence_path FROM defects WHERE defect_id = ?",
            (defect_id,),
        ).fetchone()
        if row is None:
            raise DefectNotFoundError(defect_id)
        events = connection.execute(
            "SELECT event_id, from_status, to_status, note, evidence_path, actor, at "
            "FROM defect_events WHERE defect_id = ? ORDER BY at, event_id",
            (defect_id,),
        ).fetchall()
        if not events:
            raise NothingToUndo("no_events")
        last = dict(events[-1])
        if last["from_status"] is None:
            raise NothingToUndo("nothing_to_undo")
        if str(last.get("note") or "").startswith(_UNDO_NOTE):
            raise NothingToUndo("undo_of_undo")

        restored = last["from_status"]
        evidence = None
        for earlier in reversed(events[:-1]):
            if earlier["evidence_path"]:
                evidence = earlier["evidence_path"]
                break

        moment = _now()
        connection.execute(
            "UPDATE defects SET status = ?, evidence_path = ?, updated_at = ? "
            "WHERE defect_id = ?",
            (restored, evidence, moment, defect_id),
        )
        connection.execute(
            "INSERT INTO defect_events (event_id, defect_id, from_status, to_status, note, "
            "evidence_path, actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()), defect_id, row["status"], restored,
                f"{_UNDO_NOTE}{last['to_status']} at {last['at']}",
                evidence, actor, moment,
            ),
        )
    return get_defect(defect_id, db_path=db_path)



if __name__ == "__main__":
    init_db()
    print(f"Matab reports database initialized at: {DB_PATH}")
