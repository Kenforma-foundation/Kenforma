"""
tests/test_ui_product_flex.py
=============================
Ctrl+K Flex… — discovery, emit, validation, dialog, and rebuild.

Qt-free tests pin the statement text. Qt tests drive the dialog.
The live Part is never flexed only to preview. Screenshots are
``widget.grab()`` under ``/tmp/batch-l8-flex-*.png``.

User-facing copy is asserted as literals (Decision 5), not against
the module constants that define those sentences.
"""

from __future__ import annotations

import os
import re
import sys
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_flex import (
    AXIS_LABELS,
    KEY_FLEX,
    MODE_LABELS,
    TRIM_REFS,
    FlexSpec,
    apply_flex,
    apply_flex_to_window,
    format_flex_call,
    parse_number,
    preflight_flex,
    schematic_caption,
    validate_flex_spec,
)
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_flex_dialog'
SHOT_PREFIX = '/tmp/batch-l8-flex'

BOX = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk

part.extrude(outline, depth=40 * mm, name='Boss')
"""

INCH = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

part = Part(
    name='block',
    units=UnitSystem(length=inch, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * inch, 0 * inch), (0.8 * inch, 0 * inch),
        (0.8 * inch, 0.8 * inch), (0 * inch, 0.8 * inch),
    ])
    return sk

part.extrude(outline, depth=1.6 * inch, name='Boss')
"""

METER_AS_M = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter as m

part = Part(
    name='block',
    units=UnitSystem(length=m, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * m, 0 * m), (0.02 * m, 0 * m),
        (0.02 * m, 0.02 * m), (0 * m, 0.02 * m),
    ])
    return sk

part.extrude(outline, depth=0.04 * m, name='Boss')
"""

U_UNITS = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem
import kenforma.units as u

part = Part(
    name='block',
    units=UnitSystem(length=u.inch, angle=u.degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * u.inch, 0 * u.inch), (0.8 * u.inch, 0 * u.inch),
        (0.8 * u.inch, 0.8 * u.inch), (0 * u.inch, 0.8 * u.inch),
    ])
    return sk

part.extrude(outline, depth=1.6 * u.inch, name='Boss')
"""

RADIAN = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, radian

part = Part(
    name='block',
    units=UnitSystem(length=mm, angle=radian),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk

part.extrude(outline, depth=40 * mm, name='Boss')
"""

STAR = """\
from kenforma.units import *
from kenforma.part import Material, Part

part = Part(
    name='block',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk

part.extrude(outline, depth=40 * mm, name='Boss')
"""

STAR_REFUSAL_MSG = (
    'Star-import of kenforma.units is refused '
    '(line 1: from kenforma.units import *).'
)
STAR_REFUSAL_FIX = 'Import each unit under its own name.'

FROM_M = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter as m

part = Part(
    name='block',
    units=UnitSystem(length=m, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * m, 0 * m), (0.02 * m, 0 * m),
        (0.02 * m, 0.02 * m), (0 * m, 0.02 * m),
    ])
    return sk

part.extrude(outline, depth=0.04 * m, name='Boss')
"""

BEND_CALL = (
    "part.flex('Boss', 'bend', trim_planes=("
    "part.offset_plane(part.XY_plane, 10 * mm), "
    "part.offset_plane(part.XY_plane, 30 * mm)), angle=90 * degree)"
)
TWIST_CALL = (
    "part.flex('Boss', 'twist', trim_planes=("
    "part.offset_plane(part.XY_plane, 10 * mm), "
    "part.offset_plane(part.XY_plane, 30 * mm)), angle=90 * degree)"
)
TWIST_AXIS_CALL = (
    "part.flex('Boss', 'twist', trim_planes=("
    "part.offset_plane(part.XY_plane, 10 * mm), "
    "part.offset_plane(part.XY_plane, 30 * mm)), angle=90 * degree, axis='X')"
)
YZ_CALL = (
    "part.flex('Boss', 'bend', trim_planes=("
    "part.offset_plane(part.YZ_plane, 10 * mm), "
    "part.offset_plane(part.YZ_plane, 30 * mm)), angle=90 * degree)"
)
NAMED_CALL = (
    "part.flex('Boss', 'bend', trim_planes=("
    "part.offset_plane(part.XY_plane, 10 * mm), "
    "part.offset_plane(part.XY_plane, 30 * mm)), angle=90 * degree, "
    "name='Bend1')"
)
TAPER_CALL = (
    "part.flex('Boss', 'taper', trim_planes=("
    "part.offset_plane(part.XY_plane, 10 * mm), "
    "part.offset_plane(part.XY_plane, 30 * mm)), factor=0.8)"
)
STRETCH_CALL = (
    "part.flex('Boss', 'stretch', trim_planes=("
    "part.offset_plane(part.XY_plane, 10 * mm), "
    "part.offset_plane(part.XY_plane, 30 * mm)), distance=5 * mm)"
)
SELF_FOLD_LITERAL = (
    "'Fold': flex bend radius is smaller than the inner half-width "
    "and would fold the solid through itself."
)
DUPLICATE_BOSS = "A feature named 'Boss' already exists in this part."
POINT_HINT_25 = 'Use a point for decimals: 2.5, not 2,5.'
ANGLE_DEGREE = (
    'Angle must be a non-zero number in degree, inside ±360°.'
)
ANGLE_RADIAN = (
    'Angle must be a non-zero number in radian, inside ±2π rad.'
)
OFFSETS_MM = 'Trim offsets must be numbers in mm.'
EQUAL_OFFSETS_LIT = 'Trim planes must be apart. Use two different offsets.'
FACTOR_LIT = 'Factor must be a positive number, such as 0.8.'
DISTANCE_MM = 'Distance must be a non-zero number in mm.'
DEFLECTION_MM = (
    'Deflection must be a positive number in mm, or empty for the default.'
)
UNCHANGED_LIT = 'The feature was not added. The feature tree is unchanged.'
KERNEL_BOOM = 'kernel boom'

BEND_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='XY',
    offset_1='10', offset_2='30', angle='90',
    length_unit='mm', angle_unit='degree',
)
TWIST_SPEC = FlexSpec(
    body='Boss', mode='twist', trim_ref='XY',
    offset_1='10', offset_2='30', angle='90',
    length_unit='mm', angle_unit='degree',
)
TWIST_AXIS_SPEC = FlexSpec(
    body='Boss', mode='twist', trim_ref='XY',
    offset_1='10', offset_2='30', angle='90', axis='X',
    length_unit='mm', angle_unit='degree',
)
YZ_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='YZ',
    offset_1='10', offset_2='30', angle='90',
    length_unit='mm', angle_unit='degree',
)
NAMED_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='XY',
    offset_1='10', offset_2='30', angle='90', name='Bend1',
    length_unit='mm', angle_unit='degree',
)
TAPER_SPEC = FlexSpec(
    body='Boss', mode='taper', trim_ref='XY',
    offset_1='30', offset_2='10', factor='0.8',
    length_unit='mm', angle_unit='degree',
)
STRETCH_SPEC = FlexSpec(
    body='Boss', mode='stretch', trim_ref='XY',
    offset_1='10', offset_2='30', distance='5',
    length_unit='mm', angle_unit='degree',
)
INCH_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='XY',
    offset_1='0.4', offset_2='1.2', angle='90',
    length_unit='inch', angle_unit='degree',
)
METER_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='XY',
    offset_1='0.01', offset_2='0.03', angle='90',
    length_unit='meter', angle_unit='degree',
)
U_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='XY',
    offset_1='0.4', offset_2='1.2', angle='90',
    length_unit='inch', angle_unit='degree',
)
RADIAN_SPEC = FlexSpec(
    body='Boss', mode='bend', trim_ref='XY',
    offset_1='10', offset_2='30', angle='1.57',
    length_unit='mm', angle_unit='radian',
)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _plain_exec(source: str) -> dict:
    """Compile + exec in a fresh namespace. No runner unit pre-binding."""
    ns = {'__name__': '__main__'}
    compiled = compile(source, '<flex-plain>', 'exec')
    exec(compiled, ns)
    return ns


def _flex_line(text: str) -> str:
    return [line for line in text.splitlines() if 'part.flex' in line][-1]


def _names(part) -> tuple[str, ...]:
    return tuple(getattr(n, 'name', '') for n in part.features)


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
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


class FlexHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = BOX):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.rebuild_error = ''
        self.rebuild_false = False
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            go_to_line=lambda *_a, **_k: None,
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
        if self.rebuild_error:
            raise RuntimeError(self.rebuild_error)
        if self.rebuild_false:
            return False
        self._part = _run(self._source)
        self._last_part = self._part
        return True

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


def _select_data(combo, value) -> None:
    index = combo.findData(value)
    assert index >= 0, value
    combo.setCurrentIndex(index)


def _dialog(host, **kwargs):
    from kenforma.ui.product_flex_dialog import FlexDialog
    return FlexDialog(
        window=host,
        source=host._source,
        part=host._last_part,
        **kwargs,
    )


def _focus_name(dlg) -> str:
    widget = dlg.focusWidget()
    while widget is not None:
        name = widget.objectName()
        if name:
            return name
        parent = widget.parentWidget()
        if parent is dlg or parent is None:
            break
        widget = parent
    return ''


def _fill(dlg, *, mode='bend', trim='XY', o1='10', o2='30', angle='90',
          factor='0.8', distance='5', axis='', deflection='', name=''):
    _select_data(dlg._body, 'Boss')
    _select_data(dlg._mode, mode)
    _select_data(dlg._trim_ref, trim)
    dlg._offset1.setText(o1)
    dlg._offset2.setText(o2)
    dlg._angle.setText(angle)
    dlg._factor.setText(factor)
    dlg._distance.setText(distance)
    _select_data(dlg._axis, axis)
    dlg._deflection.setText(deflection)
    dlg._name.setText(name)


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        first = discover_product_commands(force=True)
        rows = [cmd for cmd in first if cmd.spec.key == KEY_FLEX]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.origin.endswith('.cmd_26_flex')
        assert cmd.spec.title == 'Flex…'
        assert cmd.spec.contexts == frozenset(('part',))
        trigger = cmd.bind(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before


class TestDisabledReasons:
    def test_assembly_and_missing_body_literals(self):
        from kenforma.ui.product_flex import (
            flex_command_enabled, flex_disabled_reason,
        )

        assembly = SimpleNamespace(
            _last_part=object(),
            _mate_result=SimpleNamespace(assembly=object()),
        )
        assert flex_disabled_reason(assembly) == (
            'Flex works on a part. Open a part document first.'
        )
        assert flex_command_enabled(assembly) is False
        empty = SimpleNamespace(_last_part=None, _mate_result=None)
        assert flex_disabled_reason(empty) == (
            'Flex needs a solid body. Run the part first.'
        )
        assert flex_command_enabled(empty) is False
        host = FlexHost()
        assert flex_disabled_reason(host) == ''
        assert flex_command_enabled(host) is True


class TestEmit:
    def test_bend_taper_stretch_literals(self):
        assert format_flex_call('part', BEND_SPEC) == BEND_CALL
        assert format_flex_call('part', TAPER_SPEC) == TAPER_CALL
        assert format_flex_call('part', STRETCH_SPEC) == STRETCH_CALL
        assert 'axis=' not in STRETCH_CALL
        assert schematic_caption(BEND_SPEC) == (
            'Schematic only — bend between XY +10 and +30 mm, 90 degree'
        )

    def test_twist_axis_yz_and_name_literals(self):
        assert MODE_LABELS == (
            ('bend', 'Bend'),
            ('twist', 'Twist'),
            ('taper', 'Taper'),
            ('stretch', 'Stretch'),
        )
        assert TRIM_REFS == ('XY', 'YZ', 'XZ')
        assert AXIS_LABELS == (
            ('', 'Default'),
            ('X', 'X'),
            ('Y', 'Y'),
            ('Z', 'Z'),
        )
        assert format_flex_call('part', TWIST_SPEC) == TWIST_CALL
        assert format_flex_call('part', TWIST_AXIS_SPEC) == TWIST_AXIS_CALL
        assert format_flex_call('part', YZ_SPEC) == YZ_CALL
        assert format_flex_call('part', NAMED_SPEC) == NAMED_CALL
        assert "'twist'" in TWIST_CALL
        assert "'bend'" not in TWIST_CALL
        assert 'YZ_plane' in YZ_CALL
        assert 'XY_plane' not in YZ_CALL
        assert "axis='X'" in TWIST_AXIS_CALL
        assert "axis='Y'" not in TWIST_AXIS_CALL
        assert "name='Bend1'" in NAMED_CALL
        stretch_with_axis = FlexSpec(
            body='Boss', mode='stretch', trim_ref='XY',
            offset_1='10', offset_2='30', distance='5', axis='X',
            length_unit='mm', angle_unit='degree',
        )
        stretch_text = format_flex_call('part', stretch_with_axis)
        assert stretch_text == STRETCH_CALL
        assert 'axis=' not in stretch_text
        assert 'axis=' not in format_flex_call('part', BEND_SPEC)

    def test_mode_switch_does_not_emit_stale_driving_kwargs(self):
        leaked_angle = FlexSpec(
            body='Boss', mode='taper', trim_ref='XY',
            offset_1='10', offset_2='30', angle='90', factor='0.8',
            length_unit='mm', angle_unit='degree',
        )
        text = format_flex_call('part', leaked_angle)
        assert 'angle=' not in text
        assert 'factor=0.8' in text
        leaked_factor = FlexSpec(
            body='Boss', mode='stretch', trim_ref='XY',
            offset_1='10', offset_2='30', factor='0.8', distance='5',
            length_unit='mm', angle_unit='degree',
        )
        text = format_flex_call('part', leaked_factor)
        assert 'factor=' not in text
        assert 'distance=5 * mm' in text
        assert 'axis=' not in text


class TestValidation:
    def test_every_spec_five_literal(self):
        cases = [
            (FlexSpec('Boss', 'bend', 'XY', 'abc', '30', angle='90',
                      length_unit='mm', angle_unit='degree'),
             OFFSETS_MM),
            (FlexSpec('Boss', 'bend', 'XY', 'nan', '30', angle='90',
                      length_unit='mm', angle_unit='degree'),
             OFFSETS_MM),
            (FlexSpec('Boss', 'bend', 'XY', '2,5', '30', angle='90',
                      length_unit='mm', angle_unit='degree'),
             POINT_HINT_25),
            (FlexSpec('Boss', 'bend', 'XY', '10', '10', angle='90',
                      length_unit='mm', angle_unit='degree'),
             EQUAL_OFFSETS_LIT),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='0',
                      length_unit='mm', angle_unit='degree'),
             ANGLE_DEGREE),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='360',
                      length_unit='mm', angle_unit='degree'),
             ANGLE_DEGREE),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='nan',
                      length_unit='mm', angle_unit='degree'),
             ANGLE_DEGREE),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='7',
                      length_unit='mm', angle_unit='radian'),
             ANGLE_RADIAN),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='359',
                      length_unit='mm', angle_unit='radian'),
             ANGLE_RADIAN),
            (FlexSpec('Boss', 'taper', 'XY', '10', '30', factor='0',
                      length_unit='mm', angle_unit='degree'),
             FACTOR_LIT),
            (FlexSpec('Boss', 'taper', 'XY', '10', '30', factor='-1',
                      length_unit='mm', angle_unit='degree'),
             FACTOR_LIT),
            (FlexSpec('Boss', 'taper', 'XY', '10', '30', factor='abc',
                      length_unit='mm', angle_unit='degree'),
             FACTOR_LIT),
            (FlexSpec('Boss', 'stretch', 'XY', '10', '30', distance='0',
                      length_unit='mm', angle_unit='degree'),
             DISTANCE_MM),
            (FlexSpec('Boss', 'stretch', 'XY', '10', '30', distance='nan',
                      length_unit='mm', angle_unit='degree'),
             DISTANCE_MM),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='90',
                      deflection='0',
                      length_unit='mm', angle_unit='degree'),
             DEFLECTION_MM),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='90',
                      deflection='-1',
                      length_unit='mm', angle_unit='degree'),
             DEFLECTION_MM),
        ]
        source = BOX
        part = _run(source)
        for spec, message in cases:
            check = validate_flex_spec(spec)
            assert check.refusal is not None, spec
            assert check.refusal.message == message
            edit = apply_flex(source, spec, part=part)
            assert isinstance(edit, Refusal)
            assert edit.message == message
            assert source == BOX
        ok_radian = FlexSpec(
            'Boss', 'bend', 'XY', '10', '30', angle='1.57',
            length_unit='mm', angle_unit='radian',
        )
        assert validate_flex_spec(ok_radian).refusal is None

    def test_superscript_two_refuses_not_102_or_10(self):
        raw = '10²'
        got = parse_number(raw)
        assert got is None
        assert got != 102
        assert got != 10
        assert got != 10.0
        source = BOX
        part = _run(source)
        cases = [
            (FlexSpec('Boss', 'bend', 'XY', raw, '30', angle='90',
                      length_unit='mm', angle_unit='degree'),
             OFFSETS_MM),
            (FlexSpec('Boss', 'bend', 'XY', '10', raw, angle='90',
                      length_unit='mm', angle_unit='degree'),
             OFFSETS_MM),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle=raw,
                      length_unit='mm', angle_unit='degree'),
             ANGLE_DEGREE),
            (FlexSpec('Boss', 'taper', 'XY', '10', '30', factor=raw,
                      length_unit='mm', angle_unit='degree'),
             FACTOR_LIT),
            (FlexSpec('Boss', 'stretch', 'XY', '10', '30', distance=raw,
                      length_unit='mm', angle_unit='degree'),
             DISTANCE_MM),
            (FlexSpec('Boss', 'bend', 'XY', '10', '30', angle='90',
                      deflection=raw,
                      length_unit='mm', angle_unit='degree'),
             DEFLECTION_MM),
        ]
        for spec, message in cases:
            check = validate_flex_spec(spec)
            assert check.refusal is not None, spec
            assert check.refusal.message == message
            edit = apply_flex(source, spec, part=part)
            assert isinstance(edit, Refusal)
            assert edit.message == message
            assert source == BOX

    @pytest.mark.parametrize('mode, kwargs, fragment', (
        ('bend', {'offset_1': '٣٫٥', 'offset_2': '30', 'angle': '90'},
         '3.5 * mm'),
        ('bend', {'offset_1': '10', 'offset_2': '٣٢٫٥', 'angle': '90'},
         '32.5 * mm'),
        ('bend', {'offset_1': '10', 'offset_2': '30', 'angle': '٣٫٥'},
         'angle=3.5 * degree'),
        ('taper', {'offset_1': '10', 'offset_2': '30', 'factor': '٣٫٥'},
         'factor=3.5'),
        ('stretch', {'offset_1': '10', 'offset_2': '30', 'distance': '٣٫٥'},
         'distance=3.5 * mm'),
        ('bend', {'offset_1': '10', 'offset_2': '30', 'angle': '90',
                  'deflection': '٣٫٥'},
         'deflection=3.5 * mm'),
    ))
    def test_arabic_indic_decimal_folds_when_float_cannot(
            self, mode, kwargs, fragment):
        raw = next(
            value for value in kwargs.values()
            if any(ord(ch) > 127 for ch in value)
        )
        with pytest.raises(ValueError):
            float(raw)
        assert parse_number(raw) is not None
        spec = FlexSpec(
            'Boss', mode, 'XY',
            kwargs.get('offset_1', '10'),
            kwargs.get('offset_2', '30'),
            angle=kwargs.get('angle', ''),
            factor=kwargs.get('factor', ''),
            distance=kwargs.get('distance', ''),
            deflection=kwargs.get('deflection', ''),
            length_unit='mm', angle_unit='degree',
        )
        assert validate_flex_spec(spec).refusal is None
        part = _run(BOX)
        edit = apply_flex(BOX, spec, part=part)
        assert not isinstance(edit, Refusal), edit
        assert fragment in edit.text
        assert raw not in edit.text

    def test_duplicate_feature_name_refuses(self):
        part = _run(BOX)
        spec = FlexSpec(
            body='Boss', mode='bend', trim_ref='XY',
            offset_1='10', offset_2='30', angle='90', name='Boss',
            length_unit='mm', angle_unit='degree',
        )
        check = validate_flex_spec(spec, part=part)
        assert check.refusal is not None
        assert check.refusal.message == DUPLICATE_BOSS
        edit = apply_flex(BOX, spec, part=part)
        assert isinstance(edit, Refusal)
        assert edit.message == DUPLICATE_BOSS
        assert BOX.endswith("name='Boss')\n") or 'name=\'Boss\'' in BOX
        assert 'part.flex' not in BOX


class TestUnitDocuments:
    def test_plain_exec_mm_u_meter_alias_and_star(self):
        cases = (
            (BOX, BEND_SPEC, ('* mm', '* degree'), ()),
            (U_UNITS, U_SPEC, ('u.inch', 'u.degree'), ()),
            (FROM_M, METER_SPEC, (), ()),
            (METER_AS_M, METER_SPEC, (), ()),
        )
        for source, spec, needles, _extra in cases:
            part = _run(source)
            names = _names(part)
            edit = apply_flex(source, spec, part=part)
            assert not isinstance(edit, Refusal), (source[:40], edit)
            flex_line = _flex_line(edit.text)
            for needle in needles:
                assert needle in flex_line, flex_line
            if source in (FROM_M, METER_AS_M):
                assert re.search(r'\* m\b', flex_line), flex_line
                assert '* meter' not in flex_line
            if source is U_UNITS:
                assert not re.search(r'\* in\b', flex_line)
            assert _names(part) == names
            ns = _plain_exec(edit.text)
            assert ns.get('part') is not None

        inch_part = _run(INCH)
        inch_edit = apply_flex(INCH, INCH_SPEC, part=inch_part)
        assert not isinstance(inch_edit, Refusal), inch_edit
        inch_line = _flex_line(inch_edit.text)
        assert re.search(r'\* inch\b', inch_line)
        assert not re.search(r'\* in\b', inch_line)
        _plain_exec(inch_edit.text)

        rad_part = _run(RADIAN)
        rad_edit = apply_flex(RADIAN, RADIAN_SPEC, part=rad_part)
        assert not isinstance(rad_edit, Refusal), rad_edit
        rad_line = _flex_line(rad_edit.text)
        assert '* radian' in rad_line
        assert '* degree' not in rad_line
        _plain_exec(rad_edit.text)

    def test_preflight_radian_is_not_read_as_degree(self):
        part = _run(RADIAN)
        folded = FlexSpec(
            body='Boss', mode='bend', trim_ref='XY',
            offset_1='10', offset_2='30', angle='3', name='Fold',
            length_unit='mm', angle_unit='radian',
        )
        message = preflight_flex(part, folded)
        assert message is not None
        assert 'fold' in message.lower()
        as_degree = FlexSpec(
            body='Boss', mode='bend', trim_ref='XY',
            offset_1='10', offset_2='30', angle='3', name='Fold',
            length_unit='mm', angle_unit='degree',
        )
        assert preflight_flex(part, as_degree) is None
        edit = apply_flex(RADIAN, folded, part=part)
        assert isinstance(edit, Refusal)

    def test_preflight_deepcopy_does_not_mutate_live_part(self):
        host = FlexHost()
        before = _names(host._last_part)
        assert 'Flex1' not in before
        message = preflight_flex(host._last_part, BEND_SPEC)
        assert message is None
        assert _names(host._last_part) == before
        edit = apply_flex(host._source, BEND_SPEC, part=host._last_part)
        assert not isinstance(edit, Refusal), edit
        assert _names(host._last_part) == before
        apply_flex_to_window(host, BEND_SPEC)
        assert 'Flex1' in _names(host._last_part)

    def test_deepcopy_raise_refuses_without_write(self, monkeypatch):
        host = FlexHost()
        before = host._source

        def boom(*_args, **_kwargs):
            raise RuntimeError('cannot clone')

        monkeypatch.setattr(
            'kenforma.ui.product_flex.copy.deepcopy', boom)
        edit = apply_flex(before, BEND_SPEC, part=host._last_part)
        assert isinstance(edit, Refusal)
        assert edit.message == UNCHANGED_LIT
        assert host._source == before
        window_edit = apply_flex_to_window(host, BEND_SPEC)
        assert isinstance(window_edit, Refusal)
        assert host._source == before
        assert host.writes == []
        assert host.rebuilds == 0


def test_dialog_validation_writes_nothing(qapp):
    host = FlexHost()
    before = host._source
    dlg = _dialog(host)
    cases = [
        ('bend', 'abc', '30', '90', '0.8', '5', '', OFFSETS_MM),
        ('bend', 'nan', '30', '90', '0.8', '5', '', OFFSETS_MM),
        ('bend', '2,5', '30', '90', '0.8', '5', '', POINT_HINT_25),
        ('bend', '10', '10', '90', '0.8', '5', '', EQUAL_OFFSETS_LIT),
        ('bend', '10', '30', '0', '0.8', '5', '', ANGLE_DEGREE),
        ('bend', '10', '30', '360', '0.8', '5', '', ANGLE_DEGREE),
        ('bend', '10', '30', 'nan', '0.8', '5', '', ANGLE_DEGREE),
        ('taper', '10', '30', '90', '0', '5', '', FACTOR_LIT),
        ('taper', '10', '30', '90', '-1', '5', '', FACTOR_LIT),
        ('taper', '10', '30', '90', 'abc', '5', '', FACTOR_LIT),
        ('stretch', '10', '30', '90', '0.8', '0', '', DISTANCE_MM),
        ('stretch', '10', '30', '90', '0.8', 'nan', '', DISTANCE_MM),
        ('bend', '10', '30', '90', '0.8', '5', '0', DEFLECTION_MM),
        ('bend', '10', '30', '90', '0.8', '5', '-1', DEFLECTION_MM),
    ]
    for mode, o1, o2, angle, factor, distance, deflection, message in cases:
        _fill(
            dlg, mode=mode, o1=o1, o2=o2, angle=angle,
            factor=factor, distance=distance, deflection=deflection,
        )
        assert dlg._ok.isEnabled() is False
        assert 'font-weight: 600' in dlg._note.styleSheet()
        assert dlg.commit() is False
        assert dlg.last_error == message
        assert host._source == before
        assert host.writes == []
        assert host.stack.peek_undo() is None
    _teardown(dlg)


def test_dialog_live_score_and_defaults(qapp):
    host = FlexHost()
    dlg = _dialog(host)
    assert dlg.windowTitle() == 'Flex…'
    assert dlg._offset1.text() == '10'
    assert dlg._offset2.text() == '30'
    assert dlg._angle.text() == '90'
    assert dlg._factor.text() == '0.8'
    assert dlg._distance.text() == '5'
    assert dlg._ok.isEnabled() is True
    assert [
        dlg._mode.itemData(i) for i in range(dlg._mode.count())
    ] == ['bend', 'twist', 'taper', 'stretch']
    assert [
        dlg._mode.itemText(i) for i in range(dlg._mode.count())
    ] == ['Bend', 'Twist', 'Taper', 'Stretch']
    assert [
        dlg._trim_ref.itemData(i) for i in range(dlg._trim_ref.count())
    ] == ['XY', 'YZ', 'XZ']
    assert [
        dlg._axis.itemData(i) for i in range(dlg._axis.count())
    ] == ['', 'X', 'Y']
    assert dlg._axis.itemData(1) == 'X'
    assert dlg._axis.itemData(2) == 'Y'
    _select_data(dlg._trim_ref, 'YZ')
    assert [
        dlg._axis.itemData(i) for i in range(dlg._axis.count())
    ] == ['', 'Y', 'Z']
    _select_data(dlg._trim_ref, 'XZ')
    assert [
        dlg._axis.itemData(i) for i in range(dlg._axis.count())
    ] == ['', 'X', 'Z']
    _select_data(dlg._trim_ref, 'XY')

    dlg._offset1.setText('2,5')
    assert dlg._ok.isEnabled() is False
    assert dlg._note.text() == POINT_HINT_25
    assert 'font-weight: 600' in dlg._note.styleSheet()
    dlg.show()
    qapp.processEvents()
    assert 'font-weight: 600' in dlg._note.styleSheet()
    dlg._offset1.setText('10')
    assert dlg._ok.isEnabled() is True
    dlg._name.setText('Boss')
    assert dlg._ok.isEnabled() is False
    assert dlg._note.text() == DUPLICATE_BOSS
    dlg._name.setText('')
    assert dlg._ok.isEnabled() is True
    assert dlg.commit() is True
    assert BEND_CALL in host._source
    _teardown(dlg)


def test_dialog_radian_copy_and_twist_axis(qapp):
    host = FlexHost(RADIAN)
    dlg = _dialog(host)
    assert '±2π rad' in dlg._angle.toolTip()
    assert '±360' not in dlg._angle.toolTip()
    assert dlg._angle.text() != '90'
    _teardown(dlg)

    host = FlexHost()
    dlg = _dialog(host)
    _fill(dlg, mode='twist', o1='10', o2='30', angle='90', axis='X')
    assert dlg.commit() is True
    assert TWIST_AXIS_CALL in host._source
    assert "'twist'" in host._source
    flex_bit = host._source.split('part.flex', 1)[1]
    assert "'bend'" not in flex_bit
    _teardown(dlg)

    host = FlexHost()
    dlg = _dialog(host)
    _fill(dlg, mode='taper', trim='YZ', o1='5', o2='15', factor='0.8')
    assert dlg.commit() is True
    flex_bit = host._source.split('part.flex', 1)[1]
    assert 'part.YZ_plane' in flex_bit
    assert 'part.XY_plane' not in flex_bit
    _teardown(dlg)

    host = FlexHost()
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90', name='Bend1')
    assert dlg.commit() is True
    assert NAMED_CALL in host._source
    _teardown(dlg)


def test_star_import_refused_like_offset_face(qapp):
    host = FlexHost(STAR)
    before = host._source
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
    assert dlg.commit() is False
    assert dlg.last_error == f'{STAR_REFUSAL_MSG} {STAR_REFUSAL_FIX}'
    assert dlg.last_error == (
        'Star-import of kenforma.units is refused '
        '(line 1: from kenforma.units import *). '
        'Import each unit under its own name.')
    assert host._source == before
    assert host._source == STAR
    assert host.writes == []
    edit = apply_flex(STAR, BEND_SPEC, part=host._last_part)
    assert isinstance(edit, Refusal)
    assert edit.message == STAR_REFUSAL_MSG
    assert edit.fix == STAR_REFUSAL_FIX
    assert STAR.startswith('from kenforma.units import *')
    _teardown(dlg)


def test_import_helper_exception_refuses_plain_copy(qapp, monkeypatch):
    def boom(*_args, **_kwargs):
        raise SyntaxError('invalid syntax')

    monkeypatch.setattr(
        'kenforma.ui.product_flex.ensure_unit_import', boom)
    host = FlexHost()
    before = host._source
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
    assert dlg.commit() is False
    assert dlg.last_error == UNCHANGED_LIT
    assert dlg.last_error == (
        'The feature was not added. The feature tree is unchanged.')
    assert host._source == before
    assert host.writes == []
    _teardown(dlg)


def test_schematic_labels_do_not_overlap(qapp):
    host = FlexHost()
    dlg = _dialog(host)
    preview = dlg._preview
    dlg.show()
    qapp.processEvents()
    for point_size in (12, 14):
        for width, height in ((500, 188), (560, 220), (800, 240)):
            for axis in ('', 'X'):
                _fill(dlg, mode='bend', o1='10', o2='30', angle='90', axis=axis)
                dlg.resize(max(width, 560), 580)
                preview.setMinimumWidth(width)
                preview.setMinimumHeight(height)
                preview.resize(width, height)
                qapp.processEvents()
                if preview.layout() is not None:
                    preview.layout().activate()
                rects = preview.schematic_label_rects(point_size=point_size)
                caption = preview._caption_label.geometry()
                bounds = preview.rect()
                names = list(rects)
                assert any('axis' in name for name in names)
                assert caption.top() > 0
                assert caption.height() < bounds.height()
                for name, rect in rects.items():
                    assert bounds.contains(rect), (
                        name, point_size, width, height, axis, rect, bounds)
                    assert not rect.intersects(caption), (
                        name, point_size, width, height, axis, rect, caption)
                for i, a in enumerate(names):
                    for b in names[i + 1:]:
                        assert not rects[a].intersects(rects[b]), (
                            a, b, point_size, width, axis, rects[a], rects[b])
    _teardown(dlg)


def test_schematic_labels_clear_caption_at_app_font(qapp):
    from PyQt6.QtGui import QFont

    host = FlexHost()
    previous = QFont(qapp.font())
    dlg = None
    try:
        for point_size in (12, 14):
            font = QFont(previous)
            font.setPointSize(point_size)
            qapp.setFont(font)
            dlg = _dialog(host)
            _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
            dlg.show()
            qapp.processEvents()
            dlg.resize(dlg.minimumSizeHint())
            qapp.processEvents()
            preview = dlg._preview
            if preview.layout() is not None:
                preview.layout().activate()
            rects = preview.schematic_label_rects()
            caption = preview._caption_label.geometry()
            bounds = preview.rect()
            assert caption.top() > 0, point_size
            assert caption.height() < bounds.height(), point_size
            for name, rect in rects.items():
                assert bounds.contains(rect), (
                    name, point_size, rect, bounds)
                assert not rect.intersects(caption), (
                    name, point_size, rect, caption)
            _teardown(dlg)
            dlg = None
    finally:
        if dlg is not None:
            _teardown(dlg)
        qapp.setFont(previous)


def test_refusal_ink_and_caption_unclipped(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QFontMetrics, QPalette, QShowEvent
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.product_flex_dialog import _refusal_color
    from kenforma.ui.theme import (
        PALETTE_A, PALETTE_A_NAME, current_theme, set_current_theme,
    )

    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    previous_theme = current_theme()
    host = FlexHost()
    dlg = None
    try:
        set_current_theme(PALETTE_A_NAME, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        dlg = _dialog(host)
        _fill(dlg, mode='bend', o1='abc', o2='30', angle='90')
        live = _refusal_color(dlg)
        assert dlg._refusal_hex.lower() == live.name().lower()
        sheet = dlg._note.styleSheet().lower()
        assert live.name().lower() in sheet
        assert 'font-weight: 600' in sheet
        dlg.show()
        qapp.processEvents()
        live = _refusal_color(dlg)
        assert dlg._refusal_hex.lower() == live.name().lower()
        assert live.name().lower() in dlg._note.styleSheet().lower()
        assert 'font-weight: 600' in dlg._note.styleSheet()

        pal = QPalette(dlg.palette())
        pal.setColor(QPalette.ColorRole.Window, QColor('#EFEFEF'))
        dlg.setPalette(pal)
        QApplication.sendEvent(dlg, QShowEvent())
        qapp.processEvents()
        live = _refusal_color(dlg)
        assert dlg._refusal_hex.lower() == live.name().lower()
        assert live.name().lower() in dlg._note.styleSheet().lower()

        note = dlg._note
        needed = note.heightForWidth(max(note.width(), 1))
        assert note.height() >= needed
        flags = int(Qt.TextFlag.TextWordWrap)
        bounds = QFontMetrics(note.font()).boundingRect(
            note.contentsRect(), flags, note.text())
        assert note.height() >= bounds.height()
        assert note.maximumHeight() >= bounds.height()
        visible = note.visibleRegion().boundingRect()
        assert visible.height() >= bounds.height()

        cap = dlg._preview._caption_label
        cap_needed = cap.heightForWidth(max(cap.width(), 1))
        assert cap.height() >= cap_needed
        assert cap.maximumHeight() >= cap_needed
    finally:
        _teardown(dlg)
        set_current_theme(previous_theme, settings=None)
        qapp.setStyleSheet(previous_sheet)
        qapp.setPalette(previous_palette)


def test_preflight_self_fold_writes_nothing(qapp):
    host = FlexHost()
    before = host._source
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='180', name='Fold')
    assert dlg.commit() is False
    assert dlg.last_error == f'{SELF_FOLD_LITERAL} {UNCHANGED_LIT}'
    assert dlg.last_error == (
        "'Fold': flex bend radius is smaller than the inner half-width "
        "and would fold the solid through itself. "
        "The feature was not added. The feature tree is unchanged.")
    assert host._source == before
    assert host.writes == []
    _teardown(dlg)


def test_failed_rebuild_undoes_write_and_keeps_dialog(qapp):
    host = FlexHost()
    host.rebuild_error = KERNEL_BOOM
    before = host._source
    dlg = _dialog(host)
    dlg.show()
    qapp.processEvents()
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
    assert dlg.commit() is False
    assert dlg.last_error == f'{UNCHANGED_LIT} {KERNEL_BOOM}'
    assert dlg.last_error == (
        'The feature was not added. The feature tree is unchanged. '
        'kernel boom')
    assert KERNEL_BOOM == 'kernel boom'
    assert dlg._note.text() == dlg.last_error
    assert host._source == before
    assert dlg.committed is False
    assert dlg.isVisible()
    assert host.rebuilds == 2
    assert host.stack.peek_undo() is None
    _teardown(dlg)

    host = FlexHost()
    host.rebuild_false = True
    before = host._source
    edit = apply_flex_to_window(host, BEND_SPEC)
    assert isinstance(edit, Refusal)
    assert edit.message == UNCHANGED_LIT
    assert host._source == before
    assert host.stack.peek_undo() is None


def test_apply_bend_and_mode_switch(qapp):
    host = FlexHost()
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
    assert dlg.commit() is True
    assert BEND_CALL in host._source
    assert host._last_part.get_feature('Flex1') is not None
    _teardown(dlg)

    host = FlexHost()
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
    _select_data(dlg._mode, 'taper')
    dlg._factor.setText('0.8')
    assert dlg.commit() is True
    assert TAPER_CALL in host._source
    assert 'angle=' not in host._source.split('part.flex', 1)[1]
    _teardown(dlg)

    host = FlexHost()
    dlg = _dialog(host)
    _fill(dlg, mode='taper', o1='30', o2='10', factor='0.8')
    _select_data(dlg._mode, 'stretch')
    dlg._distance.setText('5')
    assert dlg.commit() is True
    assert STRETCH_CALL in host._source
    assert 'factor=' not in host._source.split('part.flex', 1)[1]
    assert 'axis=' not in host._source.split('part.flex', 1)[1]
    _teardown(dlg)


def test_apply_undo_restores_source_byte_equal(qapp):
    host = FlexHost()
    before = host._source
    edit = apply_flex_to_window(host, BEND_SPEC)
    assert not isinstance(edit, Refusal), edit
    assert BEND_CALL in host._source
    assert host.rebuilds == 1
    taken = host.undo()
    assert taken is not None
    assert host._source == before
    assert host._source == BOX


@pytest.mark.occ
def test_emitted_bend_builds_and_undo_restores():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for flex B-rep')
    from kenforma.export.step import FeatureEvaluator

    host = FlexHost()
    before = host._source
    edit = apply_flex_to_window(host, BEND_SPEC)
    assert not isinstance(edit, Refusal), edit
    part = host._last_part
    node = next(n for n in part.features if getattr(n, 'kind', None) == 'flex')
    assert node.params['mode'] == 'bend'
    solid = FeatureEvaluator(part).evaluate()[1][0]
    assert solid is not None
    taken = host.undo()
    assert taken is not None
    assert host._source == before


@pytest.mark.xdist_group('real_display_focus')
def test_tab_shift_tab_and_escape(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    host = FlexHost()
    before = host._source
    dlg = _dialog(host)
    _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
    dlg.show()
    qapp.processEvents()
    dlg._body.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    order = [
        'flexBody', 'flexMode', 'flexTrimRef', 'flexOffset1', 'flexOffset2',
        'flexAngle', 'flexAxis', 'flexDeflection', 'flexName', 'flexOk',
        'flexCancel',
    ]
    seen = [_focus_name(dlg)]
    for _ in range(len(order) - 1):
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        seen.append(_focus_name(dlg))
    assert seen[:len(order)] == order
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    qapp.processEvents()
    back = _focus_name(dlg)
    if back != order[-2]:
        QTest.keyClick(
            dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        qapp.processEvents()
        back = _focus_name(dlg)
    assert back in (order[-2], 'flexOk')

    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source == before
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
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.theme import (
        PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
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
        host = FlexHost()
        for theme in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(theme, settings=None)
            dlg = _dialog(host)
            dialogs.append(dlg)
            _fill(dlg, mode='bend', o1='10', o2='30', angle='90')
            dlg.show()
            qapp.processEvents()
            shots.append(_shot(dlg, f'bend-{theme}'))
            _select_data(dlg._mode, 'taper')
            dlg._factor.setText('0.8')
            qapp.processEvents()
            shots.append(_shot(dlg, f'taper-{theme}'))
            dlg._offset1.setText('abc')
            assert dlg.commit() is False
            qapp.processEvents()
            shots.append(_shot(dlg, f'refusal-{theme}'))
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
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    assert len(shots) == 6
