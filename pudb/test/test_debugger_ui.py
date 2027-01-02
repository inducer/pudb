from __future__ import annotations

from io import StringIO
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import Mock

import pytest
from urwid import AttrSpec, CheckBox

from pudb.debugger import CONFIG, Debugger, DebuggerUI
from pudb.settings import edit_config
from pudb.source_view import SourceLine
from pudb.theme import get_palette


if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from urwid import ListBox, SimpleListWalker, Widget


def test_hidden_cmdline_does_not_take_focus(monkeypatch, tmp_path):
    monkeypatch.setitem(CONFIG, "hide_cmdline_win", True)
    monkeypatch.setitem(CONFIG, "hotkeys_toggle_cmdline_focus", "ctrl x")
    monkeypatch.setattr("pudb.debugger.get_save_config_path", lambda: str(tmp_path))
    size = (80, 24)
    ui = DebuggerUI(Mock(spec=Debugger), StringIO(), StringIO(), size)
    ui.source[:] = [SourceLine(ui, "pass")]

    ui.top.keypress(size, "down")
    assert ui.lhs_col.focus is ui.source_attr

    ui.top.keypress(size, "ctrl x")
    assert ui.lhs_col.focus is ui.cmdline_sigwrap
    assert ui.cmdline_on

    ui.top.keypress(size, "ctrl x")
    ui.top.keypress(size, "down")
    assert ui.lhs_col.focus is ui.source_attr
    assert not ui.cmdline_on


RECURSIVE_SOURCE = """\
def recurse(depth):
    if depth:
        recurse(depth - 1)
    return depth


after = 1
"""


def press_run_to_frame_line(
            monkeypatch: pytest.MonkeyPatch,
            tmp_path: Path,
            target_lineno: int,
            *,
            generated: bool = False,
        ) -> tuple[list[tuple[int, int]], list[str]]:
    """Run ``recurse(2)``, press ``T`` on *target_lineno* at the first stop and
    return the ``(depth, lineno)`` stops and the messages shown."""
    for module in ("pudb.debugger", "pudb.settings"):
        monkeypatch.setattr(f"{module}.get_save_config_path", lambda: str(tmp_path))

    namespace: dict[str, Any] = {}
    if generated:
        filename = "<generated>"
        namespace["_MODULE_SOURCE_CODE"] = RECURSIVE_SOURCE
    else:
        script = tmp_path / "recursive.py"
        script.write_text(RECURSIVE_SOURCE)
        filename = str(script)
    exec(compile(RECURSIVE_SOURCE, filename, "exec"), namespace)

    size = (80, 24)
    dbg = Debugger(stdin=StringIO(), stdout=StringIO(), term_size=size)
    stops: list[tuple[int, int]] = []
    messages: list[str] = []

    def record_message(msg: str, *_args: object, **_kwargs: object) -> None:
        messages.append(msg)

    def scripted_ui(*_args: object, **_kwargs: object) -> None:
        dbg.ui.quit_event_loop = False
        frame = dbg.curframe
        stops.append((cast("int", frame.f_locals["depth"]), frame.f_lineno))
        if len(stops) == 1:
            dbg.ui.source_list.focus_position = target_lineno - 1
            dbg.ui.source_sigwrap.keypress(size, "T")
        if not dbg.ui.quit_event_loop:
            dbg.set_continue()

    monkeypatch.setattr(dbg.ui, "message", record_message)
    monkeypatch.setattr(dbg.ui, "call_with_ui", scripted_ui)
    try:
        dbg.runcall(cast("Callable[[int], int]", namespace["recurse"]), 2)
    finally:
        dbg.close()
    return stops, messages


@pytest.mark.parametrize("generated", [False, True])
def test_run_to_cursor_in_frame_skips_recursive_calls(
            monkeypatch: pytest.MonkeyPatch,
            tmp_path: Path,
            generated: bool) -> None:
    stops, messages = press_run_to_frame_line(
        monkeypatch, tmp_path, 4, generated=generated)

    assert messages == []
    assert stops[:2] == [(2, 2), (2, 4)]


@pytest.mark.parametrize("target_lineno", [
    2,  # the current line
    7,  # outside the current function
])
def test_run_to_cursor_in_frame_rejects_unreachable_line(
            monkeypatch: pytest.MonkeyPatch,
            tmp_path: Path,
            target_lineno: int) -> None:
    stops, messages = press_run_to_frame_line(monkeypatch, tmp_path, target_lineno)

    assert len(messages) == 1
    assert stops == [(2, 2)]


@pytest.mark.parametrize("toggles", [0, 1, 2])
@pytest.mark.parametrize(("hide_cmdline_win", "open_by_hotkey"), [
    (False, False),
    (True, False),
    (True, True),
])
def test_cancelled_preferences_restore_cmdline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    hide_cmdline_win: bool,
    open_by_hotkey: bool,
    toggles: int,
) -> None:
    monkeypatch.setitem(CONFIG, "hide_cmdline_win", hide_cmdline_win)
    monkeypatch.setitem(CONFIG, "hotkeys_toggle_cmdline_focus", "ctrl x")
    monkeypatch.setattr("pudb.debugger.get_save_config_path", lambda: str(tmp_path))
    size = (80, 24)
    debugger = Mock(spec=Debugger, stack=[], curframe=Mock(f_locals={}, f_globals={}))
    ui = DebuggerUI(debugger, StringIO(), StringIO(), size)
    ui.source[:] = [SourceLine(ui, "pass")]
    if open_by_hotkey:
        ui.top.keypress(size, "ctrl x")  # pyright: ignore[reportUnknownMemberType]

    def cmdline_shown() -> bool:
        return b"Command line:" in b"\n".join(ui.lhs_col.render(size).text)

    shown_before = cmdline_shown()
    assert shown_before == (open_by_hotkey or not hide_cmdline_win)

    def toggle_and_cancel(
        lb: ListBox[int], _buttons: object, title: str  # pyright: ignore[reportUnusedParameter]
    ) -> bool:
        check_box, = (
            w for w in cast("SimpleListWalker[Widget]", lb.body)
            if isinstance(w, CheckBox)
            and "Hide command line" in str(w.get_label()))
        for _ in range(toggles):
            check_box.toggle_state()
        return False

    monkeypatch.setattr(ui, "dialog", toggle_and_cancel)
    edit_config(ui, CONFIG)

    assert CONFIG["hide_cmdline_win"] == hide_cmdline_win
    assert cmdline_shown() == shown_before


@pytest.mark.parametrize("theme", ["vim", "solarized"])
def test_light_theme_backgrounds(theme: str) -> None:
    palette = get_palette(True, theme)
    assert palette
    for name, _, bg, _, _, high_bg in palette:
        low = AttrSpec("default", bg, colors=16)
        high = AttrSpec("default", high_bg or bg, colors=256)
        assert low.background_number < 8, name
        assert high.background_high or high.background_number < 8, name
        if name == "source":
            # A terminal may assign the same color to black and bright white.
            assert high.background_number == 231
