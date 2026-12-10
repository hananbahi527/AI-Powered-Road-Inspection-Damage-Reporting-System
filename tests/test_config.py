"""Tests for config.py: safe defaults, channel readiness, and its string keys."""

from __future__ import annotations

import config
from app import i18n


def states_by_channel(monkeypatch=None):
    return {state["channel"]: state for state in config.channel_states(config.settings())}


def test_defaults_are_dashboard_only(monkeypatch):
    for name in ("telegram", "email", "dashboard"):
        monkeypatch.delenv(f"MATAB_CHANNEL_{name.upper()}", raising=False)
    current = config.settings()
    assert current["channels"] == {"dashboard": True, "telegram": False, "email": False}
    assert [person["email"] for person in current["specialists"]] == [
        "specialist.one@example.com",
        "specialist.two@example.com",
    ]
    assert current["telegram"]["bot_token"] == ""
    assert current["email"]["password"] == ""


def test_dashboard_is_always_ready_and_never_off(monkeypatch):
    monkeypatch.setenv("MATAB_CHANNEL_DASHBOARD", "0")
    states = states_by_channel()
    assert states["dashboard"]["on"] is True
    assert states["dashboard"]["ready"] is True
    assert states["telegram"]["on"] is False
    assert states["telegram"]["problem_key"] == "channel.problem.off"
    assert states["email"]["problem_key"] == "channel.problem.off"


def test_telegram_switched_on_without_a_token_is_not_ready(monkeypatch):
    monkeypatch.setenv("MATAB_CHANNEL_TELEGRAM", "1")
    monkeypatch.delenv("MATAB_TELEGRAM_BOT_TOKEN", raising=False)
    state = states_by_channel()["telegram"]
    assert state["on"] is True
    assert state["ready"] is False
    assert state["problem_key"] == "channel.problem.missing_token"


def test_telegram_with_a_token_but_no_chat_is_not_ready(monkeypatch):
    monkeypatch.setenv("MATAB_CHANNEL_TELEGRAM", "1")
    monkeypatch.setenv("MATAB_TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.delenv("MATAB_TELEGRAM_CHAT_IDS", raising=False)
    state = states_by_channel()["telegram"]
    assert state["ready"] is False
    assert state["problem_key"] == "channel.problem.missing_chat"


def test_telegram_ready_with_token_and_chat_ids(monkeypatch):
    monkeypatch.setenv("MATAB_CHANNEL_TELEGRAM", "1")
    monkeypatch.setenv("MATAB_TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("MATAB_TELEGRAM_CHAT_IDS", "111,222")
    current = config.settings()
    assert current["telegram"]["chat_ids"] == ["111", "222"]
    assert states_by_channel()["telegram"]["ready"] is True


def test_email_switched_on_without_credentials_is_not_ready(monkeypatch):
    monkeypatch.setenv("MATAB_CHANNEL_EMAIL", "1")
    monkeypatch.delenv("MATAB_SMTP_PASSWORD", raising=False)
    state = states_by_channel()["email"]
    assert state["on"] is True
    assert state["ready"] is False
    assert state["problem_key"] == "channel.problem.missing_smtp"


def test_email_ready_needs_a_specialist_address(monkeypatch):
    monkeypatch.setenv("MATAB_CHANNEL_EMAIL", "1")
    monkeypatch.setenv("MATAB_SMTP_USER", "matab@example.com")
    monkeypatch.setenv("MATAB_SMTP_PASSWORD", "app-password")
    # The repo ships placeholder contacts, so clear them to exercise this path.
    monkeypatch.setattr(config, "SPECIALISTS", [])
    state = states_by_channel()["email"]
    assert state["ready"] is False
    assert state["problem_key"] == "channel.problem.missing_recipient"


def test_every_channel_key_exists_in_both_languages():
    """The UI renders these keys, so they must be translated."""
    for state in config.channel_states(config.settings()):
        assert i18n.t(state["label_key"], "en") != state["label_key"]
        assert i18n.t(state["label_key"], "ar") != state["label_key"]
        assert i18n.t(state["problem_key"], "en") != state["problem_key"]
        assert i18n.t(state["problem_key"], "ar") != state["problem_key"]
