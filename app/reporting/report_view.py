"""The specialists' report page: one report, with the analysis the citizen
never sees.

The citizen uploads a photo and marks the spot. What the detector found - the
boxes, the class names, the confidences, the possible duplicate - is shown
here instead, next to the report's defect, its history and the undo button.
That split is the point of this module: the analysis is a working tool for the
person who sends a crew out, not a verdict shown to the person who took the
photo.
"""

from __future__ import annotations

from html import escape
from typing import Any, Mapping, Sequence

import streamlit as st

from app.i18n import t
from app.reporting import logic
from app.reporting.defects_view import render_defect_panel
from app.reporting.photos import annotate_photo
from app.reporting.ui import card_head, direction, html, note

OPEN_KEY = "open_report"


def friendly_name(class_name: str, lang: str) -> str:
    """Plain name for one model class: the damage family, in the reader's language."""
    family = logic.damage_family(class_name)
    return t(f"type.{family}", lang) if family else t("type.unknown", lang)


def detections_table_html(payload: Mapping[str, Any], lang: str) -> str:
    """The detections a specialist reads: what it is, where it is, how sure."""
    rows = payload.get("detections") or []
    if not rows:
        return ""
    width = int(payload.get("image_width") or 0)
    height = int(payload.get("image_height") or 0)
    head = (
        f"<tr><th>{escape(t('report.table.type', lang))}</th>"
        f"<th>{escape(t('report.table.where', lang))}</th>"
        f"<th style='text-align:end'>{escape(t('report.table.confidence', lang))}</th></tr>"
    )
    body = []
    for detection in rows:
        confidence = detection.get("confidence")
        confidence_text = f"{float(confidence) * 100:.0f}%" if confidence is not None else "—"
        name = escape(friendly_name(str(detection.get("class_name") or ""), lang))
        where = escape(
            logic.position_text(detection.get("bbox") or {}, width, height, lang, short=True)
        )
        body.append(
            "<tr>"
            f"<td><span class='mt-type'><span class='mt-dot'></span>{name}</span></td>"
            f"<td class='mt-box'>{where}</td>"
            f"<td class='mt-num'>{escape(confidence_text)}</td>"
            "</tr>"
        )
    return (
        f"<table class='mt-table mt-table-detect' dir='{direction(lang)}'><thead>{head}</thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def raw_detections_table_html(payload: Mapping[str, Any], lang: str) -> str:
    """The raw model output: the class code and the pixel box."""
    rows = payload.get("detections") or []
    if not rows:
        return ""
    label_type = escape(t("report.table.type", lang), quote=True)
    label_conf = escape(t("report.table.confidence", lang), quote=True)
    label_box = escape(t("report.table.box", lang), quote=True)
    head = (
        f"<tr><th>{label_type}</th>"
        f"<th style='text-align:end'>{label_conf}</th>"
        f"<th style='text-align:end'>{label_box}</th></tr>"
    )
    body = []
    for detection in rows:
        confidence = detection.get("confidence")
        box = detection.get("bbox") or {}
        confidence_text = f"{float(confidence) * 100:.0f}%" if confidence is not None else "—"
        box_text = (
            f"{box.get('x1')}, {box.get('y1')} → {box.get('x2')}, {box.get('y2')}" if box else "—"
        )
        name = escape(str(detection.get("class_name") or "—"))
        body.append(
            "<tr>"
            f"<td data-label='{label_type}'>"
            f"<span class='mt-type'><span class='mt-dot'></span><code>{name}</code></span></td>"
            f"<td class='mt-num' data-label='{label_conf}'>{escape(confidence_text)}</td>"
            f"<td class='mt-box' data-label='{label_box}'>{escape(box_text)}</td>"
            "</tr>"
        )
    return (
        f"<table class='mt-table mt-table-raw' dir='{direction(lang)}'><thead>{head}</thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def close() -> None:
    """Leave the report page and go back to the list."""
    st.session_state.pop(OPEN_KEY, None)


def open_report(report_id: str) -> None:
    """Remember which report the specialist wants to see."""
    st.session_state[OPEN_KEY] = report_id


def _photo_card(report: Mapping[str, Any], lang: str, image_bytes: bytes | None) -> None:
    with st.container(key="detail-photo"):
        html(card_head(t("detail.photo", lang)))
        if not image_bytes:
            html(note(t("detail.no_photo", lang), lang))
            return
        try:
            rendered = annotate_photo(
                image_bytes,
                report.get("detections") or [],
                image_width=int(report.get("image_width") or 0) or None,
                image_height=int(report.get("image_height") or 0) or None,
            )
        except Exception:
            st.image(image_bytes, use_container_width=True)
        else:
            st.image(rendered, use_container_width=True)
        html(note(t("detail.annotated", lang), lang))


def _analysis_card(report: Mapping[str, Any], lang: str) -> None:
    detections = [item for item in report.get("detections") or [] if isinstance(item, Mapping)]
    with st.container(key="detail-analysis"):
        html(
            card_head(
                t("result.title", lang),
                t("result.count", lang, n=len(detections)),
            )
        )
        summary = logic.summarize_detections(
            detections,
            int(report.get("image_width") or 0),
            int(report.get("image_height") or 0),
            lang,
        )
        html(f"<p class='mt-verdict' dir='{direction(lang)}'>{escape(summary)}</p>")
        best = max(
            (float(item.get("confidence") or 0) for item in detections),
            default=0.0,
        )
        chips = [f"<span class='mt-chip is-accent'>{escape(t('result.verdict_label', lang))}</span>"]
        if detections:
            chips.append(
                f"<span class='mt-chip'>{escape(t('result.count', lang, n=len(detections)))}</span>"
            )
        if best:
            chips.append(
                f"<span class='mt-chip'>{escape(t('result.best', lang, value=f'{best * 100:.0f}'))}</span>"
            )
        html(f"<div class='mt-verdict-meta' dir='{direction(lang)}'>{''.join(chips)}</div>")

        table = detections_table_html(report, lang)
        if table:
            html(table)
            with st.expander(t("result.technical", lang)):
                html(raw_detections_table_html(report, lang))
        else:
            html(note(t("report.no_detection_table", lang), lang))


def _nearby_card(
    report: Mapping[str, Any], lang: str, others: Sequence[Mapping[str, Any]]
) -> None:
    matches = logic.find_possible_duplicates(report, others)
    with st.container(key="detail-nearby"):
        html(card_head(t("detail.nearby", lang), str(len(matches))))
        if not matches:
            html(note(t("detail.nearby_none", lang), lang))
            return
        st.dataframe(
            [
                {
                    t("report.dup.nearby", lang): item["report_id"],
                    t("report.dup.distance", lang): item["distance_meters"],
                    t("report.dup.same_type", lang): t(
                        "common.yes" if item["shared_families"] else "common.no", lang
                    ),
                    t("report.dup.recorded", lang): logic.format_local_time(item["timestamp"]),
                }
                for item in matches
            ],
            hide_index=True,
        )


def _defect_card(
    report: Mapping[str, Any],
    lang: str,
    defects: Sequence[Mapping[str, Any]],
) -> None:
    defect_id = report.get("defect_id")
    with st.container(key="detail-defect"):
        html(card_head(t("detail.defect", lang)))
        match = None
        if defect_id:
            match = next(
                (item for item in defects if str(item.get("defect_id")) == str(defect_id)),
                None,
            )
        if match is None:
            html(note(t("detail.no_defect", lang), lang))
            return
        render_defect_panel(match, lang, key_suffix="detail")


def render_report_page(
    report: Mapping[str, Any],
    lang: str,
    *,
    image_bytes: bytes | None = None,
    others: Sequence[Mapping[str, Any]] = (),
    defects: Sequence[Mapping[str, Any]] = (),
) -> None:
    """Draw one report: photo, analysis, nearby reports, its defect."""
    st.button(t("detail.back", lang), key="detail-back", on_click=close)
    st.title(t("detail.title", lang, id=logic.ltr(report.get("report_id"))))
    st.caption(
        t(
            "report.saved_at",
            lang,
            time=logic.ltr(logic.format_local_time(report.get("timestamp"))),
        )
    )
    coordinates = (
        f"{float(report['latitude']):.5f}, {float(report['longitude']):.5f}"
        if logic.has_valid_coordinates(report)
        else "—"
    )
    st.caption(f"{t('map.popup.location', lang)}: {logic.ltr(coordinates)}")
    comment = str(report.get("comment") or "").strip()
    st.caption(f"{t('detail.note', lang)}: {comment or t('detail.no_note', lang)}")

    left, right = st.columns([1.05, 1], gap="medium")
    with left:
        _photo_card(report, lang, image_bytes)
    with right:
        _analysis_card(report, lang)
    _nearby_card(report, lang, others)
    _defect_card(report, lang, defects)


__all__ = [
    "OPEN_KEY",
    "close",
    "detections_table_html",
    "friendly_name",
    "open_report",
    "raw_detections_table_html",
    "render_report_page",
]
