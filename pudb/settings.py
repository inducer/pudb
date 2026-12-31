from __future__ import annotations


__copyright__ = """
Copyright (C) 2009-2017 Andreas Kloeckner
Copyright (C) 2014-2017 Aaron Meurer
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

import os
import sys
from configparser import ConfigParser
from functools import partial
from typing import TYPE_CHECKING, ClassVar, Literal, TypedDict, cast

from pydantic import BaseModel, ConfigDict, Field, OnErrorOmit

from pudb.lowlevel import get_breakpoint_invalid_reason, lookup_module, settings_log


if TYPE_CHECKING:
    from bdb import Breakpoint
    from collections.abc import Iterable, Sequence

    from urwid import CheckBox

    from pudb.debugger import DebuggerUI
    from pudb.var_view import Stringifier, VarAccessLevel


class ConfDict(TypedDict):
    shell: str
    theme: str
    line_numbers: bool
    seen_welcome: str
    sidebar_width: float
    variables_weight: float
    stack_weight: float
    breakpoints_weight: float
    current_stack_frame: Literal["top", "bottom"]
    stringifier: Stringifier
    custom_theme: str
    custom_stringifier: str
    custom_shell: str
    wrap_variables: bool
    default_variables_access_level: VarAccessLevel
    display: str
    prompt_on_quit: bool
    hide_cmdline_win: bool
    cmdline_height: float
    hotkeys_code: str
    hotkeys_variables: str
    hotkeys_stack: str
    hotkeys_breakpoints: str
    hotkeys_toggle_cmdline_focus: str


# see https://github.com/inducer/pudb/pull/453 for context
_home = os.environ.get("HOME", os.path.expanduser("~"))
XDG_CONF_RESOURCE = "pudb"
XDG_CONFIG_HOME = os.environ.get(
    "XDG_CONFIG_HOME",
    os.path.join(_home, ".config") if _home else None)

if XDG_CONFIG_HOME:
    XDG_CONFIG_DIRS = [XDG_CONFIG_HOME]
else:
    XDG_CONFIG_DIRS = os.environ.get("XDG_CONFIG_DIRS", "/etc/xdg").split(":")


def get_save_config_path():
    # This may not raise, as it is called during import.
    if not XDG_CONFIG_HOME:
        return None

    path = os.path.join(XDG_CONFIG_HOME, XDG_CONF_RESOURCE)
    try:
        os.makedirs(path, mode=0o700, exist_ok=True)
    except Exception:
        settings_log.exception("Failed to make config dir")

    return path


CONF_SECTION = "pudb"
CONF_FILE_NAME = "pudb.cfg"

_PYTHON_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}"
_LEGACY_SAVED_BREAKPOINTS_FILE_NAME = f"saved-breakpoints-{_PYTHON_VERSION}"
SAVED_BREAKPOINTS_FILE_NAME = f"{_LEGACY_SAVED_BREAKPOINTS_FILE_NAME}.json"
BREAKPOINTS_FILE_NAME = f"breakpoints-{_PYTHON_VERSION}"


_config_: list[ConfDict | None] = [None]


def load_config():
    # This may not raise, as it is called during import.

    # Only ever do this once
    if _config_[0] is not None:
        return _config_[0]

    from os.path import isdir, join

    cparser = ConfigParser()

    conf_dict: ConfDict = {}  # pyright: ignore[reportAssignmentType]
    try:
        cparser.read([
            join(cdir, XDG_CONF_RESOURCE, CONF_FILE_NAME)
            for cdir in XDG_CONFIG_DIRS if isdir(cdir)])

        if cparser.has_section(CONF_SECTION):
            conf_dict.update(cast("ConfDict",
                                  cast("object", dict(cparser.items(CONF_SECTION)))))
    except Exception:
        settings_log.exception("Failed to load config")

    conf_dict.setdefault("shell", "internal")
    conf_dict.setdefault("theme", "classic")
    conf_dict.setdefault("line_numbers", False)
    conf_dict.setdefault("seen_welcome", "a")

    conf_dict.setdefault("sidebar_width", 0.5)
    conf_dict.setdefault("variables_weight", 1)
    conf_dict.setdefault("stack_weight", 1)
    conf_dict.setdefault("breakpoints_weight", 1)

    conf_dict.setdefault("current_stack_frame", "top")

    conf_dict.setdefault("stringifier", "default")

    conf_dict.setdefault("custom_theme", "")
    conf_dict.setdefault("custom_stringifier", "")
    conf_dict.setdefault("custom_shell", "")

    conf_dict.setdefault("wrap_variables", True)
    conf_dict.setdefault("default_variables_access_level", "public")

    conf_dict.setdefault("display", "auto")

    conf_dict.setdefault("prompt_on_quit", True)

    conf_dict.setdefault("hide_cmdline_win", False)

    # hotkeys
    conf_dict.setdefault("hotkeys_code", "C")
    conf_dict.setdefault("hotkeys_variables", "V")
    conf_dict.setdefault("hotkeys_stack", "S")
    conf_dict.setdefault("hotkeys_breakpoints", "B")
    conf_dict.setdefault("hotkeys_toggle_cmdline_focus", "ctrl x")

    def normalize_bool_inplace(name: str):
        try:
            val = conf_dict[name]
            if isinstance(val, bool):
                return
            if val.lower() in ["0", "false", "off"]:  # pyright: ignore[reportUnknownMemberType]
                conf_dict[name] = False
            else:
                conf_dict[name] = True
        except Exception:
            settings_log.exception("Failed to process config")

    normalize_bool_inplace("line_numbers")
    normalize_bool_inplace("wrap_variables")
    normalize_bool_inplace("prompt_on_quit")
    normalize_bool_inplace("hide_cmdline_win")

    _config_[0] = conf_dict
    return conf_dict


def save_config(conf_dict: ConfDict):
    # This may not raise, as it is called during import.

    from os.path import join

    cparser = ConfigParser()
    cparser.add_section(CONF_SECTION)

    for key in sorted(conf_dict):
        cparser.set(CONF_SECTION, key, str(conf_dict[key]))

    try:
        save_path = get_save_config_path()
        if not save_path:
            return
        with open(join(save_path, CONF_FILE_NAME), "w", encoding="utf-8") as outf:
            cparser.write(outf)
    except Exception:
        settings_log.exception("Failed to save config")


def edit_config(ui: DebuggerUI, conf_dict: ConfDict):
    import urwid

    old_conf_dict = conf_dict.copy()
    # may differ from hide_cmdline_win if the command line was opened by hotkey
    old_cmdline_on = ui.cmdline_on

    def _update_theme():
        ui.setup_palette(ui.screen)
        ui.screen.clear()

    def _update_line_numbers():
        for sl in ui.source:
            sl._invalidate()  # pyright: ignore[reportPrivateUsage]

    def _update_prompt_on_quit():
        pass

    def _update_hide_cmdline_win():
        ui.update_cmdline_win()

    def _update_current_stack_frame():
        ui.update_stack()

    def _update_stringifier():
        import pudb.var_view
        pudb.var_view.custom_stringifier_dict = {}
        ui.update_var_view()

    def _update_default_variables_access_level():
        ui.update_var_view()

    def _update_wrap_variables():
        ui.update_var_view()

    def _update_config(
                check_box: CheckBox,
                new_state: bool,
                option_newvalue: tuple[str, str | None]
            ):
        option, newvalue = option_newvalue
        new_conf_dict: ConfDict = cast("ConfDict", cast("object", {option: newvalue}))
        if option == "theme":
            # only activate if the new state of the radio button is 'on'
            if new_state:
                if newvalue is None:
                    # Select the custom theme entry dialog
                    lb.set_focus(lb_contents.index(theme_edit_list_item))
                    return

                conf_dict.update({"theme": newvalue})
                _update_theme()

        elif option == "line_numbers":
            new_conf_dict["line_numbers"] = not check_box.get_state()
            conf_dict.update(new_conf_dict)
            _update_line_numbers()

        elif option == "prompt_on_quit":
            new_conf_dict["prompt_on_quit"] = not check_box.get_state()
            conf_dict.update(new_conf_dict)
            _update_prompt_on_quit()

        elif option == "hide_cmdline_win":
            new_conf_dict["hide_cmdline_win"] = not check_box.get_state()
            conf_dict.update(new_conf_dict)
            _update_hide_cmdline_win()

        elif option == "current_stack_frame":
            # only activate if the new state of the radio button is 'on'
            if new_state:
                conf_dict.update(new_conf_dict)
                _update_current_stack_frame()

        elif option == "stringifier":
            # only activate if the new state of the radio button is 'on'
            if new_state:
                if newvalue is None:
                    lb.set_focus(lb_contents.index(stringifier_edit_list_item))
                    return

                conf_dict["stringifier"] = cast("Stringifier", newvalue)
                _update_stringifier()

        elif option == "default_variables_access_level":
            # only activate if the new state of the radio button is 'on'
            if new_state:
                conf_dict.update(
                    default_variables_access_level=cast("VarAccessLevel", newvalue))
                _update_default_variables_access_level()

        elif option == "wrap_variables":
            new_conf_dict["wrap_variables"] = not check_box.get_state()
            conf_dict.update(new_conf_dict)
            _update_wrap_variables()

    heading = urwid.Text("This is the preferences screen for PuDB. "
        "Hit Ctrl-P at any time to get back to it.\n\n"
        "Configuration settings are saved in "
        "$HOME/.config/pudb or $XDG_CONFIG_HOME/pudb "
        "environment variable. If both variables are not set "
        "configurations settings will not be saved.\n")

    cb_line_numbers = urwid.CheckBox("Show Line Numbers",
            bool(conf_dict["line_numbers"]),
            on_state_change=partial(
                _update_config, option_newvalue=("line_numbers", None)))

    cb_prompt_on_quit = urwid.CheckBox("Prompt before quitting",
            bool(conf_dict["prompt_on_quit"]),
            on_state_change=partial(
                _update_config, option_newvalue=("prompt_on_quit", None)))

    hide_cmdline_win = urwid.CheckBox("Hide command line"
            f"({conf_dict['hotkeys_toggle_cmdline_focus']}) window "
                                      "when not in use",
            bool(conf_dict["hide_cmdline_win"]),
            on_state_change=partial(
                _update_config, option_newvalue=("hide_cmdline_win", None)))

    # {{{ shells

    shell_info = urwid.Text("This is the shell that will be "
            "used when you hit '!'.\n")
    shells = ["internal", "classic", "ipython", "ipython_kernel", "bpython",
              "ptpython", "ptipython"]
    known_shell = conf_dict["shell"] in shells
    shell_edit = urwid.Edit(edit_text=conf_dict["custom_shell"])
    shell_edit_list_item = urwid.AttrMap(shell_edit, "input", "focused input")

    shell_rb_group = []
    shell_rbs = [
            urwid.RadioButton(shell_rb_group, name,
                conf_dict["shell"] == name)
            for name in shells]+[
                urwid.RadioButton(shell_rb_group, "Custom:",
                not known_shell,
                on_state_change=partial(
                    _update_config, option_newvalue=("shell", None))),
                shell_edit_list_item,
                urwid.Text("\nTo use a custom shell, see examples/shell.py "
                    "in the pudb distribution. Enter the full path to a "
                    "file like it in the box above. '~' will be expanded "
                    "to your home directory. The file should contain a "
                    "function called pudb_shell(_globals, _locals) "
                    "at the module level. See the PuDB documentation for "
                    "more information."),
            ]

    # }}}

    # {{{ themes

    from pudb.themes import THEMES

    known_theme = conf_dict["theme"] in THEMES

    theme_rb_group = []
    theme_edit = urwid.Edit(edit_text=conf_dict["custom_theme"])
    theme_edit_list_item = urwid.AttrMap(theme_edit, "input", "focused input")
    theme_rbs = [
            urwid.RadioButton(theme_rb_group, name,
                conf_dict["theme"] == name,
                on_state_change=partial(
                    _update_config, option_newvalue=("theme", name)))
            for name in THEMES]+[
                urwid.RadioButton(theme_rb_group, "Custom:",
                    not known_theme,
                    on_state_change=partial(
                        _update_config, option_newvalue=("theme", None))),
                theme_edit_list_item,
                urwid.Text("\nTo use a custom theme, see examples/theme.py in the "
                    "pudb distribution. Enter the full path to a file like it in "
                    "the box above. '~' will be expanded to your home directory. "
                    "Note that a custom theme will not be applied until you close "
                    "this dialog."),
            ]

    # }}}

    # {{{ stack

    stack_rb_group = []
    stack_opts = ["top", "bottom"]
    stack_info = urwid.Text("Show the current stack frame at the\n")
    stack_rbs = [
            urwid.RadioButton(stack_rb_group, name,
                conf_dict["current_stack_frame"] == name,
                on_state_change=partial(
                    _update_config, option_newvalue=("current_stack_frame", name)))
            for name in stack_opts
            ]

    # }}}

    # {{{ stringifier

    from pudb.var_view import STRINGIFIERS
    stringifier_opts = list(STRINGIFIERS.keys())
    known_stringifier = conf_dict["stringifier"] in stringifier_opts
    stringifier_rb_group = []
    stringifier_edit = urwid.Edit(edit_text=conf_dict["custom_stringifier"])
    stringifier_info = urwid.Text(
        "This is the default function that will be called on variables in the "
        "variables list. You can also change this on a per-variable basis by "
        "selecting a variable and typing 'e' to edit the variable's display "
        "settings, or by typing one of d/t/r/s/i/c. Note that str and repr will "
        "be slower than the default, type, or id stringifiers.\n")
    stringifier_edit_list_item = urwid.AttrMap(stringifier_edit,
                                               "input", "focused input")
    stringifier_rbs = [
            urwid.RadioButton(stringifier_rb_group, name,
                conf_dict["stringifier"] == name,
                on_state_change=partial(
                    _update_config, option_newvalue=("stringifier", name)))
            for name in stringifier_opts
            ]+[
                urwid.RadioButton(stringifier_rb_group, "Custom:",
                    not known_stringifier,
                    on_state_change=partial(
                        _update_config, option_newvalue=("stringifier", None))),
                stringifier_edit_list_item,
                urwid.Text("\nTo use a custom stringifier, see "
                    "examples/stringifier.py in the pudb distribution. Enter the "
                    "full path to a file like it in the box above. "
                    "'~' will be expanded to your home directory. "
                    "The file should contain a function called pudb_stringifier() "
                    "at the module level, which should take a single argument and "
                    "return the desired string form of the object passed to it. "
                    "Note that if you choose a custom stringifier, the variables "
                    "view will not be updated until you close this dialog."),
            ]

    # }}}

    # {{{ variables access level

    default_variables_access_level_opts = ["public", "private", "all"]
    default_variables_access_level_rb_group = []
    default_variables_access_level_info = urwid.Text(
            "Set the default attribute visibility "
            "of variables in the variables list.\n"
            "\nNote that you can change this option on "
            "a per-variable basis by selecting the "
            "variable and pressing '*'.")
    default_variables_access_level_rbs = [
            urwid.RadioButton(default_variables_access_level_rb_group, name,
                conf_dict["default_variables_access_level"] == name,
                on_state_change=partial(
                    _update_config,
                    option_newvalue=("default_variables_access_level", name)))
            for name in default_variables_access_level_opts
            ]

    # }}}

    # {{{ wrap variables

    cb_wrap_variables = urwid.CheckBox("Wrap variables",
            bool(conf_dict["wrap_variables"]),
            on_state_change=partial(
                _update_config, option_newvalue=("wrap_variables", None)))

    wrap_variables_info = urwid.Text("\nNote that you can change this option on "
                                     "a per-variable basis by selecting the "
                                     "variable and pressing 'w'.")

    # }}}

    # {{{ display

    display_info = urwid.Text("What driver is used to talk to your terminal. "
            "'raw' has the most features (colors and highlighting), "
            "but is only correct for "
            "XTerm and terminals like it. 'curses' "
            "has fewer "
            "features, but it will work with just about any terminal. 'auto' "
            "will attempt to pick between the two based on availability and "
            "the $TERM environment variable.\n\n"
            "Changing this setting requires a restart of PuDB.")

    displays = ["auto", "raw", "curses"]

    display_rb_group = []
    display_rbs = [
            urwid.RadioButton(display_rb_group, name,
                conf_dict["display"] == name)
            for name in displays]

    # }}}

    lb_contents = (
            [heading,
                urwid.AttrMap(
                              urwid.Text("General:\n"),
                              "group head"),
                cb_line_numbers,
                cb_prompt_on_quit,
                hide_cmdline_win,
                urwid.AttrMap(
                              urwid.Text("\nShell:\n"),
                              "group head"),
                shell_info,
                *shell_rbs,
                urwid.AttrMap(
                              urwid.Text("\nTheme:\n"),
                              "group head"),
                *theme_rbs,
                urwid.AttrMap(
                                          urwid.Text("\nStack Order:\n"),
                                          "group head"),
                stack_info,
                *stack_rbs,
                urwid.AttrMap(
                              urwid.Text("\nVariable Stringifier:\n"),
                              "group head"),
                stringifier_info,
                *stringifier_rbs,
                urwid.AttrMap(
                              urwid.Text("\nVariables Attribute Visibility:\n"),
                              "group head"),
                default_variables_access_level_info,
                *default_variables_access_level_rbs,
                urwid.AttrMap(
                              urwid.Text("\nWrap Variables:\n"),
                              "group head"),
                cb_wrap_variables,
                wrap_variables_info,
                urwid.AttrMap(
                              urwid.Text("\nDisplay driver:\n"),
                              "group head"),
                display_info,
                *display_rbs]
            )

    lb = urwid.ListBox(urwid.SimpleListWalker(lb_contents))

    if ui.dialog(lb,         [
            ("OK", True),
            ("Cancel", False),
            ],
            title="Edit Preferences"):
        # Only update the settings here that instant-apply (above) doesn't take
        # care of.

        # if we had a custom theme, it wasn't updated live
        if theme_rb_group[-1].state:
            newvalue = theme_edit.get_edit_text()
            conf_dict.update(theme=newvalue, custom_theme=newvalue)
            _update_theme()

        # Ditto for custom stringifiers
        if stringifier_rb_group[-1].state:
            newvalue = stringifier_edit.get_edit_text()
            conf_dict.update(
                    stringifier=cast("Stringifier", newvalue),
                    custom_stringifier=newvalue)
            _update_stringifier()

        if shell_rb_group[-1].state:
            newvalue = shell_edit.get_edit_text()
            conf_dict.update(shell=newvalue, custom_shell=newvalue)
        else:
            # shell_rbs also holds the custom-shell widgets after the named shells
            for shell, shell_rb in zip(shells, shell_rbs[:len(shells)], strict=True):
                if shell_rb.get_state():
                    conf_dict["shell"] = shell

        for display, display_rb in zip(displays, display_rbs, strict=True):
            if display_rb.get_state():
                conf_dict["display"] = display

    else:  # The user chose cancel, revert changes
        conf_dict.update(old_conf_dict)
        _update_theme()
        # _update_line_numbers() is equivalent to _update_theme()
        ui.set_cmdline_state(old_cmdline_on)
        _update_current_stack_frame()
        _update_stringifier()


# {{{ breakpoint saving

_BreakpointLocation = tuple[str, int, bool, str | None, str | None]


class _SavedBreakpoint(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(strict=True)

    file: str = Field(pattern=r"^[^\x00]+$")
    line: int = Field(ge=1)
    condition: str | None = None


class _SavedBreakpoints(BaseModel):
    breakpoints: list[OnErrorOmit[_SavedBreakpoint]]


def parse_breakpoints(lines: Iterable[str]):
    # b [ (filename:lineno | function) [, "condition"] ]

    breakpoints: list[_BreakpointLocation] = []
    for arg in lines:
        if not arg:
            continue
        arg = arg[1:]

        filename = None
        lineno = None
        cond = None
        comma = arg.find(",")

        if comma > 0:
            # parse stuff after comma: "condition"
            cond = arg[comma+1:].lstrip()
            arg = arg[:comma].rstrip()

        colon = arg.rfind(":")
        funcname = None

        if colon > 0:
            filename = arg[:colon].strip()

            f = lookup_module(filename)
            if not f:
                continue
            else:
                filename = f

            arg = arg[colon+1:].lstrip()
            try:
                lineno = int(arg)
            except ValueError:
                continue
        else:
            continue

        if get_breakpoint_invalid_reason(filename, lineno) is None:
            breakpoints.append((filename, lineno, False, cond, funcname))

    return breakpoints


def get_breakpoints_file_name():
    from os.path import join
    save_path = get_save_config_path()
    if not save_path:
        return None
    else:
        return join(save_path, SAVED_BREAKPOINTS_FILE_NAME)


def _load_json_breakpoints(path: str) -> list[_BreakpointLocation]:
    with open(path, encoding="utf-8") as bp_file:
        saved = _SavedBreakpoints.model_validate_json(bp_file.read())

    breakpoints: list[_BreakpointLocation] = []
    for record in saved.breakpoints:
        filename = lookup_module(record.file)
        if filename and get_breakpoint_invalid_reason(filename, record.line) is None:
            breakpoints.append((filename, record.line, False, record.condition, None))

    return breakpoints


def load_breakpoints() -> list[_BreakpointLocation]:
    """Load and validate breakpoints from the configuration directories."""
    from os.path import join

    breakpoints: list[_BreakpointLocation] = []
    for cdir in XDG_CONFIG_DIRS:
        config_dir = join(cdir, XDG_CONF_RESOURCE)
        path = join(config_dir, SAVED_BREAKPOINTS_FILE_NAME)
        legacy_names = [BREAKPOINTS_FILE_NAME]
        try:
            breakpoints.extend(_load_json_breakpoints(path))
        except FileNotFoundError:
            # Once JSON exists, don't bring back deletions from the old save file.
            legacy_names.insert(0, _LEGACY_SAVED_BREAKPOINTS_FILE_NAME)
        except (OSError, ValueError):
            settings_log.exception("Failed to load breakpoints from %s", path)

        for name in legacy_names:
            try:
                with open(join(config_dir, name), encoding="utf-8") as bp_file:
                    breakpoints.extend(
                        parse_breakpoints(line.strip() for line in bp_file))
            except OSError:
                pass

    return breakpoints


def save_breakpoints(bp_list: Sequence[Breakpoint]):
    """
    :arg bp_list: a list of `bdb.Breakpoint` objects
    """
    save_path = get_breakpoints_file_name()
    if not save_path:
        return

    locations = dict.fromkeys((bp.file, bp.line, bp.cond) for bp in bp_list)
    saved = _SavedBreakpoints(breakpoints=[
        _SavedBreakpoint(file=filename, line=lineno, condition=cond)
        for filename, lineno, cond in locations
    ])
    with open(save_path, "w", encoding="utf-8") as bp_file:
        bp_file.write(saved.model_dump_json(indent=2) + "\n")

# }}}

# vim:foldmethod=marker
