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
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import streamlit as st

import database
from app.i18n import t
from app.reporting import credibility_view, logic, osm_exposure
from app.reports import credibility
from app.reports import defects as defect_rules
from app.reports import repair_check

REPAIR_DIR = Path("data") / "reports" / "repair"
FLASH_KEY = "defects_flash"
MAX_ROWS = 12
PHOTO_TYPES = ["jpg", "jpeg", "png"]
# How long a defect's road class and nearby places are trusted before the page
# asks OpenStreetMap again. Roads do not change class and schools do not move
# often, so a week is plenty, and the answer is kept in the database either way.
EXPOSURE_TTL_DAYS = float(os.environ.get("MATAB_OSM_TTL_DAYS", "7"))


def _family_label(family: str | None, lang: str) -> str:
    if family in defect_rules.FAMILY_SEVERITY:
        return t(f"defects.family.{family}", lang)
    return t("defects.family.unknown", lang)


def _status_label(status: str, lang: str) -> str:
    return t(f"defects.status.{status}", lang)


def _road_label(road_class: str | None, lang: str) -> str:
    """The road class in the page's language, or that it was not identified."""
    key = road_class[:-5] if isinstance(road_class, str) and road_class.endswith("_link") else road_class
    if key in defect_rules.ROAD_FACTORS:
        return t(f"defects.road.{key}", lang)
    return t("defects.road.unknown", lang)


def _check_word(answer: str | None, lang: str) -> str:
    """The citizen's answer as a word: confirmed, still broken, or not checked."""
    if answer == repair_check.CONFIRMED:
        return t("defects.check.confirmed", lang)
    if answer == repair_check.DISPUTED:
        return t("defects.check.disputed", lang)
    return t("defects.check.none", lang)


def _check_line(check: Mapping[str, Any] | None, lang: str) -> str:
    """One line under a defect: who checked the repair, when, and what they said.

    No answer is not a pass: the line says "not checked yet" and that nobody is
    chased, so an unconfirmed repair never reads as a confirmed one.
    """
    if not isinstance(check, Mapping):
        return f"{t('defects.check.none', lang)} · {t('defects.check.hint', lang)}"
    return t(
        "defects.check.line",
        lang,
        answer=_check_word(check.get("answer"), lang),
        number=logic.ltr(logic.report_label(check.get("report_no"))),
        at=logic.format_local_time(check.get("at")),
    )


def _people_cell(count: int | None, lang: str) -> str:
    """How many sensitive places are near, or that nobody counted them."""
    if count is None:
        return t("defects.people.unknown", lang)
    return str(count)


def _fresh(exposure: Mapping[str, Any], half: str, now: datetime) -> bool:
    """Whether the stored road (or people) answer is still worth trusting."""
    stamp = exposure.get(f"{half}_at")
    if not isinstance(stamp, str) or not stamp.strip():
        return False
    try:
        moment = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (now - moment.astimezone(timezone.utc)).total_seconds() < EXPOSURE_TTL_DAYS * 86_400


def _scoring_facts(exposure: Mapping[str, Any]) -> dict[str, Any]:
    """The stored facts in the shape the score reads them."""
    road_class = exposure.get("road_class")
    places = exposure.get("sensitive_sites")
    return {
        "road_class": road_class if isinstance(road_class, str) else None,
        "road_known": isinstance(exposure.get("road_at"), str),
        "sensitive_sites": places if isinstance(places, int) else None,
        "people_known": isinstance(exposure.get("people_at"), str),
    }


def exposure_for(defects) -> dict[str, dict]:
    """What each defect's place costs, keyed by defect ID.

    The road class and the nearby sensitive places come from OpenStreetMap
    (``app/reporting/osm_exposure.py``), and whatever is found is kept on the
    defect row, so a page render normally costs no lookup at all and an outage
    cannot take back a road class that was already known. Anything still
    missing is looked up once and stored; anything that cannot be looked up
    stays unknown, and the score falls back to the neutral factor rather than
    inventing a cost.
    """
    rows = [item for item in (defects or ()) if isinstance(item, Mapping)]
    if not rows:
        return {}

    now = datetime.now(timezone.utc)
    stored: dict[str, dict[str, Any]] = {}
    for row in rows:
        kept = row.get("exposure")
        stored[str(row.get("defect_id"))] = dict(kept) if isinstance(kept, Mapping) else {}

    wanted = {"road": [], "people": []}
    for row in rows:
        kept = stored[str(row.get("defect_id"))]
        for half in wanted:
            if not _fresh(kept, half, now):
                wanted[half].append(row)

    for half, half_rows in wanted.items():
        if not half_rows:
            continue
        points = [(row.get("latitude"), row.get("longitude")) for row in half_rows]
        try:
            facts = osm_exposure.lookup_points(
                points,
                want_road=half == "road",
                want_people=half == "people",
            )
        except Exception:  # the ranking must survive a broken lookup
            continue
        for row, fact in zip(half_rows, facts):
            defect_id = str(row.get("defect_id"))
            merged = stored[defect_id]
            if half == "road" and fact.get("road_known"):
                merged["road_class"] = fact.get("road_class")
                merged["road_at"] = now.isoformat(timespec="seconds")
            elif half == "people" and fact.get("people_known"):
                merged["sensitive_sites"] = fact.get("sensitive_sites")
                merged["people_at"] = now.isoformat(timespec="seconds")
            else:
                continue
            try:
                database.save_defect_exposure(defect_id, merged)
            except Exception:  # a read-only database must not break the page
                pass

    return {defect_id: _scoring_facts(exposure) for defect_id, exposure in stored.items()}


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
        elif key == "road":
            shown = _road_label(value if isinstance(value, str) else None, lang)
        elif key == "people":
            shown = (
                t("defects.people.unknown", lang)
                if value is None
                else t("defects.people.nearby", lang, n=value)
            )
        else:
            shown = str(value)
        parts.append(f"{t('defects.priority.' + key, lang)}: {shown} ×{component['factor']}")
    return t(
        "defects.priority.line",
        lang,
        score=breakdown["score"],
        components=" · ".join(parts),
    )


def _exposure_note(ranked: list[dict[str, Any]], lang: str) -> None:
    """Say where the cost factors came from, and where they are missing."""
    st.caption(t("defects.exposure.source", lang))
    no_road = sum(1 for item in ranked if item["priority"].get("road_class") is None)
    no_people = sum(1 for item in ranked if not item["priority"].get("people_known"))
    if no_road:
        st.caption(t("defects.exposure.no_road", lang, n=no_road))
    if no_people:
        st.caption(t("defects.exposure.no_people", lang, n=no_people))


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


def _latest_check(defect_id: str) -> dict[str, Any] | None:
    """The newest citizen answer on one defect, or None when nobody checked."""
    try:
        return repair_check.latest(database.get_repair_checks(defect_id))
    except Exception:  # a broken database must not take the page down
        return None


def credibility_for_defect(defect_id: str) -> dict[str, Any] | None:
    """The credibility read shown for one defect, from every report behind it.

    Used where the page has one defect and no list of reports at hand (the
    report page's own panel). The board works the reads out once for the whole
    card and passes them down instead.
    """
    try:
        reports = database.get_all_reports()
        images = database.load_report_images([row.get("report_id") for row in reports])
    except Exception:  # a broken database must not take the page down
        return None
    reads = credibility_view.assessments_for(reports, images=images)
    return credibility_view.by_defect(reports, reads).get(str(defect_id))


def render_defect_panel(
    defect: Mapping[str, Any],
    lang: str,
    *,
    key_suffix: str = "",
    credibility: Mapping[str, Any] | None = None,
) -> None:
    """One defect: why it ranks where it does, its history, its actions."""
    suffix = f"-{key_suffix}" if key_suffix else ""
    priority = defect.get("priority") or defect_rules.priority_breakdown(
        defect, exposure=exposure_for([defect]).get(str(defect.get("defect_id")))
    )
    st.caption(_priority_line(priority, lang))
    st.caption(_check_line(_latest_check(defect["defect_id"]), lang))
    read = credibility if credibility is not None else credibility_for_defect(
        str(defect.get("defect_id"))
    )
    st.caption(credibility_view.line(read, lang))
    evidence = defect.get("evidence_path")
    if evidence and Path(str(evidence)).exists():
        st.image(str(evidence), width=260)
    _history(defect["defect_id"], lang)
    _move_form(defect, lang, suffix)
    _undo(defect, lang, suffix)


def render_defects(
    lang: str,
    reports: Any = None,
    images: Mapping[str, bytes] | None = None,
) -> None:
    """Draw the defects card. Safe to call on every run of the page.

    ``reports`` is the page's own list of reports, already loaded for the map;
    ``images`` are their stored photos. Both are optional so the card still
    draws if a caller has neither, in which case the credibility reads are
    worked out from the database here.
    """
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        st.success(flash)

    rows = database.get_defects()
    if not rows:
        st.caption(t("defects.empty", lang))
        return

    ranked = defect_rules.rank_defects(
        rows, exposure_by_id=exposure_for(rows)
    )
    if reports is None or images is None:
        try:
            reports = database.get_all_reports()
            images = database.load_report_images(
                [row.get("report_id") for row in reports]
            )
        except Exception:  # a broken database must not take the page down
            reports, images = reports or [], images or {}
    reads = credibility_view.by_defect(
        reports, credibility_view.assessments_for(reports, images=images)
    )
    # One read for the whole card: the citizen's answers, newest per defect.
    checks: dict[str, dict[str, Any]] = {}
    try:
        for check in database.get_repair_checks():
            checks[str(check.get("defect_id"))] = check
    except Exception:  # a broken database must not take the page down
        checks = {}
    st.caption(t("defects.note", lang))
    _exposure_note(ranked, lang)

    table = [
        {
            t("defects.col.rank", lang): index + 1,
            t("defects.col.type", lang): _family_label(item.get("damage_family"), lang),
            t("defects.col.reports", lang): item["priority"]["report_count"],
            t("defects.col.status", lang): _status_label(item["status"], lang),
            t("defects.col.citizen_check", lang): _check_word(
                (checks.get(str(item.get("defect_id"))) or {}).get("answer"), lang
            ),
            t("defects.col.credibility", lang): credibility_view.level_word(
                (reads.get(str(item.get("defect_id"))) or {}).get("level"), lang
            ),
            t("defects.col.road", lang): _road_label(
                item["priority"].get("road_class"), lang
            ),
            t("defects.col.people", lang): _people_cell(
                item["priority"].get("sensitive_sites"), lang
            ),
            t("defects.col.priority", lang): item["priority"]["score"],
            t("defects.col.age", lang): t(
                "defects.age_days", lang, n=item["priority"]["age_days"]
            ),
        }
        for index, item in enumerate(ranked)
    ]
    st.dataframe(table, hide_index=True, use_container_width=True)
    st.caption(t("defects.cred.hint", lang))

    for rank, item in enumerate(ranked[:MAX_ROWS], start=1):
        title = (
            f"#{rank} "
            f"{_family_label(item.get('damage_family'), lang)} · "
            f"{item['priority']['report_count']} × {t('defects.col.reports', lang)} · "
            f"{_status_label(item['status'], lang)}"
        )
        with st.expander(title):
            render_defect_panel(
                item,
                lang,
                credibility=reads.get(str(item.get("defect_id"))),
            )
