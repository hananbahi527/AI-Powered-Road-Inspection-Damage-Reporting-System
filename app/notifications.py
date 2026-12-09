"""Notify specialists about a saved report.

Order matters: the report is already saved before this module runs, and a
notification that fails is a quiet note, never an error page. Nothing here
raises: every channel returns a result describing what happened.

Channels come from config.py. The dashboard channel needs no setup (a saved
report simply appears on the specialists' map). Telegram and email are off by
default and are only attempted when switched on and fully configured.

Text comes from app/i18n.py in the language the app is currently showing, so a
demo in English sends English notifications.
"""

from __future__ import annotations

import smtplib
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any, Mapping

import config
from app.i18n import DEFAULT_LANGUAGE, t
from app.reporting import logic

SENT = "sent"
SKIPPED = "skipped"
NOT_CONFIGURED = "not_configured"
FAILED = "failed"


def _labels(report: Mapping[str, Any], lang: str) -> str:
    labels = logic.damage_labels(logic.parse_detections(report.get("detections")))
    return ", ".join(labels) if labels else t("common.unknown_damage", lang)


def _maps_link(latitude: float, longitude: float) -> str:
    return f"https://www.google.com/maps?q={latitude:.6f},{longitude:.6f}"


def build_message(report: Mapping[str, Any], lang: str = DEFAULT_LANGUAGE) -> str:
    """Plain-text notification body, readable in Telegram and in an inbox."""
    try:
        latitude = float(report.get("latitude"))
        longitude = float(report.get("longitude"))
        location = f"{latitude:.5f}, {longitude:.5f}"
        link = _maps_link(latitude, longitude)
    except (TypeError, ValueError):
        location = "—"
        link = ""
    lines = [
        t("notify.msg_title", lang, id=report.get("report_id")),
        t("notify.msg_type", lang, labels=_labels(report, lang)),
        t("notify.msg_location", lang, location=location),
    ]
    if link:
        lines.append(link)
    lines.append(t("notify.msg_time", lang, time=logic.format_local_time(report.get("timestamp"))))
    if report.get("is_duplicate"):
        lines.append(t("notify.msg_duplicate", lang))
    return "\n".join(lines)


def _result(channel: str, label: str, status: str, detail: str) -> dict[str, str]:
    return {"channel": channel, "label": label, "status": status, "detail": detail}


def _send_telegram(token: str, chat_id: str, text: str, timeout: float) -> None:
    payload = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "disable_web_page_preview": "false"}
    ).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=payload
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"telegram answered HTTP {response.status}")


def _send_email(
    email: Mapping[str, Any], recipient: str, subject: str, text: str, timeout: float
) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = email.get("from_address") or email.get("username")
    message["To"] = recipient
    message.set_content(text)
    port = int(email.get("smtp_port") or 587)
    with smtplib.SMTP(email["smtp_host"], port, timeout=timeout) as server:
        server.ehlo()
        if port != 25:
            server.starttls()
            server.ehlo()
        server.login(email["username"], email["password"])
        server.send_message(message)


def notify_new_report(
    report: Mapping[str, Any],
    current: Mapping[str, Any] | None = None,
    lang: str = DEFAULT_LANGUAGE,
    timeout: float = 10.0,
) -> list[dict[str, str]]:
    """Try every configured channel. Returns one result per channel, never raises."""
    dashboard_label = t("channel.dashboard", lang)
    telegram_label = t("channel.telegram", lang)
    email_label = t("channel.email", lang)
    try:
        current = current or config.settings()
        states = {
            state["channel"]: state for state in config.channel_states(dict(current))
        }
        text = build_message(report, lang)
        results: list[dict[str, str]] = [
            _result(
                "dashboard",
                dashboard_label,
                SENT,
                t("notify.dashboard_detail", lang),
            )
        ]

        telegram_state = states.get("telegram", {})
        if not telegram_state.get("on"):
            results.append(
                _result("telegram", telegram_label, SKIPPED, t("notify.off", lang))
            )
        elif not telegram_state.get("ready"):
            results.append(
                _result(
                    "telegram",
                    telegram_label,
                    NOT_CONFIGURED,
                    t(telegram_state.get("problem_key", "channel.problem.off"), lang),
                )
            )
        else:
            telegram = current["telegram"]
            chat_ids = list(telegram.get("chat_ids") or []) or [
                item.get("telegram_chat_id")
                for item in current["specialists"]
                if item.get("telegram_chat_id")
            ]
            sent, problems = 0, []
            for chat_id in chat_ids:
                try:
                    _send_telegram(str(telegram["bot_token"]), str(chat_id), text, timeout)
                    sent += 1
                except Exception as exc:  # a channel must never break the page
                    problems.append(f"{chat_id}: {str(exc)[:120]}")
            if sent and not problems:
                results.append(
                    _result(
                        "telegram",
                        telegram_label,
                        SENT,
                        t("notify.sent_chats", lang, count=sent),
                    )
                )
            elif sent:
                results.append(
                    _result(
                        "telegram",
                        telegram_label,
                        SENT,
                        t(
                            "notify.sent_chats_partial",
                            lang,
                            count=sent,
                            problems="; ".join(problems),
                        ),
                    )
                )
            else:
                results.append(
                    _result(
                        "telegram",
                        telegram_label,
                        FAILED,
                        "; ".join(problems) or t("notify.no_chat", lang),
                    )
                )

        email_state = states.get("email", {})
        if not email_state.get("on"):
            results.append(_result("email", email_label, SKIPPED, t("notify.off", lang)))
        elif not email_state.get("ready"):
            results.append(
                _result(
                    "email",
                    email_label,
                    NOT_CONFIGURED,
                    t(email_state.get("problem_key", "channel.problem.off"), lang),
                )
            )
        else:
            email = current["email"]
            recipients = [
                item.get("email") for item in current["specialists"] if item.get("email")
            ]
            subject = t("notify.msg_title", lang, id=report.get("report_id"))
            sent, problems = 0, []
            for recipient in recipients:
                try:
                    _send_email(email, str(recipient), subject, text, timeout)
                    sent += 1
                except Exception as exc:  # a channel must never break the page
                    problems.append(f"{recipient}: {str(exc)[:120]}")
            if sent and not problems:
                results.append(
                    _result(
                        "email",
                        email_label,
                        SENT,
                        t("notify.sent_recipients", lang, count=sent),
                    )
                )
            elif sent:
                results.append(
                    _result(
                        "email",
                        email_label,
                        SENT,
                        t(
                            "notify.sent_recipients_partial",
                            lang,
                            count=sent,
                            problems="; ".join(problems),
                        ),
                    )
                )
            else:
                results.append(
                    _result(
                        "email",
                        email_label,
                        FAILED,
                        "; ".join(problems) or t("notify.no_recipient", lang),
                    )
                )

        return results
    except Exception as exc:  # last line of defence: never fail the save flow
        return [
            _result("dashboard", dashboard_label, SENT, t("notify.dashboard_detail", lang)),
            _result(
                "notifications",
                t("notify.unexpected_label", lang),
                FAILED,
                t("notify.unexpected", lang, problem=str(exc)[:160]),
            ),
        ]
