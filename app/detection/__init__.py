"""Road damage detection API."""

from app.detection.detector import (
    AnnotationError,
    BoundingBox,
    Detection,
    DetectionConfigurationError,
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
    "DetectionConfigurationError",
    "DetectionError",
    "DetectionResult",
    "ImageInputError",
    "InferenceError",
    "InvalidPredictionError",
    "ModelLoadError",
    "ModelWeightsError",
    "detect_road_damage",
]
