from io import StringIO
from unittest.mock import Mock

import pytest
from urwid import AttrSpec

from pudb.debugger import CONFIG, Debugger, DebuggerUI
from pudb.source_view import SourceLine
from pudb.theme import get_palette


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
