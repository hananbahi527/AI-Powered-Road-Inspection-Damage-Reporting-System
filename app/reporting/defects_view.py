"""The defects card on the specialists page.

Reports are what people sent; defects are what a crew fixes. This card lists
the defects grouped from those reports, ranked by priority, and lets a
specialist move one along its lifecycle - including attaching the after photo
that marks a repair as done - and undo the last move when it was a mistake.

Everything here is presentation and wiring: the grouping rule, the allowed
moves and the score live in ``app/reports/defects.py``, and the storage lives
in ``database.py``. The same panel is drawn on the specialists' report page,
so one report and its defect read the same wherever a specialist meets them.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

import streamlit as st

import database
from app.i18n import t
from app.reports import defects as defect_rules

REPAIR_DIR = Path("data") / "reports" / "repair"
FLASH_KEY = "defects_flash"
MAX_ROWS = 12
PHOTO_TYPES = ["jpg", "jpeg", "png"]


def _family_label(family: str | None, lang: str) -> str:
    if family in defect_rules.FAMILY_SEVERITY:
        return t(f"defects.family.{family}", lang)
    return t("defects.family.unknown", lang)


def _status_label(status: str, lang: str) -> str:
    return t(f"defects.status.{status}", lang)


def _save_evidence(uploaded) -> str | None:
    """Store the after photo and return its path; None when nothing was sent."""
    if uploaded is None:
        return None
    payload = uploaded.getvalue()
    if not payload:
        return None
    REPAIR_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(payload).hexdigest()[:16]
    suffix = Path(uploaded.name or "after.jpg").suffix.lower() or ".jpg"
    stored = REPAIR_DIR / f"after-{digest}{suffix}"
    if not stored.exists():
        stored.write_bytes(payload)
    return str(stored)


def _priority_line(breakdown: Mapping[str, Any], lang: str) -> str:
    parts = []
    for component in breakdown["components"]:
        key = component["key"]
        value = component["value"]
        if key == "severity":
            shown = _family_label(value if value in defect_rules.FAMILY_SEVERITY else None, lang)
        elif key == "status":
            shown = _status_label(str(value), lang)
        elif key == "age":
            shown = t("defects.age_days", lang, n=value)
        else:
            shown = str(value)
        parts.append(f"{t('defects.priority.' + key, lang)}: {shown} ×{component['factor']}")
    return t(
        "defects.priority.line",
        lang,
        score=breakdown["score"],
        components=" · ".join(parts),
    )


def _history(defect_id: str, lang: str) -> None:
    events = database.get_defect_events(defect_id)
    if not events:
        return
    st.caption(t("defects.action.history", lang))
    for event in events:
        line = t(
            "defects.history.line",
            lang,
            at=event["at"].replace("T", " ")[:16],
            source=_status_label(event["from_status"], lang) if event["from_status"] else "—",
            target=_status_label(event["to_status"], lang),
        )
        st.caption(f"{line} · {event['note']}" if event.get("note") else line)


def _move_form(defect: Mapping[str, Any], lang: str, suffix: str = "") -> None:
    defect_id = defect["defect_id"]
    options = defect_rules.allowed_transitions(defect["status"])
    if not options:
        st.caption(t("defects.action.no_moves", lang))
        return

    target = st.selectbox(
        t("defects.action.next", lang),
        options,
        format_func=lambda status: _status_label(status, lang),
        key=f"defects-next-{defect_id}{suffix}",
    )
    with st.form(f"defects-form-{defect_id}{suffix}"):
        note = st.text_input(
            t("defects.action.note", lang), key=f"defects-note-{defect_id}{suffix}"
        )
        uploaded = None
        if target == "fixed":
            uploaded = st.file_uploader(
                t("defects.action.evidence", lang),
                type=PHOTO_TYPES,
                key=f"defects-photo-{defect_id}{suffix}",
            )
        submitted = st.form_submit_button(t("defects.action.submit", lang), type="primary")

    if not submitted:
        return
    try:
        database.apply_defect_transition(
            defect_id, target, note=note, evidence_path=_save_evidence(uploaded)
        )
    except defect_rules.TransitionError as error:
        st.error(t(f"defects.error.{error.reason}", lang))
    except database.DefectNotFoundError:
        st.error(t("defects.error.unknown_status", lang))
    else:
        # The table above was drawn before this move, so re-run the page with a
        # one-shot message instead of leaving the old status on screen.
        st.session_state[FLASH_KEY] = t(
            "defects.action.done", lang, status=_status_label(target, lang)
        )
        st.rerun()


def _undo(defect: Mapping[str, Any], lang: str, suffix: str = "") -> None:
    """Undo the last move of this defect, with what that move was on screen."""
    defect_id = defect["defect_id"]
    events = database.get_defect_events(defect_id)
    last = events[-1] if events else None
    if last is None or last["from_status"] is None:
        st.caption(t("defects.action.no_history", lang))
        return
    st.caption(
        t(
            "defects.action.last_move",
            lang,
            source=_status_label(last["from_status"], lang),
            target=_status_label(last["to_status"], lang),
            at=last["at"].replace("T", " ")[:16],
        )
    )
    if not st.button(
        t("defects.action.undo", lang), key=f"defects-undo-{defect_id}{suffix}"
    ):
        return
    try:
        restored = database.undo_last_defect_event(defect_id)
    except database.NothingToUndo as error:
        st.error(t(f"defects.error.{error.reason}", lang))
    except database.DefectNotFoundError:
        st.error(t("defects.error.unknown_status", lang))
    else:
        st.session_state[FLASH_KEY] = t(
            "defects.action.undone", lang, status=_status_label(restored["status"], lang)
        )
        st.rerun()


def render_defect_panel(
    defect: Mapping[str, Any], lang: str, *, key_suffix: str = ""
) -> None:
    """One defect: why it ranks where it does, its history, its actions."""
    suffix = f"-{key_suffix}" if key_suffix else ""
    priority = defect.get("priority") or defect_rules.priority_breakdown(defect)
    st.caption(_priority_line(priority, lang))
    evidence = defect.get("evidence_path")
    if evidence and Path(str(evidence)).exists():
        st.image(str(evidence), width=260)
    _history(defect["defect_id"], lang)
    _move_form(defect, lang, suffix)
    _undo(defect, lang, suffix)


def render_defects(lang: str) -> None:
    """Draw the defects card. Safe to call on every run of the page."""
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        st.success(flash)

    rows = database.get_defects()
    if not rows:
        st.caption(t("defects.empty", lang))
        return

    ranked = defect_rules.rank_defects(rows)
    st.caption(t("defects.note", lang))

    table = [
        {
            t("defects.col.rank", lang): index + 1,
            t("defects.col.type", lang): _family_label(item.get("damage_family"), lang),
            t("defects.col.reports", lang): item["priority"]["report_count"],
            t("defects.col.status", lang): _status_label(item["status"], lang),
            t("defects.col.priority", lang): item["priority"]["score"],
            t("defects.col.age", lang): t(
                "defects.age_days", lang, n=item["priority"]["age_days"]
            ),
        }
        for index, item in enumerate(ranked)
    ]
    st.dataframe(table, hide_index=True, use_container_width=True)

    for rank, item in enumerate(ranked[:MAX_ROWS], start=1):
        title = (
            f"#{rank} "
            f"{_family_label(item.get('damage_family'), lang)} · "
            f"{item['priority']['report_count']} × {t('defects.col.reports', lang)} · "
            f"{_status_label(item['status'], lang)}"
        )
        with st.expander(title):
            render_defect_panel(item, lang)
