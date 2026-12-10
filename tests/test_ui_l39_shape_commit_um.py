"""
Typed sketch lengths in a micrometre file are micrometres (l39_409).

``_shape_commit_length`` scales the typed number by
``sketch_emit._M_PER_UNIT[file unit]``. That table had no ``um``, so a
micrometre sketch fell back to millimetres: typing 25 drew a 25 mm line
(1000x too long). The same table seeds the Fillet/Chamfer, Offset
Entities and Text dialogs, so each is value-tested here in a µm file:
the SI value it returns, the ``* um`` literal it writes, and copy that
reads ``µm`` (U+00B5), never ASCII ``um``. Offscreen, no display marker.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel              # noqa: E402

from kenforma.ui import sketch_emit                           # noqa: E402
from kenforma.ui.sketch_corner_dialog import SketchCornerDialog  # noqa: E402
from kenforma.ui.sketch_draw import TOOL_CENTERLINE, TOOL_LINE  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.sketch_text_dialog import SketchTextDialog   # noqa: E402

from .test_ui_sketch_typed_length import _Window, _type_length  # noqa: E402

MICRO = '\u00b5m'
_APP = QApplication.instance() or QApplication([])
UM_SOURCE = 'from kenforma.units import um\n'


@pytest.fixture(autouse=True)
def _flush_deferred_delete():
    """Delete this test's deleteLater() widgets before the next test.

    Without it each test's dialogs pile up as zombies for the whole
    xdist worker (the #4469 crash class). Teardown only; no timing.
    """
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _close(value, expected):
    return value == pytest.approx(expected, rel=1e-12, abs=0.0)


# -- the table ---------------------------------------------------------------

def test_table_has_micrometre():
    assert sketch_emit._M_PER_UNIT['um'] == 1e-6
    for unit, scale in (('m', 1.0), ('cm', 0.01), ('mm', 0.001),
                        ('inch', 0.0254), ('in', 0.0254)):
        assert sketch_emit._M_PER_UNIT[unit] == scale


# -- _shape_commit_length (mainwindow) ---------------------------------------

@pytest.mark.parametrize('tool', [TOOL_LINE, TOOL_CENTERLINE])
def test_typed_length_in_um_file_is_micrometres(tool):
    window = _Window(unit='um', tool=tool)
    assert window._file_length_unit() == 'um'
    _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    applied = window._viewport._draw_session.applied
    assert len(applied) == 1
    assert _close(applied[0], 25e-6)
    assert not _close(applied[0], 0.025)


def test_committed_um_length_writes_the_typed_literal():
    window = _Window(unit='um')
    _type_length(window, Qt.Key.Key_7, Qt.Key.Key_5, Qt.Key.Key_Return)
    (value_m,) = window._viewport._draw_session.applied
    assert sketch_emit._length_text(value_m, 'um', UM_SOURCE) == '75.0 * um'


@pytest.mark.parametrize('unit,expected', [
    ('mm', 0.025), ('inch', 0.635), ('cm', 0.25)])
def test_typed_length_other_units_unchanged(unit, expected):
    window = _Window(unit=unit)
    _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    (value_m,) = window._viewport._draw_session.applied
    assert _close(value_m, expected)


# -- _length_text fallback ---------------------------------------------------

def test_length_text_um_literal():
    assert sketch_emit._length_text(25e-6, 'um', UM_SOURCE) == '25.0 * um'


# -- Text: text_call_source + dialog -----------------------------------------

def test_text_call_source_writes_um_in_um_file():
    line = sketch_emit.text_call_source(
        {'unit': 'um', 'text': 'A', 'at': (25e-6, 0.0), 'height': 5e-6})
    assert line == "sk.text('A', at=(25.0 * um, 0.0 * um), height=5.0 * um)"
    assert '* mm' not in line


def test_text_call_source_mm_unchanged():
    line = sketch_emit.text_call_source(
        {'unit': 'mm', 'text': 'A', 'at': (0.025, 0.0), 'height': 0.005})
    assert line == "sk.text('A', at=(25.0 * mm, 0.0 * mm), height=5.0 * mm)"


def test_text_dialog_um():
    dialog = SketchTextDialog(text='A', height_m=5e-6, unit='um')
    try:
        assert _close(dialog._height.value(), 5.0)
        dialog._height.setValue(12.0)
        params = dialog.params()
        assert params['unit'] == 'um'
        assert _close(params['height'], 12e-6)
        labels = _form_labels(dialog)
        assert f'Height ({MICRO})' in labels
        assert 'Height (um)' not in labels
        assert 'Height (mm)' not in labels
    finally:
        dialog.deleteLater()


# -- Fillet / Chamfer dialog --------------------------------------------------

def test_fillet_dialog_um():
    dialog = SketchCornerDialog(kind='fillet', distance_m=5e-6, unit='um')
    try:
        assert _close(dialog._distance.value(), 5.0)
        assert dialog._first_caption.text() == f'Radius ({MICRO})'
        dialog._distance.setValue(8.0)
        assert _close(dialog.plan().distance_m, 8e-6)
    finally:
        dialog.deleteLater()


def test_chamfer_dialog_um_two_distances():
    dialog = SketchCornerDialog(
        kind='chamfer', distance_m=5e-6, distance2_m=3e-6, unit='um')
    try:
        assert dialog._first_caption.text() == f'Distance 1 ({MICRO})'
        assert dialog._mode.currentText() == 'Two distances'
        assert dialog._second_caption.text() == f'Distance 2 ({MICRO})'
        assert _close(dialog._second.value(), 3.0)
        plan = dialog.plan()
        assert _close(plan.distance_m, 5e-6)
        assert _close(plan.distance2_m, 3e-6)
    finally:
        dialog.deleteLater()


def test_fillet_dialog_mm_unchanged():
    dialog = SketchCornerDialog(kind='fillet', distance_m=0.005, unit='mm')
    try:
        assert dialog._first_caption.text() == 'Radius (mm)'
        assert _close(dialog.plan().distance_m, 0.005)
    finally:
        dialog.deleteLater()


# -- Offset Entities dialog ---------------------------------------------------

def test_offset_dialog_um():
    dialog = OffsetEntitiesDialog(distance_m=5e-6, side='left', unit='um')
    try:
        assert _close(dialog._distance.value(), 5.0)
        assert dialog._distance_label.text() == f'Distance ({MICRO})'
        for tip in (dialog._distance.toolTip(),
                    dialog._distance_label.toolTip()):
            assert f'({MICRO})' in tip
            assert '(um)' not in tip
        dialog._distance.setValue(40.0)
        assert _close(dialog.plan().distance_m, 40e-6)
    finally:
        dialog.deleteLater()


def test_offset_dialog_mm_unchanged():
    dialog = OffsetEntitiesDialog(distance_m=0.005, side='left', unit='mm')
    try:
        assert dialog._distance_label.text() == 'Distance (mm)'
        assert _close(dialog.plan().distance_m, 0.005)
    finally:
        dialog.deleteLater()


def _form_labels(dialog):
    return [w.text() for w in dialog.findChildren(QLabel)]
