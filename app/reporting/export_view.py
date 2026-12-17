"""The specialists' export card: two CSVs of what is on the page.

The specialist narrows with the two boxes, sees the count change, and takes the
file. The narrowing is applied to both tables, so the export can never hold
more than the page says it will.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import streamlit as st

from app.i18n import t
from app.reporting import export, places
from app.reporting.defects_view import _family_label, _status_label, exposure_for
from app.reporting.ui import card_head, html, note
from app.reports import defects as defect_rules


def _multiselect(label: str, options: Sequence[str], key: str) -> list[str]:
    return st.multiselect(label, list(options), default=[], key=key)


def render_export(
    lang: str,
    reports: Sequence[Mapping[str, Any]] | None,
    defects: Sequence[Mapping[str, Any]] | None,
    named: Mapping[str, Mapping[str, Any]] | None = None,
) -> None:
    """Two download buttons and the filters that decide what they hold.

    ``named`` is the street and area of each report, already resolved by the
    page. It is read here and never looked up here: a download button rebuilds
    its file on every rerun, so a lookup inside it would make the whole page
    wait on OpenStreetMap.
    """
    named = named or {}
    defect_places = places.for_defects(reports)
    with st.container(key="export-card"):
        html(card_head(t("export.title", lang)))
        html(note(t("export.caption", lang), lang))

        columns = st.columns(2, gap="medium")
        with columns[0]:
            families = _multiselect(
                t("export.filter_type", lang),
                defect_rules.KNOWN_FAMILIES,
                "export-families",
            )
        with columns[1]:
            statuses = _multiselect(
                t("export.filter_status", lang),
                defect_rules.STATUSES,
                "export-statuses",
            )

        shown_reports = export.filter_reports(
            reports, families=families, statuses=statuses, defects=defects
        )
        shown_defects = export.filter_defects(
            defects, families=families, statuses=statuses
        )

        st.caption(
            t(
                "export.counts",
                lang,
                reports=len(shown_reports),
                defects=len(shown_defects),
            )
        )
        if families:
            st.caption(
                t(
                    "export.narrowed_by",
                    lang,
                    names=", ".join(_family_label(value, lang) for value in families),
                )
            )
        if statuses:
            st.caption(
                t(
                    "export.narrowed_by_status",
                    lang,
                    names=", ".join(_status_label(value, lang) for value in statuses),
                )
            )

        buttons = st.columns(2, gap="medium")
        with buttons[0]:
            st.download_button(
                t("export.reports_button", lang),
                data=export.to_csv(
                    export.report_table(shown_reports, defects, lang, places=named),
                    export.REPORT_FIELDS,
                    lang,
                ),
                file_name=export.file_name(export.REPORT_KIND),
                mime="text/csv",
                key="export-reports",
                disabled=not shown_reports,
            )
        with buttons[1]:
            st.download_button(
                t("export.defects_button", lang),
                data=export.to_csv(
                    export.defect_table(
                        shown_defects,
                        lang,
                        exposure_by_id=exposure_for(shown_defects),
                        places=defect_places,
                    ),
                    export.DEFECT_FIELDS,
                    lang,
                ),
                file_name=export.file_name(export.DEFECT_KIND),
                mime="text/csv",
                key="export-defects",
                disabled=not shown_defects,
            )


__all__ = ["render_export"]
