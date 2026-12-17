"""The small HTML helpers the pages share: cards, paragraphs, direction.

The design system itself (the CSS block) stays in ``app.py``; these are the
three-line builders that both the citizen page and the specialists' report page
need, kept in one place so the two pages cannot drift apart.
"""

from __future__ import annotations

from html import escape

import streamlit as st

from app.i18n import is_rtl


def direction(lang: str) -> str:
    return "rtl" if is_rtl(lang) else "ltr"


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def card_head(title: str, side: str = "") -> str:
    side_html = f'<span class="mt-side">{escape(side)}</span>' if side else ""
    return f'<div class="mt-card-head"><h3>{escape(title)}</h3>{side_html}</div>'


def block(text: str, lang: str, size: str = "1.05rem") -> None:
    """A paragraph that follows the page direction instead of the widget's."""
    st.markdown(
        f"<div dir='{direction(lang)}' style='font-size:{size};line-height:1.7'>{text}</div>",
        unsafe_allow_html=True,
    )


def note(text: str, lang: str) -> str:
    """The muted caption line that sits under a card."""
    return f"<p class='mt-note' dir='{direction(lang)}'>{escape(text)}</p>"


__all__ = ["block", "card_head", "direction", "html", "note"]
