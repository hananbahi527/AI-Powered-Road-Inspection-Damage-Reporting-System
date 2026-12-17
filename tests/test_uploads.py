"""The upload limit and the temp folder one photo lives in.

Pure functions, no Streamlit: the app calls these, the tests check them here.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.reporting import uploads


class FakeUpload:
    """The two things a Streamlit UploadedFile offers for its size."""

    def __init__(self, data: bytes, *, with_size: bool = True):
        self._data = data
        if with_size:
            self.size = len(data)
        else:
            self.size = None

    def getvalue(self) -> bytes:
        return self._data


def test_a_photo_under_the_limit_is_accepted():
    assert uploads.too_large(FakeUpload(b"x" * 1024)) is False


def test_a_photo_exactly_at_the_limit_is_accepted():
    assert uploads.MAX_UPLOAD_MB == 20
    at_limit = FakeUpload(b"x" * uploads.MAX_UPLOAD_BYTES)
    assert uploads.too_large(at_limit) is False


def test_a_photo_one_byte_over_the_limit_is_refused():
    over = FakeUpload(b"x" * (uploads.MAX_UPLOAD_BYTES + 1))
    assert uploads.too_large(over) is True


def test_the_size_falls_back_to_the_bytes_when_the_runtime_has_no_size():
    small = FakeUpload(b"x" * 10, with_size=False)
    assert uploads.upload_size(small) == 10
    big = FakeUpload(b"x" * (uploads.MAX_UPLOAD_BYTES + 1), with_size=False)
    assert uploads.too_large(big) is True


def test_the_limit_can_be_lowered_for_a_caller():
    assert uploads.too_large(FakeUpload(b"x" * 100), limit=99) is True


def test_a_temp_folder_is_created_under_the_system_temp_dir():
    folder = uploads.new_temp_dir()
    try:
        assert folder.is_dir()
        assert folder.name.startswith(uploads.TEMP_PREFIX)
        assert Path(tempfile.gettempdir()) in folder.parents
    finally:
        uploads.discard(folder)


def test_discarding_removes_the_folder_and_its_file():
    folder = uploads.new_temp_dir()
    (folder / "upload.jpg").write_bytes(b"photo")
    uploads.discard(folder)
    assert not folder.exists()


def test_discarding_twice_is_not_an_error():
    folder = uploads.new_temp_dir()
    uploads.discard(folder)
    uploads.discard(folder)
    assert not folder.exists()


def test_discarding_nothing_does_nothing():
    uploads.discard(None)
    uploads.discard("")
