"""The citizen page's spam guard: the words and the one check around throttle.

Kept out of app.py so the rule and its message can be tested without starting
the whole page. The counting itself lives in ``app.reporting.throttle``.
"""

from __future__ import annotations

import streamlit as st

from app.i18n import t
from app.reporting import throttle


def device_key() -> str:
    """A key for "this device": the address and the browser the request came from.

    Streamlit hands the request headers to the script; a host behind a proxy
    puts the real address in X-Forwarded-For. Missing headers still produce a
    key, so a request that carries nothing is counted rather than excused.
    """
    headers: dict[str, str] = {}
    try:
        headers = {str(key).lower(): str(value) for key, value in dict(st.context.headers).items()}
    except Exception:
        headers = {}
    forwarded = headers.get("x-forwarded-for", "")
    address = forwarded.split(",")[0].strip() or headers.get("remote-addr", "")
    agent = headers.get("user-agent", "")
    return throttle.device_key(address, agent)


def blocked(lang: str) -> bool:
    """True when this device has sent too many reports; shows the reason when so."""
    decision = throttle.check(device_key())
    if decision.allowed:
        return False
    minutes = max(1, round(decision.retry_after_seconds / 60))
    st.error(t("spam.blocked", lang, limit=decision.limit, minutes=minutes))
    st.caption(t("spam.blocked_hint", lang))
    return True


def note_sent() -> None:
    """Count one saved report against this device."""
    throttle.record(device_key())


__all__ = ["blocked", "device_key", "note_sent"]
