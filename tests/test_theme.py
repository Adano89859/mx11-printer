"""Tests for mx11.theme — ttkbootstrap detection/fallback logic.

This is the only testable seam of the GUI theming: whether ttkbootstrap is
importable, and what light/dark theme names and toggle behaviour follow from
that. The Tkinter widgets themselves stay untested (headless CI has no
display); this module never imports tkinter.
"""
import pytest

from mx11 import theme


class _FakeTtkbootstrap:
    """Stand-in for the real ttkbootstrap module in "available" tests."""


def _raise_import_error(name: str):
    raise ImportError(f"No module named {name!r}")


class TestResolveThemeToolkit:
    def test_falls_back_when_ttkbootstrap_is_not_installed(self):
        toolkit = theme.resolve_theme_toolkit(import_module=_raise_import_error)
        assert toolkit.available is False
        assert toolkit.module is None

    def test_uses_ttkbootstrap_when_importable(self):
        fake = _FakeTtkbootstrap()
        toolkit = theme.resolve_theme_toolkit(import_module=lambda name: fake)
        assert toolkit.available is True
        assert toolkit.module is fake

    def test_default_theme_names_are_flatly_and_darkly(self):
        toolkit = theme.resolve_theme_toolkit(import_module=lambda name: object())
        assert toolkit.light_theme == "flatly"
        assert toolkit.dark_theme == "darkly"

    def test_real_import_resolves_when_ttkbootstrap_is_installed(self):
        # Sanity check against the real dependency. ttkbootstrap is the
        # optional [gui] extra, so environments without it (e.g. CI) skip
        # this instead of failing — the fallback path is covered above.
        pytest.importorskip("ttkbootstrap")
        toolkit = theme.resolve_theme_toolkit()
        assert toolkit.available is True
        assert toolkit.module is not None


class TestThemeToggle:
    def test_toggling_light_returns_dark(self):
        toolkit = theme.resolve_theme_toolkit(import_module=lambda name: object())
        assert toolkit.next_theme("flatly") == "darkly"

    def test_toggling_dark_returns_light(self):
        toolkit = theme.resolve_theme_toolkit(import_module=lambda name: object())
        assert toolkit.next_theme("darkly") == "flatly"

    def test_toggling_unknown_theme_defaults_to_light(self):
        toolkit = theme.resolve_theme_toolkit(import_module=lambda name: object())
        assert toolkit.next_theme("something_else") == "flatly"

    def test_unavailable_toolkit_still_toggles_names(self):
        toolkit = theme.resolve_theme_toolkit(import_module=_raise_import_error)
        assert toolkit.next_theme("flatly") == "darkly"
