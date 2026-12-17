"""The upload hardening, driven through Streamlit's own test harness.

* a photo over 20 MB is refused before anything is processed;
* the temp folder a photo was written into is removed once its bytes are stored.

The detector is stubbed here, so none of this needs the model weights.
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402
from PIL import Image  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from app.detection import DetectionError  # noqa: E402
from app.reporting import uploads  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


class FakeResult:
    """What app.run_detection needs from a DetectionResult."""

    def __init__(self) -> None:
        self.annotated_image_path = None

    def to_dict(self) -> dict:
        return {
            "detections": [
                {
                    "class_id": 3,
                    "class_name": "D40-Pothole",
                    "confidence": 0.8,
                    "bbox": {"x1": 5, "y1": 5, "x2": 40, "y2": 30},
                }
            ],
            "image_width": 60,
            "image_height": 40,
        }


def photo_bytes(size=(60, 40)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (90, 90, 90)).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


@pytest.fixture
def stubbed_detector(monkeypatch):
    """The detector and the weights, without the model or a download."""
    from app.reporting import logic

    monkeypatch.setattr(logic, "ensure_model_weights", lambda *a, **k: "stub.pt")
    monkeypatch.setattr(
        "app.detection.detect_road_damage",
        lambda source, model_path=None, output_dir=None: FakeResult(),
    )


def new_app(monkeypatch, tmp_path, page: str = "report", lang: str = "en") -> AppTest:
    monkeypatch.setenv("MATAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=90)
    app.session_state["language_choice"] = lang
    app.session_state["page_choice"] = page
    app.run()
    return app


def button(app: AppTest, label: str):
    matches = [item for item in app.button if item.label == label]
    assert matches, f"button {label!r} not found in {[b.label for b in app.button]}"
    return matches[0]


def messages(items) -> str:
    return " ".join(str(item.value) for item in items)


def upload_folders() -> set[Path]:
    root = Path(tempfile.gettempdir())
    return {path for path in root.glob(uploads.TEMP_PREFIX + "*") if path.is_dir()}


# --- 1. the 20 MB upload limit -------------------------------------------
def test_a_photo_over_the_limit_is_refused_before_processing(
    monkeypatch, tmp_path, stubbed_detector
):
    app = new_app(monkeypatch, tmp_path)
    before = upload_folders()

    too_big = b"x" * (uploads.MAX_UPLOAD_BYTES + 1)
    app.file_uploader[0].set_value(("huge.jpg", too_big, "image/jpeg"))
    app.run()

    assert not app.exception
    assert any("bigger than 20 MB" in item.value for item in app.error)
    assert "detection" not in app.session_state, "nothing may be detected on a refused photo"
    assert upload_folders() == before, "a refused photo must not be written anywhere"
    assert database.get_all_reports() == []


def test_the_refusal_is_in_arabic_too(monkeypatch, tmp_path, stubbed_detector):
    app = new_app(monkeypatch, tmp_path, lang="ar")
    too_big = b"x" * (uploads.MAX_UPLOAD_BYTES + 1)
    app.file_uploader[0].set_value(("huge.jpg", too_big, "image/jpeg"))
    app.run()
    assert not app.exception
    assert any("أكبر من 20 ميجا" in item.value for item in app.error)


def test_a_photo_under_the_limit_still_goes_through(
    monkeypatch, tmp_path, stubbed_detector
):
    app = new_app(monkeypatch, tmp_path)
    app.file_uploader[0].set_value(("road.jpg", photo_bytes(), "image/jpeg"))
    app.run()
    assert not app.exception
    assert app.session_state["detection"]["payload"]["detections"]


# --- 2. the temp folder is removed ---------------------------------------
def test_the_temp_folder_goes_once_the_photo_is_in_the_database(
    monkeypatch, tmp_path, stubbed_detector
):
    app = new_app(monkeypatch, tmp_path)
    before = upload_folders()

    app.file_uploader[0].set_value(("road.jpg", photo_bytes(), "image/jpeg"))
    app.run()
    created = upload_folders() - before
    assert len(created) == 1, "the photo is written to one temp folder"
    assert app.session_state["upload_dir"] == str(next(iter(created)))

    app.session_state["picked_point"] = (30.0444, 31.2357)
    app.run()
    button(app, "Report").click()
    app.run()

    assert not app.exception
    assert len(database.get_all_reports()) == 1
    assert not next(iter(created)).exists(), "the temp copy must go after the save"
    assert "upload_dir" not in app.session_state
    # The photo itself is kept: in the database, and as the local disk copy.
    assert database.load_report_image(database.get_all_reports()[0]["report_id"])


def test_a_failed_detection_does_not_leave_the_folder_behind(monkeypatch, tmp_path):
    from app.reporting import logic

    monkeypatch.setattr(logic, "ensure_model_weights", lambda *a, **k: "stub.pt")

    def refuse(source, model_path=None, output_dir=None):
        raise DetectionError("the photo is not readable")

    monkeypatch.setattr("app.detection.detect_road_damage", refuse)

    app = new_app(monkeypatch, tmp_path)
    before = upload_folders()
    app.file_uploader[0].set_value(("road.jpg", photo_bytes(), "image/jpeg"))
    app.run()

    assert not app.exception
    assert app.error
    assert upload_folders() == before, "a failed detection must not leave a temp folder"
    assert "detection" not in app.session_state


def test_a_second_upload_removes_the_first_folder(
    monkeypatch, tmp_path, stubbed_detector
):
    app = new_app(monkeypatch, tmp_path)
    before = upload_folders()

    app.file_uploader[0].set_value(("first.jpg", photo_bytes(), "image/jpeg"))
    app.run()
    first = Path(app.session_state["upload_dir"])

    app.session_state["upload_round"] = app.session_state.get("upload_round", 0) + 1
    app.run()
    app.file_uploader[0].set_value(("second.jpg", photo_bytes((80, 50)), "image/jpeg"))
    app.run()

    second = Path(app.session_state["upload_dir"])
    assert second != first
    assert not first.exists(), "the previous photo's folder must not be kept"
    assert upload_folders() - before == {second}
