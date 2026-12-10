"""
tests/test_ui_product_cosmetic_thread.py
=======================================
Ctrl+K Cosmetic Thread… — discovery, emit, dialog, and rebuild.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()``
under ``/tmp/batch-l7-cosmetic-thread-*.png``. Modelled
``Part.thread`` is out of scope. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import ast
import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_cosmetic_thread import (
    ALREADY_THREADED,
    ASSEMBLY_REFUSAL,
    KEY_COSMETIC_THREAD,
    NEED_CYLINDER,
    TITLE_COSMETIC_THREAD,
    UNCHANGED,
    CosmeticThreadSpec,
    apply_cosmetic_thread,
    apply_cosmetic_thread_to_window,
    cosmetic_thread_command_enabled,
    cosmetic_thread_disabled_reason,
    decimal_comma_message,
    depth_too_long_message,
    emit_cosmetic_thread_call,
    length_unit_label,
    list_thread_candidates,
    misfit_warning_message,
    nearest_seed_spec,
    parse_depth_text,
    thread_fit_line,
    unknown_spec_message,
    validate_cosmetic_thread_input,
)
from kenforma.ui.product_extrude_conditions import document_length_unit
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_cosmetic_thread_dialog'
SHOT_PREFIX = '/tmp/batch-l7-cosmetic-thread'

BOSS_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 3.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * mm, 0.0 * mm)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Boss1')
"""

STAR_BOSS_SOURCE = """\
from kenforma.units import *
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 3.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * mm, 0.0 * mm)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Boss1')
"""

STAR_REFUSAL_MSG = (
    'Star-import of kenforma.units is refused '
    '(line 1: from kenforma.units import *).'
)
STAR_REFUSAL_FIX = 'Import each unit under its own name.'

PLANAR_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

INCH_BOSS_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='pad',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 0.11811 * inch

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * inch, 0.0 * inch)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=0.3 * inch, name='Boss1')
"""

METER_BOSS_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter

part = Part(
    name='pad',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 0.003 * meter

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * meter, 0.0 * meter)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=0.008 * meter, name='Boss1')
"""

BIG_BOSS_SOURCE = BOSS_SOURCE.replace('r = 3.0 * mm', 'r = 5.0 * mm')

THROUGH_RIGHT = "part.cosmetic_thread('Boss1.lateral', spec='M6x1')"
DEPTH_LEFT = (
    "part.cosmetic_thread('Boss1.lateral', spec='M6x1', depth=8 * mm, "
    "hand='left')"
)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _boss_wall(part) -> str:
    names = [face.identifier for face in part.named_faces()]
    for ident in names:
        if ident.endswith('.lateral') or ident.endswith('.side'):
            return ident
    cylinders = list_thread_candidates(part)
    assert cylinders, names
    return cylinders[0].identifier


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


class ThreadHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = BOSS_SOURCE, *, document_id='doc-a'):
        self._source = source
        self._part = _run(source)
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.fail_rebuild = False
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(text=lambda: self._source)
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = None
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            self._last_source_replace_error = 'replace refused'
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        if self.fail_rebuild:
            raise ValueError('rebuild failed')
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


def _spec(*, face='Boss1.lateral', spec='M6x1', depth=None, hand='right',
          length_unit='mm') -> CosmeticThreadSpec:
    return CosmeticThreadSpec(
        face=face, spec=spec, depth=depth, hand=hand, length_unit=length_unit,
    )


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == KEY_COSMETIC_THREAD]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.key == 'cosmetic_thread'
        assert cmd.spec.title == 'Cosmetic Thread…'
        assert cmd.origin.endswith('.cmd_09_cosmetic_thread')
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.enabled is cosmetic_thread_command_enabled
        window = SimpleNamespace()
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before


class TestEmit:
    def test_through_right_and_depth_left_literals(self):
        part = _run(BOSS_SOURCE)
        wall = _boss_wall(part)
        assert wall == 'Boss1.lateral', wall
        assert emit_cosmetic_thread_call(
            'part', wall, 'M6x1') == THROUGH_RIGHT
        assert emit_cosmetic_thread_call(
            'part', wall, 'M6x1', depth=8, hand='left', length_unit='mm',
        ) == DEPTH_LEFT
        through = apply_cosmetic_thread(
            BOSS_SOURCE, _spec(face=wall), part=part)
        assert not isinstance(through, Refusal), through
        assert THROUGH_RIGHT in through.text
        left = apply_cosmetic_thread(
            BOSS_SOURCE,
            _spec(face=wall, depth=8, hand='left'),
            part=part,
        )
        assert not isinstance(left, Refusal), left
        assert DEPTH_LEFT in left.text
        ast.parse(through.text)
        compile(through.text, '<thread-mm>', 'exec')
        _run(through.text)
        ast.parse(left.text)
        compile(left.text, '<thread-mm-left>', 'exec')
        _run(left.text)

    def test_inch_and_metre_documents_emit_legal_python(self):
        assert emit_cosmetic_thread_call(
            'part', 'Boss1.lateral', 'M6x1', depth=0.3, length_unit='in',
        ) == (
            "part.cosmetic_thread('Boss1.lateral', spec='M6x1', "
            'depth=0.3 * inch)'
        )
        assert emit_cosmetic_thread_call(
            'part', 'Boss1.lateral', 'M6x1', depth=0.008, length_unit='m',
        ) == (
            "part.cosmetic_thread('Boss1.lateral', spec='M6x1', "
            'depth=0.008 * meter)'
        )
        inch_part = _run(INCH_BOSS_SOURCE)
        inch_wall = _boss_wall(inch_part)
        assert document_length_unit(INCH_BOSS_SOURCE, inch_part) == 'in'
        assert length_unit_label('in') == 'inch'
        inch_edit = apply_cosmetic_thread(
            INCH_BOSS_SOURCE,
            _spec(face=inch_wall, depth=0.3, length_unit='in'),
            part=inch_part,
        )
        assert not isinstance(inch_edit, Refusal), inch_edit
        assert 'depth=0.3 * inch' in inch_edit.text
        assert ' * in' not in inch_edit.text.replace('inch', '')
        ast.parse(inch_edit.text)
        compile(inch_edit.text, '<thread-inch>', 'exec')
        _run(inch_edit.text)
        meter_part = _run(METER_BOSS_SOURCE)
        meter_wall = _boss_wall(meter_part)
        assert document_length_unit(METER_BOSS_SOURCE, meter_part) == 'm'
        assert length_unit_label('m') == 'meter'
        meter_edit = apply_cosmetic_thread(
            METER_BOSS_SOURCE,
            _spec(face=meter_wall, depth=0.008, length_unit='m'),
            part=meter_part,
        )
        assert not isinstance(meter_edit, Refusal), meter_edit
        assert 'depth=0.008 * meter' in meter_edit.text
        assert ' * m,' not in meter_edit.text and ' * m)' not in meter_edit.text
        ast.parse(meter_edit.text)
        compile(meter_edit.text, '<thread-meter>', 'exec')
        _run(meter_edit.text)
        mm_part = _run(BOSS_SOURCE)
        mm_wall = _boss_wall(mm_part)
        assert document_length_unit(BOSS_SOURCE, mm_part) == 'mm'
        mm_edit = apply_cosmetic_thread(
            BOSS_SOURCE, _spec(face=mm_wall, depth=8), part=mm_part)
        assert not isinstance(mm_edit, Refusal), mm_edit
        assert 'depth=8 * mm' in mm_edit.text
        ast.parse(mm_edit.text)
        compile(mm_edit.text, '<thread-mm-blind>', 'exec')
        _run(mm_edit.text)


class TestRefusals:
    def test_star_import_refused_like_offset_face(self):
        original = STAR_BOSS_SOURCE
        part = _run(STAR_BOSS_SOURCE)
        wall = _boss_wall(part)
        for depth in (8, None):
            spec = _spec(face=wall, depth=depth)
            got = apply_cosmetic_thread(STAR_BOSS_SOURCE, spec, part=part)
            assert isinstance(got, Refusal), (depth, got)
            assert got.message == STAR_REFUSAL_MSG
            assert got.fix == STAR_REFUSAL_FIX
            assert STAR_BOSS_SOURCE == original
            host = ThreadHost(STAR_BOSS_SOURCE)
            window_got = apply_cosmetic_thread_to_window(host, spec)
            assert isinstance(window_got, Refusal), (depth, window_got)
            assert window_got.message == STAR_REFUSAL_MSG
            assert window_got.fix == STAR_REFUSAL_FIX
            assert host._source == original
            assert host.writes == []
            assert host.stack.peek_undo() is None
        assert STAR_BOSS_SOURCE.startswith('from kenforma.units import *')

    def test_unknown_spec_and_bad_depth_leave_source_byte_equal(self):
        part = _run(BOSS_SOURCE)
        wall = _boss_wall(part)
        before = BOSS_SOURCE.encode()
        spec, error, field, warning = validate_cosmetic_thread_input(
            face=wall, spec_text='M99x9', depth_text='', hand='right',
            length_unit='mm', part=part,
        )
        assert spec is None
        assert warning == ''
        assert field == 'spec'
        assert error == unknown_spec_message('M99x9')
        assert error == 'Unknown thread spec M99x9. Try M6x1 or 1/4-20.'
        host = ThreadHost()
        refused = apply_cosmetic_thread_to_window(
            host, _spec(face=wall, spec='M99x9'))
        assert isinstance(refused, Refusal)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0
        for raw in ('abc', '0', '-1', 'nan'):
            parsed, depth_error, depth_field, _warn = (
                validate_cosmetic_thread_input(
                    face=wall, spec_text='M6x1', depth_text=raw,
                    hand='right', length_unit='mm', part=part,
                )
            )
            assert parsed is None
            assert depth_field == 'depth'
            assert depth_error == (
                'Depth must be a positive number in mm, or empty for Through.')
            assert parse_depth_text(raw, 'mm')[1] == depth_error
        assert parse_depth_text('abc', 'in')[1] == (
            'Depth must be a positive number in inch, or empty for Through.')
        assert parse_depth_text('abc', 'm')[1] == (
            'Depth must be a positive number in meter, or empty for Through.')
        comma, comma_error = parse_depth_text('2,5', 'mm')
        assert comma is None
        assert comma_error == 'Use a point for decimals: 2.5, not 2,5.'
        assert comma_error == decimal_comma_message('2,5')
        assert UNCHANGED == 'The feature tree is unchanged.'
        refused_edit = apply_cosmetic_thread(
            BOSS_SOURCE, _spec(face=wall, spec='M99x9'), part=part)
        assert isinstance(refused_edit, Refusal)
        assert refused_edit.fix == UNCHANGED
        assert refused_edit.fix == 'The feature tree is unchanged.'
        host = ThreadHost()
        refused = apply_cosmetic_thread_to_window(
            host, _spec(face=wall, depth=0))
        assert isinstance(refused, Refusal)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0


class TestDisabled:
    def test_assembly_and_planar_literals(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        assert cosmetic_thread_disabled_reason(assembly) == (
            'Cosmetic Thread works on a part. Open a part document first.')
        assert cosmetic_thread_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert cosmetic_thread_command_enabled(assembly) is False
        missing = SimpleNamespace(_last_part=None, _mate_result=None)
        assert cosmetic_thread_disabled_reason(missing) == (
            'Cosmetic Thread needs a cylindrical face. '
            'Run the part with a hole or boss first.')
        assert cosmetic_thread_disabled_reason(missing) == NEED_CYLINDER
        planar = SimpleNamespace(
            _last_part=_run(PLANAR_SOURCE), _mate_result=None)
        assert cosmetic_thread_disabled_reason(planar) == NEED_CYLINDER
        assert cosmetic_thread_command_enabled(planar) is False
        ready = SimpleNamespace(
            _last_part=_run(BOSS_SOURCE), _mate_result=None)
        assert cosmetic_thread_disabled_reason(ready) == ''
        assert cosmetic_thread_command_enabled(ready) is True
        found = discover_product_commands()
        cmd = next(c for c in found if c.spec.key == KEY_COSMETIC_THREAD)
        assert cmd.spec.enabled is cosmetic_thread_command_enabled
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, planar) is True
        assert spec_should_grey(cmd.spec, ready) is False

    def test_planar_face_is_need_cylinder_and_writes_nothing(self):
        part = _run(PLANAR_SOURCE)
        assert all(
            row.identifier != 'Pad.top' for row in list_thread_candidates(part))
        spec, error, field, warning = validate_cosmetic_thread_input(
            face='Pad.top', spec_text='M6x1', depth_text='', hand='right',
            length_unit='mm', part=part,
        )
        assert spec is None
        assert warning == ''
        assert field == 'face'
        assert error == NEED_CYLINDER
        host = ThreadHost(PLANAR_SOURCE)
        before = host._source
        refused = apply_cosmetic_thread_to_window(
            host, _spec(face='Pad.top'))
        assert isinstance(refused, Refusal)
        assert refused.message == NEED_CYLINDER
        assert host._source.encode() == before.encode()
        assert host.writes == []
        assert host.rebuilds == 0


class TestAlreadyThreaded:
    def test_owner_is_listed_disabled_with_tooltip(self):
        part = _run(BOSS_SOURCE)
        wall = _boss_wall(part)
        part.cosmetic_thread(wall, spec='M6x1')
        rows = [row for row in list_thread_candidates(part)
                if row.identifier == wall]
        assert len(rows) == 1
        assert rows[0].enabled is False
        assert rows[0].tooltip == (
            'Already threaded — remove the existing thread first.')
        assert rows[0].tooltip == ALREADY_THREADED
        spec, error, field, warning = validate_cosmetic_thread_input(
            face=wall, spec_text='M6x1', depth_text='', hand='right',
            length_unit='mm', part=part,
        )
        assert spec is None
        assert warning == ''
        assert field == 'face'
        assert error == ALREADY_THREADED
        host = ThreadHost()
        host._last_part.cosmetic_thread(wall, spec='M6x1')
        before = host._source
        refused = apply_cosmetic_thread_to_window(host, _spec(face=wall))
        assert isinstance(refused, Refusal)
        assert refused.message == ALREADY_THREADED
        assert host._source.encode() == before.encode()
        assert host.writes == []
        assert host.rebuilds == 0


class TestMisfit:
    def test_warning_literal_does_not_block(self):
        part = _run(BOSS_SOURCE)
        wall = _boss_wall(part)
        info, warning = thread_fit_line(part, wall, 'M10x1.5')
        assert warning == misfit_warning_message('M10x1.5', 6.0)
        assert warning == (
            'M10x1.5 does not fit this face (Ø 6.00 mm). OK still applies it.')
        assert 'Face Ø' in info
        spec, error, field, warn = validate_cosmetic_thread_input(
            face=wall, spec_text='M10x1.5', depth_text='', hand='right',
            length_unit='mm', part=part,
        )
        assert error == ''
        assert field == ''
        assert spec is not None
        assert warn == warning
        edit = apply_cosmetic_thread(BOSS_SOURCE, spec, part=part)
        assert not isinstance(edit, Refusal), edit
        assert "part.cosmetic_thread('Boss1.lateral', spec='M10x1.5')" in (
            edit.text)

    def test_nearest_seed_for_ten_millimetre_boss(self):
        assert nearest_seed_spec(10.0) == 'M10x1.5'
        assert nearest_seed_spec(6.0) == 'M6x1'
        part = _run(BIG_BOSS_SOURCE)
        wall = _boss_wall(part)
        spec, error, field, warning = validate_cosmetic_thread_input(
            face=wall, spec_text='M10x1.5', depth_text='', hand='right',
            length_unit='mm', part=part,
        )
        assert error == ''
        assert field == ''
        assert spec is not None
        assert warning == ''


class TestUndo:
    def test_one_undo_restores_source_byte_equal(self):
        host = ThreadHost()
        before = host._source
        wall = _boss_wall(host._last_part)
        edit = apply_cosmetic_thread_to_window(host, _spec(face=wall))
        assert not isinstance(edit, Refusal), edit
        assert host.rebuilds == 1
        assert host._source != before
        assert THROUGH_RIGHT in host._source
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before

    def test_rebuild_failure_rolls_back_without_new_undo(self):
        host = ThreadHost()
        host.fail_rebuild = True
        before = host._source
        wall = _boss_wall(host._last_part)
        refused = apply_cosmetic_thread_to_window(host, _spec(face=wall))
        assert isinstance(refused, Refusal)
        assert host.rebuilds == 1
        assert host._source == before
        assert host._source.encode() == before.encode()
        assert host.stack.peek_undo() is None
        assert host.stack.peek_redo() is None
        assert host._dirty is False


class TestDepthTooLong:
    @pytest.mark.parametrize('raw', ('8.0001', '9', '50'))
    def test_depth_longer_than_face_refuses_before_write(self, raw):
        part = _run(BOSS_SOURCE)
        wall = _boss_wall(part)
        assert wall == 'Boss1.lateral', wall
        expected = (
            'Depth must be at most 8 mm (the length of Boss1.lateral), '
            'or empty for Through.'
        )
        assert expected == depth_too_long_message(8, 'mm', wall)
        spec, error, field, warning = validate_cosmetic_thread_input(
            face=wall, spec_text='M6x1', depth_text=raw, hand='right',
            length_unit='mm', part=part,
        )
        assert spec is None
        assert warning == ''
        assert field == 'depth'
        assert error == expected
        host = ThreadHost()
        before = host._source
        refused = apply_cosmetic_thread_to_window(
            host, _spec(face=wall, depth=float(raw)))
        assert isinstance(refused, Refusal)
        assert refused.message == expected
        assert host._source.encode() == before.encode()
        assert host.writes == []
        assert host.rebuilds == 0

    def test_equal_face_length_is_allowed(self):
        part = _run(BOSS_SOURCE)
        wall = _boss_wall(part)
        spec, error, field, warning = validate_cosmetic_thread_input(
            face=wall, spec_text='M6x1', depth_text='8', hand='right',
            length_unit='mm', part=part,
        )
        assert error == ''
        assert field == ''
        assert spec is not None
        assert spec.depth == 8


def test_drawing_context_omits_command():
    from kenforma.ui.command_palette import bind_catalog

    rows = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_COSMETIC_THREAD for row in rows)
    assert all(row.spec.title != TITLE_COSMETIC_THREAD for row in rows)


@pytest.mark.occ
def test_rebuild_stamps_cosmetic_and_keeps_volume():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for solid volume')
    from kenforma.export.step import FeatureEvaluator

    def volume(part):
        evaluator = FeatureEvaluator(part)
        _compound, shapes = evaluator.evaluate()
        assert shapes, f'{part.name} built no solid'
        return FeatureEvaluator._solid_volume(shapes[0])

    before_part = _run(BOSS_SOURCE)
    wall = _boss_wall(before_part)
    vol_before = volume(before_part)
    edit = apply_cosmetic_thread(
        BOSS_SOURCE, _spec(face=wall), part=before_part)
    assert not isinstance(edit, Refusal), edit
    after = _run(edit.text)
    node = after.get_feature('Boss1')
    assert node.params['thread_spec'] == 'M6'
    assert node.params['thread_cosmetic'] is True
    assert node.params['thread_through'] is True
    assert volume(after) == pytest.approx(vol_before)


def test_dialog_refusals_focus_and_esc(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    before = host._source
    dlg = CosmeticThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_spec('M99x9')
    qapp.processEvents()
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Unknown thread spec M99x9. Try M6x1 or 1/4-20.')
    assert host._source.encode() == before.encode()
    assert host.writes == []
    focused = qapp.focusWidget()
    assert focused is not None
    assert focused.objectName() == 'threadSpec' or (
        focused.parent() is not None
        and focused.parent().objectName() == 'threadSpec')
    dlg.set_spec('M6x1')
    dlg.set_depth('abc')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Depth must be a positive number in mm, or empty for Through.')
    assert qapp.focusWidget() is dlg._depth or (
        qapp.focusWidget() is not None
        and qapp.focusWidget().objectName() == 'threadDepth')
    dlg.set_depth('0')
    assert dlg.commit() is False
    dlg.set_depth('-1')
    assert dlg.commit() is False
    dlg.set_depth('nan')
    assert dlg.commit() is False
    dlg.set_depth('2,5')
    assert dlg.commit() is False
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    assert qapp.focusWidget() is dlg._depth or (
        qapp.focusWidget() is not None
        and qapp.focusWidget().objectName() == 'threadDepth')
    assert host._source.encode() == before.encode()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    assert host.rebuilds == 0
    _teardown(dlg)


def test_dialog_misfit_warns_and_ok_writes(qapp):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    dlg = CosmeticThreadDialog(window=host)
    dlg.select_face('Boss1.lateral')
    dlg.set_spec('M10x1.5')
    qapp.processEvents()
    assert dlg.fit_text() == (
        'M10x1.5 does not fit this face (Ø 6.00 mm). OK still applies it.')
    assert dlg.commit() is True, dlg.last_error
    assert "part.cosmetic_thread('Boss1.lateral', spec='M10x1.5')" in (
        host._source)
    _teardown(dlg)


def test_dialog_already_threaded_item(qapp):
    from PyQt6.QtCore import Qt

    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    source = BOSS_SOURCE.rstrip() + '\n' + THROUGH_RIGHT + '\n'
    host = ThreadHost(source)
    dlg = CosmeticThreadDialog(window=host)
    index = dlg._face.findData('Boss1.lateral')
    assert index >= 0
    item = dlg._face.model().item(index)
    assert item is not None
    assert item.isEnabled() is False
    assert item.toolTip() == ALREADY_THREADED
    assert dlg._face.itemData(
        index, Qt.ItemDataRole.ToolTipRole) == ALREADY_THREADED
    assert 'already threaded' in item.text().lower()
    assert dlg.last_error == ALREADY_THREADED
    _teardown(dlg)


def test_dialog_defaults_nearest_seed_for_diameter(qapp):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    six = CosmeticThreadDialog(window=ThreadHost())
    assert six.spec_text() == 'M6x1'
    _teardown(six)
    ten = CosmeticThreadDialog(window=ThreadHost(BIG_BOSS_SOURCE))
    assert ten.spec_text() == 'M10x1.5'
    ten.set_spec('M6x1')
    qapp.processEvents()
    assert 'does not fit this face' in ten.fit_text()
    _teardown(ten)


def test_dialog_apply_undo_and_cancel(qapp):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    before = host._source
    dlg = CosmeticThreadDialog(window=host)
    dlg.select_face('Boss1.lateral')
    dlg.set_spec('M6x1')
    dlg.set_hand('left')
    dlg.set_depth('8')
    assert dlg.commit() is True, dlg.last_error
    assert DEPTH_LEFT in host._source
    taken = host.undo()
    assert taken is not None
    assert host._source.encode() == before.encode()
    _teardown(dlg)

    dlg = CosmeticThreadDialog(window=host)
    dlg.reject()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    _teardown(dlg)


def test_dialog_esc_with_valid_input_writes_nothing(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    before = host._source
    dlg = CosmeticThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.select_face('Boss1.lateral')
    dlg.set_spec('M6x1')
    dlg.set_depth('')
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    assert host.writes == []
    assert host.rebuilds == 0
    _teardown(dlg)


@pytest.mark.parametrize('raw', ('8.0001', '9', '50'))
def test_dialog_depth_longer_than_face_stays_open(qapp, raw):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    before = host._source
    dlg = CosmeticThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.select_face('Boss1.lateral')
    dlg.set_spec('M6x1')
    dlg.set_depth(raw)
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Depth must be at most 8 mm (the length of Boss1.lateral), '
        'or empty for Through.'
    )
    assert dlg.isVisible()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    assert host.writes == []
    assert host.rebuilds == 0
    _teardown(dlg)


def test_dialog_rebuild_failure_rolls_back_and_stays_open(qapp):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    host.fail_rebuild = True
    before = host._source
    dlg = CosmeticThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.select_face('Boss1.lateral')
    dlg.set_spec('M6x1')
    dlg.set_depth('')
    assert dlg.commit() is False
    assert dlg.isVisible()
    assert dlg.committed is False
    assert host._source == before
    assert host.rebuilds == 1
    assert host.stack.peek_undo() is None
    _teardown(dlg)


def test_dialog_inch_depth_label_is_canonical(qapp):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    dlg = CosmeticThreadDialog(window=ThreadHost(INCH_BOSS_SOURCE))
    assert dlg._depth.accessibleName() == 'Depth (inch)'
    meter = CosmeticThreadDialog(window=ThreadHost(METER_BOSS_SOURCE))
    assert meter._depth.accessibleName() == 'Depth (meter)'
    _teardown(dlg)
    _teardown(meter)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_and_shift_tab_order(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost()
    dlg = CosmeticThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._face.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    names = []
    widget = qapp.focusWidget()
    assert widget is not None
    names.append(widget.objectName() or widget.parent().objectName())
    for _ in range(5):
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        widget = qapp.focusWidget()
        assert widget is not None
        names.append(widget.objectName() or (
            widget.parent().objectName() if widget.parent() is not None else ''))
    assert names[:6] == [
        'threadFace', 'threadSpec', 'threadDepth', 'threadHand',
        'threadOk', 'threadCancel',
    ]
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    qapp.processEvents()
    back = qapp.focusWidget()
    back_name = back.objectName() if back is not None else ''
    if back_name != 'threadOk':
        QTest.keyClick(
            dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        qapp.processEvents()
        back = qapp.focusWidget()
        back_name = back.objectName() if back is not None else ''
    assert back_name == 'threadOk'
    _teardown(dlg)


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


@pytest.mark.xdist_group('app_chrome')
def test_offscreen_screenshots_both_palettes(qapp):
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog
    from kenforma.ui.theme import (
        PALETTE_A, PALETTE_B, current_theme, set_current_theme,
    )

    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialogs = []
    shots = []
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        host = ThreadHost()
        for theme in (PALETTE_A, PALETTE_B):
            set_current_theme(theme, settings=None)
            dlg = CosmeticThreadDialog(window=host)
            dialogs.append(dlg)
            dlg.select_face('Boss1.lateral')
            dlg.set_spec('M6x1')
            dlg.set_depth('')
            qapp.processEvents()
            shots.append(_shot(dlg, f'normal-{theme.name}'))
            dlg.set_spec('M10x1.5')
            qapp.processEvents()
            shots.append(_shot(dlg, f'misfit-{theme.name}'))
            dlg.set_spec('M99x9')
            dlg.show()
            qapp.processEvents()
            dlg.commit()
            qapp.processEvents()
            from kenforma.ui.theme import contrast_ratio
            bg = dlg.palette().color(QPalette.ColorRole.Window).name()
            assert contrast_ratio(dlg._refusal_hex, bg) >= 4.5
            sheet = dlg._note.styleSheet()
            assert 'font-weight: 600' in sheet
            assert dlg._refusal_hex.lower() in sheet.lower()
            shots.append(_shot(dlg, f'refusal-{theme.name}'))
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        for dlg in dialogs:
            _teardown(dlg)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
    assert len(shots) == 6
