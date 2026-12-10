"""End-to-end test of the dashboard, driven through Streamlit's own test harness.

This test needs the real weights in models/ (see the README for the download
command) because it runs the real detector on a real photo. It is skipped in
CI, where the weights are not present.

It covers the whole MVP flow in the default English UI: upload, detection,
rejected coordinates, save, a possible duplicate on the second report, a fresh
app session that still finds both reports, and switching to Arabic.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402
from PIL import Image  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = REPO_ROOT / "models" / "road_damage_yolov8s.pt"
SAMPLE = Path("/tmp/norway_road_test.jpg")

pytestmark = pytest.mark.skipif(
    not WEIGHTS.exists() or not SAMPLE.exists(),
    reason="needs models/road_damage_yolov8s.pt and a road photo",
)


def road_photo_bytes() -> bytes:
    image = Image.open(SAMPLE).convert("RGB")
    image.thumbnail((900, 900))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def new_app(monkeypatch, tmp_path) -> AppTest:
    monkeypatch.setenv("MATAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=300)
    app.run()
    return app


def button(app: AppTest, label: str):
    matches = [item for item in app.button if item.label == label]
    assert matches, f"button {label!r} not found in {[b.label for b in app.button]}"
    return matches[0]


def sidebar_radio(app: AppTest, key: str):
    matches = [item for item in app.sidebar.radio if item.key == key]
    assert matches, f"sidebar radio {key!r} not found"
    return matches[0]


def test_english_is_the_default_language(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    assert not app.exception
    assert sidebar_radio(app, "language_choice").value == "en"
    assert app.title[0].value == "Report road damage"
    assert any("No account" in item.value for item in app.markdown)


def test_full_report_flow(monkeypatch, tmp_path):
    photo = road_photo_bytes()

    app = new_app(monkeypatch, tmp_path)
    assert not app.exception

    # 1. upload a real road photo and let the real detector run
    app.file_uploader[0].set_value(("road.jpg", photo, "image/jpeg"))
    app.run()
    assert not app.exception
    detection = app.session_state["detection"]
    assert detection["payload"]["detections"], "the real model found nothing on a damaged road"
    assert Path(detection["annotated"]).is_file()
    assert any("We found" in item.value for item in app.markdown)

    # 2. sending without tapping the map is refused and nothing is written
    button(app, "Report").click()
    app.run()
    assert app.error, "a report without a picked location must show an error"
    assert any("needs a location" in item.value for item in app.error)
    assert database.get_all_reports() == []

    # 3. a tapped location and an optional note save the report
    app.session_state["picked_point"] = (30.0444, 31.2357)
    app.text_area(key="input_comment").set_value("Deep pothole in the right lane")
    app.run()
    button(app, "Report").click()
    app.run()
    assert not app.exception

    saved = database.get_all_reports()
    assert len(saved) == 1
    first = saved[0]
    assert first["latitude"] == pytest.approx(30.0444)
    assert first["longitude"] == pytest.approx(31.2357)
    assert first["is_duplicate"] is False
    assert first["comment"] == "Deep pothole in the right lane"
    assert first["detections"], "detections must survive the JSON round trip"
    assert Path(first["image_path"]).is_file(), "the uploaded photo must be kept"
    assert app.session_state["saved"]["report"]["report_id"] == first["report_id"]
    assert any("Report saved" in item.value for item in app.success)

    # 4. a second report at the same spot with the same damage is flagged
    button(app, "New report").click()
    app.run()
    app.file_uploader[0].set_value(("road2.jpg", photo, "image/jpeg"))
    app.run()
    app.session_state["picked_point"] = (30.0444, 31.2357)
    app.run()
    button(app, "Report").click()
    app.run()
    assert not app.exception

    saved = database.get_all_reports()
    assert len(saved) == 2
    duplicate = [row for row in saved if row["is_duplicate"]]
    assert len(duplicate) == 1
    assert duplicate[0]["comment"] is None, "an empty note must stay empty, not block the save"
    assert app.session_state["saved"]["matches"], "the duplicate warning must be shown"
    assert any("same damage type" in item.value for item in app.warning)

    # 5. a fresh app session still sees both reports and the map
    second = new_app(monkeypatch, tmp_path)
    sidebar_radio(second, "page_choice").set_value("specialists")
    second.run()
    assert not second.exception
    assert len(database.get_all_reports()) == 2
    table = str(second.dataframe[0].value)
    for row in database.get_all_reports():
        assert row["report_id"] in table
    assert second.metric[0].value == "2"


def test_switching_to_arabic_rerenders_without_repeating_the_detection(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    app.file_uploader[0].set_value(("road.jpg", road_photo_bytes(), "image/jpeg"))
    app.run()
    digest = app.session_state["detection"]["digest"]

    sidebar_radio(app, "language_choice").set_value("ar")
    app.run()
    assert not app.exception
    assert app.title[0].value == "بلّغ عن ضرر في الطريق"
    assert any("مفيش تسجيل ولا حساب" in item.value for item in app.markdown)
    # the same photo is still on screen: the model did not run again
    assert app.session_state["detection"]["digest"] == digest

    sidebar_radio(app, "language_choice").set_value("en")
    app.run()
    assert app.title[0].value == "Report road damage"


def test_bad_file_is_explained_without_a_traceback(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    app.file_uploader[0].set_value(("notes.jpg", b"this is not an image", "image/jpeg"))
    app.run()
    assert not app.exception
    assert app.error, "an unreadable file must produce a message"
    assert "not a readable JPEG" in app.error[0].value
    assert "detection" not in app.session_state


def test_page_still_renders_when_database_py_is_missing(monkeypatch, tmp_path):
    """A branch without database.py must warn, not crash."""
    monkeypatch.setenv("MATAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setitem(sys.modules, "database", None)  # makes "import database" fail
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=120)
    app.run()
    assert not app.exception
    assert app.warning, "a missing storage module must show a warning"
