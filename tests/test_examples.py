"""Keeps the shipped examples runnable so they never silently bit-rot.

The examples double as documentation; if one stops running, the docs lie.
"""
import runpy
from pathlib import Path

import pytest

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def test_game_integration_demo_runs_green():
    example = EXAMPLES_DIR / "game_integration.py"
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(example), run_name="__main__")
    assert exit_info.value.code == 0
