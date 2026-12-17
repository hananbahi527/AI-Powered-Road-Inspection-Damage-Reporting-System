"""What the citizen page promises and prints: the size limit, the field, the number.

Three lines a visitor reads before the demo, checked on the real page through
Streamlit's harness:

* the uploader states the limit the app actually enforces, not the server's;
* the tracking field carries its example and its hint as separate lines, in
  both languages, instead of a placeholder fighting Streamlit's own hint;
* the number after a send sits in its own block rather than inside the
  success line, because it is the one thing the citizen has to keep.

None of this needs the model weights.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database
from app import i18n  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

from app.reporting.uploads import MAX_UPLOAD_MB  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def new_app(monkeypatch, tmp_path, lang: str = "en") -> AppTest:
    """The app at its root, the way a visitor arrives."""
    monkeypatch.setenv("MATAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=90)
    app.session_state["language_choice"] = lang
    app.run()
    return app


def page_text(app: AppTest) -> str:
    """Everything the page puts on screen as text, the stylesheet left out."""
    parts = []
    for group in ("markdown", "caption", "text", "title", "header", "subheader"):
        for item in getattr(app, group):
            value = str(getattr(item, "value", ""))
            if value.lstrip().startswith("<style"):
                continue
            parts.append(value)
    return "\n".join(parts)


# --- the upload limit the page states ------------------------------------
def test_the_uploader_states_the_limit_the_app_enforces(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    assert not app.exception
    assert MAX_UPLOAD_MB == 20, "the app's own rule; the label follows it"
    assert app.file_uploader[0].proto.max_upload_size_mb == MAX_UPLOAD_MB, (
        "the dropzone must promise what the app allows, not the server's 200 MB"
    )


# --- the tracking field, its example and its hint ------------------------
@pytest.mark.parametrize(
    "lang, label, example, hint",
    [
        ("en", "Report number", "Example: MTB-0007", "The number is shown once"),
        ("ar", "رقم البلاغ", "مثال: MTB-0007", "الرقم بيظهر بعد ما البلاغ يتبعت"),
    ],
)
def test_the_tracking_field_keeps_its_example_and_its_hint_apart(
    monkeypatch, tmp_path, lang, label, example, hint
):
    app = new_app(monkeypatch, tmp_path, lang=lang)
    assert not app.exception

    field = app.text_input[0]
    assert field.label == label, "the label sits above the field"
    assert not field.proto.placeholder, (
        "a placeholder would be printed over Streamlit's own submit hint"
    )

    text = page_text(app)
    assert example in text, "the example is still on the page, as its own line"
    assert hint in text, "the hint is still on the page, as its own line"

    lines = [line for line in text.splitlines() if example in line or hint in line]
    assert len(lines) >= 2, "the example and the hint are not crammed into one line"
    assert not any(example in line and hint in line for line in lines)


# --- the number after a send ---------------------------------------------
def test_the_report_number_after_a_send_gets_its_own_block(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    app.session_state["saved"] = {
        "report": {
            "report_id": "0d0c1b2a-0000-4000-8000-000000000001",
            "report_no": 7,
            "image_path": "data/reports/images/road.jpg",
            "detections": [],
            "latitude": 30.0444,
            "longitude": 31.2357,
            "timestamp": "2026-12-17T10:00:00+00:00",
        },
        "matches": [],
        "notifications": [],
        "specialists": {},
    }
    app.run()
    assert not app.exception

    text = page_text(app)
    assert "mt-receipt-number" in text, "the number has its own block, not the success line"
    assert "MTB-0007" in text
    assert "Report number" in text, "the block says what the number is"
    assert any("Report saved" in str(item.value) for item in app.success)
    # The thank-you is the whole message: the two lines that used to sit under
    # it said what the page had already said, and are gone in both languages.
    assert "on the specialists' dashboard" not in text
    assert "analysis of this photo" not in text
    assert "report.on_map" not in i18n.STRINGS


# --- the lines on the gradient -------------------------------------------
def test_the_gradient_lines_follow_the_page_direction(monkeypatch, tmp_path):
    """Arabic puts the label, the example and the hint at the right edge.

    Streamlit pins markdown blocks to text-align:left, so every line that sits
    on the page gradient has to be listed in the rule that hands alignment back
    to the page direction; .mt-hint is what the tracking field uses.
    """
    app = new_app(monkeypatch, tmp_path, lang="ar")
    style = " ".join(str(item.value) for item in app.markdown if str(item.value).lstrip().startswith("<style"))
    assert ".mt-hint" in style, "the tracking lines are styled"
    rule = [line for line in style.splitlines() if "text-align:start !important" in line and ".mt-lede" in line]
    assert rule, "the direction rule is still there"
    assert ".mt-hint" in rule[0], "the tracking lines follow the page direction like the lede"
    assert ".st-key-track-form" in style, "the field label on the gradient is styled too"
