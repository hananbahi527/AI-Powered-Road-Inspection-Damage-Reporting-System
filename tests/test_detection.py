from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from PIL import Image

from app.detection import detector
from app.detection.detector import (
    AnnotationError,
    DetectionConfigurationError,
    ImageInputError,
    InferenceError,
    InvalidPredictionError,
    ModelLoadError,
    ModelWeightsError,
)


def make_image(path: Path, image_format: str = "JPEG", size: tuple[int, int] = (32, 24)) -> Path:
    Image.new("RGB", size, "gray").save(path, format=image_format)
    return path


class FakeTensor:
    def __init__(self, data):
        self.data = data

    def cpu(self):
        return self

    def tolist(self):
        return self.data


class FakeBoxes:
    def __init__(self, rows):
        self.rows = rows
        self.xyxy = FakeTensor([row[0] for row in rows])
        self.cls = FakeTensor([row[1] for row in rows])
        self.conf = FakeTensor([row[2] for row in rows])

    def __len__(self):
        return len(self.rows)


class FakeResult:
    names = {
        0: "D00-LongitudinalCrack",
        1: "D10-TransverseCrack",
        2: "D20-AlligatorCrack",
        3: "D40-Pothole",
    }

    def __init__(self, rows):
        self.boxes = FakeBoxes(rows)


class FakeModel:
    def __init__(self, rows=None, error=None):
        self.rows = rows or []
        self.error = error
        self.last_source = None

    def predict(self, **kwargs):
        if self.error:
            raise self.error
        assert kwargs["device"] in ("cpu", 0)
        self.last_source = kwargs["source"]
        return [FakeResult(self.rows)]


@pytest.fixture(autouse=True)
def clear_model_cache():
    detector._cached_model.cache_clear()
    yield
    detector._cached_model.cache_clear()


def configure_model(monkeypatch, model):
    monkeypatch.setattr(detector, "_get_model", lambda _: model)


@pytest.mark.parametrize("image_format,extension", [("JPEG", ".jpg"), ("PNG", ".png")])
def test_valid_jpeg_and_png_inference(image_format, extension, tmp_path, monkeypatch):
    image_path = make_image(tmp_path / f"road{extension}", image_format)
    weights = tmp_path / "weights.pt"
    weights.touch()
    configure_model(monkeypatch, FakeModel([([2, 3, 20, 18], 3, 0.91)]))
    source_hash = hashlib.sha256(image_path.read_bytes()).digest()

    result = detector.detect_road_damage(image_path, model_path=weights, output_dir=tmp_path / "out")

    assert result.image_path == str(image_path)
    assert (result.image_width, result.image_height) == (32, 24)
    assert result.detections[0].class_id == 3
    assert result.detections[0].class_name == "D40-Pothole"
    assert result.detections[0].confidence == pytest.approx(0.91)
    assert result.detections[0].bbox == detector.BoundingBox(2, 3, 20, 18)
    assert Image.open(result.annotated_image_path).format == "PNG"
    assert hashlib.sha256(image_path.read_bytes()).digest() == source_hash


@pytest.mark.parametrize("mode", ["L", "RGBA"])
def test_grayscale_and_transparent_images_are_converted_to_rgb(mode, tmp_path, monkeypatch):
    image_path = tmp_path / f"{mode}.png"
    Image.new(mode, (24, 16)).save(image_path)
    weights = tmp_path / "weights.pt"
    weights.touch()
    model = FakeModel()
    configure_model(monkeypatch, model)

    result = detector.detect_road_damage(image_path, model_path=weights, annotate=False)

    assert result.image_width == 24
    assert result.image_height == 16
    assert model.last_source.mode == "RGB"


def test_no_detections_still_saves_valid_annotation(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "empty.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()
    configure_model(monkeypatch, FakeModel())

    result = detector.detect_road_damage(image_path, model_path=weights, output_dir=tmp_path / "out")

    assert result.detections == ()
    assert Image.open(result.annotated_image_path).size == (32, 24)


def test_model_is_loaded_once_per_weight_path(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()
    model = FakeModel()
    loads = []
    monkeypatch.setattr(detector, "_get_model", lambda path: (loads.append(path), model)[1])

    detector.detect_road_damage(image_path, model_path=weights, annotate=False)
    detector.detect_road_damage(image_path, model_path=weights, annotate=False)

    assert len(loads) == 1


def test_multiple_detections_and_report_compatible_dict(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "multi.png", "PNG")
    weights = tmp_path / "weights.pt"
    weights.touch()
    configure_model(
        monkeypatch,
        FakeModel([([0, 0, 10, 10], 0, 0), ([12, 5, 31, 24], 2, 1)]),
    )

    data = detector.detect_road_damage(image_path, model_path=weights, annotate=False).to_dict()

    assert data["image_path"] == str(image_path)
    assert data["annotated_image_path"] is None
    assert data["detections"][0]["class_name"] == "D00-LongitudinalCrack"
    assert data["detections"][0]["confidence"] == 0
    assert data["detections"][1]["bbox"] == {"x1": 12, "y1": 5, "x2": 31, "y2": 24}


@pytest.mark.parametrize("problem", ["missing", "empty", "corrupt", "unsupported", "directory"])
def test_invalid_image_inputs(problem, tmp_path, monkeypatch):
    if problem == "missing":
        path = tmp_path / "missing.jpg"
    elif problem == "empty":
        path = tmp_path / "empty.jpg"
        path.touch()
    elif problem == "corrupt":
        path = tmp_path / "bad.jpg"
        path.write_bytes(b"not an image")
    elif problem == "unsupported":
        path = tmp_path / "road.bmp"
        Image.new("RGB", (10, 10)).save(path)
    else:
        path = tmp_path

    with pytest.raises(ImageInputError):
        detector.detect_road_damage(path, model_path=tmp_path / "weights.pt")


def test_non_path_input_rejected():
    with pytest.raises(ImageInputError, match="filesystem path"):
        detector.detect_road_damage(b"image bytes")


def test_unreadable_image_is_reported(tmp_path, monkeypatch):
    path = make_image(tmp_path / "protected.jpg")
    real_open = Image.open

    def inaccessible(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise PermissionError("access denied")
        return real_open(candidate, *args, **kwargs)

    monkeypatch.setattr(detector.Image, "open", inaccessible)
    with pytest.raises(ImageInputError, match="access denied"):
        detector.detect_road_damage(path, model_path=tmp_path / "weights.pt")


def test_oversized_image_rejected(tmp_path, monkeypatch):
    path = make_image(tmp_path / "large.png", "PNG", size=(20, 20))
    monkeypatch.setattr(detector, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(ImageInputError, match="safety limit"):
        detector.detect_road_damage(path, model_path=tmp_path / "weights.pt")


def test_missing_model_weights_has_helpful_error(tmp_path):
    image_path = make_image(tmp_path / "road.jpg")
    with pytest.raises(ModelWeightsError, match="README"):
        detector.detect_road_damage(image_path, model_path=tmp_path / "missing.pt")


def test_model_loading_failure_is_reported(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()

    def fail(_):
        raise ModelLoadError("bad model")

    monkeypatch.setattr(detector, "_get_model", fail)
    with pytest.raises(ModelLoadError, match="bad model"):
        detector.detect_road_damage(image_path, model_path=weights)


def test_unexpected_model_construction_error_is_classified_as_load_failure(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()
    def fail_loading(_):
        raise PermissionError("config path")

    monkeypatch.setattr(detector, "_get_model", fail_loading)
    with pytest.raises(ModelLoadError, match="config path"):
        detector.detect_road_damage(image_path, model_path=weights)


def test_inference_failure_is_reported(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()
    configure_model(monkeypatch, FakeModel(error=RuntimeError("runtime failed")))
    with pytest.raises(InferenceError, match="inference failed"):
        detector.detect_road_damage(image_path, model_path=weights, annotate=False)


@pytest.mark.parametrize(
    "confidence",
    [-0.1, 1.1, float("nan"), float("inf"), True, "bad"],
)
def test_invalid_confidence_rejected(confidence):
    prediction = {"class_id": 0, "class_name": "D00", "confidence": confidence}
    with pytest.raises(InvalidPredictionError):
        detector._normalize_predictions([prediction], 20, 20)


@pytest.mark.parametrize(
    "threshold",
    [-0.1, 1.1, float("nan"), float("inf"), True, "not-a-number"],
)
def test_invalid_confidence_threshold_is_configuration_error(
    threshold, tmp_path, monkeypatch
):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()

    def unexpected_model_load(_):
        pytest.fail("model loading should not occur for an invalid threshold")

    monkeypatch.setattr(detector, "_cached_model", unexpected_model_load)
    with pytest.raises(DetectionConfigurationError):
        detector.detect_road_damage(
            image_path, model_path=weights, confidence_threshold=threshold
        )


@pytest.mark.parametrize("confidence", [0, 1, 0.5])
def test_valid_confidence_boundaries(confidence):
    prediction = {"class_id": 0, "class_name": "D00", "confidence": confidence}
    assert detector._normalize_predictions([prediction], 20, 20)[0].confidence == confidence


@pytest.mark.parametrize(
    "bbox",
    [
        (10, 0, 2, 8),
        (0, 10, 8, 2),
        (float("nan"), 0, 5, 5),
        (0, 0, float("inf"), 5),
        (0, 0, True, 5),
        (1, 2, 3),
        (30, 30, 40, 40),
    ],
)
def test_invalid_bbox_rejected(bbox):
    prediction = {"class_id": 0, "class_name": "D00", "bbox": bbox}
    with pytest.raises(InvalidPredictionError):
        detector._normalize_predictions([prediction], 20, 20)


def test_out_of_bounds_bbox_is_clipped_to_image():
    prediction = {"class_id": 0, "class_name": "D00", "bbox": (-2, -3, 23, 24)}
    result = detector._normalize_predictions([prediction], 20, 20)[0]
    assert result.bbox == detector.BoundingBox(0, 0, 20, 20)


def test_missing_optional_confidence_and_bbox_are_not_fabricated():
    prediction = {"class_id": 0, "class_name": "D00"}
    result = detector._normalize_predictions([prediction], 20, 20)[0]
    assert result.confidence is None
    assert result.bbox is None


def test_explicit_missing_confidence_is_not_fabricated():
    prediction = {"class_id": 0, "class_name": "D00-LongitudinalCrack", "confidence": None}
    result = detector._normalize_predictions([prediction], 20, 20)[0]
    assert result.confidence is None


def test_malformed_prediction_and_invalid_class_id_rejected():
    with pytest.raises(InvalidPredictionError):
        detector._normalize_predictions(["not a prediction"], 20, 20)
    with pytest.raises(InvalidPredictionError):
        detector._normalize_predictions(
            [{"class_id": True, "class_name": "D00"}], 20, 20
        )


def test_annotation_failure_does_not_claim_success(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()
    configure_model(monkeypatch, FakeModel())
    source_hash = hashlib.sha256(image_path.read_bytes()).digest()

    def fail(*args):
        raise AnnotationError("disk full")

    monkeypatch.setattr(detector, "_annotate", fail)
    with pytest.raises(AnnotationError, match="disk full"):
        detector.detect_road_damage(image_path, model_path=weights)
    assert hashlib.sha256(image_path.read_bytes()).digest() == source_hash


def test_unwritable_output_directory_is_reported(tmp_path, monkeypatch):
    image_path = make_image(tmp_path / "road.jpg")
    weights = tmp_path / "weights.pt"
    weights.touch()
    configure_model(monkeypatch, FakeModel())
    output_file = tmp_path / "not-a-directory"
    output_file.touch()
    with pytest.raises(AnnotationError):
        detector.detect_road_damage(image_path, model_path=weights, output_dir=output_file)
