"""The citizen's tracking page: one number in, the state of that repair out.

No account and no login. The number on the thank-you page is the whole key, so
the page shows only what that number already identifies: when the report came
in, what was found, where, what the citizen wrote, and how far the repair has
got. The photo is not shown here - a number is not a secret, and a street photo
of someone's neighbourhood is not something to hand to whoever guesses it.

This is also where the loop closes. Once a specialist marks the defect fixed,
the person holding the number is asked one question - was it actually fixed? -
and their answer is recorded against the defect. The rules (when the question
appears, what each answer does) live in ``app/reports/repair_check.py``; this
page only draws them.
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
from app.reports import repair_check

NUMBER_KEY = "track_number"
# The result of an answer, kept for the rerun that follows it.
CHECK_FLASH_KEY = "track_check_flash"


def _status_word(status: str, lang: str) -> str:
    if status == "waiting":
        return t("track.status.waiting", lang)
    return _status_label(status, lang)


def _load(
    number: int,
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    list[dict[str, str]],
    list[dict[str, Any]],
]:
    """The report, its defect, the defect's history and its repair checks.

    Everything is empty when the number is unknown. The repair checks are the
    answers this defect has already had, so the page can ask only what has not
    been answered yet.
    """
    if database is None:
        return None, None, [], []
    try:
        reports = [logic.normalize_report(row) for row in database.get_all_reports()]
    except Exception:
        return None, None, [], []
    report = track.find_report(reports, number)
    if report is None:
        return None, None, [], []
    defect: dict[str, Any] | None = None
    events: list[dict[str, str]] = []
    checks: list[dict[str, Any]] = []
    defect_id = report.get("defect_id")
    if isinstance(defect_id, str) and defect_id.strip():
        try:
            defect = database.get_defect(defect_id)
            events = track.timeline(database.get_defect_events(defect_id))
            checks = database.get_repair_checks(defect_id)
        except Exception:
            defect, events, checks = None, [], []
    return report, defect, events, checks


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


def _check_word(answer: str, lang: str) -> str:
    """The citizen's answer as the page says it: "Confirmed fixed" or "Still broken"."""
    key = (
        "defects.check.confirmed"
        if answer == repair_check.CONFIRMED
        else "defects.check.disputed"
    )
    return t(key, lang)


def _answer(defect: dict[str, Any], report: dict[str, Any], answer: str, lang: str) -> None:
    """Record the citizen's answer, then redraw the page with what happened.

    The database decides whether the answer is allowed (``app/reports/
    repair_check.py``): a defect nobody marked fixed, or a number that already
    answered, is refused here with a sentence rather than a stack trace.
    """
    try:
        result = database.add_repair_check(
            defect["defect_id"], int(report["report_no"]), answer
        )
    except repair_check.CheckError as error:
        st.session_state[CHECK_FLASH_KEY] = (
            "error",
            t(f"track.check.error.{error.reason}", lang),
        )
    except database.DefectNotFoundError:
        st.session_state[CHECK_FLASH_KEY] = ("error", t("track.check.error.gone", lang))
    except Exception:  # a broken database must not take the page down
        st.session_state[CHECK_FLASH_KEY] = ("error", t("track.check.error.gone", lang))
    else:
        key = (
            "track.check.thanks_confirmed"
            if answer == repair_check.CONFIRMED
            else "track.check.thanks_disputed"
        )
        st.session_state[CHECK_FLASH_KEY] = (
            "success",
            t(key, lang, at=logic.format_local_time(result["check"]["at"])),
        )
    st.rerun()


def _repair_check(
    report: dict[str, Any],
    defect: dict[str, Any] | None,
    checks: list[dict[str, Any]],
    lang: str,
) -> None:
    """Ask the one question this number has not answered yet, or repeat the answer.

    Nothing is drawn before a specialist marks the repair fixed: there is no
    repair to confirm, and the status line above already says where the report
    stands.
    """
    state = repair_check.question(defect, report.get("report_no"), checks)
    if state["state"] == "not_marked" or defect is None:
        return

    flash = st.session_state.pop(CHECK_FLASH_KEY, None)
    with st.container(key="track-check"):
        if state["state"] == "answered":
            html(
                card_head(
                    t("track.check.answered_title", lang),
                    _check_word(state["answer"], lang),
                )
            )
            html(
                f"<p class='mt-note' dir='{direction(lang)}'>"
                f"{escape(t('track.check.answered', lang, at=logic.format_local_time(state['at'])))}</p>"
            )
            if state["answer"] == repair_check.DISPUTED and defect.get("status") == "assigned":
                html(
                    f"<p class='mt-note' dir='{direction(lang)}'>"
                    f"{escape(t('track.check.disputed_next', lang))}</p>"
                )
        else:
            html(card_head(t("track.check.title", lang)))
            html(
                f"<p class='mt-note' dir='{direction(lang)}'>"
                f"{escape(t('track.check.body', lang, at=logic.format_local_time(defect.get('updated_at'))))}</p>"
            )
            # Equal columns with a gap, so the two answers read as one row of
            # two choices rather than two buttons of different widths.
            yes_column, no_column = st.columns(2, gap="medium")
            if yes_column.button(
                t("track.check.yes", lang),
                key=f"track-check-yes-{report.get('report_no')}",
                type="primary",
            ):
                _answer(defect, report, repair_check.CONFIRMED, lang)
            if no_column.button(
                t("track.check.no", lang),
                key=f"track-check-no-{report.get('report_no')}",
            ):
                _answer(defect, report, repair_check.DISPUTED, lang)
        if flash is not None:
            kind, text = flash
            (st.success if kind == "success" else st.error)(text)


def _report_card(
    report: dict[str, Any],
    defect: dict[str, Any] | None,
    events,
    lang: str,
    checks: list[dict[str, Any]] | None = None,
) -> None:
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

    _repair_check(report, defect, checks or [], lang)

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
        report, defect, events, checks = _load(number)
        if report is None:
            st.warning(t("track.not_found", lang, number=value))
            html(
                f"<p class='mt-hint' dir='{direction(lang)}'>"
                f"{escape(t('track.not_found_hint', lang))}</p>"
            )
            return
        _report_card(report, defect, events, lang, checks)
        return

    if number is not None:
        report, defect, events, checks = _load(number)
        if report is not None:
            _report_card(report, defect, events, lang, checks)
            return
    html(
        f"<p class='mt-hint' dir='{direction(lang)}'>"
        f"{escape(t('track.where_number', lang))}</p>"
    )


__all__ = ["render_track_page"]
