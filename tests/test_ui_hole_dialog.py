"""
tests/test_ui_hole_dialog.py
===========================
The Place-hole form collects a HolePlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.hole_dialog import HoleDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_returns_a_placement(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    dialog.show()
    assert dialog.windowTitle() == 'Hole Wizard'
    placement = dialog.placement()
    assert placement.face == 'Slab.top'
    assert placement.kind == 'simple'
    assert placement.size == 'M8'
    assert placement.through is True
    assert placement.hand == 'right'
    assert dialog._hand.isVisible() is False
    dialog.close()


def test_an_inch_form_defaults_to_quarter_twenty(qapp):
    dialog = HoleDialog(None, face='Plate.top', unit='inch')
    dialog.show()
    assert dialog.placement().size == '1/4-20'
    dialog._kind.setCurrentIndex(1)  # tapped
    dialog._through.setChecked(False)
    dialog._depth.setText('0.5')
    placement = dialog.placement()
    assert placement.kind == 'tapped'
    assert placement.through is False
    assert placement.depth == pytest.approx(0.5)
    assert placement.hand == 'right'
    assert dialog._hand.isVisible() is True
    dialog._left.setChecked(True)
    assert dialog.placement().hand == 'left'
    dialog.close()


def test_countersink_shows_the_chart_cone(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    dialog._kind.setCurrentIndex(3)  # countersink
    assert '90°' in dialog._note.text()
    assert '16' in dialog._note.text()
    assert dialog.placement().kind == 'countersink'
    dialog.close()


def test_blind_without_depth_does_not_accept(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    dialog._through.setChecked(False)
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._depth.setText('6')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.placement().depth == pytest.approx(6.0)
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = HoleDialog(None, face='Slab.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_tapped_left_letters_lh_on_the_chart(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm',
                        kind='tapped', hand='left')
    dialog.show()
    assert dialog._left.isChecked()
    assert dialog._hand.isVisible() is True
    assert 'LH' in dialog._note.text()
    assert dialog.placement().hand == 'left'
    dialog.close()


def test_the_size_list_is_the_chart_for_that_standard(qapp):
    from kenforma.hole import common_sizes

    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    dialog.show()

    def listed():
        return [dialog._size.itemText(i) for i in range(dialog._size.count())]

    assert listed() == list(common_sizes(standard='ISO'))
    dialog._standard.setCurrentIndex(dialog._standard.findData('ANSI'))
    assert listed() == list(common_sizes(standard='ANSI'))
    dialog.close()


def test_an_m8_tap_reads_the_tap_drill(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm', kind='tapped',
                        size='M8')
    dialog.show()
    assert dialog.windowTitle() == 'Hole Wizard'
    assert dialog._note.text() == 'Tap drill 6.8 mm'
    assert dialog._hand.isVisible() is True
    assert dialog._depth.isVisible() is False
    dialog.close()


def test_adding_a_point_appends_it_and_a_refused_click_does_not(qapp):
    from types import SimpleNamespace

    from kenforma.ui.hole_dialog import OFF_FACE
    from kenforma.ui.pick_session import close_for_run, offer_pick, start

    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    dialog.show()
    dialog._point.setText('4, 2')
    dialog._add_typed_point()
    assert dialog._points == [(4.0, 2.0)]
    assert dialog._point_list.count() == 1
    start(dialog, pick_filter=dialog.filter_hit,
          on_preview=dialog.preview_hit, on_commit=lambda: None)
    readout = dialog._note.text()
    offer_pick(SimpleNamespace(kind='edge', face='Slab.top', uv=(9.0, 9.0)))
    assert dialog._status.text() == OFF_FACE
    assert dialog._note.text() == readout
    assert dialog._note.text() != OFF_FACE
    assert dialog._points == [(4.0, 2.0)]
    close_for_run()
    dialog.close()


def test_an_edit_opens_with_fit_filled_in(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm', fit='coarse',
                        title='Edit Clearance')
    dialog.show()
    assert dialog.windowTitle() == 'Hole Wizard'
    assert dialog.placement().fit == 'coarse'
    dialog.close()


def test_a_side_face_world_point_is_the_hole_axis(qapp):
    """Frame and sign: the cut axis passes through the clicked world point."""
    from types import SimpleNamespace

    from kenforma.color import ColorRegistry
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.part import Material, Part
    from kenforma.ui.hole_place import world_on_face
    from kenforma.units import Q_, UnitSystem

    part = Part(name='side', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())
    plane = part.offset_plane(part.XZ_plane, offset=Q_(0.020, 'meter'))
    frame = sketch_plane_frame(plane)
    world = world_on_face(frame, -0.012, 0.007)
    dialog = HoleDialog(None, face='Slab.side', unit='mm')
    dialog.show()
    dialog.preview_hit(SimpleNamespace(
        kind='face', face='Slab.side', uv=(0.0, 0.0),
        world=world, frame=frame))
    center = dialog.placement().center
    node = part.hole(
        plane=plane,
        center=(Q_(center[0], 'millimeter'), Q_(center[1], 'millimeter')),
        kind='simple', size='M8', through=False, depth=Q_(5.0, 'millimeter'),
    )
    sketch = next(
        feature for feature in part._features
        if feature.kind == 'sketch' and feature.name == f'{node.name}_sk')
    point = next(
        entity for entity in sketch.params['sketch']._entities
        if entity.name.endswith('_ctr'))
    got = world_on_face(frame, point.x, point.y)
    assert all(abs(got[i] - world[i]) < 1e-6 for i in range(3))
    dialog.close()


def test_a_point_typo_keeps_the_tap_drill_readout(qapp):
    from kenforma.ui.hole_dialog import POINT_PARSE

    dialog = HoleDialog(None, face='Slab.top', unit='mm', kind='tapped',
                        size='M8')
    dialog.show()
    assert dialog._note.text() == 'Tap drill 6.8 mm'
    dialog._point.setText('4 2')
    dialog._add_typed_point()
    assert dialog._status.text() == POINT_PARSE
    assert dialog._note.text() == 'Tap drill 6.8 mm'
    dialog._point.setText('a, b')
    dialog._add_typed_point()
    assert dialog._status.text() == POINT_PARSE
    assert dialog._points == []
    assert dialog._note.text() == 'Tap drill 6.8 mm'
    dialog.close()


_QUARTER = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')
part.hole(
    plane=part.plane_from_face('Slab.top'),
    center=(20 * mm, 10 * mm),
    kind='simple',
    size='1/4-20',
    through=True,
    fit='close',
    name='Mount',
)
"""

_COARSE = """\
from kenforma.units import inch
from kenforma.part import Part
part = Part(name='plate')
part.hole(
    plane=part.plane_from_face('Slab.top'),
    center=(1 * inch, 0.5 * inch),
    kind='simple',
    size='M8',
    through=True,
    fit='coarse',
    name='Mount',
)
"""


def _accepted(dialog, edit, source, unit):
    from kenforma.ui.feature_edit import HoleEdit, apply_edit

    placement = dialog.placement()
    asked = HoleEdit(
        name=edit.name,
        kind=placement.kind,
        size=placement.size,
        through=placement.through,
        depth=placement.depth,
        thread=getattr(edit, 'thread', None),
        hand=placement.hand,
        face=edit.face,
        fit=placement.fit,
        center=placement.center,
    )
    return apply_edit(source, asked, unit=unit)


def test_an_unchanged_edit_keeps_the_centre_and_the_fit(qapp):
    from kenforma.ui.feature_edit import hole_edit_from_source
    from kenforma.ui.hole_dialog import hole_dialog_for_edit

    quarter = hole_edit_from_source(_QUARTER, 'Mount', unit='mm')
    dialog = hole_dialog_for_edit(None, quarter, unit='mm')
    dialog.show()
    assert dialog.standard() == 'ANSI'
    assert dialog.placement().fit == 'close'
    assert dialog.placement().center == (20.0, 10.0)
    assert _accepted(dialog, quarter, _QUARTER, 'mm').text == _QUARTER
    dialog.close()

    coarse = hole_edit_from_source(_COARSE, 'Mount', unit='inch')
    inch = hole_dialog_for_edit(None, coarse, unit='inch')
    inch.show()
    assert inch.standard() == 'ISO'
    assert inch.placement().fit == 'coarse'
    assert _accepted(inch, coarse, _COARSE, 'inch').text == _COARSE
    inch.close()


def test_one_click_in_edit_replaces_the_centre(qapp):
    from types import SimpleNamespace

    from kenforma.ui.feature_edit import hole_edit_from_source
    from kenforma.ui.hole_dialog import hole_dialog_for_edit

    edit = hole_edit_from_source(_QUARTER, 'Mount', unit='mm')
    dialog = hole_dialog_for_edit(None, edit, unit='mm')
    dialog.show()
    dialog.preview_hit(SimpleNamespace(
        kind='face', face='Slab.top', uv=(4.0, 2.0)))
    assert dialog._points == [(4.0, 2.0)]
    text = _accepted(dialog, edit, _QUARTER, 'mm').text
    assert 'center=(4.0 * mm, 2.0 * mm)' in text
    dialog.close()


def test_simple_does_not_emit_a_hidden_left(qapp):
    dialog = HoleDialog(None, face='Slab.top', unit='mm',
                        kind='tapped', hand='left')
    dialog.show()
    dialog._kind.setCurrentIndex(0)  # simple
    assert dialog._hand.isVisible() is False
    assert dialog.placement().hand == 'right'
    dialog.close()
