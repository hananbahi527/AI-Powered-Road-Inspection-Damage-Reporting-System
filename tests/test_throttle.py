"""The spam limit: who is counted, how the window slides, and what it never does."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from app.reporting import spam_guard, throttle  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]


def store(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "throttle.json"
    monkeypatch.setenv("MATAB_THROTTLE_PATH", str(path))
    return path


# --- the device key -------------------------------------------------------
def test_the_key_is_stable_and_never_holds_the_address():
    first = throttle.device_key("41.32.1.7", "Mozilla/5.0")
    again = throttle.device_key("41.32.1.7", "Mozilla/5.0")

    assert first == again
    assert len(first) == 16
    assert "41.32" not in first


def test_a_different_device_or_browser_is_a_different_key():
    assert throttle.device_key("41.32.1.7", "A") != throttle.device_key("41.32.1.8", "A")
    assert throttle.device_key("41.32.1.7", "A") != throttle.device_key("41.32.1.7", "B")


def test_a_request_with_no_headers_still_gets_a_key():
    assert throttle.device_key("", "") == throttle.device_key(None, None)


# --- the window -----------------------------------------------------------
def test_reports_under_the_limit_are_allowed(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    key = "device"

    for index in range(3):
        decision = throttle.check(key, limit=3, window_minutes=10, path=path, now=1000 + index)
        assert decision.allowed is True
        throttle.record(key, window_minutes=10, path=path, now=1000 + index)


def test_the_report_that_reaches_the_limit_is_the_last_one_through(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    key = "device"

    for index in range(2):
        throttle.record(key, window_minutes=10, path=path, now=1000 + index)

    decision = throttle.check(key, limit=2, window_minutes=10, path=path, now=1005)

    assert decision.allowed is False
    assert decision.used == 2
    assert decision.status == throttle.BLOCKED
    # the oldest send was at 1000 and the window is ten minutes, so the wait is
    # the 595 seconds left before that one ages out at 1600
    assert 590 <= decision.retry_after_seconds <= 600


def test_the_window_slides_so_waiting_really_does_let_you_back_in(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    key = "device"
    throttle.record(key, window_minutes=10, path=path, now=1000)
    throttle.record(key, window_minutes=10, path=path, now=1001)

    assert throttle.check(key, limit=2, window_minutes=10, path=path, now=1100).allowed is False
    # ten minutes after the first one, only the second is still in the window
    assert throttle.check(key, limit=2, window_minutes=10, path=path, now=1610).allowed is True


def test_one_device_hitting_the_limit_does_not_block_another(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    throttle.record("phone-a", window_minutes=10, path=path, now=1000)

    assert throttle.check("phone-b", limit=1, window_minutes=10, path=path, now=1001).allowed is True


def test_old_devices_are_forgotten_so_the_file_cannot_grow_forever(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    throttle.record("old", window_minutes=10, path=path, now=1000)

    throttle.record("new", window_minutes=10, path=path, now=1000 + 3600)

    import json

    counts = json.loads(path.read_text("utf-8"))
    assert list(counts) == ["new"]


# --- the promise about content -------------------------------------------
def test_the_count_never_looks_at_what_was_reported(tmp_path, monkeypatch):
    """Two reports from one device both count: a repeat and a new one alike."""
    path = store(tmp_path, monkeypatch)
    key = "device"

    throttle.record(key, window_minutes=10, path=path, now=1000)  # a pothole
    throttle.record(key, window_minutes=10, path=path, now=1001)  # another pothole

    assert throttle.check(key, limit=2, window_minutes=10, path=path, now=1002).used == 2


# --- the settings ---------------------------------------------------------
def test_the_limit_and_window_can_be_set_from_the_environment(monkeypatch):
    monkeypatch.setenv("MATAB_REPORT_LIMIT", "4")
    monkeypatch.setenv("MATAB_REPORT_WINDOW_MINUTES", "2.5")

    assert throttle.limit_from_env() == 4
    assert throttle.window_from_env() == 2.5


def test_a_silly_setting_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv("MATAB_REPORT_LIMIT", "lots")
    monkeypatch.setenv("MATAB_REPORT_WINDOW_MINUTES", "-3")

    assert throttle.limit_from_env() == throttle.DEFAULT_LIMIT
    assert throttle.window_from_env() == throttle.DEFAULT_WINDOW_MINUTES


def test_a_missing_or_broken_file_counts_as_nothing_yet(tmp_path, monkeypatch):
    path = tmp_path / "throttle.json"
    path.write_text("{not json", encoding="utf-8")

    assert throttle.check("device", limit=1, window_minutes=10, path=path, now=1000).allowed is True


def test_reset_forgets_everything(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    throttle.record("device", window_minutes=10, path=path, now=1000)

    throttle.reset(path)

    assert throttle.check("device", limit=1, window_minutes=10, path=path, now=1001).allowed is True


# --- the page's own guard -------------------------------------------------
HARNESS = '''
import sys
sys.path.insert(0, {root!r})
import streamlit as st
from app.reporting import spam_guard

lang = st.session_state.get("lang", "en")
blocked = spam_guard.blocked(lang)
st.write("BLOCKED" if blocked else "ALLOWED")
'''


def guard_app(tmp_path, lang: str = "en") -> AppTest:
    script = tmp_path / "guard_harness.py"
    script.write_text(HARNESS.format(root=str(REPO_ROOT)), encoding="utf-8")
    app = AppTest.from_file(str(script), default_timeout=30)
    app.session_state["lang"] = lang
    app.run()
    return app


def test_the_guard_lets_a_report_through_when_the_device_is_under_the_limit(
    tmp_path, monkeypatch
):
    store(tmp_path, monkeypatch)
    monkeypatch.setenv("MATAB_REPORT_LIMIT", "2")

    app = guard_app(tmp_path)

    assert not app.exception
    assert "ALLOWED" in " ".join(str(item.value) for item in app.markdown)


def test_the_guard_says_why_and_for_how_long_when_the_device_is_over(
    tmp_path, monkeypatch
):
    path = store(tmp_path, monkeypatch)
    monkeypatch.setenv("MATAB_REPORT_LIMIT", "1")
    throttle.record(spam_guard.device_key(), window_minutes=10, path=path)

    app = guard_app(tmp_path)

    assert not app.exception
    assert "BLOCKED" in " ".join(str(item.value) for item in app.markdown)
    assert any("Too many reports" in str(item.value) for item in app.error)


def test_the_blocked_message_is_in_the_page_language(tmp_path, monkeypatch):
    path = store(tmp_path, monkeypatch)
    monkeypatch.setenv("MATAB_REPORT_LIMIT", "1")
    throttle.record(spam_guard.device_key(), window_minutes=10, path=path)

    app = guard_app(tmp_path, lang="ar")

    assert not app.exception
    assert any("بلاغات كتير" in str(item.value) for item in app.error)
