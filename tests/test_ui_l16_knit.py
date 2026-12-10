"""
tests/test_ui_l16_knit.py
=========================
Ctrl+K Knit Surfaces… — literals, emit, numeric ruling, palette,
real-window seam, and an OCC-marked reachable success path.

Two coincident-edge ``surface_extrude`` bodies (S1, S2) are a host a
typist can author in the editor. Dialog OK, the write, and rebuild are
pinned here. B-rep validity needs pythonocc-core.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.part.surfaces import (
    DEFAULT_KNIT_TOLERANCE_MM,
    KNIT_GAP,
    KNIT_OPEN_SOLID,
)
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_knit import (
    ALREADY_KNIT,
    ASSEMBLY_REFUSAL,
    BAD_TOL,
    CHECKING,
    INVALID_FEATURE_NAME,
    KEY_KNIT,
    KNIT_KEYWORDS,
    MAKE_SOLID_REMEDY,
    NEED_SURFACES,
    PICK_TWO,
    RESERVED_FEATURE_NAME,
    SOLID_TIP,
    TITLE_KNIT,
    UNCHANGED,
    KnitSpec,
    already_knit_line,
    apply_knit,
    apply_knit_to_window,
    bind_knit_surfaces,
    echo_tolerance_text,
    emit_knit_call,
    hidden_already_knit_count,
    knit_command_enabled,
    knit_disabled_reason,
    list_surface_bodies,
    open_edges_clause,
    parse_tolerance_text,
    preflight_knit,
    present_knit_refusal,
    seed_tolerance_text,
    validate_knit_input,
)
from kenforma.ui.product_surface_offset import KEY_SURFACE_OFFSET
from kenforma.ui.product_surface_revolve import KEY_SURFACE_REVOLVE
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_knit_dialog'
SHOT_PREFIX = '/tmp/batch-l16-knit'
KERNEL_GAP = KNIT_GAP.format(
    name='Knit1', gap=0.1, tol=DEFAULT_KNIT_TOLERANCE_MM)
KERNEL_OPEN = KNIT_OPEN_SOLID.format(name='Knit1')
KERNEL_REBUILD = KERNEL_GAP
GAP_COPY = KERNEL_GAP + open_edges_clause(('S1', 'S2'))
OPEN_COPY = KERNEL_OPEN + MAKE_SOLID_REMEDY
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
ARABIC = '٢٫٥'
SUPER = '10²'
CLASH_S1 = "A feature named 'S1' already exists in this part."
NEED_SURFACES_TEXT = (
    'Type two or more surface_extrude bodies in the editor first.')

HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm
side = 10.0 * mm

@part.sketch(part.XY_plane, name='front_edge')
def front_edge(sk):
    sk.polyline([(zero, zero), (side, zero)], closed=False, name='front_pl')
    return sk

part.surface_extrude(front_edge, depth=side, name='S1')

@part.sketch(part.XY_plane, name='left_edge')
def left_edge(sk):
    sk.polyline([(zero, zero), (zero, side)], closed=False, name='left_pl')
    return sk

part.surface_extrude(left_edge, depth=side, name='S2')
"""

INCH_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='sheet',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * inch
side = 1.0 * inch

@part.sketch(part.XY_plane, name='front_edge')
def front_edge(sk):
    sk.polyline([(zero, zero), (side, zero)], closed=False, name='front_pl')
    return sk

part.surface_extrude(front_edge, depth=side, name='S1')

@part.sketch(part.XY_plane, name='left_edge')
def left_edge(sk):
    sk.polyline([(zero, zero), (zero, side)], closed=False, name='left_pl')
    return sk

part.surface_extrude(left_edge, depth=side, name='S2')
"""

ONE_SURFACE_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm
side = 10.0 * mm

@part.sketch(part.XY_plane, name='front_edge')
def front_edge(sk):
    sk.polyline([(zero, zero), (side, zero)], closed=False, name='front_pl')
    return sk

part.surface_extrude(front_edge, depth=side, name='S1')
"""

FOUR_HOST = HOST + """
@part.sketch(part.XY_plane, name='right_edge')
def right_edge(sk):
    sk.polyline([(side, zero), (side, side)], closed=False, name='right_pl')
    return sk

part.surface_extrude(right_edge, depth=side, name='S3')

@part.sketch(part.XY_plane, name='back_edge')
def back_edge(sk):
    sk.polyline([(zero, side), (side, side)], closed=False, name='back_pl')
    return sk

part.surface_extrude(back_edge, depth=side, name='S4')
"""

TRIPLE_GAP_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm
side = 10.0 * mm
gap = 0.1 * mm

@part.sketch(part.XY_plane, name='front_edge')
def front_edge(sk):
    sk.polyline([(zero, zero), (side, zero)], closed=False, name='front_pl')
    return sk

part.surface_extrude(front_edge, depth=side, name='S1')

@part.sketch(part.XY_plane, name='left_edge')
def left_edge(sk):
    sk.polyline([(zero, zero), (zero, side)], closed=False, name='left_pl')
    return sk

part.surface_extrude(left_edge, depth=side, name='S2')

@part.sketch(part.XY_plane, name='far_left')
def far_left(sk):
    sk.polyline(
        [(zero, side + gap), (zero, side + gap + side)],
        closed=False, name='far_left_pl')
    return sk

part.surface_extrude(far_left, depth=side, name='S3')
"""

GAP_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm
side = 10.0 * mm
gap = 0.1 * mm

@part.sketch(part.XY_plane, name='front_edge')
def front_edge(sk):
    sk.polyline([(zero, zero), (side, zero)], closed=False, name='front_pl')
    return sk

part.surface_extrude(front_edge, depth=side, name='S1')

@part.sketch(part.XY_plane, name='far_edge')
def far_edge(sk):
    sk.polyline([(zero, gap), (side, gap)], closed=False, name='far_pl')
    return sk

part.surface_extrude(far_edge, depth=side, name='S2')
"""

SOLID_HOST = """\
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

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

EXPORT_HOST = HOST + "\nkept = True\nexport_step(part, 'out.step')\n"


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs) -> KnitSpec:
    values = dict(
        surfaces=('S1', 'S2'),
        length_unit='mm',
        solid=False,
        tol=0.0001,
        emit_tol=False,
        name=None,
    )
    values.update(kwargs)
    return KnitSpec(**values)


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
        errors=list(errors),
    )


def _discovered_knit():
    _clear_product_command_cache()
    found = discover_product_commands(force=True)
    rows = [cmd for cmd in found if cmd.spec.key == 'knit_surfaces']
    assert len(rows) == 1
    return found, rows[0]


class KnitHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST, *, document_id='doc-knit'):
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


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✗ '):
        return raw[2:]
    return raw


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_KNIT == 'knit_surfaces'
        assert TITLE_KNIT == 'Knit Surfaces…'
        assert KNIT_KEYWORDS == (
            'knit', 'sew', 'stitch', 'surface', 'close shell')
        assert ASSEMBLY_REFUSAL == 'Open a part document first.'
        assert NEED_SURFACES == NEED_SURFACES_TEXT
        assert NEED_SURFACES == (
            'Type two or more surface_extrude bodies in the editor first.')
        assert PICK_TWO == 'Tick two or more surfaces to knit.'
        assert INVALID_FEATURE_NAME == (
            'A feature name must be a Python identifier.')
        assert RESERVED_FEATURE_NAME == "A feature name cannot be 'part'."
        assert UNCHANGED == (
            'The feature was not added. The feature tree is unchanged.')
        assert BAD_TOL == (
            'Tolerance must be a number in {length_unit}, 0 or more.')
        assert SOLID_TIP == (
            'Make a solid when the surfaces close into one shell.')
        assert MAKE_SOLID_REMEDY == (
            ' Clear the Make solid checkbox to keep an open shell.')
        assert open_edges_clause(('S1', 'S2')) == (
            ' Open edges remain between S1 and S2.')
        assert GAP_COPY == KERNEL_GAP + (
            ' Open edges remain between S1 and S2.')
        assert OPEN_COPY == KERNEL_OPEN + MAKE_SOLID_REMEDY
        assert 'Make solid' in OPEN_COPY
        assert CHECKING == 'Checking knit…'
        assert ALREADY_KNIT == '{n} bodies already knit.'
        assert already_knit_line(0) == ''
        assert already_knit_line(1) == '1 bodies already knit.'
        assert already_knit_line(2) == '2 bodies already knit.'
        assert open_edges_clause(('S2', 'S1')) == (
            ' Open edges remain between S2 and S1.')
        assert open_edges_clause(('S2', 'S3')) == (
            ' Open edges remain between S2 and S3.')
        assert open_edges_clause(('S1', 'S2', 'S3')) == (
            ' Open edges remain between S1, S2, and S3.')
        assert present_knit_refusal(
            KERNEL_GAP, _spec(surfaces=('S3', 'S2')),
        ) == KERNEL_GAP + ' Open edges remain between S3 and S2.'
        assert present_knit_refusal(
            KERNEL_GAP, _spec(surfaces=('S1', 'S2', 'S3')),
            pair=('S2', 'S3'),
        ) == KERNEL_GAP + ' Open edges remain between S2 and S3.'

    def test_seeds(self):
        assert seed_tolerance_text('mm') == '0.0001'
        assert seed_tolerance_text('inch') == '0.000004'


class TestEmit:
    def test_defaults_two_ticked(self):
        part = _run(HOST)
        spec, error, field = validate_knit_input(
            ticked=('S1', 'S2'),
            solid=False,
            tol_text='0.0001',
            name='',
            length_unit='mm',
            part=part,
        )
        assert error == ''
        assert field == ''
        assert spec is not None
        assert emit_knit_call(spec) == "part.knit(['S1', 'S2'])"

    def test_solid_tol_name(self):
        spec = _spec(
            surfaces=('Surface1', 'Surface2'),
            solid=True,
            tol=0.01,
            emit_tol=True,
            name='Shell',
        )
        assert emit_knit_call(spec) == (
            "part.knit(['Surface1', 'Surface2'], solid=True, "
            "tol=0.01 * mm, name='Shell')"
        )

    def test_inch_tol(self):
        part = _run(INCH_HOST)
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.001',
            length_unit='inch',
            part=part,
        )
        assert error == ''
        assert spec is not None
        assert emit_knit_call(spec, length_unit='inch') == (
            "part.knit(['S1', 'S2'], tol=0.001 * inch)"
        )

    def test_zero_tol_emitted(self):
        part = _run(HOST)
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0',
            length_unit='mm',
            part=part,
        )
        assert error == ''
        assert spec is not None
        assert spec.emit_tol is True
        assert emit_knit_call(spec) == "part.knit(['S1', 'S2'], tol=0 * mm)"

    def test_apply_defaults_writes_statement(self):
        part = _run(HOST)
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=part,
        )
        assert error == ''
        edit = apply_knit(HOST, spec, part=part)
        assert not isinstance(edit, Refusal), edit
        assert "part.knit(['S1', 'S2'])" in edit.text
        assert edit.text.count('part.knit(') == 1
        assert 'tol=' not in edit.text.split('part.knit', 1)[1]
        assert 'solid=' not in edit.text.split('part.knit', 1)[1]

    def test_insert_before_export(self):
        part = _run(HOST)
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=part,
        )
        assert error == ''
        assert 'kept = True' in EXPORT_HOST
        export_at_host = EXPORT_HOST.index('export_step(')
        kept_at_host = EXPORT_HOST.index('kept = True')
        s2_at_host = EXPORT_HOST.rindex("name='S2'")
        assert s2_at_host < kept_at_host < export_at_host
        edit = apply_knit(EXPORT_HOST, spec, part=part)
        assert not isinstance(edit, Refusal), edit
        assert edit.text.count('part.knit(') == 1
        knit_at = edit.text.index("part.knit(['S1', 'S2'])")
        kept_at = edit.text.index('kept = True')
        export_at = edit.text.index('export_step(')
        assert kept_at < knit_at < export_at


class TestNumericRuling:
    def test_validator_tolerance_pins(self):
        bad = BAD_TOL.format(length_unit='mm')
        assert bad == 'Tolerance must be a number in mm, 0 or more.'
        for raw in (SUPER, '1_0', '-1'):
            value, error = parse_tolerance_text(raw, length_unit='mm')
            assert value is None
            assert error == bad
            spec, msg, field = validate_knit_input(
                ticked=('S1', 'S2'),
                tol_text=raw,
                length_unit='mm',
            )
            assert spec is None
            assert field == 'tolerance'
            assert msg == bad
        value, error = parse_tolerance_text(ARABIC, length_unit='mm')
        assert error == ''
        assert value == 2.5
        value, error = parse_tolerance_text('2,5', length_unit='mm')
        assert value is None
        assert error == COMMA_HINT
        assert error == 'Use a point for decimals: 2.5, not 2,5.'
        value, error = parse_tolerance_text('0', length_unit='mm')
        assert error == ''
        assert value == 0.0
        assert echo_tolerance_text(' 0.01 ') == '0.01'
        assert echo_tolerance_text(' 4 ') == '4'
        assert echo_tolerance_text(ARABIC) == ARABIC
        assert echo_tolerance_text(' ٢٫٥ ') == ARABIC

    def test_pick_two_zero_and_one(self):
        part = _run(HOST)
        spec, error, field = validate_knit_input(
            ticked=(), tol_text='0.0001', length_unit='mm', part=part)
        assert spec is None
        assert field == 'surfaces'
        assert error == PICK_TWO
        assert error == 'Tick two or more surfaces to knit.'
        spec, error, field = validate_knit_input(
            ticked=('S1',), tol_text='0.0001', length_unit='mm', part=part)
        assert spec is None
        assert field == 'surfaces'
        assert error == PICK_TWO


class TestNameValidation:
    def test_clash_non_identifier_and_part(self):
        part = _run(HOST)
        spec, error, field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            name='S1',
            length_unit='mm',
            part=part,
        )
        assert spec is None
        assert field == 'name'
        assert error == CLASH_S1
        assert error == "A feature named 'S1' already exists in this part."
        spec, error, field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            name='1shell',
            length_unit='mm',
            part=part,
        )
        assert spec is None
        assert field == 'name'
        assert error == INVALID_FEATURE_NAME
        assert error == 'A feature name must be a Python identifier.'
        spec, error, field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            name='not-a-name',
            length_unit='mm',
            part=part,
        )
        assert spec is None
        assert field == 'name'
        assert error == INVALID_FEATURE_NAME
        spec, error, field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            name='part',
            length_unit='mm',
            part=part,
        )
        assert spec is None
        assert field == 'name'
        assert error == RESERVED_FEATURE_NAME
        assert error == "A feature name cannot be 'part'."


class TestGreyRows:
    def test_assembly_and_solid_only(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        solid = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(SOLID_HOST),
        )
        one = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(ONE_SURFACE_HOST),
        )
        ready = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(HOST),
        )
        assert knit_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert knit_disabled_reason(assembly) == 'Open a part document first.'
        assert knit_command_enabled(assembly) is False
        assert knit_disabled_reason(solid) == NEED_SURFACES
        assert knit_disabled_reason(solid) == NEED_SURFACES_TEXT
        assert knit_disabled_reason(solid) == (
            'Type two or more surface_extrude bodies in the editor first.')
        assert knit_command_enabled(solid) is False
        assert list_surface_bodies(solid._last_part) == ()
        assert knit_disabled_reason(one) == NEED_SURFACES
        assert knit_disabled_reason(one) == NEED_SURFACES_TEXT
        assert knit_disabled_reason(one) == (
            'Type two or more surface_extrude bodies in the editor first.')
        assert knit_command_enabled(one) is False
        assert list_surface_bodies(one._last_part) == ('S1',)
        assert knit_disabled_reason(ready) == ''
        assert knit_command_enabled(ready) is True
        assert list_surface_bodies(ready._last_part) == ('S1', 'S2')

    def test_picker_omits_already_knit_surfaces(self):
        host = KnitHost()
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=host._last_part,
        )
        assert error == ''
        edit = apply_knit_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert list_surface_bodies(host._last_part) == ('Knit1',)
        assert hidden_already_knit_count(host._last_part) == 2
        assert already_knit_line(2) == '2 bodies already knit.'
        assert knit_disabled_reason(SimpleNamespace(
            _mate_result=None, _last_part=host._last_part,
        )) == NEED_SURFACES

    def test_suppressed_knit_does_not_hide_inputs(self):
        host = KnitHost()
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=host._last_part,
        )
        assert error == ''
        edit = apply_knit_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        host._last_part.suppress('Knit1')
        assert list_surface_bodies(host._last_part) == ('S1', 'S2')
        assert hidden_already_knit_count(host._last_part) == 0
        assert knit_disabled_reason(SimpleNamespace(
            _mate_result=None, _last_part=host._last_part,
        )) == ''

    def test_four_sheet_already_knit_line(self):
        host = KnitHost(FOUR_HOST)
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=host._last_part,
        )
        assert error == ''
        edit = apply_knit_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert list_surface_bodies(host._last_part) == ('Knit1', 'S3', 'S4')
        assert hidden_already_knit_count(host._last_part) == 2
        assert already_knit_line(
            hidden_already_knit_count(host._last_part),
        ) == '2 bodies already knit.'


class TestPalette:
    def test_exactly_one_knit_surfaces_row(self):
        found, cmd = _discovered_knit()
        keys = [row.spec.key for row in found]
        assert keys.count('knit_surfaces') == 1
        assert cmd.spec.key == 'knit_surfaces'
        assert cmd.spec.title == 'Knit Surfaces…'
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == KNIT_KEYWORDS
        assert cmd.spec.enabled is knit_command_enabled
        assert cmd.disabled_reason is knit_disabled_reason
        assert cmd.bind is bind_knit_surfaces

    def test_filter_knit_and_surface(self):
        found, _cmd = _discovered_knit()
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        knit_keys = [cmd.key for cmd in filter_commands('knit', specs)]
        assert knit_keys == ['knit_surfaces']
        surface_keys = [cmd.key for cmd in filter_commands('surface', specs)]
        assert {
            'knit_surfaces', 'curvature_analysis',
            KEY_SURFACE_OFFSET, KEY_SURFACE_REVOLVE,
        } <= set(surface_keys)
        assert surface_keys.index('knit_surfaces') < surface_keys.index(
            'curvature_analysis')


class TestImportHygiene:
    def test_bind_does_not_import_dialog_or_qtwidgets(self):
        script = (
            'from types import SimpleNamespace\n'
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_42_knit\n'
            'from kenforma.ui.product_knit import bind_knit_surfaces\n'
            'bind_knit_surfaces(SimpleNamespace())\n'
            'assert "kenforma.ui.product_knit_dialog" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'kenforma.ui.product_knit_dialog' not in proc.stdout
        assert 'PyQt6.QtWidgets' not in proc.stdout


class TestUndoHost:
    def test_one_write_one_undo_restores_bytes(self):
        host = KnitHost()
        before = host._source
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=host._last_part,
        )
        assert error == ''
        edit = apply_knit_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert host.rebuilds == 1
        assert "part.knit(['S1', 'S2'])" in host._source
        assert host._source.count('part.knit(') == 1
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before


@pytest.fixture(scope='module')
def qapp():
    from tests._qt import require_qt
    require_qt('PyQt6.QtWidgets', allow_module_level=False)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


class TestDialogNumeric:
    def test_live_dialog_numeric_and_pick_two(self, qapp):
        from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

        host = KnitHost()
        dlg = KnitSurfacesDialog(window=host)
        dlg.show()
        qapp.processEvents()
        assert dlg.tolerance_text() == '0.0001'
        assert dlg.make_solid() is False
        assert dlg.ticked_names() == []
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == PICK_TWO
        dlg.set_ticked(['S1'])
        qapp.processEvents()
        assert dlg.last_error == PICK_TWO
        assert dlg._ok.isEnabled() is False
        dlg.set_ticked(['S1', 'S2'])
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True
        dlg.set_name('S1')
        qapp.processEvents()
        assert dlg.last_error == CLASH_S1
        assert dlg._ok.isEnabled() is False
        dlg.set_name('1shell')
        qapp.processEvents()
        assert dlg.last_error == INVALID_FEATURE_NAME
        assert dlg._ok.isEnabled() is False
        dlg.set_name('part')
        qapp.processEvents()
        assert dlg.last_error == RESERVED_FEATURE_NAME
        assert dlg._ok.isEnabled() is False
        dlg.set_name('')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True
        dlg.set_tolerance(SUPER)
        qapp.processEvents()
        bad = 'Tolerance must be a number in mm, 0 or more.'
        assert dlg.last_error == bad
        assert dlg._ok.isEnabled() is False
        dlg.set_tolerance('1_0')
        qapp.processEvents()
        assert dlg.last_error == bad
        dlg.set_tolerance('2,5')
        qapp.processEvents()
        assert dlg.last_error == COMMA_HINT
        dlg.set_tolerance('-1')
        qapp.processEvents()
        assert dlg.last_error == bad
        dlg.set_tolerance(ARABIC)
        qapp.processEvents()
        spec, error, _field = dlg._collect()
        assert error == ''
        assert spec is not None
        assert spec.tol == 2.5
        dlg.echo_fields()
        assert dlg.tolerance_text() == ARABIC
        dlg.set_tolerance(' 0.01 ')
        qapp.processEvents()
        dlg.echo_fields()
        assert dlg.tolerance_text() == '0.01'
        dlg.set_tolerance(' 4 ')
        qapp.processEvents()
        dlg.echo_fields()
        assert dlg.tolerance_text() == '4'
        dlg.set_tolerance('0')
        qapp.processEvents()
        spec, error, _field = dlg._collect()
        assert error == ''
        assert spec.emit_tol is True
        assert emit_knit_call(spec) == "part.knit(['S1', 'S2'], tol=0 * mm)"
        _teardown(dlg)

    def test_commit_defaults(self, qapp):
        from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

        host = KnitHost()
        before = host._source
        dlg = KnitSurfacesDialog(window=host)
        dlg.set_ticked(['S1', 'S2'])
        assert dlg._ok.isEnabled() is True
        assert dlg.commit() is True
        assert "part.knit(['S1', 'S2'])" in host._source
        assert host._source.count('part.knit(') == 1
        assert host._source != before
        _teardown(dlg)
        again = KnitSurfacesDialog(window=host)
        names = [
            again._surfaces.item(i).text()
            for i in range(again._surfaces.count())
        ]
        assert names == ['Knit1']
        assert again.last_error == (
            '2 bodies already knit.\n'
            'Tick two or more surfaces to knit.')
        _teardown(again)

    def test_live_fields_do_not_call_preflight(self, qapp, monkeypatch):
        import kenforma.ui.product_knit as pk
        import kenforma.ui.product_knit_dialog as pld
        from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

        calls = []
        original = pk.preflight_knit

        def wrapped(*args, **kwargs):
            calls.append(1)
            return original(*args, **kwargs)

        monkeypatch.setattr(pk, 'preflight_knit', wrapped)
        if hasattr(pld, 'preflight_knit'):
            monkeypatch.setattr(pld, 'preflight_knit', wrapped)
        host = KnitHost()
        dlg = KnitSurfacesDialog(window=host)
        dlg.show()
        qapp.processEvents()
        dlg.set_ticked(['S1'])
        qapp.processEvents()
        dlg.set_tolerance('0.01')
        qapp.processEvents()
        dlg.set_tolerance('0.0001')
        qapp.processEvents()
        dlg.set_name('Shell')
        qapp.processEvents()
        dlg.set_name('')
        qapp.processEvents()
        dlg.set_make_solid(True)
        qapp.processEvents()
        dlg.set_make_solid(False)
        qapp.processEvents()
        dlg.set_ticked(['S1', 'S2'])
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True
        assert calls == []
        _teardown(dlg)

    def test_four_sheet_dialog_already_knit_line(self, qapp):
        from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

        host = KnitHost(FOUR_HOST)
        spec, error, _field = validate_knit_input(
            ticked=('S1', 'S2'),
            tol_text='0.0001',
            length_unit='mm',
            part=host._last_part,
        )
        assert error == ''
        edit = apply_knit_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        dlg = KnitSurfacesDialog(window=host)
        dlg.show()
        qapp.processEvents()
        names = [
            dlg._surfaces.item(i).text()
            for i in range(dlg._surfaces.count())
        ]
        assert names == ['Knit1', 'S3', 'S4']
        assert dlg.last_error == (
            '2 bodies already knit.\n'
            'Tick two or more surfaces to knit.')
        _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
class TestRealWindowFailedRebuild:
    def test_arm_failing_runner_rolls_back(self, qapp, tmp_path, monkeypatch):
        from PyQt6.QtCore import QSettings

        from kenforma.ui.mainwindow import KenformaMainWindow
        from ._ui_window import closing, without_gl

        settings_file = tmp_path / 'l16-knit-rebuild.ini'

        def _settings(self):
            return QSettings(str(settings_file), QSettings.Format.IniFormat)

        monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
        part = _run(HOST)
        with without_gl():
            window = KenformaMainWindow()
        try:
            window._editor.setText(HOST)
            window._last_part = part
            window._dirty = False
            window._update_title()
            before = window._editor.text()
            spec, error, _field = validate_knit_input(
                ticked=('S1', 'S2'),
                tol_text='0.0001',
                length_unit='mm',
                part=part,
            )
            assert error == ''

            def fake_run(src, **kwargs):
                if src != before:
                    return _ok_result(
                        success=False, errors=[KERNEL_REBUILD])
                return _ok_result(part=part)

            monkeypatch.setattr(
                'kenforma.ui.runner.run_editor_buffer', fake_run)
            refused = apply_knit_to_window(window, spec)
            assert isinstance(refused, Refusal)
            assert window._editor.text() == before
            assert window._editor.text().encode() == before.encode()
            assert window._dirty is False
            status = _status_error(window)
            assert status == KERNEL_REBUILD
            assert status.count(KERNEL_REBUILD) == 1
            assert status != UNCHANGED
        finally:
            closing(window, destroy=True)

    def test_failed_rebuild_preserves_dirty(
            self, qapp, tmp_path, monkeypatch):
        from PyQt6.QtCore import QSettings

        from kenforma.ui.mainwindow import KenformaMainWindow
        from ._ui_auto_off_no_save import arm_dirty_named
        from ._ui_window import closing, without_gl

        settings_file = tmp_path / 'l16-knit-dirty.ini'

        def _settings(self):
            return QSettings(str(settings_file), QSettings.Format.IniFormat)

        monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
        part = _run(HOST)
        with without_gl():
            window = KenformaMainWindow()
        try:
            arm_dirty_named(window, tmp_path, HOST, name='knit.kenforma')
            window._last_part = part
            before = window._editor.text()
            spec, error, _field = validate_knit_input(
                ticked=('S1', 'S2'),
                tol_text='0.0001',
                length_unit='mm',
                part=part,
            )
            assert error == ''

            def fake_run(src, **kwargs):
                if src != before:
                    return _ok_result(
                        success=False, errors=[KERNEL_REBUILD])
                return _ok_result(part=part)

            monkeypatch.setattr(
                'kenforma.ui.runner.run_editor_buffer', fake_run)
            refused = apply_knit_to_window(window, spec)
            assert isinstance(refused, Refusal)
            assert window._editor.text() == before
            assert window._dirty is True
            status = _status_error(window)
            assert status == KERNEL_REBUILD
            assert status.count(KERNEL_REBUILD) == 1
            assert status != UNCHANGED
        finally:
            closing(window, destroy=True)


def _open_knit_window(tmp_path, monkeypatch, source, part):
    """KenformaMainWindow, unstubbed load_part, real runner. No buffer stub."""
    from tests._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.viewport import KenformaViewport
    from tests._ui_window import without_gl

    settings_file = tmp_path / 'l16-knit-real-window.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        window = KenformaMainWindow()
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    window._auto_run_cb.setChecked(False)
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window


@pytest.mark.xdist_group('app_chrome')
class TestRealWindowSuccess:
    def test_dialog_ok_one_write_undo_restores_bytes(
            self, qapp, tmp_path, monkeypatch):
        from kenforma.ui import runner as ui_runner
        from kenforma.ui.product_knit_dialog import open_knit_dialog
        from kenforma.ui.viewport import KenformaViewport
        from tests._ui_window import closing

        part = _run(HOST)
        window = _open_knit_window(tmp_path, monkeypatch, HOST, part)
        dlg = None
        try:
            assert (
                window._viewport.load_part.__func__
                is KenformaViewport.load_part)
            assert ui_runner.run_editor_buffer.__name__ == 'run_editor_buffer'
            before = window._editor.text()
            dlg = open_knit_dialog(window, exec_dialog=False)
            assert dlg is not None
            dlg.set_ticked(['S1', 'S2'])
            qapp.processEvents()
            assert dlg._ok.isEnabled() is True
            dlg._ok.click()
            qapp.processEvents()
            text = window._editor.text()
            assert text.count('part.knit(') == 1
            assert "part.knit(['S1', 'S2'])" in text
            assert window._undo_action.isEnabled() is True
            window._undo()
            assert window._editor.text() == before
            assert window._editor.text().encode() == before.encode()
        finally:
            _teardown(dlg)
            closing(window, destroy=True)


def _knit_shell(part):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part, posed=False)
    compound, shapes = evaluator.evaluate()
    names = [
        feature.name for feature in part.features
        if getattr(feature, 'kind', '') == 'knit'
    ]
    assert names
    shell = evaluator._surface_bodies.get(names[-1])
    if shell is None:
        for item in list(shapes or []) + [compound]:
            if item is not None:
                shell = item
                break
    assert shell is not None
    props = GProp_GProps()
    brepgprop.SurfaceProperties(shell, props)
    return shell, float(props.Mass())


def _assert_kernel_gap(message: str) -> None:
    assert message == KERNEL_GAP
    assert message == KNIT_GAP.format(
        name='Knit1', gap=0.1, tol=DEFAULT_KNIT_TOLERANCE_MM)


def _assert_gap_copy(message: str) -> None:
    assert message == GAP_COPY
    assert message == KERNEL_GAP + ' Open edges remain between S1 and S2.'
    assert message == present_knit_refusal(KERNEL_GAP, _spec())


@pytest.mark.occ
@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache_on', [False, True], ids=['cache_off', 'cache_on'])
def test_real_window_dialog_knit_e2e(qapp, tmp_path, monkeypatch, cache_on):
    """Qt+OCC E2e. Hardware full ``not gpu and not display`` picks this up."""
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.disk_cache import (
        CACHE_DIR_ENV,
        CHECKPOINTS_ENV,
        flush_pending_checkpoints,
        reset_stats,
    )
    from kenforma.ui import runner as ui_runner
    from kenforma.ui.product_knit_dialog import open_knit_dialog
    from kenforma.ui.viewport import KenformaViewport
    from tests._ui_window import closing

    if cache_on:
        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        monkeypatch.delenv(CHECKPOINTS_ENV, raising=False)
        monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
    else:
        monkeypatch.delenv(CACHE_DIR_ENV, raising=False)
        monkeypatch.setenv('KENFORMA_NO_CACHE', '1')

    part = _run(HOST)
    if cache_on:
        reset_stats()
        FeatureEvaluator(part, posed=False).evaluate()
        flush_pending_checkpoints()

    window = _open_knit_window(tmp_path, monkeypatch, HOST, part)
    dlg = None
    try:
        assert window._viewport.load_part.__func__ is KenformaViewport.load_part
        assert ui_runner.run_editor_buffer.__name__ == 'run_editor_buffer'
        before = window._editor.text()
        dlg = open_knit_dialog(window, exec_dialog=False)
        assert dlg is not None
        dlg.set_ticked(['S1', 'S2'])
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True
        dlg._ok.click()
        qapp.processEvents()
        text = window._editor.text()
        assert text.count('part.knit(') == 1
        assert "part.knit(['S1', 'S2'])" in text
        shell, area = _knit_shell(window._last_part)
        assert bool(BRepCheck_Analyzer(shell).IsValid())
        assert area == pytest.approx(200.0)
        assert window._undo_action.isEnabled() is True
        window._undo()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
    finally:
        _teardown(dlg)
        closing(window, destroy=True)


@pytest.mark.occ
def test_preflight_gap_and_open_solid_are_kernel_sentences(monkeypatch):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from kenforma.export.step import FeatureBuildError, FeatureEvaluator

    seen = []
    original = FeatureEvaluator.evaluate

    def wrapped(self, *args, **kwargs):
        seen.append(dict(kwargs))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FeatureEvaluator, 'evaluate', wrapped)

    gap_part = _run(GAP_HOST)
    gap_spec, error, _field = validate_knit_input(
        ticked=('S1', 'S2'),
        tol_text='0.0001',
        length_unit='mm',
        part=gap_part,
    )
    assert error == ''
    pre = preflight_knit(gap_part, gap_spec)
    _assert_gap_copy(pre)
    assert [call.get('use_cache') for call in seen] == [True, False]

    clone = KenformaRunner().run_source(GAP_HOST).part
    clone.knit(['S1', 'S2'])
    with pytest.raises(FeatureBuildError) as exc:
        FeatureEvaluator(clone, posed=False).evaluate(use_cache=False)
    _assert_kernel_gap(str(exc.value))
    assert pre == present_knit_refusal(str(exc.value), gap_spec)
    assert pre == GAP_COPY

    open_part = _run(HOST)
    open_spec, error, _field = validate_knit_input(
        ticked=('S1', 'S2'),
        solid=True,
        tol_text='0.0001',
        length_unit='mm',
        part=open_part,
    )
    assert error == ''
    pre = preflight_knit(open_part, open_spec)
    expected_open = KERNEL_OPEN
    assert expected_open == (
        "'Knit1': knit(solid=True) needs a closed shell. "
        "The sewn surfaces are open.")
    assert pre == OPEN_COPY
    assert pre == expected_open + MAKE_SOLID_REMEDY
    assert 'Make solid' in pre
    clone = KenformaRunner().run_source(HOST).part
    clone.knit(['S1', 'S2'], solid=True)
    with pytest.raises(FeatureBuildError) as exc:
        FeatureEvaluator(clone, posed=False).evaluate(use_cache=False)
    assert str(exc.value) == expected_open
    assert pre == present_knit_refusal(str(exc.value), open_spec)
    assert any(call.get('use_cache') is True for call in seen)
    assert any(call.get('use_cache') is False for call in seen)

    edit = apply_knit(GAP_HOST, gap_spec, part=gap_part)
    assert isinstance(edit, Refusal)
    _assert_gap_copy(str(edit))
    edit = apply_knit(HOST, open_spec, part=open_part)
    assert isinstance(edit, Refusal)
    assert str(edit) == OPEN_COPY


def _wrap_evaluate(monkeypatch, state):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    from kenforma.export.step import FeatureEvaluator

    original = FeatureEvaluator.evaluate

    def wrapped(self, *args, **kwargs):
        state['seen'].append(dict(kwargs))
        dlg = state.get('dlg')
        if dlg is not None:
            state['notes'].append(dlg._note.text())
            cursor = QApplication.overrideCursor()
            state['cursors'].append(
                None if cursor is None else cursor.shape())
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FeatureEvaluator, 'evaluate', wrapped)
    return Qt, QApplication


@pytest.mark.occ
def test_live_dialog_keeps_ok_off_for_gap_and_open_solid(qapp, monkeypatch):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

    host = KnitHost(GAP_HOST)
    dlg = KnitSurfacesDialog(window=host)
    state = {'dlg': dlg, 'seen': [], 'notes': [], 'cursors': []}
    Qt, QApplication = _wrap_evaluate(monkeypatch, state)
    dlg.show()
    qapp.processEvents()
    dlg.set_ticked(['S1'])
    qapp.processEvents()
    dlg.set_tolerance('0.01')
    qapp.processEvents()
    dlg.set_tolerance('0.0001')
    qapp.processEvents()
    dlg.set_name('Shell')
    qapp.processEvents()
    dlg.set_name('')
    qapp.processEvents()
    dlg.set_make_solid(True)
    qapp.processEvents()
    dlg.set_make_solid(False)
    qapp.processEvents()
    dlg.set_ticked(['S1', 'S2'])
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert len(state['seen']) == 0
    assert host._source.count('part.knit(') == 0
    dlg._ok.click()
    qapp.processEvents()
    assert dlg.isVisible() is True
    assert dlg.committed is False
    _assert_gap_copy(dlg.last_error)
    assert host._source.count('part.knit(') == 0
    assert [call.get('use_cache') for call in state['seen']] == [True, False]
    assert state['notes'] == [CHECKING, CHECKING]
    assert state['cursors'] == [
        Qt.CursorShape.WaitCursor, Qt.CursorShape.WaitCursor]
    assert QApplication.overrideCursor() is None
    _teardown(dlg)

    host = KnitHost(HOST)
    dlg = KnitSurfacesDialog(window=host)
    state['dlg'] = dlg
    state['seen'].clear()
    state['notes'].clear()
    state['cursors'].clear()
    dlg.show()
    qapp.processEvents()
    dlg.set_ticked(['S1', 'S2'])
    dlg.set_make_solid(True)
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert host._source.count('part.knit(') == 0
    dlg.accept()
    qapp.processEvents()
    assert dlg.isVisible() is True
    assert dlg.committed is False
    assert dlg.last_error == OPEN_COPY
    assert dlg.last_error == (
        "'Knit1': knit(solid=True) needs a closed shell. "
        "The sewn surfaces are open."
        " Clear the Make solid checkbox to keep an open shell.")
    assert 'Make solid' in dlg.last_error
    assert host._source.count('part.knit(') == 0
    assert [call.get('use_cache') for call in state['seen']] == [True, False]
    assert state['notes'] == [CHECKING, CHECKING]
    assert state['cursors'] == [
        Qt.CursorShape.WaitCursor, Qt.CursorShape.WaitCursor]
    assert QApplication.overrideCursor() is None
    _teardown(dlg)


@pytest.mark.occ
def test_successful_ok_evaluates_once_and_restores_cursor(qapp, monkeypatch):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

    host = KnitHost()
    dlg = KnitSurfacesDialog(window=host)
    state = {'dlg': dlg, 'seen': [], 'notes': [], 'cursors': []}
    Qt, QApplication = _wrap_evaluate(monkeypatch, state)
    dlg.show()
    qapp.processEvents()
    dlg.set_ticked(['S1', 'S2'])
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert len(state['seen']) == 0
    dlg._ok.click()
    qapp.processEvents()
    assert dlg.committed is True
    assert host._source.count('part.knit(') == 1
    assert len(state['seen']) == 1
    assert state['seen'][0].get('use_cache') is True
    assert state['notes'] == [CHECKING]
    assert state['cursors'] == [Qt.CursorShape.WaitCursor]
    assert QApplication.overrideCursor() is None
    _teardown(dlg)


@pytest.mark.occ
def test_check_cursor_restored_on_evaluate_exception(qapp, monkeypatch):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    from kenforma.export.step import FeatureEvaluator
    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

    notes = []
    cursors = []

    def boom(self, *args, **kwargs):
        notes.append(dlg._note.text())
        cursor = QApplication.overrideCursor()
        cursors.append(None if cursor is None else cursor.shape())
        raise RuntimeError('knit check failed')

    monkeypatch.setattr(FeatureEvaluator, 'evaluate', boom)
    host = KnitHost()
    dlg = KnitSurfacesDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_ticked(['S1', 'S2'])
    qapp.processEvents()
    with pytest.raises(RuntimeError, match='knit check failed'):
        dlg.commit()
    assert notes == [CHECKING]
    assert dlg._note.text() == ''
    assert dlg.last_error == ''
    assert cursors == [Qt.CursorShape.WaitCursor]
    assert QApplication.overrideCursor() is None
    assert dlg.committed is False
    assert host._source.count('part.knit(') == 0
    _teardown(dlg)


@pytest.mark.occ
def test_stale_cache_refusal_is_reconfirmed_clean(tmp_path, monkeypatch):
    """A cached evaluate FeatureBuildError is not shown (L16)."""
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from kenforma.export.step import FeatureBuildError, FeatureEvaluator
    from kenforma.geometry.disk_cache import CACHE_DIR_ENV, CHECKPOINTS_ENV

    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
    monkeypatch.setenv(CHECKPOINTS_ENV, '1')
    monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
    part = _run(HOST)
    spec, error, _field = validate_knit_input(
        ticked=('S1', 'S2'),
        tol_text='0.0001',
        length_unit='mm',
        part=part,
    )
    assert error == ''
    original = FeatureEvaluator.evaluate
    seen = []

    def wrapped(self, *args, **kwargs):
        seen.append({
            'use_cache': kwargs.get('use_cache', True),
            'checkpoints': os.environ.get(CHECKPOINTS_ENV),
        })
        if kwargs.get('use_cache', True) is not False:
            raise FeatureBuildError('stale cache lie')
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FeatureEvaluator, 'evaluate', wrapped)
    before = os.environ.get(CHECKPOINTS_ENV)
    pre = preflight_knit(part, spec)
    assert pre == ''
    assert 'stale cache lie' not in pre
    assert [call['use_cache'] for call in seen] == [True, False]
    assert seen[0]['checkpoints'] == '1'
    assert seen[1]['checkpoints'] == '0'
    assert os.environ.get(CHECKPOINTS_ENV) == before


@pytest.mark.occ
def test_dirty_checkpoint_files_do_not_refuse_a_good_knit(
        tmp_path, monkeypatch):
    """Poisoned .kbc files still match a clean-cache HOST knit."""
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.disk_cache import (
        CACHE_DIR_ENV, CHECKPOINTS_ENV, flush_pending_checkpoints,
    )

    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
    monkeypatch.setenv(CHECKPOINTS_ENV, '1')
    monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
    part = _run(HOST)
    FeatureEvaluator(part, posed=False).evaluate(use_cache=True)
    flush_pending_checkpoints()
    dirty = list((tmp_path / 'brep').rglob('*.kbc'))
    assert dirty
    for path in dirty:
        path.write_bytes(b'not-a-bintools-checkpoint')
    spec, error, _field = validate_knit_input(
        ticked=('S1', 'S2'),
        tol_text='0.0001',
        length_unit='mm',
        part=part,
    )
    assert error == ''
    pre = preflight_knit(part, spec)
    assert pre == ''


@pytest.mark.occ
def test_cached_build_refusal_is_reconfirmed_clean(monkeypatch):
    """A cached build_knit error is not the shown refusal."""
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    import kenforma.export._step.surfaces as surfaces
    from kenforma.export.step import FeatureBuildError

    part = _run(HOST)
    spec, error, _field = validate_knit_input(
        ticked=('S1', 'S2'),
        tol_text='0.0001',
        length_unit='mm',
        part=part,
    )
    assert error == ''
    original = surfaces.build_knit
    n = {'n': 0}

    def wrapped(*args, **kwargs):
        n['n'] += 1
        if n['n'] == 1:
            raise FeatureBuildError('cached knit lie')
        return original(*args, **kwargs)

    monkeypatch.setattr(surfaces, 'build_knit', wrapped)
    pre = preflight_knit(part, spec)
    assert pre == ''
    assert 'cached knit lie' not in pre
    assert n['n'] == 2


@pytest.mark.occ
def test_gap_copy_names_kernel_pair_s2_s3(monkeypatch):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    part = _run(TRIPLE_GAP_HOST)
    spec, error, _field = validate_knit_input(
        ticked=('S1', 'S2', 'S3'),
        tol_text='0.0001',
        length_unit='mm',
        part=part,
    )
    assert error == ''
    pre = preflight_knit(part, spec)
    assert pre == present_knit_refusal(
        KERNEL_GAP, spec, pair=('S2', 'S3'))
    assert pre.endswith(' Open edges remain between S2 and S3.')
    assert 'between S1 and S2' not in pre


@pytest.mark.occ
@pytest.mark.timing
@pytest.mark.xdist_group('app_chrome')
def test_large_part_shows_checking_cursor(qapp, tmp_path, monkeypatch):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for knit B-rep')
    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.disk_cache import CACHE_DIR_ENV
    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
    monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
    castle = Path(__file__).resolve().parents[1] / 'examples' / 'castle_dice_tower.kenforma'
    source = castle.read_text(encoding='utf-8') + """
zero_s = 0.0 * mm
side_s = 10.0 * mm

@part.sketch(part.XY_plane, name='knit_front')
def knit_front(sk):
    sk.polyline([(zero_s, zero_s), (side_s, zero_s)], closed=False, name='kf')
    return sk

part.surface_extrude(knit_front, depth=side_s, name='S1')

@part.sketch(part.XY_plane, name='knit_left')
def knit_left(sk):
    sk.polyline([(zero_s, zero_s), (zero_s, side_s)], closed=False, name='kl')
    return sk

part.surface_extrude(knit_left, depth=side_s, name='S2')
"""
    host = KnitHost(source)
    FeatureEvaluator(host._last_part, posed=False).evaluate(use_cache=True)
    dlg = KnitSurfacesDialog(window=host)
    state = {'dlg': dlg, 'seen': [], 'notes': [], 'cursors': []}
    Qt, QApplication = _wrap_evaluate(monkeypatch, state)
    dlg.show()
    qapp.processEvents()
    dlg.set_ticked(['S1', 'S2'])
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert len(state['seen']) == 0
    started = time.perf_counter()
    ok = dlg.commit()
    elapsed = time.perf_counter() - started
    assert ok is True
    assert elapsed < 10.0
    assert len(state['seen']) == 1
    assert state['seen'][0].get('use_cache') is True
    assert state['notes'] == [CHECKING]
    assert state['cursors'] == [Qt.CursorShape.WaitCursor]
    assert QApplication.overrideCursor() is None
    _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
def test_offscreen_screenshots_both_palettes(qapp):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog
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
        host = KnitHost()
        for theme in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(theme, settings=None)
            dlg = KnitSurfacesDialog(window=host)
            dialogs.append(dlg)
            dlg.set_ticked(['S1', 'S2'])
            dlg.show()
            qapp.processEvents()
            path = f'{SHOT_PREFIX}-ready-{theme}.png'
            grabbed = dlg.grab()
            assert not grabbed.isNull(), theme
            assert grabbed.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 0
            shots.append(path)
            dlg.set_ticked([])
            qapp.processEvents()
            path = f'{SHOT_PREFIX}-pick-two-{theme}.png'
            grabbed = dlg.grab()
            assert grabbed.save(path), path
            shots.append(path)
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
    assert len(shots) == 4
