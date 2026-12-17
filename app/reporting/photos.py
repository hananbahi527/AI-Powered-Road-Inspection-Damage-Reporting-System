"""Photo handling for the specialists' view: store small, show annotated.

Two jobs, both pure functions over bytes so they work the same whether the
photo came from a local file or out of the database:

* ``prepare_photo`` shrinks a phone photo before it is stored. A 3 MB photo
  becomes roughly 200-400 KB, which is what makes a free 1 GB database hold
  thousands of reports instead of a few hundred.
* ``annotate_photo`` draws the detector's boxes on the stored photo. The
  annotated copy used to be a file written at upload time; drawing it on
  demand means the boxes are still there after a restart, and the specialists
  see them on the report page instead of the citizen.
"""

from __future__ import annotations

import base64
import io
from typing import Any, Mapping, Sequence

# One colour per damage family, muted enough for the dark dashboard.
FAMILY_COLORS = {
    "D40": (198, 96, 76),
    "D20": (206, 148, 66),
    "D10": (128, 164, 98),
    "D00": (110, 144, 184),
}
DEFAULT_COLOR = (158, 158, 158)

STORED_MAX_SIDE = 1600
STORED_QUALITY = 85
ANNOTATED_MAX_SIDE = 1400


def _open(data: bytes):
    from PIL import Image

    image = Image.open(io.BytesIO(data))
    image.load()
    return image.convert("RGB")


def _fit(image, max_side: int):
    if max(image.size) <= max_side:
        return image
    ratio = max_side / float(max(image.size))
    size = (max(1, int(image.width * ratio)), max(1, int(image.height * ratio)))
    return image.resize(size)


def prepare_photo(
    data: bytes,
    *,
    max_side: int = STORED_MAX_SIDE,
    quality: int = STORED_QUALITY,
) -> tuple[bytes, str]:
    """Shrink a photo for storage. Returns (bytes, mime); JPEG unless it is tiny."""
    image = _fit(_open(data), max_side)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue(), "image/jpeg"


def annotate_photo(
    data: bytes,
    detections: Sequence[Mapping[str, Any]] | None,
    *,
    image_width: int | None = None,
    image_height: int | None = None,
    max_side: int = ANNOTATED_MAX_SIDE,
) -> bytes:
    """Draw one box per detection. Returns PNG bytes.

    Boxes are in the original photo's pixels, so they are scaled to whatever
    size the image is shown at. A box outside the photo is clamped rather than
    dropped: a wrong box is still information for the specialist.
    """
    from PIL import ImageDraw

    image = _fit(_open(data), max_side)
    scale_x = image.width / float(image_width) if image_width else 1.0
    scale_y = image.height / float(image_height) if image_height else 1.0
    draw = ImageDraw.Draw(image)
    width = max(2, int(round(min(image.size) / 220)))

    for detection in detections or []:
        if not isinstance(detection, Mapping):
            continue
        box = detection.get("bbox") or {}
        try:
            x1 = float(box["x1"]) * scale_x
            y1 = float(box["y1"]) * scale_y
            x2 = float(box["x2"]) * scale_x
            y2 = float(box["y2"]) * scale_y
        except (KeyError, TypeError, ValueError):
            continue
        left, right = sorted((max(0.0, x1), min(float(image.width), x2)))
        top, bottom = sorted((max(0.0, y1), min(float(image.height), y2)))
        if right <= left or bottom <= top:
            continue
        family = _family(detection)
        colour = FAMILY_COLORS.get(family, DEFAULT_COLOR)
        draw.rectangle([left, top, right, bottom], outline=colour, width=width)
        label = str(detection.get("class_name") or family or "")
        confidence = detection.get("confidence")
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
            label = f"{label} {float(confidence) * 100:.0f}%"
        if label.strip():
            _draw_label(draw, label.strip(), left, top, colour)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _family(detection: Mapping[str, Any]) -> str | None:
    name = str(detection.get("class_name") or detection.get("class") or "").upper()
    for key in FAMILY_COLORS:
        if name.startswith(key):
            return key
    return None


def _draw_label(draw, text: str, left: float, top: float, colour) -> None:
    """A filled tag above the box, kept inside the photo."""
    try:
        box = draw.textbbox((0, 0), text)
        text_width, text_height = box[2] - box[0], box[3] - box[1]
    except Exception:
        text_width, text_height = 8 * len(text), 11
    pad = 3
    x = max(0.0, left)
    y = top - text_height - 2 * pad
    if y < 0:
        y = top + 1
    draw.rectangle(
        [x, y, x + text_width + 2 * pad, y + text_height + 2 * pad],
        fill=colour,
    )
    draw.text((x + pad, y + pad), text, fill=(24, 24, 28))


def thumbnail_data_uri(data: bytes | None, width: int = 180) -> str | None:
    """Small inline JPEG for a map popup; None when there is no photo."""
    if not data:
        return None
    try:
        image = _open(data)
        ratio = width / float(image.width)
        image = image.resize((width, max(1, int(image.height * ratio))))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return None
