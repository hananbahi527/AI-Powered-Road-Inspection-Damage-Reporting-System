"""The citizen's tracking page: one number in, the state of that repair out.

No account and no login. The number on the thank-you page is the whole key, so
the page shows only what that number already identifies: when the report came
in, what was found, where, what the citizen wrote, and how far the repair has
got. The photo is not shown here - a number is not a secret, and a street photo
of someone's neighbourhood is not something to hand to whoever guesses it.
"""

from __future__ import annotations

from html import escape
from typing import Any

import streamlit as st

import database
from app.i18n import t
from app.reporting import logic, track
from app.reporting.defects_view import _family_label, _status_label
from app.reporting.ui import card_head, direction, html, note

NUMBER_KEY = "track_number"


def _status_word(status: str, lang: str) -> str:
    if status == "waiting":
        return t("track.status.waiting", lang)
    return _status_label(status, lang)


def _load(number: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, str]]]:
    """The report, its defect and the defect's history; nothing when unknown."""
    if database is None:
        return None, None, []
    try:
        reports = [logic.normalize_report(row) for row in database.get_all_reports()]
    except Exception:
        return None, None, []
    report = track.find_report(reports, number)
    if report is None:
        return None, None, []
    defect: dict[str, Any] | None = None
    events: list[dict[str, str]] = []
    defect_id = report.get("defect_id")
    if isinstance(defect_id, str) and defect_id.strip():
        try:
            defect = database.get_defect(defect_id)
            events = track.timeline(database.get_defect_events(defect_id))
        except Exception:
            defect, events = None, []
    return report, defect, events


def _history(events: list[dict[str, str]], lang: str) -> None:
    if not events:
        html(note(t("track.no_history", lang), lang))
        return
    rows = []
    for event in events:
        source = _status_label(event["from"], lang) if event["from"] else "—"
        rows.append(
            {
                t("track.col.when", lang): logic.format_local_time(event["at"]),
                t("track.col.move", lang): f"{source} → {_status_label(event['to'], lang)}",
            }
        )
    st.dataframe(rows, hide_index=True, use_container_width=True)


def _report_card(report: dict[str, Any], defect: dict[str, Any] | None, events, lang: str) -> None:
    status = track.status_of(defect)
    family = track.family_of(report)
    with st.container(key="track-card"):
        html(
            card_head(
                t("track.found_title", lang, number=logic.report_label(report)),
                _status_word(status, lang),
            )
        )
        html(
            f"<p class='mt-note' dir='{direction(lang)}'>"
            f"{escape(t('track.status_line', lang, status=_status_word(status, lang)))}</p>"
        )
        st.markdown(
            "\n".join(
                [
                    f"- **{t('track.field.date', lang)}:** "
                    f"{logic.format_local_time(report.get('timestamp'))}",
                    f"- **{t('track.field.type', lang)}:** {_family_label(family, lang)}",
                    f"- **{t('track.field.place', lang)}:** {track.place_text(report)}",
                ]
            )
        )
        maps = track.maps_url(report)
        if maps:
            st.link_button(t("track.open_map", lang), maps)
        if report.get("comment"):
            html(note(t("track.field.note", lang) + ": " + str(report["comment"]), lang))

    with st.container(key="track-history"):
        html(card_head(t("track.history_title", lang)))
        _history(events, lang)


def render_track_page(lang: str) -> None:
    """The page: a number, and what happened to that report."""
    # Its own key: the lookup shares the citizen page with the report flow,
    # and two containers with the same key would not render.
    with st.container(key="track-hero"):
        html(
            f'<div class="mt-eyebrow" dir="{direction(lang)}">'
            f'<span class="mt-dot"></span>{escape(t("track.eyebrow", lang))}</div>'
        )
        st.title(t("track.title", lang))
        html(f"<p class='mt-lede' dir='{direction(lang)}'>{escape(t('track.lede', lang))}</p>")

    typed = st.session_state.get(NUMBER_KEY, "")
    # No form and no placeholder here. Inside a form Streamlit prints its own
    # "Press Enter to submit form" line over the field, and with a placeholder
    # in the box the two texts land on top of each other. The label sits above
    # the field, the example gets its own line, and the button submits.
    with st.container(key="track-form"):
        value = st.text_input(
            t("track.number_label", lang),
            value=typed,
            key="track_input",
        )
        html(
            f"<p class='mt-hint' dir='{direction(lang)}'>"
            f"{escape(t('track.number_example', lang))}</p>"
        )
        submitted = st.button(t("track.button", lang), type="primary")

    number = track.parse_report_number(value)
    if submitted:
        st.session_state[NUMBER_KEY] = value
        if number is None:
            st.error(t("track.invalid", lang))
            return
        report, defect, events = _load(number)
        if report is None:
            st.warning(t("track.not_found", lang, number=value))
            html(
                f"<p class='mt-hint' dir='{direction(lang)}'>"
                f"{escape(t('track.not_found_hint', lang))}</p>"
            )
            return
        _report_card(report, defect, events, lang)
        return

    if number is not None:
        report, defect, events = _load(number)
        if report is not None:
            _report_card(report, defect, events, lang)
            return
    html(
        f"<p class='mt-hint' dir='{direction(lang)}'>"
        f"{escape(t('track.where_number', lang))}</p>"
    )


__all__ = ["render_track_page"]
