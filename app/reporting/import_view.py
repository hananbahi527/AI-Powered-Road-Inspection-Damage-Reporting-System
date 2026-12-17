"""The specialists' import card: a file of reports in, the same reports out.

The page only does what a page should: take the two files, show what the file
says row by row, and ask once before writing. The reading, the validation and
the storing live in ``app.reporting.bulk_import``, which needs no browser to
run.

The order matters. A specialist sees every row and every reason a row will be
skipped *before* the first insert, because a batch that half-imports is worse
than a batch that waits.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

import streamlit as st

import database
from app.i18n import t
from app.reporting import bulk_import, logic
from app.reporting.bulk_import import Batch, ImportFileError, ImportSummary
from app.reporting.ui import card_head, html, note

BATCH_KEY = "import_batch"
PHOTOS_KEY = "import_photo_bytes"
MATCH_KEY = "import_photo_match"
UNUSED_KEY = "import_photo_unused"
SUMMARY_KEY = "import_summary"
ROUND_KEY = "import_round"

MAX_BATCH_PHOTO_BYTES = 60 * 1024 * 1024


def _error_text(code: str, detail: str, lang: str) -> str:
    key = f"import.error.{code}"
    text = t(key, lang)
    if text == key:
        text = code
    if "{n}" in text and detail:
        return text.format(n=detail)
    return f"{text} ({detail})" if detail else text


def _reset_batch() -> None:
    for key in (BATCH_KEY, PHOTOS_KEY, MATCH_KEY, UNUSED_KEY):
        st.session_state.pop(key, None)


def _read(table: Any, photos: Sequence[Any], lang: str) -> None:
    """Parse the uploaded file into the preview, or say why it cannot be read."""
    if table is None:
        st.error(t("import.error.no_file", lang))
        return
    try:
        batch = bulk_import.parse_batch(getattr(table, "name", ""), table.getvalue())
    except ImportFileError as exc:
        st.error(_error_text(exc.code, exc.detail, lang))
        _reset_batch()
        return

    kept: dict[str, bytes] = {}
    too_big: list[str] = []
    total = 0
    for photo in photos or []:
        name = getattr(photo, "name", "")
        data = photo.getvalue()
        if len(data) > bulk_import.MAX_PHOTO_BYTES or total + len(data) > MAX_BATCH_PHOTO_BYTES:
            too_big.append(name)
            continue
        kept[name] = data
        total += len(data)

    matched, unused = bulk_import.match_photos(batch.rows, list(kept))
    st.session_state[BATCH_KEY] = batch
    st.session_state[PHOTOS_KEY] = kept
    st.session_state[MATCH_KEY] = matched
    st.session_state[UNUSED_KEY] = unused
    if too_big:
        st.warning(t("import.photo_too_big", lang, names=", ".join(too_big)))


def _run(
    batch: Batch,
    lang: str,
    detect: Callable[[bytes, str], Mapping[str, Any] | None] | None,
    image_dir: Any,
    create_report: Callable[..., Mapping[str, Any]] | None,
) -> None:
    photos: dict[str, bytes] = st.session_state.get(PHOTOS_KEY) or {}
    matched: dict[int, str] = st.session_state.get(MATCH_KEY) or {}
    by_line = {line: photos[name] for line, name in matched.items() if name in photos}

    try:
        existing = [logic.normalize_report(row) for row in database.get_all_reports()]
    except Exception:
        existing = []

    total = len(batch.rows)
    bar = st.progress(0.0, text=t("import.progress", lang, done=0, total=total))

    def on_progress(done: int, count: int) -> None:
        bar.progress(min(1.0, done / count) if count else 1.0, text=t("import.progress", lang, done=done, total=count))

    summary = bulk_import.run_import(
        batch.rows,
        by_line,
        create_report=create_report,
        detect=detect,
        existing=existing,
        image_dir=image_dir,
        on_progress=on_progress,
    )
    st.session_state[SUMMARY_KEY] = summary
    _reset_batch()
    st.session_state[ROUND_KEY] = int(st.session_state.get(ROUND_KEY, 0)) + 1
    st.rerun()


def _column_config(lang: str, fields: tuple[str, ...]) -> dict[str, Any]:
    """Narrow the columns that hold short values, so the table fits the card."""
    widths = {
        "import.col.row": "small",
        "import.col.location": "medium",
        "import.col.type": "medium",
        "import.col.note": "medium",
        "import.col.date": "small",
        "import.col.status": "small",
        "import.col.why": "medium",
        "import.col.report": "small",
        "import.col.notes": "large",
    }
    config = {}
    for key in fields:
        label = t(key, lang)
        config[label] = st.column_config.TextColumn(label, width=widths.get(key, "small"))
    return config


def _show_preview(
    batch: Batch,
    lang: str,
    detect: Callable[[bytes, str], Mapping[str, Any] | None] | None,
    image_dir: Any,
    create_report: Callable[..., Mapping[str, Any]] | None,
) -> None:
    html(
        card_head(
            t("import.preview_title", lang),
            t("import.preview_side", lang, ready=batch.ready_count, total=len(batch.rows)),
        )
    )
    st.dataframe(
        bulk_import.preview_rows(batch.rows, lang),
        hide_index=True,
        use_container_width=True,
        height=min(430, 40 + 35 * len(batch.rows)),
        column_config=_column_config(
            lang,
            (
                "import.col.row",
                "import.col.location",
                "import.col.type",
                "import.col.note",
                "import.col.date",
                "import.col.status",
                "import.col.why",
            ),
        ),
    )
    if batch.ignored_columns:
        st.caption(t("import.ignored_columns", lang, names=", ".join(batch.ignored_columns)))
    unused = st.session_state.get(UNUSED_KEY) or []
    if unused:
        st.caption(t("import.unmatched_photos", lang, names=", ".join(unused)))

    if batch.ready_count:
        html(note(t("import.note.hint", lang), lang))
        if st.button(
            t("import.confirm", lang, n=batch.ready_count),
            type="primary",
            key="import-confirm",
        ):
            _run(batch, lang, detect, image_dir, create_report)
    else:
        st.warning(t("import.result.none", lang))


def _show_summary(summary: ImportSummary, lang: str) -> None:
    html(card_head(t("import.result_title", lang), t("import.result_side", lang, imported=summary.imported)))
    st.caption(
        t(
            "import.result.counts",
            lang,
            imported=summary.imported,
            skipped=summary.skipped,
            failed=summary.failed,
        )
    )
    st.dataframe(
        bulk_import.summary_rows(summary, lang),
        hide_index=True,
        use_container_width=True,
        height=min(430, 40 + 35 * len(summary.rows)),
        column_config=_column_config(
            lang,
            (
                "import.col.row",
                "import.col.report",
                "import.col.status",
                "import.col.notes",
            ),
        ),
    )
    if st.button(t("import.result.clear", lang), key="import-clear"):
        st.session_state.pop(SUMMARY_KEY, None)
        st.rerun()


def render_bulk_import(
    lang: str,
    *,
    detect: Callable[[bytes, str], Mapping[str, Any] | None] | None = None,
    image_dir: Any = None,
    create_report: Callable[..., Mapping[str, Any]] | None = None,
) -> None:
    """The whole import tool, behind the specialists' access code."""
    open_by_default = bool(
        st.session_state.get(BATCH_KEY) or st.session_state.get(SUMMARY_KEY)
    )
    with st.expander(t("import.title", lang), expanded=open_by_default):
        html(note(t("import.intro", lang), lang))
        html(note(t("import.columns", lang), lang))

        round_no = int(st.session_state.get(ROUND_KEY, 0))
        table = st.file_uploader(
            t("import.file", lang),
            type=["csv", "xlsx"],
            key=f"import_table_{round_no}",
        )
        photos = st.file_uploader(
            t("import.photos", lang),
            type=["jpg", "jpeg", "png"],
            accept_multiple_files=True,
            key=f"import_photos_{round_no}",
        )
        if st.button(t("import.preview", lang), type="primary", key="import-read"):
            _read(table, photos, lang)

        batch = st.session_state.get(BATCH_KEY)
        if isinstance(batch, Batch) and batch.rows:
            _show_preview(batch, lang, detect, image_dir, create_report)

        summary = st.session_state.get(SUMMARY_KEY)
        if isinstance(summary, ImportSummary):
            _show_summary(summary, lang)


__all__ = ["render_bulk_import"]
