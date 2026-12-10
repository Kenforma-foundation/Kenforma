"""
Window helpers for typed length on Line / Centerline.

Stubs the viewport and draw session. No display, no KenformaGLViewport.
"""

from __future__ import annotations

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_draw import TOOL_CENTERLINE, TOOL_LINE  # noqa: E402
from kenforma.ui.viewport_keys import ViewportKeyFilter      # noqa: E402


class _Session:
    def __init__(self):
        self.length_stage = True
        self.applied = []
        self.draft = None

    def apply_number(self, value_m):
        self.applied.append(value_m)
        return object()


class _Signal:
    def __init__(self):
        self.emitted = []

    def emit(self, stroke):
        self.emitted.append(stroke)


class _Viewport:
    def __init__(self, tool=TOOL_LINE):
        self.sketch_tool = tool
        self.sketch_plane = object()
        self.smart_dimension = False
        self._draw_session = _Session()
        self.sketchDrawn = _Signal()


class _Editor:
    def __init__(self, unit):
        self._text = f'from kenforma.units import {unit}\n'

    def text(self):
        return self._text


class _Status:
    def show_message(self, message):
        self.last = message


class _Window:
    _shape_reset_length = KenformaMainWindow._shape_reset_length
    _shape_length_stage = KenformaMainWindow._shape_length_stage
    _shape_begin_length = KenformaMainWindow._shape_begin_length
    _shape_type_length_digit = KenformaMainWindow._shape_type_length_digit
    _shape_show_length = KenformaMainWindow._shape_show_length
    _shape_commit_length = KenformaMainWindow._shape_commit_length
    _file_length_unit = KenformaMainWindow._file_length_unit

    def __init__(self, unit='mm', tool=TOOL_LINE):
        self._viewport = _Viewport(tool)
        self._editor = _Editor(unit)
        self._statusbar = _Status()
        self._shape_length_buf = ''
        self._shape_length_mode = False


class _Filt:
    _drawing_document = ViewportKeyFilter._drawing_document
    _route_shape_keys = ViewportKeyFilter._route_shape_keys

    def __init__(self, window):
        self._window = window

    def _typing_key(self, watched):
        return False


class _Key:
    def __init__(self, key, *, keypad=False):
        self._key = key
        self._keypad = keypad

    def key(self):
        return self._key

    def modifiers(self):
        if self._keypad:
            return Qt.KeyboardModifier.KeypadModifier
        return Qt.KeyboardModifier.NoModifier

    def isAutoRepeat(self):
        return False


def _type_length(window, *keys):
    filt = _Filt(window)
    watched = window._viewport
    for key in keys:
        assert filt._route_shape_keys(
            watched, _Key(key), QEvent.Type.KeyPress) is True


def test_line_typed_length_uses_the_file_unit():
    mm = _Window(unit='mm')
    _type_length(mm, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    assert mm._viewport._draw_session.applied == [0.025]

    inch = _Window(unit='inch')
    _type_length(inch, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    assert inch._viewport._draw_session.applied == [0.635]


def test_keypad_digits_are_not_consumed():
    window = _Window(unit='mm')
    filt = _Filt(window)
    assert filt._route_shape_keys(
        window._viewport, _Key(Qt.Key.Key_2, keypad=True),
        QEvent.Type.KeyPress) is False
    assert window._shape_length_buf == ''
    assert window._viewport._draw_session.applied == []


def test_centerline_typed_length_uses_the_file_unit():
    mm = _Window(unit='mm', tool=TOOL_CENTERLINE)
    _type_length(mm, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    assert mm._viewport._draw_session.applied == [0.025]

    inch = _Window(unit='inch', tool=TOOL_CENTERLINE)
    _type_length(inch, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    assert inch._viewport._draw_session.applied == [0.635]
