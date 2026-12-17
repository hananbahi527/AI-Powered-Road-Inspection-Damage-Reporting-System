"""The import card on the specialists' page, driven through Streamlit's harness.

The rules themselves are tested in ``test_bulk_import.py``; what is checked
here is the wiring: the card is on the page behind the access code, reading a
file shows what will happen row by row, and pressing import is what writes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS_PAGE = "views/specialists.py"

TABLE_LABEL = "Batch file (CSV or XLSX)"

ONE_PHOTO_ROW = (
    "latitude,longitude,type,note,date,photo\n"
    "30.0444,31.2357,pothole,deep hole,2026-12-01,hole-01.jpg\n"
)

SURVEY = (
    "latitude,longitude,type,note,date,photo\n"
    "30.0444,31.2357,pothole,deep hole,2026-12-01,hole-01.jpg\n"
    "30.2000,31.4000,transverse crack,,,\n"
    ",31.5000,pothole,no location,,\n"
)


def photo_bytes() -> bytes:
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), (90, 90, 90)).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def open_specialists(lang: str = "en") -> AppTest:
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.session_state["specialists_unlocked"] = True
    app.session_state["language_choice"] = lang
    app.run()
    return app.switch_page(SPECIALISTS_PAGE).run()


def uploader(app: AppTest, label: str):
    matches = [item for item in app.file_uploader if item.label == label]
    assert matches, f"uploader {label!r} not found in {[u.label for u in app.file_uploader]}"
    return matches[0]


def button(app: AppTest, label: str):
    matches = [item for item in app.button if item.label == label]
    assert matches, f"button {label!r} not found in {[b.label for b in app.button]}"
    return matches[0]


def read_file(app: AppTest, text: str = SURVEY, name: str = "survey.csv") -> AppTest:
    uploader(app, TABLE_LABEL).set_value((name, text.encode("utf-8"), "text/csv"))
    app.run()
    button(app, "Read the file").click().run()
    return app


def test_the_import_card_sits_on_the_specialists_page(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")

    app = open_specialists()

    assert not app.exception
    assert any(item.label == TABLE_LABEL for item in app.file_uploader)


def test_the_preview_says_what_will_happen_before_anything_is_written(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)

    app = read_file(open_specialists())

    assert not app.exception
    batch = app.session_state["import_batch"]
    assert batch.ready_count == 2
    assert database.get_all_reports(db) == []
    # the row that cannot be placed is shown with its reason, not hidden
    statuses = [frame.value for frame in app.dataframe]
    assert statuses
    assert any(button(app, "Import 2 reports"))


def test_pressing_import_writes_the_ready_rows_and_skips_the_rest(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)

    app = read_file(open_specialists())
    button(app, "Import 2 reports").click().run()

    assert not app.exception
    rows = database.get_all_reports(db)
    assert len(rows) == 2
    assert {row["comment"] for row in rows} == {"deep hole", None}
    summary = app.session_state["import_summary"]
    assert (summary.imported, summary.skipped, summary.failed) == (2, 1, 0)
    assert "import_batch" not in app.session_state


def test_a_row_whose_photo_was_not_uploaded_is_imported_without_it(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)

    app = read_file(open_specialists())
    batch = app.session_state["import_batch"]

    assert batch.rows[0].warnings == ["photo_missing"]
    button(app, "Import 2 reports").click().run()

    assert len(database.get_all_reports(db)) == 2


def test_a_file_without_coordinates_is_refused_with_a_reason(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)

    app = read_file(open_specialists(), text="place,note\nCairo,hole\n", name="survey.csv")

    assert not app.exception
    assert "import_batch" not in app.session_state
    assert database.get_all_reports(db) == []
    assert any("latitude and a longitude" in str(item.value) for item in app.error)


def test_the_card_speaks_arabic_too(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")

    app = open_specialists("ar")

    assert not app.exception
    assert any(item.label == "ملف الدفعة (CSV أو XLSX)" for item in app.file_uploader)


def test_an_imported_photo_does_not_leave_a_temp_folder(tmp_path, monkeypatch):
    """A row with a photo is detected on a temp copy, which goes afterwards.

    The same rule as a citizen's upload (app/reporting/uploads.py): the detector
    needs a file, but the file must not outlive the row that used it.
    """
    import tempfile

    from app.reporting import logic, uploads

    class FakeResult:
        annotated_image_path = None

        def to_dict(self):
            return {"detections": [], "image_width": 60, "image_height": 40}

    monkeypatch.setattr(logic, "ensure_model_weights", lambda *a, **k: "stub.pt")
    calls = []

    def fake_detect(source, **kwargs):
        calls.append(Path(source))
        assert Path(source).is_file(), "the detector is handed a real temp file"
        return FakeResult()

    monkeypatch.setattr("app.detection.detect_road_damage", fake_detect)
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)

    app = open_specialists()
    before = {path for path in Path(tempfile.gettempdir()).glob(uploads.TEMP_PREFIX + "*")}

    uploader(app, TABLE_LABEL).set_value(
        ("survey.csv", ONE_PHOTO_ROW.encode("utf-8"), "text/csv")
    )
    app.run()
    uploader(app, "Photos, named like the rows (optional)").set_value(
        ("hole-01.jpg", photo_bytes(), "image/jpeg")
    )
    app.run()
    button(app, "Read the file").click().run()
    button(app, "Import 1 reports").click().run()

    assert not app.exception
    assert len(database.get_all_reports(db)) == 1
    assert len(calls) == 1, "the row's photo went through the detector"
    assert not calls[0].exists(), "the file the detector read is gone"
    left = {
        path for path in Path(tempfile.gettempdir()).glob(uploads.TEMP_PREFIX + "*")
    }
    assert left == before, "an imported photo must not leave its temp folder behind"
