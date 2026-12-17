"""Matab — one app, two pages.

    /             the citizen page: report a damage, or track a report
    /specialists  the specialists' board, behind the access code

Both pages live in app/dashboard.py; this file only registers them. They are
registered with ``position="hidden"``, so Streamlit draws no sidebar and no
page menu: the citizen page carries no link, button or menu entry to the
specialists' page, and its address plus the access code is the only way in.

Run it locally:

    streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from app.i18n import DEFAULT_LANGUAGE, LANGUAGES, t

st.set_page_config(page_title="Matab", page_icon="🕳️", layout="wide")

# The page titles are what the browser tab says, so they follow the language
# picked on either page.
_lang = st.session_state.get("language_choice", DEFAULT_LANGUAGE)
if _lang not in LANGUAGES:
    _lang = DEFAULT_LANGUAGE

_nav = st.navigation(
    [
        st.Page(
            "views/citizen.py",
            title=t("nav.report", _lang),
            url_path="",
            default=True,
        ),
        st.Page(
            "views/specialists.py",
            title=t("nav.specialists", _lang),
            url_path="specialists",
        ),
    ],
    position="hidden",
)
_nav.run()
