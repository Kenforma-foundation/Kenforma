"""
tests/test_ui_hole_slots_panel.py
================================
Place Hole Wizard — Slot / Counterbore Slot / Countersink Slot.

Offscreen Qt. Production commit is ``pick_session.commit`` →
``apply_placement``; a recording host stands in for the window so this
module does not edit mainwindow.py. Circular EDIT cannot convert to a
slot; an existing slot is read-only.
"""

from __future__ import annotations

import ast
import math
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.feature_edit import HoleEdit  # noqa: E402
from kenforma.ui.hole_dialog import (  # noqa: E402
    CUSTOM_SIZE_LIMIT, NONFINITE, SLOT_EDIT_READONLY, SLOT_LENGTH_PARSE,
    STALE_FACE, HoleDialog, hole_dialog_for_edit,
)
from kenforma.ui.hole_emit import (  # noqa: E402
    AMBIGUOUS_UNITS, CONVERT_UNITS, ROUND_TRIP,
    apply_placement, call_text, document_length_unit,
)
from kenforma.ui.hole_place import (  # noqa: E402
    HOLE_KINDS, PLACE_HOLE_KINDS, SLOT_HOLE_KINDS, HolePlacement,
    is_slot_kind, overall_slot_length, slot_axis_uv, slot_bore_diameter,
)
from kenforma.ui.pick_session import close_for_run, start  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402


SHOTS = '/tmp'
FACE = 'Plate.top'
PLATE_MM = '''\
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 20.0 * mm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=10.0 * mm, name='Plate')
'''
PLATE_INCH = '''\
from kenforma.units import UnitSystem, inch, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('inch', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 1.0 * inch
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=0.5 * inch, name='Plate')
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str, faces=(FACE,)):
        self.source = source
        self.faces = list(faces)
        self.writes: list = []
        self.undos: list = []
        self.refusals: list = []
        self.callbacks = 0
        self.rebuild_errors: list = []

    def live_source(self):
        return self.source

    def live_faces(self):
        return tuple(self.faces)

    def commit(self, placement):
        self.callbacks += 1
        result = apply_placement(self.source, placement)
        if isinstance(result, Refusal):
            self.refusals.append(result)
            return result
        self.undos.append(self.source)
        self.source = result.text
        self.writes.append(result)
        return result

    def undo(self):
        if not self.undos:
            return
        self.source = self.undos.pop()
        if self.writes:
            self.writes.pop()


def _kinds(dialog):
    return [dialog._kind.itemData(i) for i in range(dialog._kind.count())]


def _labels(dialog):
    return [dialog._kind.itemText(i) for i in range(dialog._kind.count())]


def _select_kind(dialog, kind):
    idx = dialog._kind.findData(kind)
    assert idx >= 0, f'{kind} missing from {_kinds(dialog)}'
    dialog._kind.setCurrentIndex(idx)


def _shot(widget, name, qapp):
    widget.show()
    widget.adjustSize()
    qapp.processEvents()
    pix = widget.grab()
    path = os.path.join(SHOTS, f'ui_08_x_{name}.png')
    assert pix.save(path), path
    return path


def _place_dialog(qapp, *, host=None, unit='mm', face=FACE, **kwargs):
    source = kwargs.pop('source', None)
    live_source = kwargs.pop('live_source', None)
    live_faces = kwargs.pop('live_faces', None)
    if host is not None:
        source = host.source if source is None else source
        live_source = host.live_source if live_source is None else live_source
        live_faces = host.live_faces if live_faces is None else live_faces
    dialog = HoleDialog(
        None, face=face, unit=unit, source=source,
        live_source=live_source, live_faces=live_faces, **kwargs)
    dialog.show()
    qapp.processEvents()
    if host is not None:
        def _commit():
            host.commit(dialog.placement())
        start(dialog, pick_filter=dialog.filter_hit,
              on_preview=dialog.preview_hit, on_commit=_commit)
    return dialog


def _fill_slot(dialog, *, kind='slot', length='16', angle='0',
               size=None, through=True, depth=None, name=None):
    _select_kind(dialog, kind)
    if size is not None:
        dialog._size.setCurrentText(size)
    dialog._length.setText(str(length))
    dialog._angle.setText(str(angle))
    dialog._through.setChecked(through)
    if depth is not None:
        dialog._depth.setText(str(depth))
    if name is not None and dialog._name_field is not None:
        dialog._name_field.edit.setText(name)


def test_real_wizard_place_exposes_three_slot_kinds(qapp):
    dialog = _place_dialog(qapp)
    try:
        assert _kinds(dialog)[:4] == list(HOLE_KINDS)
        assert _kinds(dialog) == list(PLACE_HOLE_KINDS)
        assert _labels(dialog) == [
            'Simple (clearance)', 'Tapped', 'Counterbore', 'Countersink',
            'Slot', 'Counterbore Slot', 'Countersink Slot',
        ]
        assert dialog.placement().kind == 'simple'
        _fill_slot(dialog, kind='slot', length='16')
        assert dialog._length.isVisible()
        assert dialog._angle.isVisible()
        assert dialog._length_unit.text() == 'mm'
        assert dialog._angle_unit.text() == 'degree'
        assert 'centre-to-centre' in dialog._length.toolTip().lower()
        _shot(dialog, 'slot', qapp)
        _fill_slot(dialog, kind='counterbore_slot', length='16')
        _shot(dialog, 'counterbore_slot', qapp)
        _fill_slot(dialog, kind='countersink_slot', length='16')
        _shot(dialog, 'countersink_slot', qapp)
    finally:
        dialog.close()


def test_preview_spacing_vs_overall_length(qapp):
    dialog = _place_dialog(qapp)
    try:
        _fill_slot(dialog, kind='slot', length='16', size='M8')
        qapp.processEvents()
        bore = slot_bore_diameter('slot', 'M8', unit='mm')
        assert bore == pytest.approx(9.0)
        preview = dialog._preview
        assert preview.centre_spacing() == pytest.approx(16.0)
        assert preview.bore_diameter() == pytest.approx(9.0)
        assert preview.overall_length() == pytest.approx(25.0)
        assert preview.overall_length() == pytest.approx(
            overall_slot_length(16.0, 9.0))
        assert preview.overall_length() != preview.centre_spacing()
        text = dialog._overall.text().lower()
        assert 'centre-to-centre' in text or 'center-to-center' in text
        assert '25' in dialog._overall.text()
        assert '16' in dialog._overall.text()
        assert 'bore' in text
        _shot(dialog, 'preview_uv_section', qapp)
        dialog.resize(320, 720)
        qapp.processEvents()
        _shot(dialog, 'narrow', qapp)
    finally:
        dialog.close()


def test_slot_orientation_in_face_frame(qapp):
    from kenforma.color import ColorRegistry
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.part import Material, Part
    from kenforma.units import Q_, UnitSystem

    part = Part(name='side', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())
    plane = part.offset_plane(part.XZ_plane, offset=Q_(0.020, 'meter'))
    frame = sketch_plane_frame(plane)
    dialog = _place_dialog(qapp, frame=frame)
    try:
        _fill_slot(dialog, kind='slot', length='12', angle='0')
        qapp.processEvents()
        axis0 = dialog._preview.axis_uv()
        assert axis0[0] == pytest.approx(1.0)
        assert axis0[1] == pytest.approx(0.0)
        world0 = dialog._preview.axis_world()
        assert world0 is not None
        assert all(abs(world0[i] - frame.ax_x[i]) < 1e-9 for i in range(3))
        dialog._angle.setText('90')
        qapp.processEvents()
        axis90 = dialog._preview.axis_uv()
        assert axis90 == pytest.approx(slot_axis_uv(90.0))
        world90 = dialog._preview.axis_world()
        assert all(abs(world90[i] - frame.ax_y[i]) < 1e-9 for i in range(3))
        screen_x = (1.0, 0.0, 0.0)
        # Face +X is the plane frame, not a screen-axis guess.
        assert any(abs(frame.ax_x[i] - screen_x[i]) > 1e-6 for i in range(3)) or (
            abs(world90[0] - screen_x[0]) > 1e-6
        )
        placement = dialog.placement()
        got = apply_placement(PLATE_MM, placement)
        assert isinstance(got, SourceEdit)
        assert 'angle=90.0 * degree' in got.text
        assert "plane_from_face('Plate.top')" in got.text
    finally:
        dialog.close()


def _rebuild_slot(source: str, kind: str, *, length_mm: float, angle_deg: float = 0.0):
    ast.parse(source)
    from kenforma.geometry.hole_slot import occ_available

    if not occ_available():
        return None
    from kenforma.units import execute_kenforma_source
    ns = execute_kenforma_source(source)
    part = ns['part']
    nodes = [f for f in part._features if f.params.get('hole_kind') == kind]
    assert nodes, [f.params.get('hole_kind') for f in part._features]
    node = nodes[-1]
    assert node.params['hole_slot_length_si'] == pytest.approx(length_mm / 1000.0)
    assert node.params.get('hole_slot_angle_deg', 0.0) == pytest.approx(angle_deg)
    if kind == 'counterbore_slot':
        siblings = [f for f in part._features
                    if f.params.get('hole_role') == 'counterbore']
        assert siblings
    if kind == 'countersink_slot':
        siblings = [f for f in part._features
                    if f.params.get('hole_role') == 'slot_countersink']
        assert siblings
        assert siblings[-1].kind == 'loft'
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    shape, _ = FeatureEvaluator(part).evaluate()
    assert shape is not None
    assert bool(BRepCheck_Analyzer(shape).IsValid())
    return part


def test_each_kind_emits_existing_api_and_rebuilds(qapp):
    for kind in SLOT_HOLE_KINDS:
        dialog = _place_dialog(qapp)
        try:
            _fill_slot(dialog, kind=kind, length='16', angle='15', size='M8')
            dialog.add_point(0.0, 0.0)
            placement = dialog.placement()
            assert placement.kind == kind
            assert placement.length == pytest.approx(16.0)
            assert placement.angle == pytest.approx(15.0)
            got = apply_placement(PLATE_MM, placement)
            assert isinstance(got, SourceEdit), got
            assert f"kind='{kind}'" in got.text
            assert "size='M8'" in got.text
            assert 'length=16.0 * mm' in got.text
            assert 'angle=15.0 * degree' in got.text
            assert 'from kenforma.units import' in got.text
            assert 'degree' in got.text
            _rebuild_slot(got.text, kind, length_mm=16.0, angle_deg=15.0)
        finally:
            dialog.close()


def test_inch_and_mm_units(qapp):
    mm_dialog = _place_dialog(qapp, unit='mm')
    inch_dialog = _place_dialog(qapp, unit='inch')
    try:
        _fill_slot(mm_dialog, kind='slot', length='16', size='M8')
        mm_dialog.add_point(2.0, 1.0)
        mm_text = apply_placement(PLATE_MM, mm_dialog.placement())
        assert isinstance(mm_text, SourceEdit)
        assert '* mm' in mm_text.text.split('part.hole(')[1]
        assert mm_dialog._length_unit.text() == 'mm'
        assert mm_dialog._preview.bore_diameter() == pytest.approx(9.0)

        _fill_slot(inch_dialog, kind='slot', length='0.5', size='1/4-20')
        inch_dialog.add_point(0.1, 0.1)
        inch_text = apply_placement(PLATE_INCH, inch_dialog.placement())
        assert isinstance(inch_text, SourceEdit)
        assert '* inch' in inch_text.text.split('part.hole(')[1]
        assert "size='1/4-20'" in inch_text.text
        assert 'length=0.5 * inch' in inch_text.text
        assert inch_dialog._length_unit.text() == 'inch'
        bore = slot_bore_diameter('slot', '1/4-20', unit='inch')
        assert bore == pytest.approx(0.281)
        assert inch_dialog._preview.overall_length() == pytest.approx(
            overall_slot_length(0.5, 0.281))
    finally:
        mm_dialog.close()
        inch_dialog.close()


def test_two_points_one_source_undo_with_distinct_names(qapp):
    host = RecordingHost(PLATE_MM)
    dialog = _place_dialog(qapp, host=host, taken_names=())
    try:
        _fill_slot(dialog, kind='slot', length='12', angle='0', name='Slot')
        dialog.add_point(0.0, 0.0)
        dialog.add_point(4.0, 0.0)
        before = host.source
        dialog.accept()
        qapp.processEvents()
        assert host.callbacks == 1
        assert len(host.writes) == 1
        assert len(host.refusals) == 0
        text = host.source
        assert text.count('part.hole(') == 2
        assert "name='Slot'" in text
        assert "name='Slot_2'" in text
        assert text.count("name='Slot'") == 1
        assert 'length=12.0 * mm' in text
        host.undo()
        assert host.source == before
        assert host.source.count('part.hole(') == 0
        assert host.callbacks == 1
    finally:
        close_for_run()
        dialog.close()


def test_invalid_or_nonfinite_no_write(qapp):
    host = RecordingHost(PLATE_MM)
    dialog = _place_dialog(qapp, host=host)
    try:
        _fill_slot(dialog, kind='slot', length='16')
        dialog.add_point(0.0, 0.0)
        for bad in ('0', '-4', ''):
            dialog._length.setText(bad)
            dialog.accept()
            qapp.processEvents()
            assert host.callbacks == 0
            assert host.writes == []
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog._status.text() == SLOT_LENGTH_PARSE
        for bad in ('nan', 'inf', '-inf'):
            dialog._length.setText(bad)
            dialog.accept()
            qapp.processEvents()
            assert host.callbacks == 0
            assert host.writes == []
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog._status.text() == NONFINITE
        dialog._length.setText('16')
        dialog._through.setChecked(False)
        dialog._depth.setText('nan')
        dialog.accept()
        assert host.writes == []
        assert dialog._status.text() == NONFINITE
        dialog._through.setChecked(True)
        _select_kind(dialog, 'counterbore_slot')
        dialog._size.setCurrentText('8')
        dialog._length.setText('16')
        dialog.accept()
        assert host.writes == []
        assert dialog._status.text() == CUSTOM_SIZE_LIMIT
        dialog._size.setCurrentText('8 * mm + 1')
        dialog.accept()
        assert host.writes == []
        assert dialog._status.text() == CUSTOM_SIZE_LIMIT
        _shot(dialog, 'invalid', qapp)
        circular = apply_placement(PLATE_MM, HolePlacement(
            face=FACE, kind='simple', size='M8', through=True))
        assert isinstance(circular, SourceEdit)
        assert 'length=' not in circular.text.split('part.hole(')[1]
    finally:
        close_for_run()
        dialog.close()


def test_cancel_escape_and_stale_face_no_write(qapp):
    host = RecordingHost(PLATE_MM)
    dialog = _place_dialog(qapp, host=host)
    try:
        _fill_slot(dialog, kind='slot', length='16')
        dialog.add_point(0.0, 0.0)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert host.callbacks == 0
        assert host.writes == []
        assert dialog.result() == QDialog.DialogCode.Rejected
    finally:
        close_for_run()
        dialog.close()

    host = RecordingHost(PLATE_MM)
    dialog = _place_dialog(qapp, host=host)
    try:
        _fill_slot(dialog, kind='slot', length='16')
        dialog.add_point(0.0, 0.0)
        box = dialog.findChild(QDialogButtonBox)
        box.button(QDialogButtonBox.StandardButton.Cancel).click()
        qapp.processEvents()
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        close_for_run()
        dialog.close()

    host = RecordingHost(PLATE_MM)
    dialog = _place_dialog(qapp, host=host)
    try:
        _fill_slot(dialog, kind='slot', length='16')
        dialog.add_point(0.0, 0.0)
        host.faces.clear()
        dialog.accept()
        qapp.processEvents()
        assert host.callbacks == 0
        assert host.writes == []
        assert dialog._status.text() == STALE_FACE
    finally:
        close_for_run()
        dialog.close()


def test_circular_modes_are_unchanged(qapp):
    dialog = _place_dialog(qapp)
    try:
        assert dialog.placement().kind == 'simple'
        assert dialog.placement().size == 'M8'
        assert dialog.placement().through is True
        assert dialog.placement().length is None
        assert dialog.placement().angle is None
        assert not dialog._length.isVisible()
        _select_kind(dialog, 'countersink')
        assert '90°' in dialog._note.text()
        assert dialog.placement().kind == 'countersink'
        assert 'length=' not in call_text('part', dialog.placement(), 'mm')
        _select_kind(dialog, 'tapped')
        dialog._through.setChecked(False)
        dialog._depth.setText('6')
        placement = dialog.placement()
        assert placement.kind == 'tapped'
        assert placement.depth == pytest.approx(6.0)
        assert placement.hand == 'right'
        text = call_text('part', placement, 'mm')
        assert "kind='tapped'" in text
        assert 'length=' not in text
        assert "hand='right'" in text
        _select_kind(dialog, 'simple')
        assert dialog.placement().hand == 'right'
        listed = [dialog._size.itemText(i) for i in range(dialog._size.count())]
        from kenforma.hole import common_sizes
        assert listed == list(common_sizes(standard='ISO'))
    finally:
        dialog.close()

    inch = HoleDialog(None, face=FACE, unit='inch')
    try:
        assert inch.placement().size == '1/4-20'
    finally:
        inch.close()


def test_edit_cannot_convert_to_slot(qapp):
    edit = HoleEdit(
        name='Mount', kind='simple', size='M8', through=True,
        face=FACE, center=(2.0, 1.0), fit='coarse')
    dialog = hole_dialog_for_edit(None, edit, unit='mm')
    dialog.show()
    qapp.processEvents()
    try:
        assert _kinds(dialog) == list(HOLE_KINDS)
        for kind in SLOT_HOLE_KINDS:
            assert dialog._kind.findData(kind) < 0
        assert 'Slot' not in _labels(dialog)
        assert dialog.placement().kind == 'simple'
        assert dialog.placement().fit == 'coarse'
        assert dialog.placement().length is None
        _select_kind(dialog, 'countersink')
        assert dialog.placement().kind == 'countersink'
        assert not is_slot_kind(dialog.placement().kind)
    finally:
        dialog.close()


def test_existing_slot_edit_never_silently_becomes_simple(qapp):
    edit = SimpleNamespace(
        name='Slot', kind='slot', size='M8', through=True, depth=None,
        hand='right', face=FACE, fit=None, center=(0.0, 0.0),
        thread=None, length=16.0, angle=30.0)
    dialog = hole_dialog_for_edit(None, edit, unit='mm')
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog._kind.currentData() == 'slot'
        assert dialog._kind.findData('simple') < 0
        assert not dialog._kind.isEnabled()
        assert dialog._warning.text() == SLOT_EDIT_READONLY
        assert dialog._length.text() == '16'
        assert dialog._angle.text() == '30'
        assert not dialog._length.isEnabled()
        ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert ok is not None and not ok.isEnabled()
        assert dialog.placement().kind == 'slot'
        assert dialog.placement().kind != 'simple'
        assert dialog.placement().length == pytest.approx(16.0)
        assert dialog.placement().angle == pytest.approx(30.0)
        _shot(dialog, 'readonly_edit', qapp)
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
    finally:
        dialog.close()

    stripped = HoleEdit(
        name='Slot', kind='slot', size='M8', through=True, face=FACE)
    locked = hole_dialog_for_edit(None, stripped, unit='mm')
    try:
        assert locked._kind.currentData() == 'slot'
        assert locked._kind.findData('simple') < 0
        locked.accept()
        assert locked.result() != QDialog.DialogCode.Accepted
    finally:
        locked.close()


PLATE_INCH_RADIAN = '''\
from kenforma.units import UnitSystem, inch, radian
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('inch', 'radian'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 1.0 * inch
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=0.5 * inch, name='Plate')
'''

PLATE_RADIAN_ONLY = '''\
from kenforma.units import radian
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', material=Material.aluminum(),
            registry=ColorRegistry())
'''

PLATE_U_INCH = '''\
import kenforma.units as u
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=u.UnitSystem('inch', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 1.0 * u.inch
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=0.5 * u.inch, name='Plate')
'''


class _HoleCatcher:
    def __init__(self):
        self.kwargs = None

    def plane_from_face(self, face):
        return face

    def hole(self, **kwargs):
        self.kwargs = kwargs
        return self


def _exec_hole(source, **bound):
    idx = source.find('part.hole(')
    assert idx >= 0, source
    catcher = _HoleCatcher()
    ns = {'part': catcher}
    ns.update(bound)
    exec(compile(source[idx:], '<hole>', 'exec'), ns)
    return catcher.kwargs


def _hole_block(source: str) -> str:
    idx = source.find('part.hole(')
    assert idx >= 0
    return source[idx:]


def test_document_length_unit_sees_bare_and_qualified():
    assert document_length_unit(PLATE_MM) == 'mm'
    assert document_length_unit(PLATE_INCH) == 'inch'
    assert document_length_unit(PLATE_INCH_RADIAN) == 'inch'
    assert document_length_unit(PLATE_U_INCH) == 'inch'
    assert document_length_unit('from kenforma.units import inch\n') == 'inch'
    qualified = 'import kenforma.units as u\nW = 0.5 * u.inch\n'
    assert document_length_unit(qualified) == 'inch'
    assert document_length_unit(PLATE_RADIAN_ONLY) is None


def test_inch_radian_all_slot_kinds_bind_without_degree():
    from kenforma.units import inch, radian

    for kind in SLOT_HOLE_KINDS:
        size = '1/4-20' if kind != 'slot' else '1/4-20'
        placement = HolePlacement(
            face=FACE, kind=kind, size=size, through=True,
            length=0.5, angle=30.0, center=(0.1, 0.2), unit='inch')
        got = apply_placement(PLATE_INCH_RADIAN, placement)
        assert isinstance(got, SourceEdit), got
        ast.parse(got.text)
        hole = _hole_block(got.text)
        assert 'degree' not in hole
        assert '* radian' in hole
        assert '* inch' in hole
        kwargs = _exec_hole(got.text, inch=inch, radian=radian)
        assert abs(float(kwargs['angle'].to('degree').magnitude) - 30.0) < 1e-9
        assert abs(float(kwargs['length'].to('inch').magnitude) - 0.5) < 1e-12
        assert kwargs['kind'] == kind


def test_radian_only_nonzero_angle_is_bound():
    from kenforma.units import mm, radian

    placement = HolePlacement(
        face=FACE, kind='slot', size='M8', through=True,
        length=16.0, angle=30.0, center=(0.0, 0.0), unit='mm')
    got = apply_placement(PLATE_RADIAN_ONLY, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    imports = [line for line in got.text.splitlines()
               if 'kenforma.units' in line]
    assert any('radian' in line for line in imports)
    assert all('degree' not in line for line in imports)
    hole = _hole_block(got.text)
    assert 'degree' not in hole
    assert '* radian' in hole
    kwargs = _exec_hole(got.text, mm=mm, radian=radian)
    assert abs(float(kwargs['angle'].to('degree').magnitude) - 30.0) < 1e-9
    assert abs(float(kwargs['length'].to('mm').magnitude) - 16.0) < 1e-12


def test_qualified_u_inch_round_trips_diameter_depth_coords(qapp):
    import kenforma.units as u

    assert document_length_unit(PLATE_U_INCH) == 'inch'
    dialog = _place_dialog(qapp, unit='inch', source=PLATE_U_INCH)
    try:
        _fill_slot(dialog, kind='slot', length='0.5', angle='15',
                   size='0.37', through=False, depth='0.25')
        dialog.add_point(0.5, 0.1)
        placement = dialog.placement()
        assert placement.unit == 'inch'
        assert placement.length == pytest.approx(0.5)
        got = apply_placement(PLATE_U_INCH, placement)
        assert isinstance(got, SourceEdit), got
        ast.parse(got.text)
        hole = _hole_block(got.text)
        assert '* mm' not in hole
        assert 'u.inch' in hole
        assert ' * degree' not in hole
        assert '* u.degree' in hole
        assert f'center=({repr(0.5)} * u.inch, {repr(0.1)} * u.inch)' in hole
        assert f'depth={repr(0.25)} * u.inch' in hole
        assert f'length={repr(0.5)} * u.inch' in hole
        assert f'size={repr(0.37)} * u.inch' in hole
        kwargs = _exec_hole(got.text, u=u)
        assert abs(float(kwargs['size'].to('inch').magnitude) - 0.37) < 1e-12
        assert abs(float(kwargs['depth'].to('inch').magnitude) - 0.25) < 1e-12
        assert abs(float(kwargs['length'].to('inch').magnitude) - 0.5) < 1e-12
        cx, cy = kwargs['center']
        assert abs(float(cx.to('inch').magnitude) - 0.5) < 1e-12
        assert abs(float(cy.to('inch').magnitude) - 0.1) < 1e-12
    finally:
        dialog.close()


def test_mm_input_is_converted_not_rescaled_on_inch_doc():
    from kenforma.units import inch

    placement = HolePlacement(
        face=FACE, kind='slot', size='16', through=False, depth=16.0,
        length=16.0, angle=0.0, center=(16.0, 0.0), points=((16.0, 0.0),),
        unit='mm')
    got = apply_placement(PLATE_INCH, placement)
    assert isinstance(got, SourceEdit), got
    hole = _hole_block(got.text)
    assert '16.0 * inch' not in hole
    assert '16 * inch' not in hole
    expected = 16.0 * 0.001 / 0.0254
    assert f'length={repr(expected)} * inch' in hole
    assert f'depth={repr(expected)} * inch' in hole
    assert f'size={repr(expected)} * inch' in hole
    assert f'center=({repr(expected)} * inch, {repr(0.0)} * inch)' in hole
    kwargs = _exec_hole(got.text, inch=inch)
    assert abs(float(kwargs['length'].to('mm').magnitude) - 16.0) < 1e-9
    assert abs(float(kwargs['size'].to('mm').magnitude) - 16.0) < 1e-9
    assert abs(float(kwargs['depth'].to('mm').magnitude) - 16.0) < 1e-9


def test_tiny_positive_length_round_trips():
    tiny = 0.00001
    placement = HolePlacement(
        face=FACE, kind='slot', size='M8', through=True,
        length=tiny, angle=0.0, center=(tiny, 0.0), unit='mm')
    got = apply_placement(PLATE_MM, placement)
    assert isinstance(got, SourceEdit), got
    hole = _hole_block(got.text)
    assert 'length=0.0 * mm' not in hole
    assert f'length={repr(tiny)} * mm' in hole
    assert f'center=({repr(tiny)} * mm, {repr(0.0)} * mm)' in hole
    assert float(repr(tiny)) == tiny


PLATE_RADIAN_AS_A = '''\
from kenforma.units import UnitSystem, mm, radian as a
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('mm', 'radian'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 20.0 * mm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=10.0 * mm, name='Plate')
'''

PLATE_DEGREE_AS_RAD = '''\
from kenforma.units import UnitSystem, mm, degree as rad
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 20.0 * mm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=10.0 * mm, name='Plate')
'''

PLATE_INCH_AS_L = '''\
from kenforma.units import UnitSystem, inch as L, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('inch', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 1.0 * L
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=0.5 * L, name='Plate')
'''


def test_radian_as_a_converts_dialog_degrees():
    from kenforma.units import mm, radian as a

    placement = HolePlacement(
        face=FACE, kind='slot', size='M8', through=True,
        length=16.0, angle=30.0, center=(0.0, 0.0), unit='mm')
    got = apply_placement(PLATE_RADIAN_AS_A, placement)
    assert isinstance(got, SourceEdit), got
    hole = _hole_block(got.text)
    assert f'angle={repr(math.radians(30.0))} * a' in hole
    assert '30.0 * a' not in hole
    kwargs = _exec_hole(got.text, mm=mm, a=a)
    assert abs(float(kwargs['angle'].to('degree').magnitude) - 30.0) < 1e-9
    assert abs(float(kwargs['length'].to('mm').magnitude) - 16.0) < 1e-12


def test_degree_as_rad_keeps_dialog_degrees():
    from kenforma.units import mm, degree as rad

    placement = HolePlacement(
        face=FACE, kind='slot', size='M8', through=True,
        length=16.0, angle=30.0, center=(0.0, 0.0), unit='mm')
    got = apply_placement(PLATE_DEGREE_AS_RAD, placement)
    assert isinstance(got, SourceEdit), got
    hole = _hole_block(got.text)
    assert f'angle={repr(30.0)} * rad' in hole
    assert '* radian' not in hole
    kwargs = _exec_hole(got.text, mm=mm, rad=rad)
    assert abs(float(kwargs['angle'].to('degree').magnitude) - 30.0) < 1e-9


def test_inch_as_L_emits_local_name():
    from kenforma.units import degree, inch as L

    assert document_length_unit(PLATE_INCH_AS_L) == 'inch'
    placement = HolePlacement(
        face=FACE, kind='slot', size='0.37', through=False, depth=0.25,
        length=0.5, angle=15.0, center=(0.5, 0.1), unit='inch')
    got = apply_placement(PLATE_INCH_AS_L, placement)
    assert isinstance(got, SourceEdit), got
    hole = _hole_block(got.text)
    assert '* inch' not in hole
    assert f'length={repr(0.5)} * L' in hole
    assert f'depth={repr(0.25)} * L' in hole
    assert f'size={repr(0.37)} * L' in hole
    assert f'center=({repr(0.5)} * L, {repr(0.1)} * L)' in hole
    kwargs = _exec_hole(got.text, L=L, degree=degree)
    assert abs(float(kwargs['length'].to('inch').magnitude) - 0.5) < 1e-12
    assert abs(float(kwargs['size'].to('inch').magnitude) - 0.37) < 1e-12
    assert abs(float(kwargs['depth'].to('inch').magnitude) - 0.25) < 1e-12
    assert abs(float(kwargs['angle'].to('degree').magnitude) - 15.0) < 1e-9

    mm_in = HolePlacement(
        face=FACE, kind='slot', size='16', through=False, depth=16.0,
        length=16.0, angle=0.0, center=(16.0, 0.0), unit='mm')
    converted = apply_placement(PLATE_INCH_AS_L, mm_in)
    assert isinstance(converted, SourceEdit), converted
    expected = 16.0 * 0.001 / 0.0254
    chole = _hole_block(converted.text)
    assert '16.0 * L' not in chole
    assert f'length={repr(expected)} * L' in chole


def test_refusal_messages_are_pinned():
    from kenforma.ui.hole_emit import _magnitude_text

    assert AMBIGUOUS_UNITS == (
        'This file binds more than one length unit. '
        'Hole Wizard will not guess which to write.')
    assert CONVERT_UNITS == (
        'Cannot convert length {src!r} to the document unit {dst!r}.')
    assert ROUND_TRIP == 'Cannot write {value} without rounding it away.'

    both = (
        'from kenforma.units import mm, inch\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
    )
    ambiguous = apply_placement(both, HolePlacement(
        face=FACE, kind='slot', size='M8', through=True,
        length=16.0, unit='mm'))
    assert isinstance(ambiguous, Refusal)
    assert ambiguous.message == AMBIGUOUS_UNITS

    unknown = apply_placement(PLATE_MM, HolePlacement(
        face=FACE, kind='slot', size='M8', through=True,
        length=16.0, unit='parsec'))
    assert isinstance(unknown, Refusal)
    assert unknown.message == CONVERT_UNITS.format(src='parsec', dst='mm')

    with pytest.raises(ValueError) as exc:
        _magnitude_text(float('inf'))
    assert str(exc.value) == ROUND_TRIP.format(value=float('inf'))
