"""Menu / Shift+F10 open the viewport context menu. QUICK_XVFB_EXTRA."""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import hold_reusable_main_window, reset_main_window

require_editor_qt()

from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.context_menu import (                        # noqa: E402
    KEY_FILLET, KEY_SKETCH_DELETE, KEY_SKETCH_ON_FACE,
    KEY_SKETCH_SMART_DIMENSION,
)
from kenforma.ui.keyboard_menu import (                       # noqa: E402
    clamp_inside_view, cursor_in_widget, cursor_inside_view,
    global_from_local, overlay_anchor_uv, project_overlay_uv,
    view_centre, widget_size,
)
from kenforma.ui.sketch_constraint import (                   # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_on_plane import place_on_standard     # noqa: E402

pytestmark = [
    pytest.mark.display,
    pytest.mark.xdist_group('real_display_focus'),
]


LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _hold_shared_window(qapp, tmp_path_factory):
    global _SHARED_WINDOW
    root = tmp_path_factory.mktemp('kf')
    with hold_reusable_main_window(settings_dir=root, home=root) as window:
        _SHARED_WINDOW = window
        yield
    _SHARED_WINDOW = None


_SHARED_WINDOW = None


class ShownMenu:
    """Captures entries and the global anchor without running QMenu.exec."""

    def __init__(self):
        self.entries = []
        self.at = None
        self.opened = 0

    def __call__(self, entries, at=None, toolbar=()):
        self.entries = list(entries)
        self.at = at
        self.opened += 1
        return None


def _keys(entries):
    found = []
    for item in entries:
        nested = getattr(item, 'entries', None)
        if nested:
            found.extend(_keys(nested))
        elif getattr(item, 'key', None):
            found.append(item.key)
    return found


def _window():
    window = _SHARED_WINDOW
    reset_main_window(window)
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    return window


@pytest.fixture
def window():
    """Reset helper: sit via the test, exit before the live-child guard."""
    w = _window()
    yield w
    reset_main_window(w)


def _arm(window):
    shown = ShownMenu()
    window._choose_from_menu = shown
    return shown


def _surface(window):
    """The 3D view the key filter treats as the view surface.

    Offscreen without PyOpenGL, ``_gl()`` is None and the opener
    uses the viewport widget itself.
    """
    return window._gl() or window._viewport


def _sit_line(window):
    window._editor.setText(LINE)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    line = next(
        item for item in overlay_entities(LINE, place_on_standard('xy'))
        if isinstance(item, OverlayLine) and item.name == 'L1')
    window._viewport.set_overlay_lines((line,))
    window._viewport.set_selected_overlay_lines((line,))
    return line


def _expected_anchor(window, surface, line):
    """Projected line midpoint, or the documented cursor / centre fallback."""
    width, height = widget_size(surface)
    pixel = project_overlay_uv(window._viewport, overlay_anchor_uv(line))
    if pixel is not None:
        x, y = clamp_inside_view(pixel[0], pixel[1], width, height)
    else:
        cursor = cursor_in_widget(surface)
        if cursor_inside_view(cursor, width, height):
            x, y = cursor
        else:
            x, y = view_centre(width, height)
    return global_from_local(surface, x, y)


def test_menu_key_and_shift_f10_open_sketch_entity_menu_at_midpoint(qapp, window):
    line = _sit_line(window)
    shown = _arm(window)
    surface = _surface(window)
    surface.resize(400, 300)
    surface.setFocus()
    QApplication.processEvents()

    QTest.keyClick(surface, Qt.Key.Key_Menu)
    QApplication.processEvents()
    assert shown.opened == 1
    assert window._viewport.last_menu_overlay is line
    keys = _keys(shown.entries)
    assert KEY_SKETCH_SMART_DIMENSION in keys
    assert KEY_SKETCH_DELETE in keys
    expected = _expected_anchor(window, surface, line)
    assert shown.at.x() == expected.x()
    assert shown.at.y() == expected.y()

    shown.opened = 0
    QTest.keyClick(surface, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    QApplication.processEvents()
    assert shown.opened == 1
    assert window._viewport.last_menu_overlay is line
    assert KEY_SKETCH_SMART_DIMENSION in _keys(shown.entries)


def test_menu_key_opens_face_menu_for_selected_face(qapp, window):
    window._selected_face_identifier = 'Pad.top'
    window._selected_instance_name = ''
    shown = _arm(window)
    surface = _surface(window)
    surface.resize(400, 300)
    surface.setFocus()
    QApplication.processEvents()

    QTest.keyClick(surface, Qt.Key.Key_Menu)
    QApplication.processEvents()
    assert shown.opened == 1
    keys = _keys(shown.entries)
    assert KEY_SKETCH_ON_FACE in keys
    assert KEY_FILLET in keys


def test_menu_keys_in_the_editor_do_not_open_the_viewport_menu(qapp, window):
    _sit_line(window)
    shown = _arm(window)
    editor = window._editor
    editor.setFocus()
    QApplication.processEvents()

    QTest.keyClick(editor, Qt.Key.Key_Menu)
    QTest.keyClick(editor, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    QApplication.processEvents()
    assert shown.opened == 0
    assert getattr(window._viewport, 'last_menu_overlay', None) is None
