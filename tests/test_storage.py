"""Storage: the local file, the remote Postgres option, and the photos.

The Postgres cases run only when ``pgserver`` is installed, which brings a
throwaway Postgres server for the test to talk to:

    pip install pgserver 'psycopg[binary]'

Without it they are skipped, exactly like the tests that need the model
weights. Everything else here runs everywhere.
"""

from __future__ import annotations

import pytest

import database
from app import storage


def detection(name: str = "D40-Pothole") -> dict:
    return {
        "class_id": 3,
        "class_name": name,
        "confidence": 0.8,
        "bbox": {"x1": 10, "y1": 10, "x2": 100, "y2": 100},
    }


def payload(**overrides) -> dict:
    data = {
        "image_path": "data/reports/images/road.jpg",
        "detections": [detection()],
        "latitude": 30.0,
        "longitude": 31.0,
        "is_duplicate": False,
        "comment": "deep pothole",
    }
    data.update(overrides)
    return data


# --- which server ---------------------------------------------------------
def test_with_nothing_configured_the_app_uses_the_local_file(monkeypatch):
    monkeypatch.delenv(storage.ENV_VAR, raising=False)
    storage.reset()
    assert storage.database_url() == ""
    assert database.storage_backend() == "sqlite"


def test_a_configured_url_switches_storage_to_postgres(monkeypatch):
    monkeypatch.setenv(storage.ENV_VAR, "postgresql://matab:s3cret@db.example.neon.tech/matab")
    storage.reset()
    assert database.storage_backend() == "postgres"
    assert storage.is_remote() is True


def test_the_status_line_names_the_host_and_never_the_password(monkeypatch):
    monkeypatch.setenv(storage.ENV_VAR, "postgresql://matab:s3cret@db.example.neon.tech/matab")
    storage.reset()
    host = storage.host_of(storage.database_url())
    assert host == "db.example.neon.tech"
    assert "s3cret" not in host


def test_an_explicit_path_always_means_the_local_file(monkeypatch, tmp_path):
    monkeypatch.setenv(storage.ENV_VAR, "postgresql://matab:s3cret@db.example.neon.tech/matab")
    storage.reset()
    connection = storage.connect(tmp_path / "local.db")
    try:
        assert connection.dialect == "sqlite"
    finally:
        connection.close()


# --- photos next to their report -----------------------------------------
def test_a_report_and_its_photo_are_stored_together(tmp_path, monkeypatch):
    db = tmp_path / "matab.db"
    monkeypatch.setattr(database, "DB_PATH", db)
    saved = database.create_report(
        payload(), image_bytes=b"\xff\xd8jpegbytes", image_mime="image/jpeg", db_path=db
    )
    assert database.load_report_image(saved["report_id"], db_path=db) == b"\xff\xd8jpegbytes"
    assert database.report_image_mime(saved["report_id"], db_path=db) == "image/jpeg"


def test_a_photo_is_read_from_the_old_file_path_when_the_table_has_none(tmp_path):
    db = tmp_path / "matab.db"
    photo = tmp_path / "old.jpg"
    photo.write_bytes(b"older bytes")
    saved = database.create_report(payload(image_path=str(photo)), db_path=db)
    assert database.load_report_image(saved["report_id"], db_path=db) == b"older bytes"


def test_photos_for_several_reports_come_back_in_one_read(tmp_path):
    db = tmp_path / "matab.db"
    first = database.create_report(payload(), image_bytes=b"one", db_path=db)
    second = database.create_report(payload(), image_bytes=b"two", db_path=db)
    images = database.load_report_images([first["report_id"], second["report_id"]], db_path=db)
    assert images == {first["report_id"]: b"one", second["report_id"]: b"two"}


def test_a_report_without_a_photo_reads_as_none(tmp_path):
    db = tmp_path / "matab.db"
    saved = database.create_report(payload(image_path=str(tmp_path / "missing.jpg")), db_path=db)
    assert database.load_report_image(saved["report_id"], db_path=db) is None
    assert database.report_image_mime(saved["report_id"], db_path=db) == "image/jpeg"


def test_one_damaged_row_does_not_hide_the_other_reports(tmp_path):
    """A row whose detections are not valid JSON reads as empty, not as a crash."""
    import sqlite3

    db = tmp_path / "matab.db"
    good = database.create_report(payload(), db_path=db)
    damaged = database.create_report(payload(latitude=30.5), db_path=db)
    connection = sqlite3.connect(db)
    connection.execute("PRAGMA ignore_check_constraints=ON")
    connection.execute(
        "UPDATE reports SET detections = ?, defect_id = NULL WHERE report_id = ?",
        ("{not json", damaged["report_id"]),
    )
    connection.commit()
    connection.close()

    reports = {row["report_id"]: row for row in database.get_all_reports(db_path=db)}
    assert set(reports) == {good["report_id"], damaged["report_id"]}
    assert reports[damaged["report_id"]]["detections"] == []
    assert reports[good["report_id"]]["detections"] == [detection()]
    database.init_db(db_path=db)  # the defect backfill reads it again, without raising


# --- the same schema on a real Postgres ----------------------------------
@pytest.fixture
def postgres_url(tmp_path, monkeypatch):
    pgserver = pytest.importorskip("pgserver")
    pytest.importorskip("psycopg")
    server = pgserver.get_server(str(tmp_path / "pgdata"))
    url = server.get_uri()
    monkeypatch.setenv(storage.ENV_VAR, url)
    storage.reset()
    yield url
    monkeypatch.delenv(storage.ENV_VAR, raising=False)
    storage.reset()


def test_a_report_defect_and_photo_survive_on_postgres(postgres_url):
    saved = database.create_report(payload(), image_bytes=b"remote bytes", image_mime="image/png")

    again = database.get_report(saved["report_id"])
    assert again is not None
    assert again["comment"] == "deep pothole"
    assert again["detections"][0]["class_name"] == "D40-Pothole"
    assert database.load_report_image(saved["report_id"]) == b"remote bytes"
    assert database.report_image_mime(saved["report_id"]) == "image/png"
    assert len(database.get_all_reports()) == 1


def test_reports_of_one_pothole_group_into_one_defect_on_postgres(postgres_url):
    first = database.create_report(payload())
    second = database.create_report(payload(latitude=30.00001))
    assert first["defect_id"] and first["defect_id"] == second["defect_id"]
    defect = database.get_defect(first["defect_id"])
    assert defect["report_count"] == 2


def test_status_moves_and_undo_work_on_postgres(postgres_url):
    saved = database.create_report(payload())
    database.apply_defect_transition(saved["defect_id"], "verified", note="seen")
    assert database.get_defect(saved["defect_id"])["status"] == "verified"

    restored = database.undo_last_defect_event(saved["defect_id"])
    assert restored["status"] == "new"
    history = [event["to_status"] for event in database.get_defect_events(saved["defect_id"])]
    assert history == ["new", "verified", "new"]


def test_a_duplicate_report_id_is_rejected_on_postgres(postgres_url):
    first = database.create_report(payload())
    with pytest.raises(database.ReportValidationError):
        database.create_report(payload(report_id=first["report_id"]))
