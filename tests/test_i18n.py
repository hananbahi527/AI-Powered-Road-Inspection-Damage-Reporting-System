"""Both languages must resolve every key, with matching placeholders."""

from __future__ import annotations

import pytest

from app import i18n


def test_every_key_exists_in_every_language():
    assert i18n.missing_keys() == []


def test_every_string_has_a_column_for_each_declared_language():
    for key, entry in i18n.STRINGS.items():
        assert set(entry) == set(i18n.LANGUAGES), key


def test_no_placeholder_mismatch_between_languages():
    assert i18n.placeholder_mismatches() == {}


def test_arabic_is_not_just_the_english_text():
    assert i18n.untranslated_keys() == []


@pytest.mark.parametrize("lang", list(i18n.LANGUAGES))
def test_every_key_resolves_in_each_language(lang):
    for key in i18n.STRINGS:
        assert i18n.t(key, lang).strip(), key


def test_unknown_key_falls_back_to_the_key_itself():
    assert i18n.t("does.not.exist", "en") == "does.not.exist"


def test_missing_translation_falls_back_to_english(monkeypatch):
    monkeypatch.setitem(i18n.STRINGS, "test.only_english", {"en": "Only English"})
    assert i18n.t("test.only_english", "ar") == "Only English"
    assert "test.only_english" in i18n.missing_keys()


def test_placeholders_are_filled_in_both_languages():
    assert "3" in i18n.t("notify.sent_chats", "en", count=3)
    assert "3" in i18n.t("notify.sent_chats", "ar", count=3)


def test_only_arabic_is_right_to_left():
    assert i18n.is_rtl("ar") is True
    assert i18n.is_rtl("en") is False
    assert i18n.is_rtl("fr") is False


def test_english_is_the_default_language():
    assert i18n.DEFAULT_LANGUAGE == "en"
    assert i18n.LANGUAGES["en"] == "English"
    assert i18n.t("report.title") == "Report road damage"
