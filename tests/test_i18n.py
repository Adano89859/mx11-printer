"""Tests for mx11.i18n — the GUI translation catalog.

The important guarantee is completeness: every supported language must define
exactly the same keys as English, so no untranslated (or misspelled) key can
reach the UI. This runs under headless CI because i18n touches no GUI.
"""
import pytest

from mx11 import i18n


def test_default_language_is_supported():
    assert i18n.DEFAULT_LANGUAGE in i18n.LANGUAGES
    assert i18n.DEFAULT_LANGUAGE in i18n.TRANSLATIONS


def test_languages_and_translations_match():
    assert set(i18n.LANGUAGES) == set(i18n.TRANSLATIONS)


@pytest.mark.parametrize("lang", sorted(i18n.LANGUAGES))
def test_every_language_has_the_same_keys_as_english(lang):
    english_keys = set(i18n.TRANSLATIONS[i18n.DEFAULT_LANGUAGE])
    assert set(i18n.TRANSLATIONS[lang]) == english_keys, (
        f"{lang} keys differ from English"
    )


@pytest.mark.parametrize("lang", sorted(i18n.LANGUAGES))
def test_no_blank_translations(lang):
    assert all(value.strip() for value in i18n.TRANSLATIONS[lang].values())


def test_translate_returns_language_specific_string():
    assert i18n.translate("print", "es") == "Imprimir"
    assert i18n.translate("print", "de") == "Drucken"


def test_translate_falls_back_to_english_for_unknown_language():
    assert i18n.translate("print", "xx") == i18n.TRANSLATIONS["en"]["print"]


def test_parameterized_strings_share_placeholders_across_languages():
    # Any '{...}' placeholder in the English string must exist in every
    # translation, or a .format() call in the GUI would raise KeyError.
    import re

    placeholder = re.compile(r"\{(\w+)\}")
    for key, english in i18n.TRANSLATIONS["en"].items():
        expected = set(placeholder.findall(english))
        for lang in i18n.LANGUAGES:
            got = set(placeholder.findall(i18n.TRANSLATIONS[lang][key]))
            assert got == expected, f"{lang}/{key} placeholders {got} != {expected}"
