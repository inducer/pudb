from __future__ import annotations

import bdb
import gc
import sys
from io import StringIO
from types import ModuleType
from typing import TYPE_CHECKING

import pytest

from pudb.debugger import Debugger


if TYPE_CHECKING:
    from pathlib import Path
    from types import FrameType

    from pudb.debugger import OptExcInfo


def _make_debugger(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> Debugger:
    monkeypatch.setattr("pudb.debugger.get_save_config_path", lambda: str(tmp_path))
    monkeypatch.setattr("pudb.settings.load_breakpoints", list)
    monkeypatch.setattr(Debugger, "_current_debugger", [])
    return Debugger(stdin=StringIO(), stdout=StringIO(), term_size=(80, 24))


def test_step_next_exception_keeps_caller_frame(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    dbg = _make_debugger(monkeypatch, tmp_path)
    interactions: list[tuple[str, list[str], int, OptExcInfo | None]] = []

    def fake_call_with_ui(
        _func: object,
        exc_tuple: OptExcInfo | None = None,
        show_exc_dialog: bool = True,
    ) -> None:
        _ = show_exc_dialog
        stack_names = [frame.f_code.co_name for frame, _lineno in dbg.stack]
        interactions.append(
            (dbg.curframe.f_code.co_name, stack_names, dbg.curindex, exc_tuple)
        )
        if exc_tuple is None:
            dbg.set_next(dbg.curframe)
        else:
            dbg.set_quit()

    monkeypatch.setattr(dbg.ui, "call_with_ui", fake_call_with_ui)

    def failing() -> None:
        raise ValueError("boom")

    def caller() -> None:
        dbg.set_trace(paused=True)
        failing()

    try:
        with pytest.raises(bdb.BdbQuit):
            caller()
    finally:
        sys.settrace(None)
        dbg.close()

    assert len(interactions) == 2

    step_cur, step_stack, _, step_exc = interactions[0]
    assert step_cur == "caller"
    assert step_exc is None
    assert "test_step_next_exception_keeps_caller_frame" in step_stack

    exc_cur, exc_stack, exc_idx, exc_tuple = interactions[1]
    assert exc_tuple is not None
    assert exc_tuple[0] is ValueError
    assert exc_cur == "caller"
    assert exc_stack[exc_idx] == "caller"
    assert exc_stack[-2:] == ["caller", "failing"]
    assert "test_step_next_exception_keeps_caller_frame" in exc_stack


def test_post_mortem_avoids_duplicate_stack_frames(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    dbg = _make_debugger(monkeypatch, tmp_path)

    def noop(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(dbg.ui, "call_with_ui", noop)

    def inner() -> None:
        raise RuntimeError("inner boom")

    def outer() -> None:
        inner()

    exc_info: OptExcInfo | None = None
    outer_frame: FrameType | None = None
    try:
        outer()
    except RuntimeError:
        exc_info = sys.exc_info()
        assert exc_info[2] is not None
        outer_frame = exc_info[2].tb_next.tb_frame if exc_info[2].tb_next else None

    assert exc_info is not None
    assert outer_frame is not None

    try:
        dbg.enter_post_mortem(exc_info)  # pyright: ignore[reportUnknownMemberType]
        dbg.interaction(outer_frame, exc_info)

        stack_names = [frame.f_code.co_name for frame, _lineno in dbg.stack]
        assert stack_names == [
            "test_post_mortem_avoids_duplicate_stack_frames",
            "outer",
            "inner",
        ]
        assert dbg.curindex == len(dbg.stack) - 1
        assert dbg.curframe.f_code.co_name == "inner"
    finally:
        dbg.close()


def test_get_shortened_stack_trims_above_bottom_frame_with_tb(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    dbg = _make_debugger(monkeypatch, tmp_path)

    def inner() -> None:
        raise ZeroDivisionError("zero")

    def caller() -> None:
        inner()

    exc_info: OptExcInfo | None = None
    try:
        caller()
    except ZeroDivisionError:
        exc_info = sys.exc_info()

    assert exc_info is not None
    tb = exc_info[2]
    assert tb is not None
    caller_tb = tb.tb_next
    assert caller_tb is not None

    try:
        dbg.botframe = tb.tb_frame
        dbg.bottom_frame = caller_tb.tb_frame
        stack, index = dbg.get_shortened_stack(  # pyright: ignore[reportUnknownMemberType]
            caller_tb.tb_frame, caller_tb
        )
        stack_names = [frame.f_code.co_name for frame, _lineno in stack]
        assert stack_names == ["caller", "inner"]
        assert index == 0
    finally:
        dbg.close()


@pytest.mark.parametrize("attr", ["last_exc", "last_value"])
def test_pm_uses_last_unhandled_exception(
    monkeypatch: pytest.MonkeyPatch, attr: str
) -> None:
    # Inside sys.excepthook, sys.exc_info() is empty and the exception is
    # only available through sys.last_exc (3.12+) or sys.last_value.
    import pudb  # ruff:ignore[debugger]

    try:
        raise ValueError("boom")
    except ValueError as e:
        exc = e

    monkeypatch.delattr(sys, "last_exc", raising=False)
    monkeypatch.delattr(sys, "last_value", raising=False)
    monkeypatch.setattr(sys, attr, exc, raising=False)
    calls: list[tuple[object, ...]] = []

    def fake_post_mortem(*args: object) -> None:
        calls.append(args)

    monkeypatch.setattr(pudb, "post_mortem", fake_post_mortem)

    pudb.pm()

    assert calls == [(exc.__traceback__, ValueError, exc)]


def _collect_unraisables(
    monkeypatch: pytest.MonkeyPatch,
) -> list[sys.UnraisableHookArgs]:
    unraisables: list[sys.UnraisableHookArgs] = []
    monkeypatch.setattr(sys, "unraisablehook", unraisables.append)
    return unraisables


def test_failed_second_debugger_does_not_disturb_live_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    unraisables = _collect_unraisables(monkeypatch)
    dbg = _make_debugger(monkeypatch, tmp_path)

    with pytest.raises(ValueError, match="already exists"):
        Debugger(stdin=StringIO(), stdout=StringIO(), term_size=(80, 24))
    gc.collect()

    assert Debugger._current_debugger == [dbg]
    assert not unraisables


def test_close_after_failed_init_does_not_raise(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    unraisables = _collect_unraisables(monkeypatch)
    monkeypatch.setattr("pudb.debugger.get_save_config_path", lambda: str(tmp_path))
    monkeypatch.setattr(Debugger, "_current_debugger", [])

    def failing_ui(*args: object, **kwargs: object) -> None:
        raise RuntimeError("UI creation failed")

    monkeypatch.setattr("pudb.debugger.DebuggerUI", failing_ui)

    with pytest.raises(RuntimeError, match="UI creation failed"):
        Debugger(stdin=StringIO(), stdout=StringIO(), term_size=(80, 24))
    gc.collect()

    assert Debugger._current_debugger == []
    assert not unraisables


@pytest.mark.parametrize(("script_name", "source"), [
    ("latin1.py", b"# -*- coding: latin-1 -*-\nname = 'Jos\xe9'\n"),
    ("bom.py", b"\xef\xbb\xbfname = 'Jos\xc3\xa9'\n"),
    ('quote".py', b"name = 'Jos\xc3\xa9'\n"),
])
def test_runscript_reads_source_like_python(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    script_name: str,
    source: bytes,
) -> None:
    script = tmp_path / script_name
    script.write_bytes(source)

    # _runscript clears __main__ and installs a signal handler
    main = ModuleType("__main__")
    monkeypatch.setitem(sys.modules, "__main__", main)
    monkeypatch.setattr("pudb.set_interrupt_handler", lambda: None)

    dbg = _make_debugger(monkeypatch, tmp_path)
    dbg._continue_at_start = True  # pyright: ignore[reportPrivateUsage]
    try:
        dbg._runscript(str(script))  # pyright: ignore[reportPrivateUsage, reportUnknownMemberType]
    finally:
        sys.settrace(None)
        dbg.close()

    assert main.__dict__["name"] == "Jos\xe9"
