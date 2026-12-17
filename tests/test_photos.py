"""Photo handling: store small, draw the boxes on demand, thumbnail for a popup."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.reporting.photos import annotate_photo, prepare_photo, thumbnail_data_uri


def photo_bytes(size=(2400, 1600), colour=(90, 90, 90)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def test_a_phone_photo_is_shrunk_for_storage():
    original = photo_bytes()
    stored, mime = prepare_photo(original)
    assert mime == "image/jpeg"
    assert len(stored) < len(original)
    with Image.open(io.BytesIO(stored)) as image:
        assert max(image.size) <= 1600


def test_a_small_photo_keeps_its_size():
    small = photo_bytes(size=(800, 600))
    stored, _ = prepare_photo(small)
    with Image.open(io.BytesIO(stored)) as image:
        assert image.size == (800, 600)


def test_the_boxes_are_drawn_on_the_photo():
    stored, _ = prepare_photo(photo_bytes())
    with Image.open(io.BytesIO(stored)) as image:
        width, height = image.size
    png = annotate_photo(
        stored,
        [{"class_name": "D40-Pothole", "confidence": 0.9,
          "bbox": {"x1": 20, "y1": 20, "x2": 200, "y2": 160}}],
        image_width=2400,
        image_height=1600,
    )
    with Image.open(io.BytesIO(png)) as image:
        assert image.format == "PNG"
        # the box colour appears where the box is, not where it is not
        edge = image.getpixel((int(20 * width / 2400) + 1, int(20 * height / 1600) + 1))
        middle = image.getpixel((width // 2, height // 2))
    assert edge != middle


def test_annotating_without_detections_still_returns_a_photo():
    stored, _ = prepare_photo(photo_bytes())
    png = annotate_photo(stored, [])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_a_broken_box_is_skipped_not_fatal():
    stored, _ = prepare_photo(photo_bytes(size=(400, 300)))
    png = annotate_photo(stored, [{"bbox": {"x1": "no"}}, {"class_name": "D00"}])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_the_popup_thumbnail_is_an_inline_image():
    stored, _ = prepare_photo(photo_bytes(size=(600, 400)))
    uri = thumbnail_data_uri(stored, width=120)
    assert uri.startswith("data:image/jpeg;base64,")


def test_no_photo_means_no_thumbnail():
    assert thumbnail_data_uri(None) is None
    assert thumbnail_data_uri(b"not an image") is None


def test_a_photo_that_is_not_an_image_raises_for_the_caller_to_handle():
    with pytest.raises(Exception):
        prepare_photo(b"not an image")
