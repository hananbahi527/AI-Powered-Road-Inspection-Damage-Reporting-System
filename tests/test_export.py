"""The CSV export: what leaves the app, in what shape, and narrowed how."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

from app.reporting import export  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS_PAGE = "views/specialists.py"


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def save(db, lat=30.0444, lon=31.2357, name="D40-Pothole", comment=None, when=None):
    payload = {
        "image_path": f"data/reports/images/{lat}-{lon}.jpg",
        "detections": [detection(name)] if name else [],
        "latitude": lat,
        "longitude": lon,
        "is_duplicate": False,
        "comment": comment,
    }
    if when:
        payload["timestamp"] = when
    return database.create_report(payload, db_path=db)


def read_csv(data: bytes) -> list[dict[str, str]]:
    text = data.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


# --- the reports file -----------------------------------------------------
def test_a_report_row_carries_its_place_its_state_and_its_dates(tmp_path):
    db = tmp_path / "matab.db"
    report = save(db, comment="deep hole", when="2026-12-01T10:00:00+00:00")
    reports = database.get_all_reports(db)
    defects = database.get_defects(db)

    rows = export.report_table(reports, defects, "en")

    assert len(rows) == 1
    row = rows[0]
    assert row["Report"] == f"MTB-{int(report['report_no']):04d}"
    assert row["Date (Cairo)"] == "2026-12-01 12:00"
    assert row["Damage type"] == "Pothole"
    assert row["Latitude"] == "30.04440"
    assert row["Longitude"] == "31.23570"
    assert row["Repair status"] == "New"
    assert row["Possible duplicate"] == "No"
    assert row["Note"] == "deep hole"
    assert row["Report ID"] == report["report_id"]


def test_a_report_with_no_known_damage_exports_an_empty_type_and_status(tmp_path):
    db = tmp_path / "matab.db"
    save(db, name="")

    row = export.report_table(database.get_all_reports(db), database.get_defects(db), "en")[0]

    assert row["Damage type"] == "—"
    assert row["Repair status"] == ""


# --- the defects file -----------------------------------------------------
def test_a_defect_row_carries_its_priority_and_its_window(tmp_path):
    db = tmp_path / "matab.db"
    save(db, when="2026-12-01T10:00:00+00:00")
    save(db, lat=30.04445, lon=31.23575, when="2026-12-02T10:00:00+00:00")
    defects = database.get_defects(db)

    rows = export.defect_table(defects, "en", now=datetime(2026, 12, 10, tzinfo=timezone.utc))

    assert len(rows) == 1
    row = rows[0]
    assert row["Damage type"] == "Pothole"
    assert row["Status"] == "New"
    assert row["Reports"] == "2"
    assert float(row["Priority"]) > 0
    assert row["First report"] == "2026-12-01 12:00"
    assert row["Last report"] == "2026-12-02 12:00"
    assert row["Latitude"] == "30.04440"
    assert len(row["Defect ID"]) == 36


def test_defects_come_out_highest_priority_first(tmp_path):
    db = tmp_path / "matab.db"
    save(db, lat=30.0, lon=31.0, name="D00-LongitudinalCrack", when="2026-12-09T10:00:00+00:00")
    save(db, lat=31.0, lon=30.0, name="D40-Pothole", when="2026-12-01T10:00:00+00:00")

    rows = export.defect_table(
        database.get_defects(db), "en", now=datetime(2026, 12, 10, tzinfo=timezone.utc)
    )

    assert [row["Damage type"] for row in rows] == ["Pothole", "Longitudinal crack"]
    assert float(rows[0]["Priority"]) > float(rows[1]["Priority"])


# --- the file itself ------------------------------------------------------
def test_the_file_is_csv_with_a_bom_so_excel_reads_arabic():
    rows = export.report_table(
        [
            {
                "report_id": "r1",
                "report_no": 1,
                "detections": [detection()],
                "latitude": 30.0444,
                "longitude": 31.2357,
                "timestamp": "2026-12-01T10:00:00+00:00",
                "is_duplicate": False,
                "comment": "\u062d\u0641\u0631\u0629 \u0643\u0628\u064a\u0631\u0629 \u0639\u0646\u062f \u0645\u062d\u0637\u0629 \u0627\u0644\u0623\u062a\u0648\u0628\u064a\u0633",
            }
        ],
        [],
        "ar",
    )

    data = export.to_csv(rows, export.REPORT_FIELDS, "ar")

    assert data.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in data
    parsed = read_csv(data)
    assert parsed[0]["\u0645\u0644\u0627\u062d\u0638\u0629"] == (
        "\u062d\u0641\u0631\u0629 \u0643\u0628\u064a\u0631\u0629 \u0639\u0646\u062f \u0645\u062d\u0637\u0629 \u0627\u0644\u0623\u062a\u0648\u0628\u064a\u0633"
    )
    assert parsed[0]["\u0646\u0648\u0639 \u0627\u0644\u0636\u0631\u0631"] == "\u062d\u0641\u0631\u0629"
    assert parsed[0]["\u062e\u0637 \u0627\u0644\u0639\u0631\u0636"] == "30.04440"


def test_a_note_with_commas_and_quotes_survives_the_file():
    rows = export.report_table(
        [
            {
                "report_id": "r1",
                "report_no": 3,
                "detections": [detection()],
                "latitude": 30.0,
                "longitude": 31.0,
                "timestamp": "2026-12-01T10:00:00+00:00",
                "is_duplicate": True,
                "comment": 'a hole, "really" deep',
            }
        ],
        [],
        "en",
    )

    parsed = read_csv(export.to_csv(rows, export.REPORT_FIELDS, "en"))

    assert parsed[0]["Note"] == 'a hole, "really" deep'
    assert parsed[0]["Possible duplicate"] == "Yes"


def test_the_file_name_says_what_it_holds_and_when():
    name = export.file_name(export.REPORT_KIND, datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc))

    assert name == "matab-reports-2026-12-17.csv"
    assert export.file_name(export.DEFECT_KIND, datetime(2026, 12, 17, tzinfo=timezone.utc)) == (
        "matab-defects-2026-12-17.csv"
    )


# --- narrowing ------------------------------------------------------------
def three_reports(tmp_path):
    db = tmp_path / "matab.db"
    save(db, lat=30.0, lon=31.0, name="D40-Pothole")
    save(db, lat=30.1, lon=31.1, name="D00-LongitudinalCrack")
    save(db, lat=30.2, lon=31.2, name="")
    return database.get_all_reports(db), database.get_defects(db)


def test_narrowing_by_damage_type_leaves_the_other_rows_out(tmp_path):
    reports, defects = three_reports(tmp_path)

    kept = export.filter_reports(reports, families=["D40"], defects=defects)

    assert len(kept) == 1
    assert export.report_table(kept, defects, "en")[0]["Damage type"] == "Pothole"


def test_narrowing_by_status_leaves_the_other_rows_out(tmp_path):
    reports, defects = three_reports(tmp_path)
    defect_id = defects[0]["defect_id"]
    database.apply_defect_transition(defect_id, "verified", db_path=tmp_path / "matab.db")
    defects = database.get_defects(tmp_path / "matab.db")

    kept = export.filter_reports(reports, statuses=["verified"], defects=defects)

    assert [row["defect_id"] for row in kept] == [defect_id]


def test_nothing_selected_means_no_filter(tmp_path):
    reports, defects = three_reports(tmp_path)

    assert len(export.filter_reports(reports, families=[], statuses=[], defects=defects)) == 3
    assert len(export.filter_defects(defects, families=[], statuses=[])) == 2


def test_defects_narrow_by_their_own_family_and_status(tmp_path):
    _, defects = three_reports(tmp_path)

    assert [row["damage_family"] for row in export.filter_defects(defects, families=["D00"])] == [
        "D00"
    ]
    assert export.filter_defects(defects, statuses=["confirmed"]) == []


# --- the card -------------------------------------------------------------
def open_specialists(tmp_path, monkeypatch, lang: str = "en") -> AppTest:
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["specialists_unlocked"] = True
    app.session_state["language_choice"] = lang
    app.run()
    return app.switch_page(SPECIALISTS_PAGE).run()


def test_the_export_card_is_on_the_specialists_page_and_counts_what_it_will_write(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    save(tmp_path / "matab.db", lat=30.0, lon=31.0, name="D40-Pothole")
    save(tmp_path / "matab.db", lat=30.1, lon=31.1, name="D00-LongitudinalCrack")

    app = open_specialists(tmp_path, monkeypatch)

    assert not app.exception
    captions = " ".join(str(item.value) for item in app.caption)
    assert "2 reports, 2 defects" in captions
    assert any(item.label == "Download the reports" for item in app.download_button)


def test_the_page_narrows_the_count_when_a_type_is_picked(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    save(tmp_path / "matab.db", lat=30.0, lon=31.0, name="D40-Pothole")
    save(tmp_path / "matab.db", lat=30.1, lon=31.1, name="D00-LongitudinalCrack")

    app = open_specialists(tmp_path, monkeypatch)
    boxes = {item.label: item for item in app.multiselect}
    boxes["Damage type (all when empty)"].set_value(["D40"])
    app.run()

    assert not app.exception
    captions = " ".join(str(item.value) for item in app.caption)
    assert "1 reports, 1 defects" in captions


def test_the_card_speaks_arabic_too(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    save(tmp_path / "matab.db", lat=30.0, lon=31.0, name="D40-Pothole")

    app = open_specialists(tmp_path, monkeypatch, lang="ar")

    assert not app.exception
    assert any(item.label == "نزّل البلاغات" for item in app.download_button)
    assert any("1 بلاغ" in str(item.value) for item in app.caption)
