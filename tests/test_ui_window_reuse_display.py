"""
tests/test_ui_window_reuse_display.py
=====================================
#3198 B3: ``reset_main_window`` on a real ``KenformaMainWindow``.

The stand-in in ``test_ui_window_reuse.py`` cannot see a stubbed
``_exit_sketch`` swallow the real exit, or ``setText`` restart timers.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                    # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from ._ui_window import (                                   # noqa: E402
    closing, remember_built_gl_widget, reset_main_window,
)

pytestmark = pytest.mark.display

SOURCE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_reset_drops_stubs_exits_the_sketch_and_stops_timers(qapp):
    window = KenformaMainWindow()
    remember_built_gl_widget(window)
    try:
        window._last_part = object()
        window._run_now = lambda: None
        window._editor.setText(SOURCE)
        window._sketch_on_standard('xy')
        assert window._sketch_on_plane.active is True
        assert window._viewport.sketch_plane is not None

        window._exit_sketch = lambda: None
        window._ask_extrude_edit = lambda *args, **kwargs: None
        window._editor.setText = lambda *args, **kwargs: None
        window._viewport._uv_at_event = lambda *args, **kwargs: None
        window._viewport.set_gizmo_mode(True)

        reset_main_window(window)

        assert window._sketch_on_plane.active is False
        assert window._viewport.sketch_plane is None
        assert '_exit_sketch' not in vars(window)
        assert '_ask_extrude_edit' not in vars(window)
        assert 'setText' not in vars(window._editor)
        assert '_uv_at_event' not in vars(window._viewport)
        assert window._run_timer.isActive() is False
        assert window._recovery_timer.isActive() is False
        assert window._editor.text() == ''
        assert window._dirty is False
        assert window._viewport.gizmo_mode is False
    finally:
        closing(window, destroy=True)
