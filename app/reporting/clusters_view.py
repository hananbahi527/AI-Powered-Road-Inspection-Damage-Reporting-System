"""The "areas to work" card: reports grouped by place, worked as one cluster.

A specialist does not want to open twenty rows to learn that they are all on
the same 200 metres of road. This card lists the areas that hold more than one
report, what damage is in each, which defects are still open there, and two
one-click moves that advance every defect in the area at once - each one still
written as its own event, so any single move can be undone afterwards.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import streamlit as st

import database
from app.i18n import t
from app.reporting import logic
from app.reporting.clusters import DEFAULT_AREA_RADIUS_METERS, cluster_reports
from app.reporting.defects_view import FLASH_KEY, _family_label, _status_label
from app.reporting.report_view import friendly_name
from app.reporting.ui import card_head, html, note
from app.reports import defects as defect_rules

MAX_CLUSTERS = 8
MAX_REPORTS_IN_LIST = 12


def _selected_rows(event: Any) -> list[int]:
    """Row indices from a selectable dataframe, on every Streamlit shape."""
    selection = getattr(event, "selection", None)
    if selection is None and isinstance(event, Mapping):
        selection = event.get("selection")
    if selection is None:
        return []
    rows = getattr(selection, "rows", None)
    if rows is None and isinstance(selection, Mapping):
        rows = selection.get("rows")
    return [int(index) for index in (rows or [])]


def _bulk(
    defects: Sequence[Mapping[str, Any]],
    from_status: str,
    to_status: str,
    lang: str,
    cluster_id: str,
) -> None:
    """Move every defect in the area that is in ``from_status`` one step on."""
    moved = 0
    for defect in defects:
        if str(defect.get("status")) != from_status:
            continue
        try:
            database.apply_defect_transition(
                str(defect["defect_id"]),
                to_status,
                note=f"area {cluster_id[:8]}",
                actor="specialist",
            )
        except (defect_rules.TransitionError, database.DefectNotFoundError):
            continue
        moved += 1
    st.session_state[FLASH_KEY] = (
        t("clusters.moved", lang, n=moved) if moved else t("clusters.none_moved", lang)
    )
    st.rerun()


def render_clusters(
    lang: str,
    reports: Sequence[Mapping[str, Any]],
    defects: Sequence[Mapping[str, Any]],
    *,
    radius_meters: float = DEFAULT_AREA_RADIUS_METERS,
    open_report=None,
) -> None:
    """Draw the areas card. ``open_report`` opens one report when a row is picked."""
    clusters = cluster_reports(reports, defects, radius_meters)
    workable = [item for item in clusters if item["report_count"] > 1]

    with st.container(key="clusters-card"):
        html(card_head(t("clusters.title", lang), str(len(workable))))
        html(note(t("clusters.note", lang, radius=int(radius_meters)), lang))
        if not workable:
            html(note(t("clusters.empty", lang), lang))
            return

        by_id = {str(report.get("report_id")): report for report in reports}
        table = []
        for cluster in workable:
            families = ", ".join(
                friendly_name(f"{family}-", lang) for family in cluster["families"]
            ) or "—"
            table.append(
                {
                    t("clusters.col.area", lang): t(
                        "area.label", lang, n=cluster.get("area_no", 0)
                    ),
                    t("clusters.col.reports", lang): cluster["report_count"],
                    t("clusters.col.types", lang): families,
                    t("clusters.col.open", lang): len(cluster["open_defect_ids"]),
                    t("clusters.col.last", lang): logic.format_local_time(
                        cluster["last_seen"]
                    ),
                }
            )
        st.dataframe(table, hide_index=True, use_container_width=True)

        defects_by_id = {str(item.get("defect_id")): item for item in defects}
        for cluster in workable[:MAX_CLUSTERS]:
            label = (
                t("area.label", lang, n=cluster.get("area_no", 0))
                + " · "
                + t(
                    "clusters.label",
                    lang,
                    n=cluster["report_count"],
                    radius=int(round(cluster["radius_meters"])),
                )
            )
            with st.expander(label):
                center = f"{cluster['center'][0]:.5f}, {cluster['center'][1]:.5f}"
                st.caption(f"{t('clusters.center', lang)}: {logic.ltr(center)}")

                st.caption(t("clusters.reports_here", lang))
                rows = []
                ids = []
                for report_id in cluster["report_ids"][:MAX_REPORTS_IN_LIST]:
                    report = by_id.get(report_id) or {}
                    ids.append(report_id)
                    rows.append(
                        {
                            t("spec.table.id", lang): logic.report_label(report),
                            t("spec.table.date", lang): logic.format_local_time(
                                report.get("timestamp")
                            ),
                            t("spec.table.type", lang): ", ".join(
                                friendly_name(name, lang)
                                for name in logic.damage_labels(report.get("detections") or [])
                            ) or "—",
                            t("spec.table.comment", lang): str(report.get("comment") or "").strip()
                            or "—",
                        }
                    )
                event = st.dataframe(
                    rows,
                    hide_index=True,
                    use_container_width=True,
                    on_select="rerun",
                    selection_mode="single-row",
                    key=f"cluster-table-{cluster['cluster_id'][:8]}",
                )
                picked = _selected_rows(event)
                if picked and open_report is not None:
                    index = picked[0]
                    if 0 <= index < len(ids):
                        # Clear the tick first, so coming back to the areas card
                        # does not reopen the same report on the next rerun.
                        st.session_state.pop(
                            f"cluster-table-{cluster['cluster_id'][:8]}", None
                        )
                        open_report(ids[index])
                        st.rerun()

                st.caption(t("clusters.defects_here", lang))
                here = [
                    defects_by_id[defect_id]
                    for defect_id in cluster["defect_ids"]
                    if defect_id in defects_by_id
                ]
                if not here:
                    st.caption(t("clusters.no_defects", lang))
                else:
                    st.dataframe(
                        [
                            {
                                t("defects.col.type", lang): _family_label(
                                    item.get("damage_family"), lang
                                ),
                                t("defects.col.status", lang): _status_label(
                                    str(item.get("status")), lang
                                ),
                                t("defects.col.reports", lang): item.get("report_count"),
                            }
                            for item in here
                        ],
                        hide_index=True,
                        use_container_width=True,
                    )

                left, right = st.columns(2, gap="small")
                with left:
                    if st.button(
                        t("clusters.verify_all", lang),
                        key=f"cluster-verify-{cluster['cluster_id'][:8]}",
                    ):
                        _bulk(here, "new", "verified", lang, cluster["cluster_id"])
                with right:
                    if st.button(
                        t("clusters.assign_all", lang),
                        key=f"cluster-assign-{cluster['cluster_id'][:8]}",
                    ):
                        _bulk(here, "verified", "assigned", lang, cluster["cluster_id"])
