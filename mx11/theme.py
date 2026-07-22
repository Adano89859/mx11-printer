"""Theme resolution for the optional Tkinter preview GUI.

Isolates the ``import ttkbootstrap`` try/except into one small, pure, fully
unit-tested seam. :func:`resolve_theme_toolkit` is the single entry point:
it reports whether ttkbootstrap is installed and, if so, hands back the
imported module plus the light/dark theme names to use. ``mx11-preview``
keeps working with no extras installed — the GUI shell falls back to plain
stdlib ``tkinter``/``ttk`` whenever :attr:`ThemeToolkit.available` is False.

Nothing here imports tkinter, so this module is exercised under headless CI.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Callable

#: Modern flat ttkbootstrap themes used for the light/dark toggle.
LIGHT_THEME = "flatly"
DARK_THEME = "darkly"


@dataclass(frozen=True)
class ThemeToolkit:
    """What the GUI shell needs to know to build itself.

    ``module`` is the imported ``ttkbootstrap`` package when ``available`` is
    True, or None when the GUI must fall back to plain ``tkinter``/``ttk``.
    """

    available: bool
    module: Any = None
    light_theme: str = LIGHT_THEME
    dark_theme: str = DARK_THEME

    def next_theme(self, current: str) -> str:
        """Toggle between the light and dark theme names.

        Any value other than the exact ``light_theme`` name is treated as
        dark-or-unknown, so an unrecognised starting value still lands on
        the light theme rather than raising.
        """
        return self.dark_theme if current == self.light_theme else self.light_theme


def resolve_theme_toolkit(
    import_module: Callable[[str], Any] = importlib.import_module,
) -> ThemeToolkit:
    """Try to import ttkbootstrap; fall back to plain ttk on ImportError.

    ``import_module`` is injectable so tests can simulate ttkbootstrap being
    present or absent without touching ``sys.modules`` or requiring the
    optional dependency to be installed.
    """
    try:
        module = import_module("ttkbootstrap")
    except ImportError:
        return ThemeToolkit(available=False, module=None)
    return ThemeToolkit(available=True, module=module)
