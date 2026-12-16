"""Bulk import: a spreadsheet of reports becomes reports in the database.

Why it exists
-------------
Citizens report one damage at a time. A survey team or a maintenance contractor
brings a file with hundreds of rows, already located and sometimes already
photographed. This module turns such a file into the same rows a citizen's
report produces, so nothing downstream needs a second path:
``database.create_report`` stores the row, groups it into a defect, and the
map, the tables and the areas read it like any other report.

The rules
---------
* Only ``latitude`` and ``longitude`` are required. A row without a usable
  location is skipped, with the reason shown before anything is written.
* A damage type in the file is kept as a declared detection when the row has no
  photo; a row with a photo gets the detector run on it instead.
* A photo that is named but missing, or cannot be read, costs the photo and not
  the row: the report keeps its place, its type and its note.
* Every row keeps its spreadsheet line number, so a specialist can fix the file
  and re-import only what failed.

Nothing here imports Streamlit: the parsing and the import run the same way in
a test as in the page.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

import database
from app.i18n import t
from app.reporting import logic
from app.reporting.photos import prepare_photo

# A batch is a survey, not a data dump: past this the app should be reading the
# database directly. The limit also keeps one click from blocking the server.
MAX_ROWS = 500
MAX_NOTE_CHARS = 500
MAX_PHOTO_BYTES = 12 * 1024 * 1024
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png"}
LOCAL_TIMEZONE = logic.DISPLAY_TIMEZONE  # Africa/Cairo
DAMAGE_FAMILIES = logic.DAMAGE_FAMILIES

READY = "ready"
IMPORTED = "imported"
SKIPPED = "skipped"
FAILED = "failed"

# --- columns --------------------------------------------------------------
# Header names are matched after lower-casing and dropping spaces, dashes,
# underscores and dots, so "Damage Type", "damage_type" and "damagetype" are
# one column. Arabic aliases are folded the same way (see _fold_arabic).
COLUMN_ALIASES: dict[str, frozenset[str]] = {
    "latitude": frozenset({"latitude", "lat", "y", "خطالعرض", "العرض"}),
    "longitude": frozenset({"longitude", "lon", "lng", "long", "x", "خطالطول", "الطول"}),
    "type": frozenset({"type", "damagetype", "damage", "class", "kind", "نوعالضرر", "النوع", "نوع"}),
    "note": frozenset(
        {"note", "notes", "comment", "comments", "description", "ملاحظه", "ملاحظات", "تعليق"}
    ),
    "date": frozenset({"date", "timestamp", "datetime", "time", "التاريخ", "الوقت", "تاريخ"}),
    "photo": frozenset(
        {"photo", "photos", "image", "picture", "file", "filename", "photofile", "الصوره", "صوره", "اسمالصوره"}
    ),
}

REQUIRED_COLUMNS = ("latitude", "longitude")

# --- damage types ---------------------------------------------------------
# What a person writes in a file, mapped to the four families the detector
# knows. Keys are already folded by _type_key().
TYPE_ALIASES: dict[str, str] = {
    # D00 - longitudinal crack
    "d00": "D00",
    "longitudinalcrack": "D00",
    "longitudinal": "D00",
    "linearcrack": "D00",
    "شرخطولي": "D00",
    "شرخطولى": "D00",
    "شروخطوليه": "D00",
    # D10 - transverse crack
    "d10": "D10",
    "transversecrack": "D10",
    "transverse": "D10",
    "شرخعرضي": "D10",
    "شرخعرضى": "D10",
    "شروخعرضيه": "D10",
    # D20 - alligator crack
    "d20": "D20",
    "alligatorcrack": "D20",
    "alligator": "D20",
    "fatiguecrack": "D20",
    "blockcrack": "D20",
    "تشققشبكي": "D20",
    "شرختمساحي": "D20",
    "تشققاتشبكيه": "D20",
    # D40 - pothole
    "d40": "D40",
    "pothole": "D40",
    "potholes": "D40",
    "hole": "D40",
    "حفره": "D40",
    "حفر": "D40",
}

_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%d-%m-%Y",
)

_DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u0640]")
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class ImportFileError(ValueError):
    """The file itself cannot be read. ``code`` is a stable key for the page."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


@dataclass
class ImportRow:
    """One spreadsheet row, validated, with its line number kept."""

    line: int
    latitude: float | None = None
    longitude: float | None = None
    family: str | None = None
    declared_type: str = ""
    note: str | None = None
    timestamp: str | None = None
    photo: str = ""
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.problems


@dataclass
class Batch:
    """A parsed file: the rows, plus what was ignored on the way."""

    rows: list[ImportRow] = field(default_factory=list)
    ignored_columns: list[str] = field(default_factory=list)

    @property
    def ready_count(self) -> int:
        return sum(1 for row in self.rows if row.ready)


@dataclass
class ImportReport:
    """What happened to one row when the import ran."""

    line: int
    status: str = READY
    label: str = ""
    report_id: str = ""
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""


@dataclass
class ImportSummary:
    rows: list[ImportReport] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.rows)

    @property
    def imported(self) -> int:
        return sum(1 for row in self.rows if row.status == IMPORTED)

    @property
    def skipped(self) -> int:
        return sum(1 for row in self.rows if row.status == SKIPPED)

    @property
    def failed(self) -> int:
        return sum(1 for row in self.rows if row.status == FAILED)


# --- text helpers ---------------------------------------------------------
def _fold_arabic(text: str) -> str:
    """One spelling per Arabic letter, so "حفرة" and "حفره" are the same word."""
    text = _DIACRITICS.sub("", text)
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي"), ("ؤ", "و"), ("ئ", "ي")):
        text = text.replace(source, target)
    return text


def _header_key(value: Any) -> str:
    text = str(value or "").replace("\ufeff", "").strip().lower()
    for char in (" ", "\t", "_", "-", ".", "(", ")", "/"):
        text = text.replace(char, "")
    return _fold_arabic(text)


def _type_key(value: Any) -> str:
    return _header_key(value)


def family_of(value: Any) -> str | None:
    """The damage family a file's type column names, or None when it is unknown.

    Accepts the family code itself, the detector's class name
    ("D40-Pothole"), and the plain English or Arabic word for the damage.
    """
    text = _type_key(value)
    if not text:
        return None
    if text in TYPE_ALIASES:
        return TYPE_ALIASES[text]
    for family in DAMAGE_FAMILIES:
        if text.startswith(family.lower()):
            return family
    return None


def parse_moment(raw: Any, tz: str = LOCAL_TIMEZONE) -> tuple[str | None, str | None]:
    """Read a file's date into the UTC ISO text storage expects.

    Returns ``(timestamp, None)`` or ``(None, "date_invalid")``. A date without
    a timezone is Cairo time, which is where the file was written.
    """
    if raw is None:
        return None, None
    if isinstance(raw, datetime):
        moment = raw
    elif isinstance(raw, date):
        moment = datetime.combine(raw, time.min)
    else:
        text = str(raw).strip()
        if not text:
            return None, None
        moment = None
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            for pattern in _DATE_FORMATS:
                try:
                    moment = datetime.strptime(text, pattern)
                except ValueError:
                    continue
                break
        if moment is None:
            return None, "date_invalid"
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo(tz))
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds"), None


def _text(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, (datetime, date)):
        return raw.isoformat()
    return str(raw).strip()


def _note(raw: Any) -> tuple[str | None, bool]:
    """The row's note, cut to the length storage accepts. (note, was_cut)"""
    text = _text(raw)
    if not text:
        return None, False
    if len(text) > MAX_NOTE_CHARS:
        return text[:MAX_NOTE_CHARS].rstrip(), True
    return text, False


# --- reading the file -----------------------------------------------------
def read_table(filename: str, data: bytes) -> tuple[list[Any], list[tuple[int, list[Any]]]]:
    """Return (header, rows) from a CSV or XLSX file's bytes.

    Each row keeps the line it came from in the file, because that is how a
    specialist finds it again after the import tells them it was skipped.
    """
    if not data:
        raise ImportFileError("empty_file")
    suffix = Path(str(filename or "")).suffix.lower()
    if suffix in {".csv", ".txt", ".tsv"}:
        return _read_csv(data)
    if suffix in {".xlsx", ".xlsm"}:
        return _read_xlsx(data)
    raise ImportFileError("unsupported_format", suffix or "?")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ImportFileError("unreadable")


def _read_csv(data: bytes) -> tuple[list[Any], list[tuple[int, list[Any]]]]:
    text = _decode(data)
    sample = text[:8192]
    try:
        dialect: Any = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    records: list[tuple[int, list[Any]]] = []
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        for row in reader:
            # line_num is where the row ended, which is its line in the file
            # for the ordinary one-line rows a survey produces.
            records.append((reader.line_num, list(row)))
    except csv.Error as exc:
        raise ImportFileError("unreadable", str(exc)[:120]) from exc
    return _split_header(records)


def _read_xlsx(data: bytes) -> tuple[list[Any], list[tuple[int, list[Any]]]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise ImportFileError("xlsx_unavailable") from exc
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ImportFileError("unreadable", str(exc)[:120]) from exc
    try:
        sheet = book[book.sheetnames[0]]
        records = [
            (index, list(row))
            for index, row in enumerate(sheet.iter_rows(values_only=True), start=1)
        ]
    finally:
        book.close()
    return _split_header(records)


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _split_header(
    records: Sequence[tuple[int, Sequence[Any]]],
) -> tuple[list[Any], list[tuple[int, list[Any]]]]:
    """The first non-empty row is the header; every empty row after it is dropped."""
    header: list[Any] | None = None
    rows: list[tuple[int, list[Any]]] = []
    for line, record in records:
        cells = list(record)
        if all(_blank(cell) for cell in cells):
            continue
        if header is None:
            header = cells
            continue
        rows.append((line, cells))
    if header is None:
        raise ImportFileError("no_rows")
    return header, rows


def _column_map(header: Sequence[Any]) -> tuple[dict[str, int], list[str]]:
    """(canonical field -> column index, ignored header names)"""
    found: dict[str, int] = {}
    used_keys: set[str] = set()
    ignored: list[str] = []
    for index, name in enumerate(header):
        key = _header_key(name)
        if not key:
            continue
        match = next((field for field, aliases in COLUMN_ALIASES.items() if key in aliases), None)
        if match is None:
            ignored.append(str(name).strip())
            continue
        used_keys.add(key)
        found.setdefault(match, index)
    return found, ignored


def _cell(record: Sequence[Any], index: int | None) -> Any:
    if index is None or index >= len(record):
        return None
    return record[index]


def parse_batch(filename: str, data: bytes) -> Batch:
    """Read and validate a whole file. Raises ImportFileError when it cannot be read."""
    header, records = read_table(filename, data)
    columns, ignored = _column_map(header)
    missing = [field for field in REQUIRED_COLUMNS if field not in columns]
    if missing:
        raise ImportFileError("missing_columns", ", ".join(missing))
    if len(records) > MAX_ROWS:
        raise ImportFileError("too_many_rows", str(MAX_ROWS))

    batch = Batch(ignored_columns=ignored)
    for line, record in records:
        batch.rows.append(_parse_row(line, record, columns))
    if not batch.rows:
        raise ImportFileError("no_rows")
    return batch


def _parse_row(line: int, record: Sequence[Any], columns: Mapping[str, int]) -> ImportRow:
    row = ImportRow(line=line)

    latitude, lat_error = logic.parse_coordinate(_cell(record, columns.get("latitude")), "latitude")
    longitude, lon_error = logic.parse_coordinate(_cell(record, columns.get("longitude")), "longitude")
    row.latitude, row.longitude = latitude, longitude
    if lat_error:
        row.problems.append(f"latitude_{lat_error}")
    if lon_error:
        row.problems.append(f"longitude_{lon_error}")

    raw_type = _text(_cell(record, columns.get("type")))
    row.declared_type = raw_type
    if raw_type:
        row.family = family_of(raw_type)
        if row.family is None:
            row.warnings.append("type_unknown")

    row.note, cut = _note(_cell(record, columns.get("note")))
    if cut:
        row.warnings.append("note_truncated")

    timestamp, date_error = parse_moment(_cell(record, columns.get("date")))
    row.timestamp = timestamp
    if date_error:
        row.problems.append(date_error)

    row.photo = _text(_cell(record, columns.get("photo")))
    return row


# --- matching photos to rows ---------------------------------------------
def _photo_key(name: Any) -> str:
    return Path(str(name or "")).name.strip().lower()


def match_photos(
    rows: Sequence[ImportRow], photo_names: Iterable[str]
) -> tuple[dict[int, str], list[str]]:
    """Pair uploaded photo names with rows. Returns (line -> name, unused names).

    A row that names a photo nobody uploaded is not an error: the row still has
    a place, a type and a note, so it is imported without its picture and the
    row says so.
    """
    available: dict[str, str] = {}
    for name in photo_names:
        available.setdefault(_photo_key(name), str(name))
    matched: dict[int, str] = {}
    used: set[str] = set()
    for row in rows:
        if not row.photo:
            continue
        key = _photo_key(row.photo)
        if key in available:
            matched[row.line] = available[key]
            used.add(key)
        elif "photo_missing" not in row.warnings:
            row.warnings.append("photo_missing")
    unused = [str(name) for name in photo_names if _photo_key(name) not in used]
    return matched, unused


# --- writing the reports --------------------------------------------------
def declared_detections(family: str | None) -> list[dict[str, Any]]:
    """A row's typed damage, in the shape the detector's output has.

    No confidence and no box: the specialist said what it is, not where in a
    photo it is, and the specialist's page shows the difference.
    """
    if not family:
        return []
    return [{"class_name": family, "confidence": None, "bbox": None, "source": "declared"}]


def _safe_name(name: str, fallback: str) -> str:
    cleaned = _UNSAFE_NAME.sub("-", Path(str(name or "")).name).strip("-.")
    return cleaned or fallback


def _store_photo(image_bytes: bytes, name: str, image_dir: Path | None, line: int) -> str:
    """Keep a copy on disk beside the database row; the row also carries the bytes."""
    label = f"imports/{_safe_name(name, f'row-{line}.jpg')}"
    if image_dir is None:
        return label
    try:
        image_dir.mkdir(parents=True, exist_ok=True)
        target = image_dir / f"import-{uuid.uuid4().hex[:8]}-{_safe_name(name, f'row-{line}.jpg')}"
        target.write_bytes(image_bytes)
        return str(target)
    except OSError:
        return label


def _families(detections: Sequence[Mapping[str, Any]]) -> set[str]:
    found = set()
    for detection in detections:
        family = logic.damage_family(str(detection.get("class_name") or detection.get("class") or ""))
        if family:
            found.add(family)
    return found


def run_import(
    rows: Sequence[ImportRow],
    photos: Mapping[int, bytes] | None = None,
    *,
    create_report: Callable[..., Mapping[str, Any]] | None = None,
    detect: Callable[[bytes, str], Mapping[str, Any] | None] | None = None,
    existing: Sequence[Mapping[str, Any]] | None = None,
    image_dir: Path | str | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> ImportSummary:
    """Store every ready row. Bad rows are reported, never guessed.

    ``photos`` is keyed by row line. ``detect`` takes (bytes, name) and returns
    the detector's payload, or raises when the model cannot run; a detection
    that fails costs the detection and not the row.
    """
    create = create_report or database.create_report
    directory = Path(image_dir) if image_dir is not None else None
    # The duplicate rule needs the reports that already exist, then each row as
    # it lands, so two rows of the same file can flag each other.
    seen: list[Mapping[str, Any]] = [row for row in (existing or []) if isinstance(row, Mapping)]
    summary = ImportSummary()
    total = len(rows)

    for index, row in enumerate(rows, start=1):
        report = ImportReport(line=row.line, problems=list(row.problems), warnings=list(row.warnings))
        if not row.ready:
            report.status = SKIPPED
            summary.rows.append(report)
            if on_progress is not None:
                on_progress(index, total)
            continue

        photo_bytes = (photos or {}).get(row.line)
        image_bytes: bytes | None = None
        image_mime: str | None = None
        image_path = f"imports/row-{row.line}"
        detections: list[dict[str, Any]] = []
        width = height = None

        if photo_bytes:
            try:
                image_bytes, image_mime = prepare_photo(photo_bytes)
            except Exception:
                report.warnings.append("photo_unreadable")
                image_bytes = image_mime = None
            if image_bytes:
                image_path = _store_photo(
                    image_bytes, row.photo or f"row-{row.line}.jpg", directory, row.line
                )
                if detect is not None:
                    try:
                        payload = detect(photo_bytes, row.photo or f"row-{row.line}.jpg")
                    except Exception as exc:
                        report.warnings.append("detection_failed")
                        report.error = f"{type(exc).__name__}: {exc}"[:200]
                        payload = None
                    if payload:
                        detections = [
                            dict(item)
                            for item in payload.get("detections") or []
                            if isinstance(item, Mapping)
                        ]
                        width = payload.get("image_width")
                        height = payload.get("image_height")

        if not detections:
            detections = declared_detections(row.family)
        elif row.family and row.family not in _families(detections):
            report.warnings.append("type_mismatch")

        candidate = {
            "detections": detections,
            "latitude": row.latitude,
            "longitude": row.longitude,
        }
        matches = logic.find_possible_duplicates(candidate, seen)
        if matches:
            report.warnings.append("possible_duplicate")

        report_data: dict[str, Any] = {
            "image_path": image_path,
            "detections": detections,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "is_duplicate": bool(matches),
            "comment": row.note,
            "image_width": width,
            "image_height": height,
        }
        if row.timestamp:
            report_data["timestamp"] = row.timestamp

        try:
            saved = create(report_data, image_bytes=image_bytes, image_mime=image_mime)
        except Exception as exc:
            report.status = FAILED
            report.error = f"{type(exc).__name__}: {exc}"[:300]
        else:
            report.status = IMPORTED
            report.label = logic.report_label(saved)
            report.report_id = str(saved.get("report_id") or "")
            seen.append({**report_data, **dict(saved)})

        summary.rows.append(report)
        if on_progress is not None:
            on_progress(index, total)

    return summary


# --- tables for the page --------------------------------------------------
def _problem_text(code: str, lang: str) -> str:
    key = f"import.problem.{code}"
    text = t(key, lang)
    return code if text == key else text


def _warning_text(code: str, lang: str) -> str:
    key = f"import.warning.{code}"
    text = t(key, lang)
    return code if text == key else text


def _status_text(status: str, lang: str) -> str:
    key = f"import.status.{status}"
    text = t(key, lang)
    return status if text == key else text


def _short(text: str, limit: int = 60) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _type_text(row: ImportRow, lang: str) -> str:
    if row.family:
        return t(f"type.{row.family}", lang)
    if row.declared_type:
        return _short(row.declared_type, 30)
    return "—"


def preview_rows(rows: Sequence[ImportRow], lang: str) -> list[dict[str, str]]:
    """The table a specialist checks before anything is written.

    Two columns answer the only question that matters here: will this row be
    stored, and if not, why. Warnings sit beside the reason, because a row that
    goes in without its photo is still a decision the specialist is making.
    """
    table = []
    for row in rows:
        reasons = [_problem_text(code, lang) for code in row.problems]
        reasons += [_warning_text(code, lang) for code in row.warnings]
        table.append(
            {
                t("import.col.row", lang): str(row.line),
                t("import.col.location", lang): (
                    f"{row.latitude:.5f}, {row.longitude:.5f}"
                    if row.latitude is not None and row.longitude is not None
                    else "—"
                ),
                t("import.col.type", lang): _type_text(row, lang),
                t("import.col.note", lang): _short(row.note or "", 48) or "—",
                t("import.col.date", lang): (
                    logic.format_local_time(row.timestamp) if row.timestamp else "—"
                ),
                t("import.col.status", lang): _status_text(
                    READY if row.ready else SKIPPED, lang
                ),
                t("import.col.why", lang): _short("; ".join(reasons), 90) or "—",
            }
        )
    return table


def summary_rows(summary: ImportSummary, lang: str) -> list[dict[str, str]]:
    """What the import did, row by row, in the same order as the file."""
    table = []
    for report in summary.rows:
        if report.status == IMPORTED:
            status = _status_text(IMPORTED, lang)
        elif report.status == SKIPPED:
            status = _status_text(SKIPPED, lang)
        else:
            status = _status_text(FAILED, lang)
        notes = [_problem_text(code, lang) for code in report.problems]
        notes += [_warning_text(code, lang) for code in report.warnings]
        if report.error:
            notes.append(report.error)
        table.append(
            {
                t("import.col.row", lang): str(report.line),
                t("import.col.report", lang): report.label or "—",
                t("import.col.status", lang): status,
                t("import.col.notes", lang): _short("; ".join(notes), 160),
            }
        )
    return table


__all__ = [
    "Batch",
    "COLUMN_ALIASES",
    "ImportFileError",
    "ImportReport",
    "ImportRow",
    "ImportSummary",
    "MAX_ROWS",
    "READY",
    "IMPORTED",
    "SKIPPED",
    "FAILED",
    "declared_detections",
    "family_of",
    "match_photos",
    "parse_batch",
    "parse_moment",
    "preview_rows",
    "read_table",
    "run_import",
    "summary_rows",
]
