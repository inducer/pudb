from __future__ import annotations


__copyright__ = """
Copyright (C) 2026 University of Illinois Board of Trustees
Copyright (C) 2026 'mayuriphad' (via https://github.com/inducer/pudb/pull/761)
"""

__license__ = """
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
"""


import json
import sys
from bdb import Breakpoint
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from urwid import RadioButton


if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from urwid import ListBox, SimpleListWalker, Widget

    from pudb.settings import ConfDict


@pytest.fixture
def conf_dict(monkeypatch: pytest.MonkeyPatch) -> ConfDict:
    from pudb import settings

    def save_config(_conf_dict: ConfDict) -> None:
        pass

    monkeypatch.setattr(settings, "save_config", save_config)
    monkeypatch.setattr(settings, "_config_", [None])
    monkeypatch.setattr(settings, "XDG_CONFIG_DIRS", [])
    return settings.load_config()


@pytest.mark.parametrize("shell", ["classic", "ptipython"])
def test_edit_config_saves_selected_shell(conf_dict: ConfDict, shell: str) -> None:
    """Accepting the settings dialog with a named shell selected must not
    raise and must store that shell."""
    from pudb.settings import edit_config

    def accept(
        lb: ListBox[int],
        _buttons: Sequence[tuple[str, object] | None],
        **_kwargs: object,
    ) -> bool:
        for widget in cast("SimpleListWalker[Widget]", lb.body):
            base_widget = widget.base_widget
            if (isinstance(base_widget, RadioButton)
                    and base_widget.get_label() == shell):
                base_widget.set_state(True)
        return True

    ui = MagicMock(dialog=MagicMock(side_effect=accept))

    edit_config(ui, conf_dict)

    assert conf_dict["shell"] == shell


@pytest.fixture
def breakpoint_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from pudb import settings

    monkeypatch.setattr(settings, "XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "XDG_CONFIG_DIRS", [str(tmp_path)])
    config_dir = tmp_path / settings.XDG_CONF_RESOURCE
    config_dir.mkdir()
    return config_dir


def test_save_and_load_breakpoints(
    breakpoint_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pudb.settings import load_breakpoints, save_breakpoints

    monkeypatch.setattr(Breakpoint, "next", 1)
    monkeypatch.setattr(Breakpoint, "bplist", {})
    monkeypatch.setattr(Breakpoint, "bpbynumber", [None])
    script = tmp_path / "a,b:ç.py"
    script.write_text("x = 1\ny = 2\n", encoding="utf-8")
    condition = 'x in (1, 2) and "ç" != ""\n'
    conditional = Breakpoint(str(script), 1, cond=condition)
    unconditional = Breakpoint(str(script), 2)
    save_breakpoints([conditional, unconditional, conditional])

    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    saved_file = breakpoint_dir / f"saved-breakpoints-{version}.json"
    assert json.loads(saved_file.read_text(encoding="utf-8")) == {
        "breakpoints": [
            {"file": str(script), "line": 1, "condition": condition},
            {"file": str(script), "line": 2, "condition": None},
        ],
    }
    assert load_breakpoints() == [
        (str(script), 1, False, condition, None),
        (str(script), 2, False, None, None),
    ]


def test_legacy_breakpoints(breakpoint_dir: Path, tmp_path: Path) -> None:
    from pudb.settings import load_breakpoints, save_breakpoints

    script = tmp_path / "example.py"
    script.write_text("x = 1\ny = 2\n", encoding="utf-8")
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    (breakpoint_dir / f"saved-breakpoints-{version}").write_text(
        f"b {script}:1, x == 1\n", encoding="utf-8")
    (breakpoint_dir / f"breakpoints-{version}").write_text(
        f"b {script}:2\n", encoding="utf-8")

    assert load_breakpoints() == [
        (str(script), 1, False, "x == 1", None),
        (str(script), 2, False, None, None),
    ]
    save_breakpoints([])
    assert load_breakpoints() == [(str(script), 2, False, None, None)]


def test_load_skips_invalid_breakpoint_records(
    breakpoint_dir: Path, tmp_path: Path,
) -> None:
    from pudb.settings import SAVED_BREAKPOINTS_FILE_NAME, load_breakpoints

    script = tmp_path / "example.py"
    script.write_text("x = 1\n", encoding="utf-8")
    records = [
        None,
        {"file": str(script), "line": "1"},
        {"file": str(script), "line": True},
        {"file": str(script), "line": 1, "condition": 5},
        {"file": str(script), "line": 2},
        {"file": str(script), "line": 1, "condition": "x == 1"},
    ]
    (breakpoint_dir / SAVED_BREAKPOINTS_FILE_NAME).write_text(
        json.dumps({"breakpoints": records}), encoding="utf-8")

    assert load_breakpoints() == [(str(script), 1, False, "x == 1", None)]


def test_load_rejects_top_level_breakpoint_array(
    breakpoint_dir: Path, tmp_path: Path,
) -> None:
    from pudb.settings import SAVED_BREAKPOINTS_FILE_NAME, load_breakpoints

    script = tmp_path / "example.py"
    script.write_text("x = 1\n", encoding="utf-8")
    (breakpoint_dir / SAVED_BREAKPOINTS_FILE_NAME).write_text(
        json.dumps([{"file": str(script), "line": 1}]), encoding="utf-8")

    assert load_breakpoints() == []


@pytest.mark.parametrize("contents", ["[", "{}", '{"breakpoints": {}}'])
def test_load_skips_invalid_breakpoint_file(
    breakpoint_dir: Path, contents: str,
) -> None:
    from pudb.settings import SAVED_BREAKPOINTS_FILE_NAME, load_breakpoints

    (breakpoint_dir / SAVED_BREAKPOINTS_FILE_NAME).write_text(
        contents, encoding="utf-8")
    assert load_breakpoints() == []
