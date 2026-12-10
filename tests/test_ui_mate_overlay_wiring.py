"""
tests/test_ui_mate_overlay_wiring.py
===================================
The mate-distance overlay, wired to a run. Display tier.

``tests/test_ui_mate_overlay.py`` decides what the marks say and needs
no display. This checks when the window fills the overlay, when a
mate click emphasises one gap, and that Ctrl+Shift+4 is bound.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtGui import QPixmap                            # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.ui.mate_overlay import MateDistanceMark      # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay       # noqa: E402
from ._ui_window import closing, without_gl

pytestmark = pytest.mark.display


class _Camera:
    def __init__(self, pos=(4.0, 4.0, 6.0), target=(0.0, 0.0, 0.0),
                 fov=45.0, distance=8.0):
        import numpy as np
        self._pos = np.array(pos, dtype=np.float64)
        self.target = np.array(target, dtype=np.float64)
        self.fov = fov
        self.distance = distance

    def position(self):
        return self._pos


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w)


def _faces(gap_m=0.00635):
    plate = SimpleNamespace(
        name='+Z', point_world=(0.0, 0.0, 0.0),
        instance=SimpleNamespace(name='plate'))
    block = SimpleNamespace(
        name='-Z', point_world=(0.0, 0.0, gap_m),
        instance=SimpleNamespace(name='block'))
    return plate, block


def _mate(name='stack_gap', offset_si=0.00635, kind='OFFSET'):
    a, b = _faces(offset_si)
    return SimpleNamespace(
        kind=SimpleNamespace(name=kind),
        name=name,
        offset_si=offset_si,
        entity_a=a,
        entity_b=b,
    )


def _result(*, success=True, assembly=None, part=None):
    return SimpleNamespace(
        success=success, assembly=assembly, part=part, drawing=None,
    )


class TestTheAction:

    def test_the_shortcut_exists(self, window):
        assert window._mate_distance_action is not None
        assert window._mate_distance_action.isCheckable()
        assert window._mate_distance_action.shortcut().toString() \
            == 'Ctrl+Shift+4'

    def test_toggling_it_is_remembered(self, window):
        window._mate_distance_action.setChecked(True)
        assert str(window._settings().value('mateDistanceVisible')).lower() \
            in ('true', '1')
        window._mate_distance_action.setChecked(False)
        assert str(window._settings().value('mateDistanceVisible')).lower() \
            in ('false', '0')


class TestTheOverlay:

    def test_an_assembly_run_fills_it(self, window):
        assembly = SimpleNamespace(mates=[_mate()], units=None)
        window._update_mate_distance(_result(assembly=assembly))
        marks = window._viewport.mate_distance_marks()
        assert len(marks) == 1
        assert marks[0].name == 'stack_gap'
        assert marks[0].label == '6.35 mm'
        assert marks[0].face_a == 'plate.+Z'
        assert marks[0].selected is True

    def test_a_part_run_empties_it(self, window):
        assembly = SimpleNamespace(mates=[_mate()], units=None)
        window._update_mate_distance(_result(assembly=assembly))
        window._update_mate_distance(_result(assembly=None, part=object()))
        assert window._viewport.mate_distance_marks() == ()

    def test_a_failed_run_empties_it(self, window):
        assembly = SimpleNamespace(mates=[_mate()], units=None)
        window._update_mate_distance(_result(assembly=assembly))
        window._update_mate_distance(
            _result(success=False, assembly=assembly))
        assert window._viewport.mate_distance_marks() == ()

    def test_hiding_it_does_not_drop_the_marks(self, window):
        assembly = SimpleNamespace(mates=[_mate()], units=None)
        window._update_mate_distance(_result(assembly=assembly))
        window._mate_distance_action.setChecked(False)
        assert window._viewport.mate_distance_visible() is False
        assert len(window._viewport.mate_distance_marks()) == 1
        window._mate_distance_action.setChecked(True)
        assert window._viewport.mate_distance_visible() is True

    def test_clicking_a_mate_emphasises_that_gap(self, window):
        lower = _mate(name='lower')
        upper = _mate(name='upper', offset_si=0.0127)
        assembly = SimpleNamespace(mates=[lower, upper], units=None)
        window._mate_result = _result(assembly=assembly)
        window._update_mate_distance(window._mate_result)
        assert [m.selected for m in window._viewport.mate_distance_marks()] \
            == [False, False]
        window._on_mate_selected('upper')
        marks = window._viewport.mate_distance_marks()
        assert [m.name for m in marks] == ['lower', 'upper']
        assert [m.selected for m in marks] == [False, True]
        assert '12.7 mm' in window._statusbar._msg_label.text()
        assert 'plate.+Z' in window._statusbar._msg_label.text()


class TestThePaint:

    def test_painting_marks_on_an_empty_part_run_does_not_abort(self, qapp):
        overlay = SketchOverlay()
        overlay.resize(400, 300)
        overlay.set_camera(_Camera())
        overlay.set_mate_distance_marks((
            MateDistanceMark(
                name='stack_gap', label='6.35 mm',
                face_a='plate.+Z', face_b='block.-Z',
                point_a=(0.0, 0.0, 0.0),
                point_b=(0.0, 0.0, 0.00635),
                selected=True,
            ),
        ))
        pixmap = QPixmap(overlay.size())
        pixmap.fill()
        overlay.render(pixmap)
        overlay.deleteLater()
