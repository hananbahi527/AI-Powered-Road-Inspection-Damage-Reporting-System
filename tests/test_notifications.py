"""Tests for the notification layer: quiet, ordered, bilingual, never fatal."""

from __future__ import annotations

import pytest

from app import notifications


def make_settings(channels=None, specialists=None, telegram=None, email=None):
    return {
        "channels": {"dashboard": True, "telegram": False, "email": False, **(channels or {})},
        "specialists": specialists or [],
        "telegram": {"bot_token": "", "chat_ids": [], **(telegram or {})},
        "email": {
            "smtp_host": "smtp.example.com",
            "smtp_port": 587,
            "username": "",
            "password": "",
            "from_address": "",
            **(email or {}),
        },
    }


def make_report(**overrides):
    report = {
        "report_id": "abc-123",
        "image_path": "data/reports/images/road.jpg",
        "detections": [
            {"class_name": "D40-Pothole", "confidence": 0.91, "bbox": {"x1": 1, "y1": 2, "x2": 3, "y2": 4}}
        ],
        "latitude": 30.0444,
        "longitude": 31.2357,
        "timestamp": "2026-12-09T18:00:00+00:00",
        "is_duplicate": False,
    }
    report.update(overrides)
    return report


def by_channel(results):
    return {item["channel"]: item for item in results}


def test_default_settings_only_report_to_the_dashboard():
    states = by_channel(notifications.notify_new_report(make_report(), make_settings()))
    assert states["dashboard"]["status"] == notifications.SENT
    assert states["telegram"]["status"] == notifications.SKIPPED
    assert states["email"]["status"] == notifications.SKIPPED


def test_labels_follow_the_chosen_language():
    english = by_channel(notifications.notify_new_report(make_report(), make_settings(), "en"))
    arabic = by_channel(notifications.notify_new_report(make_report(), make_settings(), "ar"))
    assert english["telegram"]["label"] == "Telegram"
    assert arabic["telegram"]["label"] == "تيليجرام"


def test_telegram_on_but_unconfigured_is_a_note_not_a_crash():
    results = notifications.notify_new_report(
        make_report(), make_settings(channels={"telegram": True})
    )
    assert by_channel(results)["telegram"]["status"] == notifications.NOT_CONFIGURED


def test_telegram_success_is_reported(monkeypatch):
    sent = []
    monkeypatch.setattr(notifications, "_send_telegram", lambda *args: sent.append(args))
    settings = make_settings(
        channels={"telegram": True},
        telegram={"bot_token": "123:abc", "chat_ids": ["111"]},
    )
    results = notifications.notify_new_report(make_report(), settings)
    assert by_channel(results)["telegram"]["status"] == notifications.SENT
    assert len(sent) == 1


def test_telegram_failure_does_not_raise(monkeypatch):
    def boom(*args):
        raise OSError("network is down")

    monkeypatch.setattr(notifications, "_send_telegram", boom)
    settings = make_settings(
        channels={"telegram": True},
        telegram={"bot_token": "123:abc", "chat_ids": ["111"]},
    )
    results = notifications.notify_new_report(make_report(), settings)
    telegram = by_channel(results)["telegram"]
    assert telegram["status"] == notifications.FAILED
    assert "network is down" in telegram["detail"]
    assert by_channel(results)["dashboard"]["status"] == notifications.SENT


def test_email_on_but_missing_credentials_is_a_note():
    settings = make_settings(
        channels={"email": True},
        specialists=[{"name": "team", "email": "team@example.com"}],
    )
    assert (
        by_channel(notifications.notify_new_report(make_report(), settings))["email"]["status"]
        == notifications.NOT_CONFIGURED
    )


def test_email_success_goes_to_every_specialist(monkeypatch):
    sent = []
    monkeypatch.setattr(notifications, "_send_email", lambda *args: sent.append(args))
    settings = make_settings(
        channels={"email": True},
        specialists=[{"email": "a@example.com"}, {"email": "b@example.com"}],
        email={"username": "matab@example.com", "password": "pw", "from_address": "matab@example.com"},
    )
    results = notifications.notify_new_report(make_report(), settings)
    assert by_channel(results)["email"]["status"] == notifications.SENT
    assert len(sent) == 2


def test_email_failure_does_not_raise(monkeypatch):
    def boom(*args):
        raise RuntimeError("SMTP auth failed")

    monkeypatch.setattr(notifications, "_send_email", boom)
    settings = make_settings(
        channels={"email": True},
        specialists=[{"email": "a@example.com"}],
        email={"username": "matab@example.com", "password": "pw"},
    )
    email = by_channel(notifications.notify_new_report(make_report(), settings))["email"]
    assert email["status"] == notifications.FAILED
    assert "SMTP auth failed" in email["detail"]


def test_a_broken_settings_dict_still_returns_results():
    results = notifications.notify_new_report(make_report(), {"channels": {}})
    assert results
    assert results[0]["channel"] == "dashboard"


def test_message_names_the_report_and_the_location_in_english():
    text = notifications.build_message(make_report(), "en")
    assert "abc-123" in text
    assert "Potholes" in text
    assert "91%" in text
    assert "30.04440, 31.23570" in text
    assert "https://www.google.com/maps?q=30.044400,31.235700" in text
    assert "New Matab report" in text


def test_message_is_written_in_arabic_when_asked():
    text = notifications.build_message(make_report(), "ar")
    assert "بلاغ جديد على مطب" in text
    assert "أنواع الضرر" in text
    assert "حفر" in text


@pytest.mark.parametrize("lang,needle", [("en", "human review"), ("ar", "مراجعة")])
def test_message_warns_about_a_possible_duplicate(lang, needle):
    assert needle in notifications.build_message(make_report(is_duplicate=True), lang)
