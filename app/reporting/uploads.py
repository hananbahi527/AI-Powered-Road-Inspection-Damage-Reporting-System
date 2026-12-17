"""The uploaded photo on its way into the database: one size limit, one folder.

The citizen's photo has to be a file before the detector can read it, so it is
written into a temp folder first. That folder used to be left behind for every
photo ever uploaded, and on Streamlit Community Cloud the container disk fills
up that way. Everything about that folder's life lives here, so the rules are
in one place and testable without Streamlit:

* a photo over ``MAX_UPLOAD_BYTES`` is refused before anything is processed;
* the folder is removed once the photo's bytes are safely in the database, and
  when detection fails on it;
* a new upload removes the folder the previous photo was written to.

A refused or failed upload never leaves the folder behind, so the app's disk
use does not grow with the number of photos people send.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

# 20 MB per photo: generous for a phone camera, small enough that the app never
# holds an unbounded upload in memory or in the database.
MAX_UPLOAD_MB = 20
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

TEMP_PREFIX = "matab-upload-"


def upload_size(uploaded) -> int:
    """Bytes in an uploaded file, whichever way the runtime exposes them."""
    size = getattr(uploaded, "size", None)
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    return len(uploaded.getvalue())


def too_large(uploaded, limit: int = MAX_UPLOAD_BYTES) -> bool:
    """True when the upload is over the limit and must be refused."""
    return upload_size(uploaded) > limit


def new_temp_dir() -> Path:
    """A fresh temp folder for one upload."""
    return Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))


def discard(path) -> None:
    """Remove a temp folder. A folder that is already gone is not an error."""
    if not path:
        return
    shutil.rmtree(str(path), ignore_errors=True)
