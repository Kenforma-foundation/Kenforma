"""
tests/test_ui_product_extrude_conditions.py
==========================================
Ctrl+K Extrude / Cut with End Conditions. Display tier.

Emitted source is rebuilt with ``KenformaRunner.run_source`` against
the public ``Part.extrude`` / ``Part.cut_extrude`` APIs. OCC-marked
tests evaluate actual cut solids. Screenshots are ``widget.grab()``
of the dialog backing store (``/tmp/ui_01_*.png``), not a GPU
viewport and not OCC HLR.

Keyboard Tab / Shift+Tab / Esc use ``xdist_group real_display_focus``.
"""

from __future__ import annotations

import ast
import math
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtTest import QTest                             # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog          # noqa: E402

from kenforma.runner import KenformaRunner                 # noqa: E402
from kenforma.ui.command_palette import (                  # noqa: E402
    CUT_CONDITIONS_KEYWORDS,
    EXTRUDE_CONDITIONS_KEYWORDS,
    bind_catalog,
)
from kenforma.ui.picking import Refusal                    # noqa: E402
from kenforma.ui.dimension_drag import format_magnitude     # noqa: E402
from kenforma.ui.product_extrude_conditions import (       # noqa: E402
    END_BLIND,
    END_TWO_DIRECTION,
    END_UP_TO_BODY,
    END_UP_TO_FACE,
    END_UP_TO_VERTEX,
    KEY_CUT_CONDITIONS,
    KEY_EXTRUDE_CONDITIONS,
    KIND_BOSS,
    KIND_CUT,
    ConditionsSpec,
    _qty,
    _source_number,
    apply_conditions,
    default_depth,
    default_thickness,
    document_length_unit,
    format_conditions_call,
    list_named_faces,
    list_reference_points,
    list_sketches,
    list_solid_bodies,
)
from kenforma.ui.product_extrude_conditions_dialog import (  # noqa: E402
    ExtrudeConditionsDialog,
)
pytestmark = pytest.mark.display


HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm
height = 10.0 * mm

@part.sketch(part.XY_plane, name='plate_profile')
def plate_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(plate_profile, depth=height, name='Plate')
part.reference_point(face='Plate.top', name='V1')

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(10.0 * mm, 10.0 * mm), (20.0 * mm, 10.0 * mm),
         (20.0 * mm, 20.0 * mm), (10.0 * mm, 20.0 * mm)],
        name='boss',
    )
    return sk

@part.sketch(part.plane_from_face('Plate.top'), name='cut_profile')
def cut_profile(sk):
    sk.polyline(
        [(10.0 * mm, 10.0 * mm), (30.0 * mm, 10.0 * mm),
         (30.0 * mm, 30.0 * mm), (10.0 * mm, 30.0 * mm)],
        name='slot',
    )
    return sk
"""

HOST_LID = HOST + """
@part.sketch(part.offset_plane(part.XY_plane, offset=40.0 * mm), name='lid_profile')
def lid_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='lid',
    )
    return sk

part.extrude(lid_profile, depth=10.0 * mm, name='Lid')
"""

HOST_INCH = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, degree

part = Part(
    name='plate',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.0 * inch
zero = 0.0 * inch

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.25 * inch, name='Pad')

@part.sketch(part.plane_from_face('Pad.top'), name='cut_profile')
def cut_profile(sk):
    o = sk.point(0.5 * inch, 0.5 * inch, name='O')
    sk.circle(o, radius=0.1 * inch, name='C')
    return sk
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _present(widget) -> None:
    widget.show()
    widget.raise_()
    widget.activateWindow()
    QApplication.processEvents()
    assert QTest.qWaitForWindowActive(widget, 2000)


def _wait_focus(predicate, timeout_ms: int = 2000):
    elapsed = 0
    step = 50
    while elapsed <= timeout_ms:
        QApplication.processEvents()
        got = QApplication.focusWidget()
        if predicate(got):
            return got
        QTest.qWait(step)
        elapsed += step
    return QApplication.focusWidget()


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _host(source=HOST):
    held = {'text': source, 'undo': [], 'part': _run(source)}
    editor = SimpleNamespace(text=lambda: held['text'])

    def replace(after, *, label):
        held['undo'].append(held['text'])
        held['text'] = after
        held['writes'] = held.get('writes', 0) + 1
        held['part'] = _run(after)
        return True

    window = SimpleNamespace(
        _editor=editor,
        _last_part=held['part'],
        _mate_result=None,
        _statusbar=SimpleNamespace(show_error=lambda *_a, **_k: None),
        _replace_feature_source=replace,
        _feature_source_undo=lambda: None,
    )
    held['window'] = window

    def source_get():
        return held['text']

    def apply_edit(edit):
        return replace(edit.text, label=edit.summary)

    held['source_get'] = source_get
    held['apply_edit'] = apply_edit
    return held


def _dialog(held, *, kind=KIND_BOSS, source=None):
    text = held['text'] if source is None else source
    dlg = ExtrudeConditionsDialog(
        None,
        kind=kind,
        source=text,
        part=held['part'],
        apply_edit=held['apply_edit'],
        source_get=held['source_get'],
        unit=document_length_unit(text, held['part']),
    )
    return dlg


def _select_sketch(dlg, token: str) -> None:
    for index in range(dlg._sketch.count()):
        data = dlg._sketch.itemData(index)
        if data and data[0] == token:
            dlg._sketch.setCurrentIndex(index)
            return
    raise AssertionError(f'sketch {token!r} not in combo')


def _select_data(combo, value) -> None:
    index = combo.findData(value)
    assert index >= 0, value
    combo.setCurrentIndex(index)


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'/tmp/ui_01_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def test_palette_opens_conditions(qapp, monkeypatch):
    """Ctrl+K lists both commands and the bound trigger opens the form."""
    held = _host()
    opened = []

    def fake_exec(self):
        opened.append(self)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    bound = bind_catalog(held['window'])
    titles = [row.spec.title for row in bound]
    assert 'Extrude with End Conditions' in titles
    assert 'Cut with End Conditions' in titles
    by_key = {row.spec.key: row for row in bound}
    assert by_key[KEY_EXTRUDE_CONDITIONS].spec.keywords == (
        EXTRUDE_CONDITIONS_KEYWORDS)
    assert by_key[KEY_CUT_CONDITIONS].spec.keywords == CUT_CONDITIONS_KEYWORDS
    by_key[KEY_EXTRUDE_CONDITIONS].trigger()
    by_key[KEY_CUT_CONDITIONS].trigger()
    assert len(opened) == 2
    assert opened[0].windowTitle() == 'Extrude with End Conditions'
    assert opened[1].windowTitle() == 'Cut with End Conditions'
    assert opened[1]._thin.toolTip() == (
        'Part.cut_extrude thin= is a wall-thickness Quantity, not a boolean. '
        'Default thin_dir is inward. Thin cannot combine with up-to.')
    assert opened[0]._thin.toolTip() == (
        'Part.extrude thin=True with thickness= in the document unit. '
        'Direction is both, inward, or outward.')
    assert opened[0]._preview.objectName() == 'endConditionPreview'
    for dialog in opened:
        _teardown(dialog)


def test_mm_inch_defaults(qapp):
    mm_held = _host()
    mm_dlg = _dialog(mm_held)
    assert mm_dlg._unit == 'mm'
    assert parse_depth(mm_dlg) == pytest.approx(default_depth('mm'))
    assert default_depth('mm') == pytest.approx(10.0)
    _teardown(mm_dlg)

    inch_held = _host(HOST_INCH)
    inch_dlg = _dialog(inch_held, kind=KIND_CUT)
    assert inch_dlg._unit == 'in'
    assert parse_depth(inch_dlg) == pytest.approx(default_depth('inch'))
    assert default_depth('inch') == pytest.approx(0.25)
    assert default_thickness('inch') == pytest.approx(0.04)
    _teardown(inch_dlg)


def parse_depth(dlg) -> float:
    return float(dlg._depth.text())


def test_thin_draft_cut_roundtrip(qapp):
    """Thin Quantity + draft on cut_extrude rebuilds through the public API."""
    held = _host()
    before = held['text']
    dlg = _dialog(held, kind=KIND_CUT)
    _select_sketch(dlg, 'cut_profile')
    _select_data(dlg._kind, KIND_CUT)
    _select_data(dlg._end, END_BLIND)
    dlg._depth.setText('10')
    dlg._thin.setChecked(True)
    dlg._thickness.setText('1')
    dlg._draft.setText('3')
    dlg._name.setText('Slot')
    _shot(dlg._preview, 'preview')
    assert dlg._preview._caption_label.isHidden() is False
    assert dlg._preview._caption_label.text() == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Cut, Blind, -Z, 10.0 mm, thin, draft outward)')
    assert dlg.commit() is True
    assert held['text'] != before
    assert 'part.cut_extrude(' in held['text']
    assert 'thin=1.0 * mm' in held['text'] or 'thin=1 * mm' in held['text']
    assert 'draft=3.0 * degree' in held['text'] or 'draft=3 * degree' in held['text']
    part = held['part']
    node = part.get_feature('Slot')
    assert node.kind == 'cut_extrude'
    assert node.params['thin'] is True
    assert node.params['thickness_si'] == pytest.approx(0.001)
    assert node.params['thin_dir'] == 'inward'
    assert node.params['draft_si'] == pytest.approx(math.radians(3.0))
    assert node.params['draft_dir'] == 'outward'
    _teardown(dlg)


@pytest.mark.occ
def test_thin_draft_cut_volume():
    """OCC evaluator: the emitted thin+draft cut removes a drafted wall."""
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.BRepGProp import brepgprop_VolumeProperties

    held = _host()
    spec = ConditionsSpec(
        kind=KIND_CUT,
        sketch_token='cut_profile',
        sketch_lineno=_lineno(held, 'cut_profile'),
        end=END_BLIND,
        direction='-Z',
        depth=10.0,
        thin=True,
        thickness=1.0,
        thin_dir='inward',
        draft=3.0,
        name='Slot',
        length_unit='mm',
        angle_unit='degree',
    )
    edit = apply_conditions(held['text'], spec, part=held['part'])
    assert not isinstance(edit, Refusal), edit
    part = _run(edit.text)
    solid = FeatureEvaluator(part).evaluate()[1][0]
    props = GProp_GProps()
    brepgprop_VolumeProperties(solid, props)
    remaining = float(props.Mass())
    block = 40.0 * 40.0 * 10.0
    assert remaining < block
    assert remaining > 0.0


def _lineno(held, token: str) -> int:
    for option in list_sketches(held['text'], held['part']):
        if option.token == token:
            return option.lineno
    raise AssertionError(token)


def test_up_to_targets(qapp):
    """Named face, vertex, and body termination emit the public kwargs."""
    held = _host()
    faces = list_named_faces(held['part'])
    assert 'Plate.top' in faces
    assert 'V1' in list_reference_points(held['part'])
    assert 'Plate' in list_solid_bodies(held['part'])

    dlg = _dialog(held)
    _select_sketch(dlg, 'boss_profile')
    _select_data(dlg._end, END_UP_TO_FACE)
    _select_data(dlg._face, 'Plate.top')
    dlg._offset.setText('0')
    dlg._name.setText('ToFace')
    assert dlg.commit() is True
    part = held['part']
    node = part.get_feature('ToFace')
    assert node.kind == 'extrude'
    assert node.params['up_to'] == 'Plate.top'
    assert node.params['offset_si'] == pytest.approx(0.0)
    assert node.params['depth_si'] == pytest.approx(0.010)
    _teardown(dlg)

    held_v = _host()
    spec_v = ConditionsSpec(
        kind=KIND_BOSS,
        sketch_token='boss_profile',
        sketch_lineno=_lineno(held_v, 'boss_profile'),
        end=END_UP_TO_VERTEX,
        up_to_vertex='V1',
        name='ToVertex',
        length_unit='mm',
        angle_unit='degree',
    )
    edit_v = apply_conditions(held_v['text'], spec_v, part=held_v['part'])
    assert not isinstance(edit_v, Refusal), edit_v
    assert "up_to_vertex='V1'" in edit_v.text
    part_v = _run(edit_v.text)
    vertex = part_v.get_feature('ToVertex')
    assert vertex.params['up_to_vertex'] == 'V1'
    assert vertex.params['up_to'] is None
    assert vertex.params['depth_si'] == pytest.approx(0.010)

    held_b = _host(HOST_LID)
    spec_b = ConditionsSpec(
        kind=KIND_BOSS,
        sketch_token='boss_profile',
        sketch_lineno=_lineno(held_b, 'boss_profile'),
        end=END_UP_TO_BODY,
        up_to_body='Lid',
        name='ToBody',
        length_unit='mm',
        angle_unit='degree',
    )
    edit_b = apply_conditions(held_b['text'], spec_b, part=held_b['part'])
    assert not isinstance(edit_b, Refusal), edit_b
    assert "up_to_body='Lid'" in edit_b.text


@pytest.mark.occ
def test_up_to_body_resolves_depth():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    held = _host(HOST_LID)
    spec = ConditionsSpec(
        kind=KIND_BOSS,
        sketch_token='boss_profile',
        sketch_lineno=_lineno(held, 'boss_profile'),
        end=END_UP_TO_BODY,
        up_to_body='Lid',
        name='ToBody',
        length_unit='mm',
        angle_unit='degree',
    )
    edit = apply_conditions(held['text'], spec, part=held['part'])
    assert not isinstance(edit, Refusal), edit
    part = _run(edit.text)
    node = part.get_feature('ToBody')
    assert node.params['up_to_body'] == 'Lid'
    assert node.params['depth_si'] == pytest.approx(0.040)


def test_invalid_target_is_atomic(qapp):
    """A missing or exclusive target does not write source or push undo."""
    held = _host()
    before = held['text']
    history = tuple(held['undo'])
    dlg = _dialog(held)
    _select_sketch(dlg, 'boss_profile')
    _select_data(dlg._end, END_UP_TO_FACE)
    dlg._face.addItem('Ghost.top', 'Ghost.top')
    _select_data(dlg._face, 'Ghost.top')
    assert dlg.commit() is False
    assert dlg.last_error == 'Select a named face that belongs to this part.'
    assert held['text'] == before
    assert tuple(held['undo']) == history
    _shot(dlg, 'error')
    _teardown(dlg)

    spec = ConditionsSpec(
        kind=KIND_BOSS,
        sketch_token='boss_profile',
        sketch_lineno=_lineno(held, 'boss_profile'),
        end=END_UP_TO_FACE,
        up_to_face='Plate.top',
        up_to_vertex='V1',
        length_unit='mm',
    )
    refused = apply_conditions(held['text'], spec, part=held['part'])
    assert isinstance(refused, Refusal)
    assert refused.message == (
        'Pick one termination — a face, a vertex, or a body — not more than one.')
    assert held['text'] == before

    dlg_nan = _dialog(held)
    _select_sketch(dlg_nan, 'boss_profile')
    dlg_nan._depth.setText('nan')
    assert dlg_nan.commit() is False
    assert dlg_nan.last_error == 'Depth must be a positive finite length.'
    assert held['text'] == before
    dlg_nan._depth.setText('10')
    dlg_nan._thin.setChecked(True)
    dlg_nan._thickness.setText('nan')
    assert dlg_nan.commit() is False
    assert dlg_nan.last_error == 'Wall thickness must be a positive finite length.'
    assert held['text'] == before
    _teardown(dlg_nan)


@pytest.mark.xdist_group('real_display_focus')
def test_cancel_and_single_undo(qapp):
    """Esc / Cancel restore source; Apply is one document undo."""
    held = _host()
    before = held['text']
    dlg = _dialog(held, kind=KIND_CUT)
    _select_sketch(dlg, 'cut_profile')
    dlg._depth.setText('10')
    dlg._name.setText('Hole')
    dlg.show()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert dlg.committed is False
    assert held['text'] == before
    _teardown(dlg)

    cancelled = _dialog(held, kind=KIND_CUT)
    _select_sketch(cancelled, 'cut_profile')
    cancelled._name.setText('Hole')
    cancelled.reject()
    assert cancelled.committed is False
    assert held['text'] == before
    _teardown(cancelled)

    applied = _dialog(held, kind=KIND_CUT)
    _select_sketch(applied, 'cut_profile')
    applied._depth.setText('10')
    applied._name.setText('Hole')
    assert applied.commit() is True
    assert len(held['undo']) == 1
    assert held['part'].get_feature('Hole').kind == 'cut_extrude'
    held['text'] = held['undo'].pop()
    held['part'] = _run(held['text'])
    assert held['text'] == before
    assert held['part'].get_feature('Hole') is None
    _teardown(applied)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_and_shift_tab_and_stale_source(qapp):
    held = _host()
    dlg = _dialog(held)
    _present(dlg)
    dlg._sketch.setFocus(Qt.FocusReason.OtherFocusReason)
    start = _wait_focus(lambda w: w is dlg._sketch)
    assert start is not None
    assert start is dlg._sketch
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    mid = _wait_focus(lambda w: w is not None and w is not start)
    assert mid is not None
    assert mid is not start
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    back = _wait_focus(lambda w: w is start or w is dlg._sketch)
    if back is not start and back is not dlg._sketch:
        QTest.keyClick(
            dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        back = _wait_focus(lambda w: w is start or w is dlg._sketch)
    assert back is start or back is dlg._sketch
    _shot(dlg, 'normal')

    held['text'] = held['text'] + '# stale\n'
    _select_sketch(dlg, 'boss_profile')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'The file changed while this dialog was open. '
        'Cancel, then open Extrude with End Conditions again.')
    _teardown(dlg)


def test_two_direction_hidden_for_cut(qapp):
    held = _host()
    dlg = _dialog(held, kind=KIND_CUT)
    keys = [dlg._end.itemData(i) for i in range(dlg._end.count())]
    labels = [dlg._end.itemText(i) for i in range(dlg._end.count())]
    assert END_BLIND in keys
    assert 'two_direction' not in keys
    assert labels == [
        'Blind', 'Mid-plane', 'Up to face', 'Up to vertex', 'Up to body',
    ]
    _teardown(dlg)

    boss = _dialog(held)
    assert [boss._end.itemText(i) for i in range(boss._end.count())] == [
        'Blind', 'Mid-plane', 'Two-direction',
        'Up to face', 'Up to vertex', 'Up to body',
    ]
    _teardown(boss)


def test_sketches_are_listed_from_source(qapp):
    held = _host()
    tokens = [row.token for row in list_sketches(held['text'], held['part'])]
    assert 'plate_profile' in tokens
    assert 'boss_profile' in tokens
    assert 'cut_profile' in tokens
    dlg = _dialog(held)
    assert dlg._sketch.count() >= 3
    _teardown(dlg)


def test_nonempty_invalid_second_depth_refuses(qapp):
    h = _host()
    d = _dialog(h)
    _select_sketch(d, 'boss_profile')
    _select_data(d._end, END_TWO_DIRECTION)
    d._depth_1.setText('10')
    d._depth_2.setText('nan')
    before = h['text']
    assert d.commit() is False
    assert h['text'] == before
    assert d.last_error == (
        'Each two-direction depth must be a positive finite length, or left blank.')
    assert d._ok is not None and d._ok.isEnabled() is False
    d._depth_2.setText('8')
    d._depth_1.setText('10 / nan')
    assert d.commit() is False
    assert h['text'] == before
    assert d._ok.isEnabled() is False
    d._depth_1.setText('10')
    d._depth_2.setText('')
    assert d.commit() is True
    assert 'depth_1=' in h['text']
    assert 'depth_2=' not in h['text'].split('part.extrude(')[-1]
    _teardown(d)


def test_qualified_inch_units_preserve_dimension(qapp):
    source = HOST_INCH.replace(
        'from kenforma.units import UnitSystem, inch, degree',
        'from kenforma.units import UnitSystem, degree\nimport kenforma.units as u',
    ).replace(' * inch', ' * u.inch')
    h = _host(source)
    d = _dialog(h, kind=KIND_CUT)
    _select_sketch(d, 'cut_profile')
    d._name.setText('ReviewCut')
    assert d._unit == 'in'
    assert d._depth.text() == '0.25'
    assert d.commit() is True
    assert h['part'].get_feature('ReviewCut').params['depth_si'] == pytest.approx(0.00635)
    emitted = h['text']
    assert 'depth=0.25 * u.inch' in emitted
    assert '0.25 * mm' not in emitted
    _teardown(d)


def test_inch_radian_document_units_emit_quantities(qapp):
    source = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
import kenforma.units as u

part = Part(
    name='plate',
    units=u.UnitSystem('inch', 'radian'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.0 * u.inch
zero = 0.0 * u.inch

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.25 * u.inch, name='Pad')

@part.sketch(part.plane_from_face('Pad.top'), name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(0.1 * u.inch, 0.1 * u.inch), (0.4 * u.inch, 0.1 * u.inch),
         (0.4 * u.inch, 0.4 * u.inch), (0.1 * u.inch, 0.4 * u.inch)],
        name='boss',
    )
    return sk
"""
    held = _host(source)
    dlg = _dialog(held)
    _select_sketch(dlg, 'boss_profile')
    dlg._name.setText('BossInch')
    dlg._draft.setText('0.05')
    assert dlg._unit == 'in'
    assert dlg._angle == 'rad'
    assert dlg._depth.text() == '0.25'
    assert dlg.commit() is True
    emitted = held['text']
    assert 'depth=0.25 * u.inch' in emitted
    assert 'draft=0.05 * u.radian' in emitted
    assert '0.25 * mm' not in emitted
    node = held['part'].get_feature('BossInch')
    assert node.params['depth_si'] == pytest.approx(0.00635)
    assert node.params['draft_si'] == pytest.approx(0.05)
    _teardown(dlg)


def test_hidden_target_labels_and_thin_cut_up_to(qapp):
    held = _host()
    dlg = _dialog(held)
    assert dlg._face_label.isHidden() is True
    assert dlg._vertex_label.isHidden() is True
    assert dlg._body_label.isHidden() is True
    _select_data(dlg._end, END_UP_TO_FACE)
    assert dlg._face_label.isHidden() is False
    assert dlg._vertex_label.isHidden() is True
    _select_data(dlg._kind, KIND_CUT)
    _select_data(dlg._end, END_UP_TO_FACE)
    assert dlg._thin.isEnabled() is False
    assert dlg._thin.isChecked() is False
    dlg._thin.setChecked(True)
    assert dlg._thin.isChecked() is False
    _teardown(dlg)


def test_schematic_caption_tracks_direction_and_draft(qapp):
    held = _host()
    dlg = _dialog(held)
    _select_sketch(dlg, 'boss_profile')
    dlg._depth.setText('10')
    _select_data(dlg._direction, '-Z')
    dlg._draft.setText('3')
    _select_data(dlg._draft_dir, 'inward')
    QApplication.processEvents()
    assert dlg._preview._caption_label.isHidden() is False
    assert dlg._preview._caption_label.text() == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Boss, Blind, -Z, 10.0 mm, draft inward)')
    assert dlg._preview._direction == '-Z'
    assert dlg._preview._draft_outward is False
    _teardown(dlg)


def test_error_text_is_not_clipped(qapp):
    held = _host()
    dlg = _dialog(held)
    dlg.show()
    QApplication.processEvents()
    dlg.set_status(
        'Each two-direction depth must be a positive finite length, or left blank.')
    QApplication.processEvents()
    assert dlg._note.wordWrap() is True
    assert dlg._note.minimumHeight() >= 48
    assert dlg._note.text() == (
        'Each two-direction depth must be a positive finite length, or left blank.')
    assert dlg._note.height() >= dlg._note.minimumHeight()
    hint = dlg._note.heightForWidth(max(dlg._note.width(), 200))
    assert dlg._note.height() >= hint or hint <= 0
    _teardown(dlg)


def _call_kw_float(source: str, name: str) -> float:
    """Magnitude of ``name=<number> * unit`` on the last extrude/cut call."""
    tree = ast.parse(source)
    found = None
    for node in tree.body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        if not (isinstance(call.func, ast.Attribute)
                and call.func.attr in ('extrude', 'cut_extrude')):
            continue
        for kw in call.keywords:
            if kw.arg == name:
                found = kw.value
    assert found is not None, source
    if isinstance(found, ast.BinOp) and isinstance(found.op, ast.Mult):
        lit = found.left if isinstance(found.left, ast.Constant) else found.right
        return float(lit.value)
    if isinstance(found, ast.Constant):
        return float(found.value)
    raise AssertionError(ast.dump(found))


def test_qty_is_revert_sensitive_to_four_decimal_rounding():
    """Restoring format_magnitude in _qty must fail these pins."""
    tiny = 0.00001
    inch_depth = 1.23456789
    third_mm = 25.4 / 3
    nano_mm = 1e-7
    large = 123456.789012345
    assert format_magnitude(tiny) == '0.0'
    assert format_magnitude(nano_mm) == '0.0'
    assert format_magnitude(inch_depth) == '1.2346'
    assert format_magnitude(third_mm) != _source_number(third_mm)
    assert format_magnitude(large) != _source_number(large)
    assert _qty(tiny, 'radian') != f'{format_magnitude(tiny)} * radian'
    assert float(_qty(tiny, 'radian').split(' *')[0]) == tiny
    assert float(_qty(nano_mm, 'mm').split(' *')[0]) == nano_mm
    assert float(_qty(third_mm, 'mm').split(' *')[0]) == third_mm
    assert float(_qty(large, 'mm').split(' *')[0]) == large
    assert float(_qty(inch_depth, 'inch').split(' *')[0]) == inch_depth


def test_lossless_numbers_round_trip_through_apply(qapp):
    tiny_rad = 0.00001
    nano_mm = 1e-7
    third_mm = 25.4 / 3
    large_mm = 123456.789012345
    inch_depth = 1.23456789

    call = format_conditions_call('part', ConditionsSpec(
        kind=KIND_BOSS, sketch_token='boss_profile', sketch_lineno=1,
        end=END_BLIND, depth=nano_mm, draft=tiny_rad,
        length_unit='mm', angle_unit='radian', name='Nano',
    ))
    assert _call_kw_float(call, 'depth') == nano_mm
    assert _call_kw_float(call, 'draft') == tiny_rad
    assert format_magnitude(tiny_rad) not in call.split('draft=')[-1]

    held = _host()
    dlg = _dialog(held)
    _select_sketch(dlg, 'boss_profile')
    dlg._depth.setText(repr(third_mm))
    dlg._name.setText('ThirdMm')
    assert dlg.commit() is True
    assert _call_kw_float(held['text'], 'depth') == third_mm
    _teardown(dlg)

    held_n = _host()
    spec_n = ConditionsSpec(
        kind=KIND_BOSS, sketch_token='boss_profile',
        sketch_lineno=_lineno(held_n, 'boss_profile'),
        end=END_BLIND, depth=nano_mm, name='NanoDepth',
        length_unit='mm', angle_unit='degree',
    )
    candidate = format_conditions_call('part', spec_n)
    assert _call_kw_float(candidate, 'depth') == nano_mm
    dlg_n = _dialog(held_n)
    _select_sketch(dlg_n, 'boss_profile')
    dlg_n._depth.setText('1e-7')
    dlg_n._name.setText('NanoDepth')
    before_n = held_n['text']
    wrote = dlg_n.commit()
    if wrote:
        assert _call_kw_float(held_n['text'], 'depth') == nano_mm
    else:
        assert held_n['text'] == before_n
        assert _call_kw_float(format_conditions_call(
            'part', dlg_n.collect()), 'depth') == nano_mm
    _teardown(dlg_n)

    held_l = _host()
    dlg_l = _dialog(held_l)
    _select_sketch(dlg_l, 'boss_profile')
    dlg_l._depth.setText(repr(large_mm))
    dlg_l._name.setText('LargeDepth')
    assert dlg_l.commit() is True
    assert _call_kw_float(held_l['text'], 'depth') == large_mm
    _teardown(dlg_l)

    held_r = _host()
    spec_r = ConditionsSpec(
        kind=KIND_BOSS, sketch_token='boss_profile',
        sketch_lineno=_lineno(held_r, 'boss_profile'),
        end=END_BLIND, depth=10.0, draft=tiny_rad,
        name='TinyRad', length_unit='mm', angle_unit='radian',
    )
    edit_r = apply_conditions(held_r['text'], spec_r, part=held_r['part'])
    assert not isinstance(edit_r, Refusal), edit_r
    assert _call_kw_float(edit_r.text, 'draft') == tiny_rad
    dlg_r = _dialog(held_r)
    _select_sketch(dlg_r, 'boss_profile')
    dlg_r._depth.setText('10')
    dlg_r._draft.setText('0.00001')
    dlg_r._name.setText('TinyDraft')
    assert dlg_r.commit() is True
    assert _call_kw_float(held_r['text'], 'draft') == tiny_rad
    _teardown(dlg_r)

    held_o = _host()
    dlg_o = _dialog(held_o)
    _select_sketch(dlg_o, 'boss_profile')
    _select_data(dlg_o._end, END_UP_TO_FACE)
    _select_data(dlg_o._face, 'Plate.top')
    dlg_o._offset.setText('0.00001')
    dlg_o._name.setText('TinyOffset')
    assert dlg_o.commit() is True
    assert _call_kw_float(held_o['text'], 'offset') == tiny_rad
    _teardown(dlg_o)

    source = HOST_INCH.replace(
        'from kenforma.units import UnitSystem, inch, degree',
        'from kenforma.units import UnitSystem, degree\nimport kenforma.units as u',
    ).replace(' * inch', ' * u.inch')
    held_i = _host(source)
    dlg_i = _dialog(held_i)
    _select_sketch(dlg_i, 'cut_profile')
    _select_data(dlg_i._kind, KIND_BOSS)
    dlg_i._depth.setText(repr(inch_depth))
    dlg_i._draft.setText('0.00001')
    dlg_i._name.setText('InchLong')
    assert dlg_i._unit == 'in'
    assert dlg_i.commit() is True
    assert _call_kw_float(held_i['text'], 'depth') == inch_depth
    assert _call_kw_float(held_i['text'], 'draft') == tiny_rad
    _teardown(dlg_i)
