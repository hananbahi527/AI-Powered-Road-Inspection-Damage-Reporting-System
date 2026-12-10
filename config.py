"""Settings for the Matab dashboard: who hears about a new report, and how.

Everything in this file is safe to commit: names, switches, and an SMTP host
name. Credentials (a Telegram bot token, an email app password) do NOT belong
here. They go in ``.streamlit/secrets.toml`` (copy the example file next to
this one), in the Streamlit Cloud app's "Secrets" box, or in environment
variables. ``.streamlit/secrets.toml`` is gitignored.

The app works with everything left at its default: the dashboard channel only,
no contacts, no credentials.

Three places are read, later wins:
  1. the defaults in this file
  2. .streamlit/secrets.toml / Streamlit Cloud secrets
  3. environment variables (MATAB_...)

Channels
  dashboard  Always on and always works. A saved report appears on the
             specialists' map page. Nothing to configure.
  telegram   Off by default. Needs a bot token and at least one chat id.
  email      Off by default. Needs an SMTP host, a username, an app password,
             and at least one specialist with an email address.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

# --- Who gets notified ---------------------------------------------------
# Add the people or teams who should hear about a new report. Leave the list
# empty to keep the dashboard as the only destination. Real addresses belong
# in .streamlit/secrets.toml, not in this public file.
#
# Example:
# SPECIALISTS = [
#     {"name": "إدارة الطرق - أسيوط", "email": "roads@example.gov.eg", "telegram_chat_id": ""},
#     {"name": "فريق الصيانة", "email": "", "telegram_chat_id": "123456789"},
# ]
# Demo placeholders only: no real people, no real addresses. Replace these with the
# team's addresses after the submission, or set them in Manage app > Settings > Secrets
# with a [[specialists]] block, which wins over this list.
SPECIALISTS: list[dict[str, str]] = [
    {
        "name": "Specialist one (placeholder)",
        "email": "specialist.one@example.com",
        "telegram_chat_id": "",
    },
    {
        "name": "Specialist two (placeholder)",
        "email": "specialist.two@example.com",
        "telegram_chat_id": "",
    },
]

# --- Which channels are on ----------------------------------------------
CHANNELS: dict[str, bool] = {
    "dashboard": True,  # keep this on: it is the map the specialists look at
    "telegram": False,
    "email": False,
}

# --- Telegram (only used when CHANNELS["telegram"] is True) --------------
TELEGRAM: dict[str, Any] = {
    "bot_token": "",  # from @BotFather; put the real one in secrets.toml
    "chat_ids": [],  # chat ids to message; leave empty to use the specialists' ids
}

# --- Email (only used when CHANNELS["email"] is True) -------------------
EMAIL: dict[str, Any] = {
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 587,
    "username": "",  # the mailbox that sends, e.g. matab.reports@gmail.com
    "password": "",  # an app password, never the account password
    "from_address": "",  # defaults to username
}

SECRETS_PATH = Path(".streamlit") / "secrets.toml"


def _read_secrets_file() -> dict[str, Any]:
    """Read .streamlit/secrets.toml without requiring Streamlit or Python 3.11."""
    try:
        import streamlit as st  # type: ignore

        secrets = st.secrets
        if secrets:
            return {key: secrets[key] for key in secrets}
    except Exception:
        pass
    try:
        import tomllib  # Python 3.11+
    except ModuleNotFoundError:
        return {}
    try:
        with open(SECRETS_PATH, "rb") as handle:
            return tomllib.load(handle)
    except (OSError, ValueError):
        return {}


def _env_bool(name: str) -> bool | None:
    value = os.environ.get(name)
    if value is None:
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str) -> list[str] | None:
    value = os.environ.get(name)
    if value is None:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def settings() -> dict[str, Any]:
    """Merged settings: defaults from this file, then secrets, then env vars."""
    secrets = _read_secrets_file()

    channels = dict(CHANNELS)
    secret_channels = secrets.get("channels") or {}
    if isinstance(secret_channels, dict):
        for name in channels:
            if name in secret_channels:
                channels[name] = bool(secret_channels[name])
    for name in list(channels):
        override = _env_bool(f"MATAB_CHANNEL_{name.upper()}")
        if override is not None:
            channels[name] = override
    channels["dashboard"] = True  # the map is never switched off

    specialists = [dict(item) for item in SPECIALISTS if isinstance(item, dict)]
    secret_specialists = secrets.get("specialists")
    if isinstance(secret_specialists, list) and secret_specialists:
        specialists = [dict(item) for item in secret_specialists if isinstance(item, dict)]

    telegram = dict(TELEGRAM)
    secret_telegram = secrets.get("telegram") or {}
    if isinstance(secret_telegram, dict):
        telegram.update({k: v for k, v in secret_telegram.items() if k in telegram})
    telegram["bot_token"] = os.environ.get("MATAB_TELEGRAM_BOT_TOKEN") or telegram.get("bot_token") or ""
    env_chats = _env_list("MATAB_TELEGRAM_CHAT_IDS")
    if env_chats is not None:
        telegram["chat_ids"] = env_chats
    telegram["chat_ids"] = [str(item) for item in (telegram.get("chat_ids") or []) if str(item).strip()]

    email = dict(EMAIL)
    secret_email = secrets.get("email") or {}
    if isinstance(secret_email, dict):
        email.update({k: v for k, v in secret_email.items() if k in email})
    for key, env_name in (
        ("smtp_host", "MATAB_SMTP_HOST"),
        ("username", "MATAB_SMTP_USER"),
        ("password", "MATAB_SMTP_PASSWORD"),
        ("from_address", "MATAB_SMTP_FROM"),
    ):
        email[key] = os.environ.get(env_name) or email.get(key) or ""
    env_port = os.environ.get("MATAB_SMTP_PORT")
    if env_port:
        try:
            email["smtp_port"] = int(env_port)
        except ValueError:
            pass
    if not email.get("from_address"):
        email["from_address"] = email.get("username", "")

    return {
        "channels": channels,
        "specialists": specialists,
        "telegram": telegram,
        "email": email,
    }


def channel_states(current: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Per-channel state for the UI: on/off, ready, and why not (a string key).

    The wording itself lives in app/i18n.py; this returns keys so the same
    state can be shown in English or Arabic.
    """
    current = current or settings()
    channels = current["channels"]
    specialists = current["specialists"]
    telegram = current["telegram"]
    email = current["email"]

    telegram_ids = list(telegram.get("chat_ids") or []) or [
        item.get("telegram_chat_id") for item in specialists if item.get("telegram_chat_id")
    ]
    email_addresses = [item.get("email") for item in specialists if item.get("email")]

    states = [
        {
            "channel": "dashboard",
            "label_key": "channel.dashboard",
            "on": True,
            "ready": True,
            "problem_key": "channel.problem.ready",
        }
    ]

    if not channels.get("telegram"):
        states.append({"channel": "telegram", "label_key": "channel.telegram", "on": False, "ready": False, "problem_key": "channel.problem.off"})
    elif not telegram.get("bot_token"):
        states.append({"channel": "telegram", "label_key": "channel.telegram", "on": True, "ready": False, "problem_key": "channel.problem.missing_token"})
    elif not telegram_ids:
        states.append({"channel": "telegram", "label_key": "channel.telegram", "on": True, "ready": False, "problem_key": "channel.problem.missing_chat"})
    else:
        states.append({"channel": "telegram", "label_key": "channel.telegram", "on": True, "ready": True, "problem_key": "channel.problem.ready"})

    if not channels.get("email"):
        states.append({"channel": "email", "label_key": "channel.email", "on": False, "ready": False, "problem_key": "channel.problem.off"})
    elif not (email.get("smtp_host") and email.get("username") and email.get("password")):
        states.append({"channel": "email", "label_key": "channel.email", "on": True, "ready": False, "problem_key": "channel.problem.missing_smtp"})
    elif not email_addresses:
        states.append({"channel": "email", "label_key": "channel.email", "on": True, "ready": False, "problem_key": "channel.problem.missing_recipient"})
    else:
        states.append({"channel": "email", "label_key": "channel.email", "on": True, "ready": True, "problem_key": "channel.problem.ready"})

    return states
