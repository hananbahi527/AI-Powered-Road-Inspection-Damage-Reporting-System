"""Local image inference for the Matab road damage detector.

The public result uses the proposed Matab report fields ``image_path`` and
``detections``. Bounding boxes are integer pixel ``xyxy`` coordinates in the
original image's coordinate system; out-of-frame values are clipped.
"""

from __future__ import annotations

import math
import os
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

DEFAULT_MODEL_PATH = Path("models") / "road_damage_yolov8s.pt"
DEFAULT_OUTPUT_DIR = Path("runs") / "detections"
MAX_IMAGE_PIXELS = 40_000_000
SUPPORTED_FORMATS = {"JPEG", "PNG"}


class DetectionError(Exception):
    """Base class for expected road-detection failures."""


class ImageInputError(DetectionError):
    """The supplied path does not contain a supported, decodable image."""


class DetectionConfigurationError(DetectionError):
    """A caller-provided detector option is invalid."""


class ModelWeightsError(DetectionError):
    """The configured model weight file is missing or inaccessible."""


class ModelLoadError(DetectionError):
    """The inference framework could not load the configured model."""


class InferenceError(DetectionError):
    """The model failed while processing a validated image."""


class InvalidPredictionError(DetectionError):
    """The model returned malformed or invalid prediction data."""


class AnnotationError(DetectionError):
    """The annotated image could not be written."""


@dataclass(frozen=True)
class BoundingBox:
    """Pixel coordinates in left, top, right, bottom order."""

    x1: int
    y1: int
    x2: int
    y2: int


@dataclass(frozen=True)
class Detection:
    """One validated model prediction."""

    class_id: int | None
    class_name: str
    confidence: float | None
    bbox: BoundingBox | None


@dataclass(frozen=True)
class DetectionResult:
    """Detection output aligned with Matab's proposed report fields."""

    image_path: str
    image_width: int
    image_height: int
    detections: tuple[Detection, ...]
    annotated_image_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible representation."""
        return asdict(self)


def _validate_image_path(image_path: os.PathLike[str] | str) -> Path:
    if not isinstance(image_path, (str, os.PathLike)):
        raise ImageInputError("Image input must be a filesystem path.")
    try:
        path = Path(image_path)
        if not path.exists():
            raise ImageInputError(f"Image file does not exist: {path}")
        if not path.is_file():
            raise ImageInputError(f"Image path is not a file: {path}")
        if path.stat().st_size == 0:
            raise ImageInputError(f"Image file is empty: {path}")
        with Image.open(path) as image:
            if image.format not in SUPPORTED_FORMATS:
                raise ImageInputError("Only JPEG and PNG images are supported.")
            if image.width <= 0 or image.height <= 0:
                raise ImageInputError("Image dimensions must be greater than zero.")
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ImageInputError(
                    f"Image exceeds the {MAX_IMAGE_PIXELS:,}-pixel safety limit."
                )
            image.verify()
    except DetectionError:
        raise
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ImageInputError(f"Could not read a valid JPEG or PNG image: {exc}") from exc
    return path


def _load_rgb(path: Path) -> Image.Image:
    try:
        with Image.open(path) as source:
            return ImageOps.exif_transpose(source).convert("RGB")
    except (OSError, ValueError, UnidentifiedImageError) as exc:
        raise ImageInputError(f"Could not decode image {path}: {exc}") from exc


def _get_model(model_path: Path) -> Any:
    """Load a YOLO model once per resolved weight path."""
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise ModelLoadError(
            f"Ultralytics could not be imported: {exc}. "
            "Install the project requirements and the system libraries they need."
        ) from exc
    try:
        return YOLO(str(model_path))
    except Exception as exc:
        raise ModelLoadError(f"Could not load road-damage model at {model_path}: {exc}") from exc


@lru_cache(maxsize=2)
def _cached_model(model_path: str) -> Any:
    return _get_model(Path(model_path))


def _inference_device() -> str | int:
    """Use CUDA only when the installed PyTorch build reports it available."""
    try:
        import torch

        if torch.cuda.is_available():
            return 0
    except Exception:
        # CPU inference remains available even if optional accelerator probing fails.
        pass
    return "cpu"


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise InvalidPredictionError(f"Prediction {field} must not be boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidPredictionError(f"Prediction {field} must be numeric.") from exc
    if not math.isfinite(number):
        raise InvalidPredictionError(f"Prediction {field} must be finite.")
    return number


def _normalize_confidence(value: Any) -> float:
    confidence = _number(value, "confidence")
    if not 0 <= confidence <= 1:
        raise InvalidPredictionError("Prediction confidence must be between 0 and 1.")
    return confidence


def _validate_confidence_threshold(value: Any) -> float:
    """Validate the caller's confidence threshold separately from predictions."""
    if isinstance(value, bool):
        raise DetectionConfigurationError("Confidence threshold must not be boolean.")
    try:
        threshold = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DetectionConfigurationError("Confidence threshold must be numeric.") from exc
    if not math.isfinite(threshold):
        raise DetectionConfigurationError("Confidence threshold must be finite.")
    if not 0 <= threshold <= 1:
        raise DetectionConfigurationError(
            "Confidence threshold must be between 0 and 1."
        )
    return threshold


def _normalize_bbox(value: Any, width: int, height: int) -> BoundingBox:
    if isinstance(value, (str, bytes)):
        raise InvalidPredictionError("Prediction bbox must contain four coordinates.")
    try:
        coords = list(value)
    except TypeError as exc:
        raise InvalidPredictionError("Prediction bbox must contain four coordinates.") from exc
    if len(coords) != 4:
        raise InvalidPredictionError("Prediction bbox must contain four coordinates.")
    x1, y1, x2, y2 = (_number(part, "bbox coordinate") for part in coords)
    if x2 <= x1 or y2 <= y1:
        raise InvalidPredictionError("Prediction bbox coordinates must be ordered x1<x2, y1<y2.")
    x1i = max(0, min(width, math.floor(x1)))
    y1i = max(0, min(height, math.floor(y1)))
    x2i = max(0, min(width, math.ceil(x2)))
    y2i = max(0, min(height, math.ceil(y2)))
    if x2i <= x1i or y2i <= y1i:
        raise InvalidPredictionError("Prediction bbox is outside the image boundaries.")
    return BoundingBox(x1=x1i, y1=y1i, x2=x2i, y2=y2i)


def _normalize_predictions(
    predictions: Any, width: int, height: int
) -> tuple[Detection, ...]:
    if not isinstance(predictions, Sequence) or isinstance(predictions, (str, bytes)):
        raise InvalidPredictionError("Model predictions must be a sequence.")
    normalized: list[Detection] = []
    for index, item in enumerate(predictions):
        if not isinstance(item, Mapping):
            raise InvalidPredictionError(f"Prediction {index} must be a mapping.")
        class_id_value = item.get("class_id")
        if class_id_value is None:
            class_id = None
        else:
            class_number = _number(class_id_value, "class_id")
            if not class_number.is_integer() or class_number < 0:
                raise InvalidPredictionError("Prediction class_id must be a non-negative integer.")
            class_id = int(class_number)
        class_name = item.get("class_name")
        if not isinstance(class_name, str) or not class_name.strip():
            raise InvalidPredictionError(f"Prediction {index} has no valid class_name.")
        confidence = (
            None
            if "confidence" not in item or item["confidence"] is None
            else _normalize_confidence(item["confidence"])
        )
        bbox = (
            None
            if "bbox" not in item or item["bbox"] is None
            else _normalize_bbox(item["bbox"], width, height)
        )
        normalized.append(
            Detection(class_id, class_name.strip(), confidence, bbox)
        )
    return tuple(normalized)


def _ultralytics_predictions(result: Any) -> list[dict[str, Any]]:
    """Convert one Ultralytics Results object to framework-neutral records."""
    try:
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return []
        names = result.names
        xyxy = boxes.xyxy.cpu().tolist()
        class_ids = boxes.cls.cpu().tolist() if boxes.cls is not None else [None] * len(xyxy)
        confidences = boxes.conf.cpu().tolist() if boxes.conf is not None else [None] * len(xyxy)
        if len(class_ids) != len(xyxy) or len(confidences) != len(xyxy):
            raise InvalidPredictionError("Model returned inconsistent box, class, and confidence counts.")
        records = []
        for coords, class_id, confidence in zip(xyxy, class_ids, confidences):
            if class_id is None:
                raise InvalidPredictionError("Model prediction is missing its class ID.")
            class_number = _number(class_id, "class_id")
            if not class_number.is_integer() or class_number < 0:
                raise InvalidPredictionError("Model returned an invalid class ID.")
            resolved_id = int(class_number)
            try:
                name = names[resolved_id]
            except (KeyError, IndexError, TypeError) as exc:
                raise InvalidPredictionError(
                    f"Model returned class ID {resolved_id} without a configured class name."
                ) from exc
            records.append(
                {
                    "class_id": resolved_id,
                    "class_name": name,
                    "confidence": confidence,
                    "bbox": coords,
                }
            )
        return records
    except InvalidPredictionError:
        raise
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise InvalidPredictionError(f"Could not extract model predictions: {exc}") from exc


def _annotate(image: Image.Image, detections: tuple[Detection, ...], destination: Path) -> None:
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        annotated = image.copy()
        draw = ImageDraw.Draw(annotated)
        font = ImageFont.load_default()
        for detection in detections:
            if detection.bbox is None:
                continue
            box = detection.bbox
            draw.rectangle((box.x1, box.y1, box.x2, box.y2), outline=(255, 40, 40), width=3)
            label = detection.class_name
            if detection.confidence is not None:
                label += f" {detection.confidence:.2f}"
            left, top, right, bottom = draw.textbbox((box.x1, box.y1), label, font=font)
            draw.rectangle((left, top, right, bottom), fill=(255, 40, 40))
            draw.text((box.x1, box.y1), label, fill="white", font=font)
        annotated.save(destination, format="PNG")
    except (OSError, ValueError) as exc:
        raise AnnotationError(f"Could not save annotated image to {destination}: {exc}") from exc


def detect_road_damage(
    image_path: os.PathLike[str] | str,
    *,
    model_path: os.PathLike[str] | str | None = None,
    annotate: bool = True,
    output_dir: os.PathLike[str] | str | None = None,
    confidence_threshold: float = 0.25,
) -> DetectionResult:
    """Run local YOLO inference on a JPEG/PNG and return validated predictions.

    ``image_path`` is preserved as supplied in ``result.image_path``. The model
    is cached by resolved weight path and runs on CPU unless Ultralytics finds
    a compatible accelerator. ``annotate=False`` avoids writing an output file.
    """
    path = _validate_image_path(image_path)
    image = _load_rgb(path)
    weights = Path(model_path) if model_path is not None else DEFAULT_MODEL_PATH
    weights = weights.expanduser().resolve()
    if not weights.is_file():
        raise ModelWeightsError(
            f"Road-damage weights were not found at {weights}. See the README for download instructions."
        )
    threshold = _validate_confidence_threshold(confidence_threshold)
    try:
        model = _cached_model(str(weights))
    except DetectionError:
        raise
    except Exception as exc:
        raise ModelLoadError(f"Could not load road-damage model at {weights}: {exc}") from exc
    try:
        raw_results = model.predict(
            source=image, conf=threshold, device=_inference_device(), verbose=False
        )
    except DetectionError:
        raise
    except Exception as exc:
        raise InferenceError(f"Road-damage inference failed: {exc}") from exc
    if not isinstance(raw_results, Sequence) or not raw_results:
        raise InvalidPredictionError("Model returned no result object for the image.")
    records = _ultralytics_predictions(raw_results[0])
    detections = _normalize_predictions(records, image.width, image.height)
    annotated_path: Path | None = None
    if annotate:
        destination_dir = Path(output_dir) if output_dir is not None else DEFAULT_OUTPUT_DIR
        annotated_path = destination_dir / f"{path.stem}_annotated.png"
        _annotate(image, detections, annotated_path)
    return DetectionResult(
        image_path=os.fspath(image_path),
        image_width=image.width,
        image_height=image.height,
        detections=detections,
        annotated_image_path=str(annotated_path) if annotated_path else None,
    )
