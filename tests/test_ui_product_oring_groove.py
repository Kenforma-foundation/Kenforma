"""
tests/test_ui_product_oring_groove.py
=====================================
Ctrl+K O-Ring Groove… — discovery, emit, dialog, and rebuild.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()``
under ``/tmp/batch-l10-oring-*.png``. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import math
import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.oring import oring_groove_spec, oring_spec
from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_oring_groove import (
    ASSEMBLY_REFUSAL,
    CUT_INTO_LABEL,
    DECIMAL_COMMA,
    KEY_ORING_GROOVE,
    MID_SLAB,
    MISS_SOLID,
    MODE_FACE,
    MODE_RADIAL,
    NEED_CYLINDER,
    NEED_SOLID,
    SEAL_FACE_LABEL,
    THROUGH_WALL,
    TITLE_ORING_GROOVE,
    UNCHANGED,
    ORingGrooveSpec,
    apply_oring_groove,
    apply_oring_groove_to_window,
    emit_oring_groove_call,
    oring_groove_command_enabled,
    oring_groove_disabled_reason,
    preflight_oring_groove,
    seed_face_offset_text,
    spec_info_line,
    validate_oring_groove_input,
)
from kenforma.ui.source_undo import SourceUndoStack

pytest_plugins = ['tests._app_chrome_leaks']


DIALOG = 'kenforma.ui.product_oring_groove_dialog'
SHOT_PREFIX = '/tmp/batch-l10-oring'

SLAB_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

STAR_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

STAR_MM_INCH_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *
mm = inch

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

STAR_INCH_MM_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *
inch = mm

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

STAR_SHADOW_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *

def _local():
    mm = 3
    return mm

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

NAMED_MM_INCH_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, inch
mm = inch

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

INCH_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='slab',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -1.0 * inch
pos = 1.0 * inch

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.4 * inch, name='Pad')
"""

CM_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, cm

part = Part(
    name='slab',
    units=UnitSystem('cm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -3.0 * cm
pos = 3.0 * cm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=1.0 * cm, name='Pad')
"""

METER_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter as m

part = Part(
    name='slab',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -0.03 * m
pos = 0.03 * m

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.01 * m, name='Pad')
"""

THIN_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='thin',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=1.0 * mm, name='Pad')
"""

SHAFT_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='shaft',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 12.5 * mm

@part.sketch(part.XY_plane)
def shaft_profile(sk):
    sk.circle(sk.origin, r, name='od')
    return sk

part.extrude(shaft_profile, depth=20.0 * mm, name='Shaft')
"""

SKETCH_ONLY_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='empty',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm
side = 10.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk
"""

FACE_OFFSET_10 = (
    "part.oring_groove(plane=part.offset_plane(part.XY_plane, 10 * mm), "
    "spec='AS568-214')"
)
FACE_NAMED_UP = (
    "part.oring_groove(plane=part.XY_plane, spec='AS568-214', "
    "bore_dia=30 * mm, direction='+Z', name='Seal')"
)
RADIAL_FEMALE = (
    "part.oring_groove_radial(spec='AS568-214', seal_dia=25 * mm, "
    "z_center=5 * mm, gland_type='female', name='Gland')"
)
SIZE_999 = (
    'AS568 dash 999 not in v1 table. Supported: 4-50, 102-178, '
    '201-284, 309-395, 425-475.'
)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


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


class GrooveHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = SLAB_SOURCE, *, document_id='doc-a'):
        self._source = source
        self._part = _run(source)
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.fail_rebuild = False
        self.fail_rebuild_false = False
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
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
            raise RuntimeError('')
        if self.fail_rebuild_false:
            return False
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


def _face(**kwargs) -> ORingGrooveSpec:
    values = dict(
        mode=MODE_FACE, spec='AS568-214', length_unit='mm',
        face_offset=10.0, direction='-Z',
    )
    values.update(kwargs)
    return ORingGrooveSpec(**values)


def _radial(**kwargs) -> ORingGrooveSpec:
    values = dict(
        mode=MODE_RADIAL, spec='AS568-214', length_unit='mm',
        seal_dia=25.0, z_center=5.0, gland_type='female', name='Gland',
    )
    values.update(kwargs)
    return ORingGrooveSpec(**values)


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == KEY_ORING_GROOVE]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.key == 'oring_groove'
        assert cmd.spec.title == 'O-Ring Groove…'
        assert cmd.origin.endswith('.cmd_35_oring_groove')
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.enabled is oring_groove_command_enabled
        window = SimpleNamespace()
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert DIALOG not in sys.modules
        assert 'kenforma.ui.product_oring_groove_dialog' not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before


class TestEmit:
    def test_face_and_radial_literals_mm(self):
        assert emit_oring_groove_call(_face()) == FACE_OFFSET_10
        assert emit_oring_groove_call(_face(
            face_offset=0, bore_dia=30, direction='+Z', name='Seal',
        )) == FACE_NAMED_UP
        assert emit_oring_groove_call(_radial()) == RADIAL_FEMALE
        part = _run(SLAB_SOURCE)
        edit = apply_oring_groove(SLAB_SOURCE, _face(), part=part)
        assert not isinstance(edit, Refusal), edit
        assert FACE_OFFSET_10 in edit.text
        named = apply_oring_groove(
            SLAB_SOURCE,
            _face(face_offset=0, bore_dia=30, direction='+Z', name='Seal'),
            part=part,
        )
        assert not isinstance(named, Refusal), named
        assert FACE_NAMED_UP in named.text
        radial_miss = apply_oring_groove(SLAB_SOURCE, _radial(), part=part)
        assert isinstance(radial_miss, Refusal)
        shaft = _run(SHAFT_SOURCE)
        radial = apply_oring_groove(
            SHAFT_SOURCE,
            _radial(gland_type='male', z_center=10.0, seal_dia=25.0),
            part=shaft,
        )
        assert not isinstance(radial, Refusal), radial
        assert 'oring_groove_radial' in radial.text
        assert 'import *, mm' not in radial.text
        assert 'import *, inch' not in radial.text


class TestValidation:
    def test_literals_leave_source_byte_equal(self):
        before = SLAB_SOURCE.encode()
        spec, error, field = validate_oring_groove_input(
            mode=MODE_FACE, spec_text='AS568-999', offset_text='10',
            length_unit='mm',
        )
        assert spec is None
        assert field == 'size'
        assert error == SIZE_999
        assert error == str(_oring_spec_error('AS568-999'))
        host = GrooveHost()
        refused = apply_oring_groove_to_window(
            host, _face(spec='AS568-999'))
        assert isinstance(refused, Refusal)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0

        spec, error, field = validate_oring_groove_input(
            mode=MODE_FACE, spec_text='AS568-214', offset_text='abc',
            length_unit='mm',
        )
        assert spec is None
        assert field == 'offset'
        assert error == 'Face offset must be a number in mm.'

        for raw in ('0', 'nan'):
            spec, error, field = validate_oring_groove_input(
                mode=MODE_FACE, spec_text='AS568-214', offset_text='10',
                groove_dia_text=raw, length_unit='mm',
            )
            assert spec is None
            assert field == 'groove_diameter'
            assert error == (
                'Groove diameter must be a positive number in mm, '
                'or empty for the o-ring midline.'
            )

        for raw in ('', '-1'):
            spec, error, field = validate_oring_groove_input(
                mode=MODE_RADIAL, spec_text='AS568-214',
                seal_dia_text=raw, z_center_text='5', length_unit='mm',
            )
            assert spec is None
            assert field == 'seal_diameter'
            assert error == 'Seal diameter must be a positive number in mm.'

        spec, error, field = validate_oring_groove_input(
            mode=MODE_RADIAL, spec_text='AS568-214',
            seal_dia_text='25', z_center_text='nan', length_unit='mm',
        )
        assert spec is None
        assert field == 'centre_z'
        assert error == 'Groove centre Z must be a number in mm.'

        host = GrooveHost()
        for raw in ('abc',):
            parsed, offset_error, offset_field = validate_oring_groove_input(
                mode=MODE_FACE, spec_text='AS568-214', offset_text=raw,
                length_unit='mm',
            )
            assert parsed is None
            assert offset_field == 'offset'
            assert host._source.encode() == before
            assert host.writes == []


class TestDisabled:
    def test_assembly_and_no_solid_literals(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        assert oring_groove_disabled_reason(assembly) == (
            'O-Ring Groove works on a part. Open a part document first.')
        assert oring_groove_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert oring_groove_command_enabled(assembly) is False
        missing = SimpleNamespace(_last_part=None, _mate_result=None)
        assert oring_groove_disabled_reason(missing) == (
            'O-Ring Groove needs a solid body. Run the part first.')
        assert oring_groove_disabled_reason(missing) == NEED_SOLID
        sketch_only = SimpleNamespace(
            _last_part=_run(SKETCH_ONLY_SOURCE), _mate_result=None)
        assert oring_groove_disabled_reason(sketch_only) == NEED_SOLID
        assert oring_groove_command_enabled(sketch_only) is False
        ready = SimpleNamespace(
            _last_part=_run(SLAB_SOURCE), _mate_result=None)
        assert oring_groove_disabled_reason(ready) == ''
        assert oring_groove_command_enabled(ready) is True
        found = discover_product_commands()
        cmd = next(c for c in found if c.spec.key == KEY_ORING_GROOVE)
        assert cmd.spec.enabled is oring_groove_command_enabled
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, sketch_only) is True
        assert spec_should_grey(cmd.spec, ready) is False


class TestSeed:
    def test_ten_millimetre_slab_opens_offset_at_ten(self):
        part = _run(SLAB_SOURCE)
        assert seed_face_offset_text(part, 'mm') == '10'


class TestPreflight:
    def test_too_small_bore_is_verbatim_and_writes_nothing(self):
        part = _run(SLAB_SOURCE)
        spec = _face(bore_dia=1)
        message = preflight_oring_groove(part, spec)
        assert 'would extend through the part axis' in message
        host = GrooveHost()
        before = host._source
        refused = apply_oring_groove_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert 'would extend through the part axis' in refused.message
        assert host._source.encode() == before.encode()
        assert host.writes == []
        assert host.rebuilds == 0


class TestUndo:
    def test_one_undo_restores_source_byte_equal(self):
        host = GrooveHost()
        before = host._source
        edit = apply_oring_groove_to_window(host, _face())
        assert not isinstance(edit, Refusal), edit
        assert host.rebuilds == 1
        assert FACE_OFFSET_10 in host._source
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before


def test_drawing_context_omits_command():
    from kenforma.ui.command_palette import bind_catalog

    rows = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_ORING_GROOVE for row in rows)
    assert all(row.spec.title != TITLE_ORING_GROOVE for row in rows)


@pytest.mark.occ
def test_rebuild_face_seal_volume_and_undo():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for solid volume')
    from kenforma.export.step import FeatureEvaluator

    def volume(part):
        evaluator = FeatureEvaluator(part)
        _compound, shapes = evaluator.evaluate()
        assert shapes, f'{part.name} built no solid'
        return FeatureEvaluator._solid_volume(shapes[0])

    host = GrooveHost()
    before = host._source
    vol_before = volume(host._last_part)
    ring = oring_spec('AS568-214')
    groove = oring_groove_spec('AS568-214', seal_type='static_axial')
    midline_m = (ring.id + ring.cs) * 0.0254
    width_m = groove.groove_width * 0.0254
    depth_m = groove.gland_depth * 0.0254
    expected = math.pi * midline_m * width_m * depth_m * 1e9
    edit = apply_oring_groove_to_window(host, _face())
    assert not isinstance(edit, Refusal), edit
    vol_after = volume(host._last_part)
    removed = vol_before - vol_after
    assert removed == pytest.approx(expected, rel=1e-6)
    taken = host.undo()
    assert taken is not None
    assert host._source.encode() == before.encode()


def test_dialog_refusals_focus_and_esc(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    host = GrooveHost()
    before = host._source
    dlg = ORingGrooveDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_spec('AS568-999')
    qapp.processEvents()
    assert dlg.commit() is False
    assert dlg.last_error == SIZE_999
    assert host._source.encode() == before.encode()
    assert host.writes == []
    focused = qapp.focusWidget()
    assert focused is not None
    assert focused.objectName() == 'oringSize' or (
        focused.parent() is not None
        and focused.parent().objectName() == 'oringSize')
    dlg.set_spec('AS568-214')
    dlg.set_offset('abc')
    assert dlg.commit() is False
    assert dlg.last_error == 'Face offset must be a number in mm.'
    assert qapp.focusWidget() is dlg._offset or (
        qapp.focusWidget() is not None
        and qapp.focusWidget().objectName() == 'oringFaceOffset')
    dlg.set_offset('10')
    dlg.set_groove_dia('0')
    assert dlg.commit() is False
    dlg.set_groove_dia('nan')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Groove diameter must be a positive number in mm, '
        'or empty for the o-ring midline.')
    dlg.set_groove_dia('')
    dlg.set_mode(MODE_RADIAL)
    qapp.processEvents()
    dlg.set_seal_dia('')
    dlg.set_z_center('5')
    assert dlg.commit() is False
    assert dlg.last_error == 'Seal diameter must be a positive number in mm.'
    dlg.set_seal_dia('-1')
    assert dlg.commit() is False
    dlg.set_seal_dia('25')
    dlg.set_z_center('nan')
    assert dlg.commit() is False
    assert dlg.last_error == 'Groove centre Z must be a number in mm.'
    assert host._source.encode() == before.encode()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    assert host.rebuilds == 0
    _teardown(dlg)


def test_dialog_seed_and_info(qapp):
    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    dlg = ORingGrooveDialog(window=GrooveHost())
    dlg.show()
    qapp.processEvents()
    assert dlg.offset_text() == '10'
    assert dlg.spec_text() == 'AS568-214'
    ring = oring_spec('AS568-214')
    groove = oring_groove_spec('AS568-214', seal_type='static_axial')
    assert f'{ring.cs_mm:.2f}' == '3.53'
    assert f'{ring.id_mm:.2f}' == '24.99'
    expected = (
        f'{ring.name} · CS {ring.cs_mm:.2f} mm · ID {ring.id_mm:.2f} mm · '
        f'groove {groove.groove_width_mm:.2f} × {groove.gland_depth_mm:.2f} mm'
    )
    assert dlg.info_text() == expected
    assert 'CS 3.53 mm' in dlg.info_text()
    assert 'ID 24.99 mm' in dlg.info_text()
    radial_groove = oring_groove_spec('AS568-214', seal_type='static_radial')
    radial_line = spec_info_line('AS568-214', MODE_RADIAL)
    assert radial_line == (
        f'{ring.name} · CS {ring.cs_mm:.2f} mm · ID {ring.id_mm:.2f} mm · '
        f'groove {radial_groove.groove_width_mm:.2f} × '
        f'{radial_groove.gland_depth_mm:.2f} mm'
    )
    assert dlg._disclosure.objectName() == 'oringDisclosure'
    assert dlg._disclosure.text() == (
        'Cuts the gland only (no o-ring body), about the part Z axis at '
        'X = Y = 0. Dimensions follow the Parker AS568 tables; corner radii '
        'are recorded, not modelled.')
    assert dlg._info.objectName() == 'oringSpecInfo'
    assert dlg._seal_face.isVisible()
    assert dlg._seal_radial.isVisible()
    assert dlg._seal_face.text() == SEAL_FACE_LABEL
    assert dlg._direction.itemText(0) == CUT_INTO_LABEL
    assert UNCHANGED == 'The feature tree is unchanged.'
    assert CUT_INTO_LABEL == 'Into the part (−Z)'
    assert SEAL_FACE_LABEL == 'Face seal'
    assert dlg._note.maximumHeight() > 8
    _teardown(dlg)


def test_dialog_mode_switch_omits_hidden_fields(qapp):
    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    host = GrooveHost()
    dlg = ORingGrooveDialog(window=host)
    dlg.set_mode(MODE_FACE)
    dlg.set_offset('10')
    dlg.set_groove_dia('')
    dlg.set_mode(MODE_RADIAL)
    qapp.processEvents()
    dlg.set_seal_dia('25')
    dlg.set_z_center('5')
    dlg.set_gland('female')
    dlg.set_mode(MODE_FACE)
    qapp.processEvents()
    assert dlg.commit() is True, dlg.last_error
    assert FACE_OFFSET_10 in host._source
    assert 'seal_dia' not in host._source.split('oring_groove')[-1]
    assert 'z_center' not in host._source.split('oring_groove')[-1]
    _teardown(dlg)

    host = GrooveHost()
    dlg = ORingGrooveDialog(window=host)
    dlg.set_mode(MODE_RADIAL)
    dlg.set_seal_dia('25')
    dlg.set_z_center('5')
    dlg.set_gland('female')
    dlg.set_name('Gland')
    dlg.set_mode(MODE_FACE)
    qapp.processEvents()
    dlg.set_offset('0')
    dlg.set_groove_dia('30')
    dlg.set_direction('+Z')
    dlg.set_name('Seal')
    assert dlg.commit() is True, dlg.last_error
    assert FACE_NAMED_UP in host._source
    assert 'gland_type' not in host._source
    _teardown(dlg)


def test_dialog_apply_undo_and_cancel(qapp):
    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    host = GrooveHost(SHAFT_SOURCE)
    before = host._source
    dlg = ORingGrooveDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_mode(MODE_RADIAL)
    qapp.processEvents()
    assert dlg._seal_radial.isVisible()
    dlg.set_seal_dia('25')
    dlg.set_z_center('10')
    dlg.set_gland('male')
    dlg.set_name('Gland')
    assert dlg.commit() is True, dlg.last_error
    assert (
        "part.oring_groove_radial(spec='AS568-214', seal_dia=25 * mm, "
        "z_center=10 * mm, name='Gland')"
    ) in host._source
    taken = host.undo()
    assert taken is not None
    assert host._source.encode() == before.encode()
    _teardown(dlg)

    dlg = ORingGrooveDialog(window=host)
    dlg.reject()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    _teardown(dlg)


def test_dialog_esc_with_valid_input_writes_nothing(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    host = GrooveHost()
    before = host._source
    dlg = ORingGrooveDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_offset('10')
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    assert host.writes == []
    assert host.rebuilds == 0
    _teardown(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_and_shift_tab_order(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    host = GrooveHost()
    dlg = ORingGrooveDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._seal_face.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    names = []
    widget = qapp.focusWidget()
    assert widget is not None
    names.append(widget.objectName() or widget.parent().objectName())
    for _ in range(7):
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        widget = qapp.focusWidget()
        assert widget is not None
        names.append(widget.objectName() or (
            widget.parent().objectName() if widget.parent() is not None else ''))
    assert names[:8] == [
        'oringSealFace', 'oringSize', 'oringFaceOffset', 'oringCutDirection',
        'oringGrooveDiameter', 'oringName', 'oringOk', 'oringCancel',
    ]
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    qapp.processEvents()
    back = qapp.focusWidget()
    back_name = back.objectName() if back is not None else ''
    if back_name != 'oringOk':
        QTest.keyClick(
            dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        qapp.processEvents()
        back = qapp.focusWidget()
        back_name = back.objectName() if back is not None else ''
    assert back_name == 'oringOk'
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

    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog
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
        host = GrooveHost()
        for theme in (PALETTE_A, PALETTE_B):
            set_current_theme(theme, settings=None)
            dlg = ORingGrooveDialog(window=host)
            dialogs.append(dlg)
            dlg.set_mode(MODE_FACE)
            dlg.set_offset('10')
            qapp.processEvents()
            shots.append(_shot(dlg, f'face-{theme.name}'))
            dlg.set_mode(MODE_RADIAL)
            dlg.set_seal_dia('25')
            dlg.set_z_center('5')
            qapp.processEvents()
            shots.append(_shot(dlg, f'radial-{theme.name}'))
            dlg.set_mode(MODE_FACE)
            dlg.set_spec('AS568-999')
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


def _oring_spec_error(text: str) -> ValueError:
    try:
        oring_spec(text)
    except ValueError as exc:
        return exc
    raise AssertionError(f'{text!r} did not raise')


def _plain_exec(source: str):
    compile(source, '<oring>', 'exec')
    namespace = {}
    exec(compile(source, '<oring>', 'exec'), namespace, namespace)
    return namespace


class TestDuplicateName:
    def test_pad_already_used_is_literal_and_writes_nothing(self):
        part = _run(SLAB_SOURCE)
        spec, error, field = validate_oring_groove_input(
            mode=MODE_FACE, spec_text='AS568-214', offset_text='10',
            name='Pad', length_unit='mm', part=part,
        )
        assert spec is None
        assert field == 'name'
        assert error == "A feature named 'Pad' already exists in this part."
        host = GrooveHost()
        before = host._source.encode()
        refused = apply_oring_groove_to_window(host, _face(name='Pad'))
        assert isinstance(refused, Refusal)
        assert refused.message == (
            "A feature named 'Pad' already exists in this part.")
        assert UNCHANGED in (refused.fix, UNCHANGED)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0


class TestUnitImports:
    def test_star_mm_inch_cm_m_compile_and_plain_exec(self):
        cases = (
            (SLAB_SOURCE, 'mm', 10.0, ' * mm'),
            (STAR_SOURCE, 'mm', 10.0, ' * mm'),
            (INCH_SOURCE, 'inch', 0.4, ' * inch'),
            (CM_SOURCE, 'cm', 1.0, ' * cm'),
            (METER_SOURCE, 'm', 0.01, ' * m'),
        )
        for source, unit, offset, token in cases:
            part = _run(source)
            edit = apply_oring_groove(
                source, _face(face_offset=offset, length_unit=unit),
                part=part,
            )
            assert not isinstance(edit, Refusal), (unit, edit)
            assert 'import *, mm' not in edit.text
            assert 'import *, inch' not in edit.text
            assert 'import *, cm' not in edit.text
            assert 'import *, m' not in edit.text
            assert token in edit.text
            compile(edit.text, '<oring>', 'exec')
            _plain_exec(edit.text)
            if source is STAR_SOURCE:
                assert 'from kenforma.units import *' in edit.text
                assert '* mm' in edit.text


class TestStarRebind:
    def test_star_mm_equals_inch_refuses_and_leaves_source(self):
        part = _run(STAR_SOURCE)
        before = STAR_MM_INCH_SOURCE.encode()
        edit = apply_oring_groove(
            STAR_MM_INCH_SOURCE, _face(), part=part)
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 5: mm = inch).')
        assert STAR_MM_INCH_SOURCE.encode() == before
        host = GrooveHost(STAR_SOURCE)
        host._source = STAR_MM_INCH_SOURCE
        refused = apply_oring_groove_to_window(host, _face())
        assert isinstance(refused, Refusal)
        assert refused.message == edit.message
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0

    def test_star_inch_equals_mm_refuses(self):
        part = _run(STAR_SOURCE)
        before = STAR_INCH_MM_SOURCE.encode()
        edit = apply_oring_groove(
            STAR_INCH_MM_SOURCE, _face(), part=part)
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "Unit name 'inch' is rebound before the insertion point "
            '(line 5: inch = mm).')
        assert STAR_INCH_MM_SOURCE.encode() == before

    def test_star_shadow_refuses(self):
        part = _run(STAR_SOURCE)
        before = STAR_SHADOW_SOURCE.encode()
        edit = apply_oring_groove(
            STAR_SHADOW_SOURCE, _face(), part=part)
        assert isinstance(edit, Refusal)
        assert 'mm' in edit.message
        assert ('rebound' in edit.message or 'shadowed' in edit.message)
        assert STAR_SHADOW_SOURCE.encode() == before

    def test_named_import_rebind_refuses(self):
        part = _run(SLAB_SOURCE)
        before = NAMED_MM_INCH_SOURCE.encode()
        edit = apply_oring_groove(
            NAMED_MM_INCH_SOURCE, _face(), part=part)
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 5: mm = inch).')
        assert NAMED_MM_INCH_SOURCE.encode() == before
        host = GrooveHost(SLAB_SOURCE)
        host._source = NAMED_MM_INCH_SOURCE
        refused = apply_oring_groove_to_window(host, _face())
        assert isinstance(refused, Refusal)
        assert host._source.encode() == before
        assert host.writes == []


class TestMissSolid:
    def test_offset_100_mid_slab_through_wall_and_non_cylinder(self):
        part = _run(SLAB_SOURCE)
        miss = preflight_oring_groove(part, _face(spec='AS568-440', face_offset=100))
        assert miss == MISS_SOLID
        assert miss == 'That groove does not meet the solid.'
        host = GrooveHost()
        before = host._source.encode()
        refused = apply_oring_groove_to_window(
            host, _face(spec='AS568-440', face_offset=100))
        assert isinstance(refused, Refusal)
        assert refused.message == MISS_SOLID
        assert host._source.encode() == before
        assert host.writes == []

        mid = preflight_oring_groove(part, _face(face_offset=5))
        assert mid == MID_SLAB
        assert mid == (
            'A face-seal groove must sit on a face, not inside the solid.')

        radial = preflight_oring_groove(
            part, _radial(z_center=100.0, gland_type='male'))
        assert radial == NEED_CYLINDER
        assert radial == (
            'A radial groove needs a cylindrical face on the part Z axis.')
        radial_write = apply_oring_groove_to_window(
            host, _radial(z_center=100.0, gland_type='male'))
        assert isinstance(radial_write, Refusal)
        assert host._source.encode() == before

        thin = _run(THIN_SOURCE)
        through = preflight_oring_groove(
            thin, _face(face_offset=1.0, spec='AS568-214'))
        assert through == THROUGH_WALL
        assert through == 'That gland is deeper than the remaining wall.'

        shaft = _run(SHAFT_SOURCE)
        far = preflight_oring_groove(
            shaft, _radial(
                gland_type='male', seal_dia=25.0, z_center=100.0, name=None,
            ))
        assert far == MISS_SOLID


class TestNumericFold:
    def test_superscript_refuses_fullwidth_and_arabic_fold(self):
        bad_offset = 'Face offset must be a number in mm.'
        spec, error, field = validate_oring_groove_input(
            mode=MODE_FACE, spec_text='AS568-214', offset_text='10²',
            length_unit='mm',
        )
        assert spec is None
        assert field == 'offset'
        assert error == bad_offset
        assert error == 'Face offset must be a number in mm.'
        for raw in ('10\u00b2', '10\u2082', '\u2469', '\u00bd'):
            spec, error, field = validate_oring_groove_input(
                mode=MODE_FACE, spec_text='AS568-214', offset_text=raw,
                length_unit='mm',
            )
            assert spec is None
            assert field == 'offset'
            assert error == 'Face offset must be a number in mm.'
        spec, error, field = validate_oring_groove_input(
            mode=MODE_FACE, spec_text='AS568-214', offset_text='５',
            length_unit='mm',
        )
        assert error == ''
        assert spec is not None
        assert spec.face_offset == 5.0
        spec, error, field = validate_oring_groove_input(
            mode=MODE_FACE, spec_text='AS568-214', offset_text='١٠',
            length_unit='mm',
        )
        assert error == ''
        assert spec is not None
        assert spec.face_offset == 10.0


class TestFailClosed:
    def test_missing_part_and_empty_exception_are_unchanged(self, monkeypatch):
        assert preflight_oring_groove(None, _face()) == UNCHANGED
        part = _run(SLAB_SOURCE)

        def boom(_part):
            raise RuntimeError('')

        monkeypatch.setattr(
            'kenforma.ui.product_oring_groove.copy.deepcopy', boom)
        assert preflight_oring_groove(part, _face()) == UNCHANGED


class TestRebuildRollback:
    def test_raised_rebuild_restores_source_and_commit_false(self, qapp):
        from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

        host = GrooveHost()
        before = host._source
        host.fail_rebuild = True
        dlg = ORingGrooveDialog(window=host)
        dlg.set_offset('10')
        assert dlg.commit() is False
        assert dlg.last_error == (
            'The feature tree is unchanged. '
            'The rebuild stopped with an error before it finished.')
        assert dlg.last_error == (
            f'{UNCHANGED} The rebuild stopped with an error before it finished.')
        assert host._source.encode() == before.encode()
        assert host._statusbar.errors == [dlg.last_error]
        assert UNCHANGED in host._statusbar.errors[0]
        _teardown(dlg)

        host = GrooveHost()
        before = host._source
        host.fail_rebuild_false = True
        dlg = ORingGrooveDialog(window=host)
        dlg.set_offset('10')
        assert dlg.commit() is False
        assert dlg.last_error == (
            'The feature tree is unchanged. '
            'The rebuild stopped with an error before it finished.')
        assert dlg.last_error == (
            f'{UNCHANGED} The rebuild stopped with an error before it finished.')
        assert host._source.encode() == before.encode()
        _teardown(dlg)

    @pytest.mark.xdist_group('app_chrome')
    def test_real_window_rebuild_raise_and_false(self, qapp, tmp_path, monkeypatch):
        from PyQt6.QtCore import QSettings

        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

        from ._ui_window import closing, without_gl

        settings_file = tmp_path / 'oring-rebuild.ini'

        def _settings(self):
            return QSettings(str(settings_file), QSettings.Format.IniFormat)

        monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
        part = _run(SLAB_SOURCE)
        with without_gl():
            window = KenformaMainWindow()
        dialogs = []
        try:
            window._editor.setText(SLAB_SOURCE)
            window._last_part = part
            window._dirty = False
            before = window._editor.text()
            assert before.encode() == SLAB_SOURCE.encode()

            def raise_empty():
                raise RuntimeError('')

            window._run_now_after_edit = raise_empty
            dlg = ORingGrooveDialog(window=window)
            dialogs.append(dlg)
            dlg.set_offset('10')
            assert dlg.commit() is False
            assert dlg.last_error == (
                'The feature tree is unchanged. '
                'The rebuild stopped with an error before it finished.')
            assert dlg.last_error == (
                f'{UNCHANGED} The rebuild stopped with an error before '
                'it finished.')
            assert window._editor.text().encode() == before.encode()
            _teardown(dlg)

            window._editor.setText(SLAB_SOURCE)
            window._last_part = part
            window._dirty = False
            before = window._editor.text()

            def return_false():
                return False

            window._run_now_after_edit = return_false
            dlg = ORingGrooveDialog(window=window)
            dialogs.append(dlg)
            dlg.set_offset('10')
            assert dlg.commit() is False
            assert dlg.last_error == (
                'The feature tree is unchanged. '
                'The rebuild stopped with an error before it finished.')
            assert dlg.last_error == (
                f'{UNCHANGED} The rebuild stopped with an error before '
                'it finished.')
            assert window._editor.text().encode() == before.encode()
            _teardown(dlg)
        finally:
            for dlg in dialogs:
                _teardown(dlg)
            # destroy=True: deleteLater + DeferredDelete flush so the next
            # test's app.setStyleSheet cannot repolish this tree.
            try:
                window._dirty = False
            except (AttributeError, RuntimeError):
                pass
            closing(window, destroy=True)
            qapp.processEvents()


def test_dialog_comma_ok_disabled_live_clear_nfkc(qapp):
    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    dlg = ORingGrooveDialog(window=GrooveHost())
    dlg.show()
    qapp.processEvents()
    dlg.set_offset('2,5')
    qapp.processEvents()
    hint = DECIMAL_COMMA.format(pointed='2.5', text='2,5')
    assert hint == 'Use a point for decimals: 2.5, not 2,5.'
    assert dlg.last_error == hint
    assert dlg._ok.isEnabled() is False
    dlg.set_offset('10')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert dlg._note.text() == ''
    spec, error, field = validate_oring_groove_input(
        mode=MODE_FACE, spec_text='AS568-214', offset_text='１０',
        length_unit='mm',
    )
    assert error == ''
    assert spec is not None
    assert spec.face_offset == 10.0
    assert field == ''
    spec, error, field = validate_oring_groove_input(
        mode=MODE_FACE, spec_text='AS568-214', offset_text='2,5',
        length_unit='mm',
    )
    assert spec is None
    assert field == 'offset'
    assert error == hint
    _teardown(dlg)


def test_superscript_offset_writes_nothing(qapp):
    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    host = GrooveHost()
    before = host._source.encode()
    dlg = ORingGrooveDialog(window=host)
    dlg.set_offset('10²')
    assert dlg.commit() is False
    assert dlg.last_error == 'Face offset must be a number in mm.'
    assert host._source.encode() == before
    assert host.writes == []
    assert host.rebuilds == 0
    _teardown(dlg)


def test_dialog_disclosure_height_for_width_at_14pt(qapp):
    from PyQt6.QtGui import QFont

    from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog

    dlg = ORingGrooveDialog(window=GrooveHost())
    font = QFont(dlg.font())
    font.setPointSize(14)
    dlg.setFont(font)
    dlg._disclosure.setFont(font)
    dlg.show()
    dlg.resize(500, 460)
    qapp.processEvents()
    dlg._fit_wrapped_labels()
    qapp.processEvents()
    label = dlg._disclosure
    width = max(1, label.width())
    hfw = label.heightForWidth(width)
    assert hfw > 0
    assert label.height() >= hfw
    assert dlg.height() <= 720
    assert dlg._note.maximumHeight() > 8
    _teardown(dlg)
