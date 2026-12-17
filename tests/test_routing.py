"""The two pages: the citizen page at / and the specialists' page at /specialists.

These drive the real app through Streamlit's test harness, so they check the
thing that matters for the demo: what a visitor gets at the root, and that the
specialists' board is only reachable by its own address and the access code.

None of this needs the model weights.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import database  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
CITIZEN_PAGE = "views/citizen.py"
SPECIALISTS_PAGE = "views/specialists.py"


def new_app(monkeypatch, tmp_path, lang: str = "en") -> AppTest:
    """The app at its root, the way a visitor arrives."""
    monkeypatch.setenv("MATAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "matab.db")
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=90)
    app.session_state["language_choice"] = lang
    app.run()
    return app


def open_specialists(
    monkeypatch, tmp_path, lang: str = "en", unlock: bool = True
) -> AppTest:
    """The app at /specialists, with the code already accepted unless asked."""
    app = new_app(monkeypatch, tmp_path, lang=lang)
    if unlock:
        app.session_state["specialists_unlocked"] = True
    return app.switch_page(SPECIALISTS_PAGE).run()


def button(app: AppTest, label: str):
    matches = [item for item in app.button if item.label == label]
    assert matches, f"button {label!r} not found in {[b.label for b in app.button]}"
    return matches[0]


def language_switch(app: AppTest, code: str):
    matches = [item for item in app.button if item.key == f"lang-{code}"]
    assert matches, f"no {code!r} language button in {[b.label for b in app.button]}"
    return matches[0]


def page_text(app: AppTest) -> str:
    """Everything the page puts on screen as text, links included.

    The injected stylesheet is left out: it carries class names, not content.
    """
    parts = []
    for group in ("markdown", "caption", "html", "text", "title", "header", "subheader"):
        for item in getattr(app, group):
            value = str(getattr(item, "value", ""))
            if value.lstrip().startswith("<style"):
                continue
            parts.append(value)
    return "\n".join(parts)


def save(lat: float, lon: float, name: str = "D40-Pothole") -> dict:
    return database.create_report(
        {
            "image_path": f"data/reports/images/{lat}-{lon}.jpg",
            "detections": [
                {
                    "class_id": 3,
                    "class_name": name,
                    "confidence": 0.8,
                    "bbox": {"x1": 1, "y1": 1, "x2": 50, "y2": 50},
                }
            ],
            "latitude": lat,
            "longitude": lon,
            "is_duplicate": False,
            "timestamp": "2026-12-17T10:00:00+00:00",
        }
    )


# --- the citizen page at the root ----------------------------------------
def test_the_root_page_is_the_citizen_page(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    assert not app.exception
    assert app.title[0].value == "Report road damage"
    assert app.file_uploader, "the citizen still starts from a photo"
    assert "specialists_code" not in [
        item.key for item in app.text_input
    ], "the access code belongs to the specialists' page only"


def test_the_citizen_page_has_no_sidebar_and_no_page_menu(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    assert not app.sidebar.radio
    assert not app.sidebar.button
    assert not app.sidebar.markdown
    assert not app.page_link, "no page menu entry anywhere"


def test_the_citizen_page_offers_no_way_to_the_specialists_page(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    assert not app.exception

    # No link of any kind, and no button that would take a visitor there.
    assert not app.link_button
    assert not app.page_link
    assert not any("specialist" in item.label.lower() for item in app.button)
    assert not any("مختص" in item.label for item in app.button)

    # No anchor and no address either. The page may talk about the specialists
    # (the hero does); what it must not carry is a way to get to their page.
    text = page_text(app)
    assert "/specialists" not in text
    assert not any(
        "specialists" in line.lower() for line in text.splitlines() if "href" in line.lower()
    )


def test_the_specialists_address_is_not_reachable_by_a_query_parameter(
    monkeypatch, tmp_path
):
    """The old ?page=specialists shortcut is gone; the address is the only way."""
    app = new_app(monkeypatch, tmp_path)
    app.query_params["page"] = "specialists"
    app.run()
    assert not app.exception
    assert "specialists_code" not in [
        item.key for item in app.text_input
    ], "a query parameter must not open the board"
    assert app.title[0].value == "Report road damage"


# --- the specialists page at /specialists --------------------------------
def test_the_specialists_address_asks_for_the_code(monkeypatch, tmp_path):
    app = open_specialists(monkeypatch, tmp_path, unlock=False)
    assert not app.exception
    assert [item.key for item in app.text_input] == ["specialists_code"]
    assert not app.dataframe, "the board stays closed until the code is right"
    assert not app.title, "the gate is the whole page"
    assert any("Access code needed" in str(item.value) for item in app.markdown)


def test_a_wrong_code_keeps_the_board_closed(monkeypatch, tmp_path):
    app = open_specialists(monkeypatch, tmp_path, unlock=False)
    app.text_input(key="specialists_code").set_value("not-the-code")
    button(app, "Open the map").click()
    app.run()
    assert not app.exception
    assert any("not right" in item.value for item in app.error)
    assert not app.dataframe, "a wrong code leaves the board closed"


def test_the_team_code_opens_the_board(monkeypatch, tmp_path):
    app = open_specialists(monkeypatch, tmp_path, unlock=False)
    app.text_input(key="specialists_code").set_value("matab2026")
    button(app, "Open the map").click()
    app.run()
    assert not app.exception
    assert app.session_state["specialists_unlocked"] is True
    assert not app.text_input, "the gate is gone once the code is accepted"


def test_the_board_renders_its_views_on_the_new_address(monkeypatch, tmp_path):
    """The map, the totals and the reports table, on /specialists."""
    app = open_specialists(monkeypatch, tmp_path)
    save(30.0444, 31.2357)
    app.run()
    assert not app.exception
    assert app.metric, "the totals are on the board"
    assert app.dataframe, "the reports table is on the board"
    assert "specialists_code" not in [item.key for item in app.text_input]


def test_the_empty_board_links_back_to_the_citizen_page(monkeypatch, tmp_path):
    app = open_specialists(monkeypatch, tmp_path)
    assert not app.exception
    assert [item.label for item in app.page_link] == ["Open the report page"]


# --- the language switch on both pages -----------------------------------
def test_both_pages_carry_the_en_ar_switch_and_nothing_else_does(
    monkeypatch, tmp_path
):
    citizen = new_app(monkeypatch, tmp_path)
    assert [item.label for item in citizen.button][:2] == ["EN", "عربي"]
    assert not citizen.radio, "the switch is the only language control"

    board = open_specialists(monkeypatch, tmp_path, unlock=False)
    assert [item.label for item in board.button][:2] == ["EN", "عربي"]


def test_the_switch_changes_the_language_on_the_citizen_page(monkeypatch, tmp_path):
    app = new_app(monkeypatch, tmp_path)
    language_switch(app, "ar").click()
    app.run()
    assert not app.exception
    assert app.title[0].value == "بلّغ عن ضرر في الطريق"

    language_switch(app, "en").click()
    app.run()
    assert app.title[0].value == "Report road damage"


def test_the_language_chosen_on_one_page_is_still_chosen_on_the_other(
    monkeypatch, tmp_path
):
    app = new_app(monkeypatch, tmp_path)
    language_switch(app, "ar").click()
    app.run()

    app.session_state["specialists_unlocked"] = True
    app.switch_page(SPECIALISTS_PAGE).run()
    assert not app.exception
    assert app.session_state["language_choice"] == "ar"
    texts = list(app.markdown) + list(app.caption)
    assert any("المختصين" in str(item.value) for item in texts)


def test_the_specialists_gate_is_in_the_chosen_language(monkeypatch, tmp_path):
    app = open_specialists(monkeypatch, tmp_path, lang="ar", unlock=False)
    assert not app.exception
    assert app.text_input[0].label == "كود الدخول"
    assert any("محتاج كود الدخول" in str(item.value) for item in app.markdown)


# --- what the specialists' notification points at ------------------------
def test_the_notification_links_to_the_specialists_address():
    from app import notifications

    report = {
        "report_id": "abc-123",
        "image_path": "data/reports/images/road.jpg",
        "detections": [
            {
                "class_name": "D40-Pothole",
                "confidence": 0.91,
                "bbox": {"x1": 1, "y1": 2, "x2": 3, "y2": 4},
            }
        ],
        "latitude": 30.0444,
        "longitude": 31.2357,
        "timestamp": "2026-12-09T18:00:00+00:00",
        "is_duplicate": False,
    }
    message = notifications.build_message(report, "en")
    assert notifications.APP_URL + "/specialists" in message
    assert "?page=" not in message


def test_the_tracking_page_is_a_tab_on_the_citizen_page(monkeypatch, tmp_path):
    """The citizen's lookup belongs to the citizen page, not a third address."""
    app = new_app(monkeypatch, tmp_path)
    assert not app.exception
    labels = [item.label for item in app.button]
    assert "Show my report" in labels, "the lookup is on the citizen page"
    assert app.text_input and app.text_input[0].label == "Report number"
    assert "/specialists" not in page_text(app)


def test_the_citizen_page_still_reports_a_damage(monkeypatch, tmp_path):
    """Both citizen jobs are there: the report flow and the lookup."""
    app = new_app(monkeypatch, tmp_path)
    assert not app.exception
    assert app.file_uploader, "the report flow is on the page"
    assert app.title[0].value == "Report road damage"
