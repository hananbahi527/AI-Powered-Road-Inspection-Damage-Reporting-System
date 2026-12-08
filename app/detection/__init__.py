"""Road damage detection API."""

from app.detection.detector import (
    AnnotationError,
    BoundingBox,
    Detection,
    DetectionError,
    DetectionResult,
    ImageInputError,
    InferenceError,
    InvalidPredictionError,
    ModelLoadError,
    ModelWeightsError,
    detect_road_damage,
)

__all__ = [
    "AnnotationError",
    "BoundingBox",
    "Detection",
    "DetectionError",
    "DetectionResult",
    "ImageInputError",
    "InferenceError",
    "InvalidPredictionError",
    "ModelLoadError",
    "ModelWeightsError",
    "detect_road_damage",
]
