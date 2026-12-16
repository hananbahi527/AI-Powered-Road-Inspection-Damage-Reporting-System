"""Bulk import: reading a file, judging its rows, and storing them.

The point of these tests is the promise the import makes to a specialist: a row
with a usable place is stored, a row without one is skipped with its reason,
and a missing photo costs the photo and nothing else.
"""

from __future__ import annotations

import io
from datetime import date, datetime

import pytest
from PIL import Image

import database
from app.reporting import bulk_import as bi
from app.reporting import logic
from app.reporting.bulk_import import ImportFileError

HEADER = "latitude,longitude,type,note,date,photo"


def csv_bytes(text: str) -> bytes:
    return (text.strip("\n") + "\n").encode("utf-8")


def jpeg_bytes(size: tuple[int, int] = (64, 48), colour: str = "gray") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="JPEG")
    return buffer.getvalue()


def stored(db, payload, **kwargs):
    """create_report pointed at the test's own database file."""
    return database.create_report(payload, db_path=db, **kwargs)


# --- reading the type column ---------------------------------------------
def test_a_type_is_read_as_a_code_a_class_name_or_a_word():
    assert bi.family_of("D40") == "D40"
    assert bi.family_of("D40-Pothole") == "D40"
    assert bi.family_of("pothole") == "D40"
    assert bi.family_of("Potholes") == "D40"
    assert bi.family_of("transverse crack") == "D10"
    assert bi.family_of("Alligator crack") == "D20"
    assert bi.family_of("longitudinal") == "D00"


def test_a_type_is_read_in_arabic_too():
    assert bi.family_of("حفرة") == "D40"
    assert bi.family_of("حفره") == "D40"
    assert bi.family_of("شرخ طولي") == "D00"
    assert bi.family_of("شرخ عرضي") == "D10"
    assert bi.family_of("تشقق شبكي") == "D20"


def test_a_type_nobody_taught_it_stays_unknown():
    assert bi.family_of("") is None
    assert bi.family_of(None) is None
    assert bi.family_of("broken bricks") is None


# --- reading the date column ---------------------------------------------
def test_a_date_keeps_its_own_timezone():
    assert bi.parse_moment("2026-12-10T14:30:00+02:00")[0] == "2026-12-10T12:30:00+00:00"


def test_a_date_without_a_timezone_is_cairo_time():
    assert bi.parse_moment("2026-12-10")[0] == "2026-12-09T22:00:00+00:00"
    assert bi.parse_moment("10/12/2026 09:15")[0] == "2026-12-10T07:15:00+00:00"


def test_a_spreadsheet_date_cell_is_read_as_a_date():
    assert bi.parse_moment(datetime(2026, 12, 10, 12, 0))[0] == "2026-12-10T10:00:00+00:00"
    assert bi.parse_moment(date(2026, 12, 10))[0] == "2026-12-09T22:00:00+00:00"


def test_an_empty_date_is_no_date_and_a_silly_one_is_an_error():
    assert bi.parse_moment("") == (None, None)
    assert bi.parse_moment(None) == (None, None)
    assert bi.parse_moment("last Tuesday") == (None, "date_invalid")


# --- reading the file -----------------------------------------------------
def test_headers_are_read_in_any_order_and_in_either_language():
    batch = bi.parse_batch(
        "survey.csv",
        csv_bytes(
            "ملاحظة,خط العرض,نوع الضرر,خط الطول\n"
            "حفرة كبيرة,30.0444,حفرة,31.2357"
        ),
    )
    assert len(batch.rows) == 1
    row = batch.rows[0]
    assert row.line == 2
    assert row.latitude == pytest.approx(30.0444)
    assert row.longitude == pytest.approx(31.2357)
    assert row.family == "D40"
    assert row.note == "حفرة كبيرة"
    assert row.ready


def test_a_semicolon_separated_file_is_read():
    batch = bi.parse_batch("survey.csv", csv_bytes("lat;lon\n30.1;31.1"))
    assert batch.rows[0].latitude == pytest.approx(30.1)
    assert batch.rows[0].longitude == pytest.approx(31.1)


def test_arabic_digits_in_a_coordinate_are_read():
    batch = bi.parse_batch("survey.csv", csv_bytes("latitude,longitude\n٣٠٫٠٤,٣١٫٢٤"))
    row = batch.rows[0]
    assert row.latitude == pytest.approx(30.04)
    assert row.longitude == pytest.approx(31.24)


def test_blank_lines_are_not_rows():
    batch = bi.parse_batch(
        "survey.csv", csv_bytes("latitude,longitude\n30.1,31.1\n,\n\n30.2,31.2")
    )
    assert [row.line for row in batch.rows] == [2, 5]


def test_a_column_nobody_reads_is_named_not_swallowed():
    batch = bi.parse_batch(
        "survey.csv", csv_bytes("latitude,longitude,surveyor\n30.1,31.1,Ahmed")
    )
    assert batch.ignored_columns == ["surveyor"]


def test_bad_rows_keep_their_line_number_and_their_reason():
    batch = bi.parse_batch(
        "survey.csv",
        csv_bytes(
            "latitude,longitude,date\n"
            "30.1,31.1,\n"          # line 2: ready
            ",31.1,\n"              # line 3: no latitude
            "30.1,999,\n"           # line 4: longitude out of range
            "30.1,31.1,yesterday"   # line 5: unreadable date
        ),
    )
    ready = [row for row in batch.rows if row.ready]
    skipped = {row.line: row.problems for row in batch.rows if not row.ready}
    assert [row.line for row in ready] == [2]
    assert skipped == {
        3: ["latitude_missing"],
        4: ["longitude_out_of_range"],
        5: ["date_invalid"],
    }
    assert batch.ready_count == 1


def test_a_coordinate_that_is_not_a_number_is_its_own_reason():
    batch = bi.parse_batch("survey.csv", csv_bytes("latitude,longitude\nnorth,31.1"))
    assert batch.rows[0].problems == ["latitude_not_number"]


def test_a_file_without_coordinate_columns_is_refused():
    with pytest.raises(ImportFileError) as caught:
        bi.parse_batch("survey.csv", csv_bytes("place,note\nCairo,hole"))
    assert caught.value.code == "missing_columns"
    assert "latitude" in caught.value.detail


def test_an_empty_file_is_refused():
    with pytest.raises(ImportFileError) as caught:
        bi.parse_batch("survey.csv", b"")
    assert caught.value.code == "empty_file"


def test_a_file_with_only_a_header_is_refused():
    with pytest.raises(ImportFileError) as caught:
        bi.parse_batch("survey.csv", csv_bytes("latitude,longitude"))
    assert caught.value.code == "no_rows"


def test_a_format_the_import_does_not_read_is_named():
    with pytest.raises(ImportFileError) as caught:
        bi.parse_batch("survey.pdf", b"%PDF-1.4")
    assert caught.value.code == "unsupported_format"


def test_a_file_over_the_row_limit_is_refused_rather_than_half_read():
    rows = "\n".join(f"30.{index:04d},31.1" for index in range(bi.MAX_ROWS + 1))
    with pytest.raises(ImportFileError) as caught:
        bi.parse_batch("survey.csv", csv_bytes(f"latitude,longitude\n{rows}"))
    assert caught.value.code == "too_many_rows"


def test_an_xlsx_file_is_read():
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Latitude", "Longitude", "Type", "Date"])
    sheet.append([30.0444, 31.2357, "pothole", datetime(2026, 12, 10, 9, 0)])
    buffer = io.BytesIO()
    book.save(buffer)

    batch = bi.parse_batch("survey.xlsx", buffer.getvalue())

    assert batch.rows[0].family == "D40"
    assert batch.rows[0].latitude == pytest.approx(30.0444)
    assert batch.rows[0].timestamp == "2026-12-10T07:00:00+00:00"


# --- matching photos ------------------------------------------------------
def test_a_photo_is_paired_with_its_row_by_name():
    batch = bi.parse_batch(
        "survey.csv",
        csv_bytes(f"{HEADER}\n30.1,31.1,pothole,,,Pothole-01.JPG\n30.2,31.2,,,,"),
    )
    matched, unused = bi.match_photos(batch.rows, ["pothole-01.jpg"])
    assert matched == {2: "pothole-01.jpg"}
    assert unused == []
    assert batch.rows[0].warnings == []


def test_a_row_whose_photo_is_missing_is_flagged_but_stays_ready():
    batch = bi.parse_batch(
        "survey.csv", csv_bytes(f"{HEADER}\n30.1,31.1,pothole,,,pothole-01.jpg")
    )
    matched, unused = bi.match_photos(batch.rows, [])

    assert matched == {}
    assert unused == []
    assert batch.rows[0].ready is True
    assert batch.rows[0].warnings == ["photo_missing"]


def test_a_photo_no_row_asked_for_is_listed():
    batch = bi.parse_batch("survey.csv", csv_bytes("latitude,longitude\n30.1,31.1"))
    matched, unused = bi.match_photos(batch.rows, ["spare.jpg"])
    assert matched == {}
    assert unused == ["spare.jpg"]


# --- importing ------------------------------------------------------------
def two_ready_rows() -> list[bi.ImportRow]:
    return [
        bi.ImportRow(line=2, latitude=30.0444, longitude=31.2357, family="D40", note="deep hole"),
        bi.ImportRow(line=3, latitude=30.2000, longitude=31.4000, family="D00"),
    ]


def test_ready_rows_are_stored_through_the_same_table_citizen_reports_use(tmp_path):
    db = tmp_path / "matab.db"

    summary = bi.run_import(two_ready_rows(), create_report=lambda payload, **kw: stored(db, payload, **kw))

    assert summary.imported == 2
    assert summary.skipped == 0
    assert summary.failed == 0
    # The table comes back newest first, so key the rows by their number rather
    # than trusting the order two reports saved in the same second come back in.
    rows = {row["report_no"]: row for row in database.get_all_reports(db)}
    assert sorted(rows) == [1, 2]
    assert rows[1]["comment"] == "deep hole"
    assert rows[2]["comment"] is None
    assert [summary.rows[0].label, summary.rows[1].label] == ["MTB-0001", "MTB-0002"]


def test_a_row_with_a_type_and_no_photo_keeps_its_type(tmp_path):
    db = tmp_path / "matab.db"

    bi.run_import(two_ready_rows(), create_report=lambda payload, **kw: stored(db, payload, **kw))

    first = {row["report_no"]: row for row in database.get_all_reports(db)}[1]
    assert first["detections"] == [
        {"class_name": "D40", "confidence": None, "bbox": None, "source": "declared"}
    ]


def test_bad_rows_are_skipped_and_never_written(tmp_path):
    db = tmp_path / "matab.db"
    rows = two_ready_rows() + [
        bi.ImportRow(line=9, problems=["latitude_missing"]),
        bi.ImportRow(line=10, problems=["date_invalid"]),
    ]

    summary = bi.run_import(rows, create_report=lambda payload, **kw: stored(db, payload, **kw))

    assert summary.imported == 2
    assert summary.skipped == 2
    assert [row.status for row in summary.rows] == ["imported", "imported", "skipped", "skipped"]
    assert summary.rows[3].problems == ["date_invalid"]
    assert len(database.get_all_reports(db)) == 2


def test_a_date_from_the_file_is_the_date_that_is_stored(tmp_path):
    db = tmp_path / "matab.db"
    rows = [
        bi.ImportRow(
            line=2,
            latitude=30.1,
            longitude=31.1,
            family="D40",
            timestamp="2026-12-01T08:00:00+00:00",
        )
    ]

    bi.run_import(rows, create_report=lambda payload, **kw: stored(db, payload, **kw))

    assert database.get_all_reports(db)[0]["timestamp"] == "2026-12-01T08:00:00+00:00"


def test_two_rows_of_one_file_flag_each_other_as_possible_duplicates(tmp_path):
    db = tmp_path / "matab.db"
    rows = [
        bi.ImportRow(line=2, latitude=30.0444, longitude=31.2357, family="D40"),
        bi.ImportRow(line=3, latitude=30.0445, longitude=31.2358, family="D40"),
        bi.ImportRow(line=4, latitude=30.0500, longitude=31.3000, family="D40"),
    ]

    summary = bi.run_import(rows, create_report=lambda payload, **kw: stored(db, payload, **kw))

    assert summary.rows[0].warnings == []
    assert summary.rows[1].warnings == ["possible_duplicate"]
    assert summary.rows[2].warnings == []
    flags = {row["report_no"]: row["is_duplicate"] for row in database.get_all_reports(db)}
    assert flags == {1: False, 2: True, 3: False}


def test_an_existing_report_near_a_imported_row_is_found(tmp_path):
    db = tmp_path / "matab.db"
    stored(
        db,
        {
            "image_path": "citizen.jpg",
            "detections": [{"class_name": "D40-Pothole", "confidence": 0.7, "bbox": None}],
            "latitude": 30.0444,
            "longitude": 31.2357,
            "is_duplicate": False,
        },
    )

    summary = bi.run_import(
        [bi.ImportRow(line=2, latitude=30.0445, longitude=31.2358, family="D40")],
        create_report=lambda payload, **kw: stored(db, payload, **kw),
        existing=database.get_all_reports(db),
    )

    assert summary.rows[0].warnings == ["possible_duplicate"]


def test_a_photo_travels_with_its_imported_row(tmp_path):
    db = tmp_path / "matab.db"
    image_dir = tmp_path / "images"
    photo = jpeg_bytes()

    summary = bi.run_import(
        [bi.ImportRow(line=2, latitude=30.1, longitude=31.1, photo="hole.jpg")],
        {2: photo},
        create_report=lambda payload, **kw: stored(db, payload, **kw),
        image_dir=image_dir,
    )

    assert summary.imported == 1
    saved = database.load_report_image(summary.rows[0].report_id, db_path=db)
    assert saved is not None and len(saved) > 0
    assert list(image_dir.iterdir())  # a copy stays beside the database
    row = database.get_all_reports(db)[0]
    assert row["image_width"] is None and row["image_height"] is None


def test_the_detector_runs_on_a_row_that_has_a_photo(tmp_path):
    db = tmp_path / "matab.db"
    calls = []

    def detect(data: bytes, name: str) -> dict:
        calls.append(name)
        return {
            "detections": [
                {"class_name": "D40-Pothole", "confidence": 0.83, "bbox": {"x1": 1, "y1": 2, "x2": 9, "y2": 9}}
            ],
            "image_width": 64,
            "image_height": 48,
        }

    summary = bi.run_import(
        [bi.ImportRow(line=2, latitude=30.1, longitude=31.1, family="D40", photo="hole.jpg")],
        {2: jpeg_bytes()},
        create_report=lambda payload, **kw: stored(db, payload, **kw),
        detect=detect,
    )

    assert calls == ["hole.jpg"]
    row = database.get_all_reports(db)[0]
    assert row["detections"][0]["class_name"] == "D40-Pothole"
    assert (row["image_width"], row["image_height"]) == (64, 48)
    assert summary.rows[0].warnings == []


def test_a_photo_that_disagrees_with_the_type_is_flagged(tmp_path):
    db = tmp_path / "matab.db"

    summary = bi.run_import(
        [bi.ImportRow(line=2, latitude=30.1, longitude=31.1, family="D00", photo="hole.jpg")],
        {2: jpeg_bytes()},
        create_report=lambda payload, **kw: stored(db, payload, **kw),
        detect=lambda data, name: {
            "detections": [{"class_name": "D40-Pothole", "confidence": 0.5, "bbox": None}],
            "image_width": 64,
            "image_height": 48,
        },
    )

    assert summary.rows[0].warnings == ["type_mismatch"]
    assert summary.rows[0].status == "imported"


def test_a_detection_that_fails_costs_the_detection_not_the_row(tmp_path):
    db = tmp_path / "matab.db"

    def broken(data: bytes, name: str) -> dict:
        raise RuntimeError("model weights missing")

    summary = bi.run_import(
        [bi.ImportRow(line=2, latitude=30.1, longitude=31.1, family="D40", photo="hole.jpg")],
        {2: jpeg_bytes()},
        create_report=lambda payload, **kw: stored(db, payload, **kw),
        detect=broken,
    )

    assert summary.imported == 1
    assert summary.rows[0].warnings == ["detection_failed"]
    assert "model weights missing" in summary.rows[0].error
    assert database.get_all_reports(db)[0]["detections"][0]["class_name"] == "D40"


def test_a_photo_that_cannot_be_read_costs_the_photo_not_the_row(tmp_path):
    db = tmp_path / "matab.db"

    summary = bi.run_import(
        [bi.ImportRow(line=2, latitude=30.1, longitude=31.1, family="D40", photo="notes.txt")],
        {2: b"this is not an image"},
        create_report=lambda payload, **kw: stored(db, payload, **kw),
    )

    assert summary.imported == 1
    assert summary.rows[0].warnings == ["photo_unreadable"]
    assert database.get_all_reports(db)[0]["detections"][0]["class_name"] == "D40"


def test_a_row_that_storage_rejects_is_reported_and_the_batch_carries_on(tmp_path):
    db = tmp_path / "matab.db"
    rows = two_ready_rows()
    calls = []

    def flaky(payload, **kwargs):
        calls.append(payload["latitude"])
        if len(calls) == 1:
            raise ValueError("disk full")
        return stored(db, payload, **kwargs)

    summary = bi.run_import(rows, create_report=flaky)

    assert [row.status for row in summary.rows] == ["failed", "imported"]
    assert "disk full" in summary.rows[0].error
    assert summary.failed == 1
    assert len(database.get_all_reports(db)) == 1


def test_progress_is_reported_for_every_row_including_the_skipped_ones(tmp_path):
    db = tmp_path / "matab.db"
    seen = []
    rows = two_ready_rows() + [bi.ImportRow(line=8, problems=["latitude_missing"])]

    bi.run_import(
        rows,
        create_report=lambda payload, **kw: stored(db, payload, **kw),
        on_progress=lambda done, total: seen.append((done, total)),
    )

    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_a_long_note_is_cut_to_what_storage_accepts():
    batch = bi.parse_batch(
        "survey.csv",
        csv_bytes(f"latitude,longitude,note\n30.1,31.1,{'x' * 900}"),
    )
    row = batch.rows[0]
    assert row.warnings == ["note_truncated"]
    assert len(row.note) == bi.MAX_NOTE_CHARS


def test_an_unknown_type_is_a_warning_not_a_skip():
    batch = bi.parse_batch(
        "survey.csv", csv_bytes("latitude,longitude,type\n30.1,31.1,broken bricks")
    )
    row = batch.rows[0]
    assert row.ready is True
    assert row.family is None
    assert row.warnings == ["type_unknown"]


# --- what the specialist reads -------------------------------------------
def test_the_preview_names_the_reason_a_row_will_be_skipped():
    batch = bi.parse_batch(
        "survey.csv", csv_bytes("latitude,longitude\n,31.1\n30.1,31.1")
    )

    english = bi.preview_rows(batch.rows, "en")
    arabic = bi.preview_rows(batch.rows, "ar")

    assert english[0]["Status"] == "Skipped"
    assert english[0]["Why"] == "No latitude"
    assert english[1]["Status"] == "Ready"
    assert english[1]["Why"] == "—"
    assert arabic[0]["الحالة"] == "اتخطى"
    assert arabic[0]["السبب"] == "مفيش خط عرض"
    assert arabic[1]["الحالة"] == "جاهز"


def test_the_result_says_what_happened_to_each_row(tmp_path):
    db = tmp_path / "matab.db"
    summary = bi.run_import(
        two_ready_rows() + [bi.ImportRow(line=7, problems=["latitude_missing"])],
        create_report=lambda payload, **kw: stored(db, payload, **kw),
    )

    table = bi.summary_rows(summary, "en")

    assert [row["Status"] for row in table] == ["Imported", "Imported", "Skipped"]
    assert table[0]["Report"] == "MTB-0001"
    assert table[2]["What happened"] == "No latitude"


# --- the pipeline downstream ---------------------------------------------
def test_imported_rows_reach_the_defects_the_areas_and_the_table(tmp_path):
    db = tmp_path / "matab.db"
    rows = [
        bi.ImportRow(line=2, latitude=30.0444, longitude=31.2357, family="D40", note="survey A"),
        bi.ImportRow(line=3, latitude=30.04445, longitude=31.23575, family="D40", note="survey B"),
    ]

    bi.run_import(rows, create_report=lambda payload, **kw: stored(db, payload, **kw))

    reports = [logic.normalize_report(row) for row in database.get_all_reports(db)]
    defects = database.get_defects(db)
    assert len(defects) == 1  # one pothole, two reports of it
    assert {row["defect_id"] for row in reports} == {defects[0]["defect_id"]}

    table = logic.report_rows(reports, "en", label=lambda name: name)
    assert len(table) == 2
    assert all(row for row in table)

    from app.reporting.clusters import cluster_reports

    areas = cluster_reports(reports)
    assert len(areas) == 1
    assert areas[0]["report_count"] == 2
