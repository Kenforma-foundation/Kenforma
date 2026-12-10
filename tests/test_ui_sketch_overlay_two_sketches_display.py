"""#3375 T1 — window-route construction dash with two sketches loaded.

Display-marked and listed in QUICK_XVFB_EXTRA. Stub GL only.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QSettings, Qt                      # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget           # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.sketch_constraint import OverlayLine       # noqa: E402
from kenforma.ui.sketch_overlay import (                    # noqa: E402
    SketchOverlay, _build_projection,
)
from kenforma.units import execute_kenforma_source          # noqa: E402
from tests.test_ui_sketch_overlay_pen_cache import (        # noqa: E402
    TWO_SKETCH_SRC, _Camera, _PenRecorder,
)

pytestmark = pytest.mark.display


class _GL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = SketchOverlay()
        self._overlay.resize(400, 300)
        self._overlay.set_camera(_Camera())

    def load_part(self, part, *, keep_camera=False):
        del part, keep_camera
        return False


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    del qapp
    ini = tmp_path / 'kenforma.ini'
    (tmp_path / 'projects' / '.git').mkdir(parents=True)

    def _settings(self):
        return QSettings(str(ini), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    with without_gl():
        w = KenformaMainWindow()
    gl = _GL()
    w._viewport._gl_widget = gl
    w._viewport._get_or_create_gl = lambda: gl
    w._run_timer.stop()
    rec = getattr(w, '_recovery_timer', None)
    if rec is not None:
        rec.stop()
    yield w
    closing(w, destroy=True)


def test_construction_diagonal_is_dashed_on_the_window_two_sketch_route(
        window, monkeypatch):
    """#3375 T1: Edit Sketch on profile; L5 is DashDot, L1 is Solid."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    part = execute_kenforma_source(TWO_SKETCH_SRC)['part']
    window._editor.setText(TWO_SKETCH_SRC)
    window._last_part = part
    window._viewport._part = part
    window._run_timer.stop()
    window._selected_feature_name = 'profile'
    assert window._edit_feature('profile') is True
    window._refresh_overlay_lines()
    assert window._sitting_feature_pin() is not None
    live = window._sitting_live_sketch()
    assert live is not None
    assert getattr(live.get_entity('L5'), 'name', '') == 'L5'

    overlay = window._viewport._sketch_overlay()
    assert overlay is not None
    diag = next(
        item for item in overlay.committed_entities
        if isinstance(item, OverlayLine) and item.name == 'L5')
    side = next(
        item for item in overlay.committed_entities
        if isinstance(item, OverlayLine) and item.name == 'L1')
    assert diag.construction_name == 'CL'
    cache = overlay._entity_pen_cache(None, suppressed=False)
    assert cache(diag).style() == Qt.PenStyle.DashDotLine
    assert cache(side).style() == Qt.PenStyle.SolidLine
    mvp = _build_projection(_Camera(), 400, 300)
    painter = _PenRecorder()
    overlay._draw_committed_entities(painter, mvp, 400, 300)
    assert cache(diag) in painter.pens
