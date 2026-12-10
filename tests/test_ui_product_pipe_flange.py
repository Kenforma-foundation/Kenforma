"""
tests/test_ui_product_pipe_flange.py
===================================
Ctrl+K Pipe Flange… — discovery, emit, dialog, and rebuild.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()``
under ``/tmp/batch-l10-flange-*.png``. Weld-neck and Class 400+ are
out of scope. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import ast
import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.flange import flange_spec
from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_pipe_flange import (
    ASSEMBLY_REFUSAL,
    DEFAULT_BOLT_CLEARANCE_IN,
    DISCLOSURE,
    INVALID_FEATURE_NAME as INVALID_NAME,
    KEY_PIPE_FLANGE,
    NPS_LABELS,
    PIPE_FLANGE_KEYWORDS,
    RESERVED_FEATURE_NAME as RESERVED_NAME,
    RTJ_NPS_HALF_CLASS_150,
    TITLE_PIPE_FLANGE,
    UNCHANGED,
    PipeFlangeSpec,
    apply_pipe_flange,
    apply_pipe_flange_to_window,
    clearance_error_message,
    cut_hole_dia_inches,
    decimal_comma_message,
    emit_pipe_flange_call,
    flange_lookup_error,
    flange_spec_info_line,
    format_display_length,
    inches_to_document,
    parse_clearance_text,
    pipe_flange_command_enabled,
    pipe_flange_disabled_reason,
    preflight_pipe_flange,
    validate_pipe_flange_input,
)
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_pipe_flange_dialog'
SHOT_PREFIX = '/tmp/batch-l10-flange'

EMPTY_MM_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='flange',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_INCH_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='flange',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_CM_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, cm

part = Part(
    name='flange',
    units=UnitSystem('cm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_M_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter

part = Part(
    name='flange',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_STAR_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *

part = Part(
    name='flange',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_ALIAS_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
import kenforma.units as u

part = Part(
    name='flange',
    units=u.UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_NO_MM_IMPORT_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem

part = Part(
    name='flange',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

METER_AS_M_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter as m

part = Part(
    name='flange',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

INCH_AS_U_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch as u

part = Part(
    name='flange',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_STAR_INCH_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *

part = Part(
    name='flange',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

STAR_REBOUND_MM_SOURCE = EMPTY_STAR_SOURCE.rstrip() + '\nmm = inch\n'
STAR_REBOUND_INCH_SOURCE = EMPTY_STAR_INCH_SOURCE.rstrip() + '\ninch = mm\n'
NAMED_REBIND_MM_SOURCE = EMPTY_MM_SOURCE.rstrip() + '\nmm = inch\n'
STAR_REBOUND_MM_MSG = (
    "Unit name 'mm' is rebound before the insertion point "
    '(line 12: mm = inch).'
)
STAR_REBOUND_INCH_MSG = (
    "Unit name 'inch' is rebound before the insertion point "
    '(line 12: inch = mm).'
)
NAMED_REBIND_MM_MSG = (
    "Unit name 'mm' is rebound before the insertion point "
    '(line 12: mm = inch).'
)
CLEARANCE_2_MM = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * mm)'
)
CLEARANCE_2_INCH = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * inch)'
)
CLEARANCE_2_CM = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * cm)'
)
CLEARANCE_2_METER = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * meter)'
)
CLEARANCE_2_M = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * m)'
)
CLEARANCE_2_U_MM = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * u.mm)'
)
CLEARANCE_2_U = (
    "part.flange('4', pressure_class=150, face_type='RF', "
    'bolt_clearance=2 * u)'
)
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."

DEFAULT_CALL = "part.flange('4', pressure_class=150, face_type='RF')"
NAMED_CALL = (
    "part.flange('1-1/2', pressure_class=300, face_type='FF', "
    "bolt_clearance=2 * mm, name='Inlet')"
)
NPS_COMBO_LABELS = (
    '1/2', '3/4', '1', '1-1/4', '1-1/2', '2', '2-1/2', '3', '3-1/2',
    '4', '5', '6', '8', '10', '12', '14', '16', '18', '20', '24',
)
CLEARANCE_MM = (
    'Clearance must be 0 or a positive number in mm, or empty for '
    'the 1/16 in standard.'
)
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
DUPLICATE_INLET = "A feature named 'Inlet' already exists in this part."
EMPTY_NAME = 'A feature name cannot be empty.'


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


def _snapshot_app(app):
    from PyQt6.QtGui import QPalette

    from kenforma.ui.theme import current_theme
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _restore_app(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import set_current_theme
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import current_theme
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


class FlangeHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = EMPTY_MM_SOURCE, *, document_id='doc-a'):
        self._source = source
        self._part = _run(source)
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            go_to_line=lambda _line: None,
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
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part

    def _feature_source_undo(self):
        return self.stack

    def _update_title(self):
        return None

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


def _spec(
    *,
    nps='4',
    pressure_class=150,
    face_type='RF',
    bolt_clearance=None,
    name='',
    length_unit='mm',
) -> PipeFlangeSpec:
    return PipeFlangeSpec(
        nps=nps,
        pressure_class=pressure_class,
        face_type=face_type,
        bolt_clearance=bolt_clearance,
        name=name,
        length_unit=length_unit,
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
        rows = [cmd for cmd in found if cmd.spec.key == KEY_PIPE_FLANGE]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.key == 'pipe_flange'
        assert cmd.spec.title == 'Pipe Flange…'
        assert cmd.origin.endswith('.cmd_36_pipe_flange')
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.enabled is pipe_flange_command_enabled
        window = SimpleNamespace()
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before
        assert 'slip on' in cmd.spec.keywords
        assert 'slip-on' in cmd.spec.keywords
        assert cmd.spec.keywords == PIPE_FLANGE_KEYWORDS
        assert 'weld neck' not in cmd.spec.keywords
        assert 'weld-neck' not in cmd.spec.keywords
        hay = cmd.spec.haystack
        assert 'slip on' in hay
        assert 'slip-on' in hay
        assert 'weld neck' not in hay


class TestEmit:
    def test_defaults_and_named_clearance_literals(self):
        assert emit_pipe_flange_call('part') == DEFAULT_CALL
        assert emit_pipe_flange_call(
            'part', '4', pressure_class=150, face_type='RF',
        ) == "part.flange('4', pressure_class=150, face_type='RF')"
        assert emit_pipe_flange_call(
            'part', '1-1/2', pressure_class=300, face_type='FF',
            bolt_clearance=2, name='Inlet', length_unit='mm',
        ) == NAMED_CALL
        part = _run(EMPTY_MM_SOURCE)
        defaults = apply_pipe_flange(EMPTY_MM_SOURCE, _spec(), part=part)
        assert not isinstance(defaults, Refusal), defaults
        assert DEFAULT_CALL in defaults.text
        named = apply_pipe_flange(
            EMPTY_MM_SOURCE,
            _spec(nps='1-1/2', pressure_class=300, face_type='FF',
                  bolt_clearance=2, name='Inlet'),
            part=part,
        )
        assert not isinstance(named, Refusal), named
        assert NAMED_CALL in named.text
        ast.parse(defaults.text)
        compile(defaults.text, '<flange-mm>', 'exec')
        ast.parse(named.text)
        compile(named.text, '<flange-mm-named>', 'exec')


class TestInfoLine:
    def test_nps4_class150_inch_pins_kept_chart_and_cut_hole(self):
        spec = flange_spec('4')
        assert format_display_length(spec.flange_od) == '9'
        assert format_display_length(spec.bolt_circle) == '7.5'
        assert spec.n_bolts == 8
        assert format_display_length(spec.bolt_hole_dia) == '0.75'
        assert DEFAULT_BOLT_CLEARANCE_IN == 0.0625
        cut = cut_hole_dia_inches(spec, None, 'inch')
        assert cut == spec.bolt_hole_dia + DEFAULT_BOLT_CLEARANCE_IN
        assert format_display_length(cut) == '0.8125'
        line = flange_spec_info_line('4', 150, 'RF', length_unit='inch')
        bore = format_display_length(spec.bore_dia)
        assert line == (
            f'OD 9 · bolt circle 7.5 · 8 × Ø0.8125 holes · bore {bore}'
        )
        assert flange_spec_info_line('4', length_unit='inch') == line
        assert 'Ø0.75 holes' not in line


class TestRefusals:
    def test_clearance_literals_leave_source_byte_equal(self):
        part = _run(EMPTY_MM_SOURCE)
        before = EMPTY_MM_SOURCE.encode()
        assert CLEARANCE_MM == clearance_error_message('mm')
        for raw in ('-1', 'abc', 'nan', '10²', '10₂', '①', '½'):
            spec, error, field = validate_pipe_flange_input(
                nps='4', pressure_class=150, face_type='RF',
                clearance_text=raw, length_unit='mm', part=part,
            )
            assert spec is None
            assert field == 'clearance'
            assert error == CLEARANCE_MM
            assert parse_clearance_text(raw, 'mm')[1] == CLEARANCE_MM
        host = FlangeHost()
        refused = apply_pipe_flange_to_window(
            host, _spec(bolt_clearance=-1))
        assert isinstance(refused, Refusal)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0
        for raw in ('-1', 'abc', 'nan', '10²', '10₂', '①', '½'):
            host = FlangeHost()
            dlg_before = host._source.encode()
            parsed, error, field = validate_pipe_flange_input(
                nps='4', pressure_class=150, face_type='RF',
                clearance_text=raw, length_unit='mm', part=host._last_part,
            )
            assert parsed is None
            assert error == (
                'Clearance must be 0 or a positive number in mm, or empty '
                'for the 1/16 in standard.'
            )
            assert host._source.encode() == dlg_before
            assert host.writes == []
        assert UNCHANGED == 'The feature tree is unchanged.'
        refused_edit = apply_pipe_flange(
            EMPTY_MM_SOURCE, _spec(bolt_clearance=-1), part=part)
        assert isinstance(refused_edit, Refusal)
        assert refused_edit.fix == UNCHANGED
        comma, comma_error = parse_clearance_text('2,5', 'mm')
        assert comma is None
        assert comma_error == COMMA_HINT
        assert comma_error == decimal_comma_message('2,5')
        assert comma_error == 'Use a point for decimals: 2.5, not 2,5.'
        super_parsed, super_error = parse_clearance_text('10²', 'mm')
        assert super_parsed is None
        assert super_error == CLEARANCE_MM
        assert super_error == (
            'Clearance must be 0 or a positive number in mm, or empty '
            'for the 1/16 in standard.'
        )
        host = FlangeHost()
        super_before = host._source.encode()
        super_spec, super_msg, super_field = validate_pipe_flange_input(
            nps='4', pressure_class=150, face_type='RF',
            clearance_text='10²', length_unit='mm', part=part,
        )
        assert super_spec is None
        assert super_field == 'clearance'
        assert super_msg == CLEARANCE_MM
        assert host._source.encode() == super_before
        assert host.writes == []
        assert host.rebuilds == 0
        five, five_error = parse_clearance_text('５', 'mm')
        assert five == 5.0
        assert five_error == ''
        fullwidth, fullwidth_error = parse_clearance_text('２', 'mm')
        assert fullwidth == 2.0
        assert fullwidth_error == ''
        arabic, arabic_error = parse_clearance_text('٢', 'mm')
        assert arabic == 2.0
        assert arabic_error == ''
        arabic_five, arabic_five_error = parse_clearance_text('٥', 'mm')
        assert arabic_five == 5.0
        assert arabic_five_error == ''


class TestDisabled:
    def test_assembly_literal_and_empty_part_enabled(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        assert pipe_flange_disabled_reason(assembly) == (
            'Pipe Flange works on a part. Open a part document first.')
        assert pipe_flange_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert pipe_flange_command_enabled(assembly) is False
        empty = SimpleNamespace(
            _last_part=_run(EMPTY_MM_SOURCE), _mate_result=None)
        assert pipe_flange_disabled_reason(empty) == ''
        assert pipe_flange_command_enabled(empty) is True
        found = discover_product_commands()
        cmd = next(c for c in found if c.spec.key == KEY_PIPE_FLANGE)
        assert cmd.spec.enabled is pipe_flange_command_enabled
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, empty) is False


class TestUndo:
    def test_one_undo_restores_source_byte_equal(self):
        host = FlangeHost()
        before = host._source
        edit = apply_pipe_flange_to_window(host, _spec())
        assert not isinstance(edit, Refusal), edit
        assert host.rebuilds == 1
        assert host._source != before
        assert DEFAULT_CALL in host._source
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before


def test_drawing_context_omits_command():
    from kenforma.ui.command_palette import bind_catalog

    rows = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_PIPE_FLANGE for row in rows)
    assert all(row.spec.title != TITLE_PIPE_FLANGE for row in rows)


@pytest.mark.occ
def test_rebuild_nps4_bbox_and_undo():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for flange bbox')
    host = FlangeHost()
    before = host._source.encode()
    edit = apply_pipe_flange_to_window(host, _spec())
    assert not isinstance(edit, Refusal), edit
    assert DEFAULT_CALL in host._source
    lo, hi = host._last_part.bbox_si()
    x_mm = (hi[0] - lo[0]) * 1000.0
    expected_mm = flange_spec('4').flange_od * 25.4
    assert x_mm == pytest.approx(expected_mm, rel=1e-6)
    taken = host.undo()
    assert taken is not None
    assert host._source.encode() == before


def test_dialog_combo_nps_labels(qapp):
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    dlg = PipeFlangeDialog(window=FlangeHost())
    items = [dlg._nps.itemText(i) for i in range(dlg._nps.count())]
    assert items == list(NPS_LABELS)
    assert items == list(NPS_COMBO_LABELS)
    assert dlg.selected_nps() == '4'
    assert dlg.selected_class() == 150
    assert dlg.selected_face() == 'RF'
    assert dlg._disclosure.objectName() == 'flangeDisclosure'
    assert dlg._disclosure.text() == DISCLOSURE
    assert dlg._disclosure.text() == (
        'Builds a complete slip-on flange about the Z axis at the origin: '
        'front face at Z = 0, hub toward −Z. Weld-neck and Class 400+ are '
        'not available.'
    )
    _teardown(dlg)


def test_dialog_info_line_inch(qapp):
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    dlg = PipeFlangeDialog(window=FlangeHost(EMPTY_INCH_SOURCE))
    spec = flange_spec('4')
    cut = cut_hole_dia_inches(spec, None, 'inch')
    bore = format_display_length(inches_to_document(spec.bore_dia, 'inch'))
    computed = (
        f'OD {format_display_length(inches_to_document(spec.flange_od, "inch"))}'
        f' · bolt circle {format_display_length(inches_to_document(spec.bolt_circle, "inch"))}'
        f' · {spec.n_bolts} × Ø{format_display_length(inches_to_document(cut, "inch"))}'
        f' holes · bore {bore}'
    )
    assert format_display_length(spec.flange_od) == '9'
    assert format_display_length(spec.bolt_circle) == '7.5'
    assert spec.n_bolts == 8
    assert format_display_length(spec.bolt_hole_dia) == '0.75'
    assert dlg.spec_info_text() == computed
    assert 'Ø0.8125 holes' in dlg.spec_info_text()
    assert 'Ø0.75 holes' not in dlg.spec_info_text()
    _teardown(dlg)


def test_dialog_refusals_focus_and_esc(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost()
    before = host._source
    dlg = PipeFlangeDialog(window=host)
    dlg.show()
    qapp.processEvents()
    for raw in ('-1', 'abc', 'nan', '10²', '10₂', '①', '½'):
        dlg.set_clearance(raw)
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == CLEARANCE_MM
        assert dlg.last_error == (
            'Clearance must be 0 or a positive number in mm, or empty for '
            'the 1/16 in standard.'
        )
        assert dlg.commit() is False
        assert dlg.last_error == CLEARANCE_MM
        assert qapp.focusWidget() is dlg._clearance or (
            qapp.focusWidget() is not None
            and qapp.focusWidget().objectName() == 'flangeClearance')
        assert host._source.encode() == before.encode()
        assert host.writes == []
        assert host.rebuilds == 0
    dlg.set_clearance('2,5')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == COMMA_HINT
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    assert dlg.commit() is False
    assert host._source.encode() == before.encode()
    dlg.set_clearance('2')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert dlg.last_error == ''
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    assert host.rebuilds == 0
    _teardown(dlg)


def test_dialog_rtj_half_inch_class150_disables_ok(qapp):
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    dlg = PipeFlangeDialog(window=FlangeHost())
    dlg.set_nps('1/2')
    dlg.set_pressure_class(150)
    dlg.set_face('RTJ')
    qapp.processEvents()
    expected = flange_lookup_error('1/2', 150, 'RTJ')
    assert expected == RTJ_NPS_HALF_CLASS_150
    assert expected == (
        'NPS 1/2 not available with RTJ for Class 150. '
        'Supported: 1, 1-1/4, 1-1/2, 2, 2-1/2, 3, 3-1/2, 4, 5, 6, 8, 10, '
        '12, 14, 16, 18, 20, 24.'
    )
    assert '[' not in expected
    assert dlg.spec_info_text() == expected
    assert dlg.spec_info_text() == RTJ_NPS_HALF_CLASS_150
    assert dlg._ok.isEnabled() is False
    _teardown(dlg)


def test_dialog_apply_undo_and_cancel(qapp):
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost()
    before = host._source
    dlg = PipeFlangeDialog(window=host)
    dlg.set_nps('1-1/2')
    dlg.set_pressure_class(300)
    dlg.set_face('FF')
    dlg.set_clearance('2')
    dlg.set_name('Inlet')
    assert dlg.commit() is True, dlg.last_error
    assert NAMED_CALL in host._source
    taken = host.undo()
    assert taken is not None
    assert host._source.encode() == before.encode()
    _teardown(dlg)

    dlg = PipeFlangeDialog(window=host)
    dlg.reject()
    assert dlg.committed is False
    assert host._source.encode() == before.encode()
    _teardown(dlg)


def test_dialog_esc_with_valid_input_writes_nothing(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost()
    before = host._source
    dlg = PipeFlangeDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_nps('4')
    dlg.set_pressure_class(150)
    dlg.set_face('RF')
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

    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost()
    dlg = PipeFlangeDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._nps.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    names = []
    widget = qapp.focusWidget()
    assert widget is not None
    names.append(widget.objectName() or widget.parent().objectName())
    for _ in range(6):
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        widget = qapp.focusWidget()
        assert widget is not None
        names.append(widget.objectName() or (
            widget.parent().objectName() if widget.parent() is not None else ''))
    assert names[:7] == [
        'flangeNps', 'flangeClass', 'flangeFace', 'flangeClearance',
        'flangeName', 'flangeOk', 'flangeCancel',
    ]
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    qapp.processEvents()
    back = qapp.focusWidget()
    back_name = back.objectName() if back is not None else ''
    if back_name != 'flangeOk':
        QTest.keyClick(
            dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        qapp.processEvents()
        back = qapp.focusWidget()
        back_name = back.objectName() if back is not None else ''
    assert back_name == 'flangeOk'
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
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog
    from kenforma.ui.theme import (
        PALETTE_A, PALETTE_B, current_theme, set_current_theme,
    )

    app = qapp
    previous_sheet, previous_palette, previous_theme = _snapshot_app(app)
    dialogs = []
    shots = []
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        host = FlangeHost()
        for theme in (PALETTE_A, PALETTE_B):
            set_current_theme(theme, settings=None)
            dlg = PipeFlangeDialog(window=host)
            dialogs.append(dlg)
            dlg.set_nps('4')
            dlg.set_pressure_class(150)
            dlg.set_face('RF')
            qapp.processEvents()
            shots.append(_shot(dlg, f'rf-{theme.name}'))
            dlg.set_face('RTJ')
            qapp.processEvents()
            shots.append(_shot(dlg, f'rtj-{theme.name}'))
            dlg.set_nps('1/2')
            dlg.set_pressure_class(150)
            dlg.set_face('RTJ')
            qapp.processEvents()
            assert dlg._ok.isEnabled() is False
            assert dlg._refusal_hex.lower() == theme.error.lower()
            assert dlg._refusal_hex.lower() != '#8b1a1a'
            shots.append(_shot(dlg, f'refusal-{theme.name}'))
        _restore_app(app, previous_sheet, previous_palette, previous_theme)
        _assert_app_unchanged(
            app, previous_sheet, previous_palette, previous_theme)
    finally:
        for dlg in dialogs:
            _teardown(dlg)
        _assert_app_unchanged(
            app, previous_sheet, previous_palette, previous_theme)
        _restore_app(app, previous_sheet, previous_palette, previous_theme)
    assert current_theme() is previous_theme
    assert len(shots) == 6


def _plain_exec(source: str) -> dict:
    namespace = {}
    compiled = compile(source, '<flange>', 'exec')
    exec(compiled, namespace)
    return namespace


def _flange_line(source: str) -> str:
    for line in source.splitlines():
        if '.flange(' in line:
            return line
    raise AssertionError(f'no flange call in {source!r}')


def _clearance_spec(length_unit='mm') -> PipeFlangeSpec:
    return _spec(bolt_clearance=2, length_unit=length_unit)


class TestUnitBind:
    def test_star_mm_inch_cm_m_and_alias_compile_and_exec(self):
        cases = (
            (EMPTY_STAR_SOURCE, 'mm', CLEARANCE_2_MM),
            (EMPTY_MM_SOURCE, 'mm', CLEARANCE_2_MM),
            (EMPTY_INCH_SOURCE, 'inch', CLEARANCE_2_INCH),
            (EMPTY_CM_SOURCE, 'cm', CLEARANCE_2_CM),
            (EMPTY_M_SOURCE, 'm', CLEARANCE_2_METER),
            (EMPTY_ALIAS_SOURCE, 'mm', CLEARANCE_2_U_MM),
            (METER_AS_M_SOURCE, 'm', CLEARANCE_2_M),
            (INCH_AS_U_SOURCE, 'inch', CLEARANCE_2_U),
        )
        for source, unit, call in cases:
            part = _run(source)
            edit = apply_pipe_flange(source, _clearance_spec(unit), part=part)
            assert not isinstance(edit, Refusal), (unit, edit)
            assert 'from kenforma.units import *,' not in edit.text
            assert 'import *, mm' not in edit.text
            assert _flange_line(edit.text) == call
            compile(edit.text, f'<flange-{unit}>', 'exec')
            namespace = _plain_exec(edit.text)
            assert namespace['part'] is not None
        star_part = _run(EMPTY_STAR_SOURCE)
        star = apply_pipe_flange(
            EMPTY_STAR_SOURCE, _clearance_spec('mm'), part=star_part)
        assert not isinstance(star, Refusal), star
        assert 'from kenforma.units import *' in star.text
        assert _flange_line(star.text) == CLEARANCE_2_MM
        meter_part = _run(METER_AS_M_SOURCE)
        meter = apply_pipe_flange(
            METER_AS_M_SOURCE, _clearance_spec('m'), part=meter_part)
        assert not isinstance(meter, Refusal), meter
        assert _flange_line(meter.text) == (
            "part.flange('4', pressure_class=150, face_type='RF', "
            'bolt_clearance=2 * m)'
        )
        assert '* meter' not in _flange_line(meter.text)
        alias_part = _run(INCH_AS_U_SOURCE)
        alias = apply_pipe_flange(
            INCH_AS_U_SOURCE, _clearance_spec('inch'), part=alias_part)
        assert not isinstance(alias, Refusal), alias
        assert _flange_line(alias.text) == (
            "part.flange('4', pressure_class=150, face_type='RF', "
            'bolt_clearance=2 * u)'
        )

    def test_star_and_named_rebind_refuse_before_write(self):
        cases = (
            (STAR_REBOUND_MM_SOURCE, 'mm', STAR_REBOUND_MM_MSG),
            (STAR_REBOUND_INCH_SOURCE, 'inch', STAR_REBOUND_INCH_MSG),
            (NAMED_REBIND_MM_SOURCE, 'mm', NAMED_REBIND_MM_MSG),
        )
        for source, unit, message in cases:
            before = source.encode()
            part = _run(EMPTY_STAR_SOURCE if 'import *' in source else EMPTY_MM_SOURCE)
            spec, error, field = validate_pipe_flange_input(
                nps='4', pressure_class=150, face_type='RF',
                clearance_text='2', length_unit=unit, part=part,
                source=source,
            )
            assert spec is None, source
            assert field == 'clearance'
            assert error == message
            refused = apply_pipe_flange(
                source, _clearance_spec(unit), part=part)
            assert isinstance(refused, Refusal), source
            assert refused.message == message
            assert source.encode() == before
            assert '.flange(' not in source

    def test_missing_mm_import_is_added(self):
        part = _run(EMPTY_NO_MM_IMPORT_SOURCE)
        before = EMPTY_NO_MM_IMPORT_SOURCE
        assert 'import mm' not in before
        edit = apply_pipe_flange(
            before, _clearance_spec('mm'), part=part)
        assert not isinstance(edit, Refusal), edit
        assert _flange_line(edit.text) == CLEARANCE_2_MM
        compile(edit.text, '<flange-add-mm>', 'exec')
        namespace = _plain_exec(edit.text)
        assert namespace['part'] is not None


class TestPaletteAliases:
    def test_slip_on_spellings_match_and_weld_neck_does_not(self):
        from kenforma.ui.command_palette import bind_catalog
        from kenforma.ui.primary_chrome import filter_commands

        host = SimpleNamespace(
            _last_part=_run(EMPTY_MM_SOURCE), _mate_result=None)
        rows = bind_catalog(host)
        specs = [row.spec for row in rows]
        assert any(spec.key == KEY_PIPE_FLANGE for spec in specs)
        for query in ('slip on', 'slip-on'):
            hits = filter_commands(query, specs)
            assert any(spec.key == KEY_PIPE_FLANGE for spec in hits), query
        weld = filter_commands('weld neck', specs)
        assert all(spec.key != KEY_PIPE_FLANGE for spec in weld)


class TestRtjCopy:
    def test_half_inch_class150_literal_not_python_repr(self):
        part = _run(EMPTY_MM_SOURCE)
        spec, error, field = validate_pipe_flange_input(
            nps='1/2', pressure_class=150, face_type='RTJ',
            length_unit='mm', part=part,
        )
        assert spec is None
        assert field == 'face'
        assert error == RTJ_NPS_HALF_CLASS_150
        assert error == (
            'NPS 1/2 not available with RTJ for Class 150. '
            'Supported: 1, 1-1/4, 1-1/2, 2, 2-1/2, 3, 3-1/2, 4, 5, 6, 8, '
            '10, 12, 14, 16, 18, 20, 24.'
        )
        assert '[' not in error
        assert "'" not in error.split('Supported: ', 1)[1]
        source = EMPTY_MM_SOURCE
        refused = apply_pipe_flange(
            source, _spec(nps='1/2', face_type='RTJ'), part=part)
        assert isinstance(refused, Refusal)
        assert refused.message == RTJ_NPS_HALF_CLASS_150
        assert source.encode() == EMPTY_MM_SOURCE.encode()


class TestFeatureName:
    def test_duplicate_and_blank_literals_before_write(self):
        host = FlangeHost()
        before = host._source.encode()
        first = apply_pipe_flange_to_window(
            host, _spec(name='Inlet'))
        assert not isinstance(first, Refusal), first
        assert "name='Inlet'" in host._source
        spec, error, field = validate_pipe_flange_input(
            nps='4', pressure_class=150, face_type='RF',
            name='Inlet', length_unit='mm', part=host._last_part,
        )
        assert spec is None
        assert field == 'name'
        assert error == DUPLICATE_INLET
        assert error == "A feature named 'Inlet' already exists in this part."
        refused = apply_pipe_flange_to_window(
            host, _spec(name='Inlet'))
        assert isinstance(refused, Refusal)
        assert refused.message == DUPLICATE_INLET
        blank, blank_error, blank_field = validate_pipe_flange_input(
            nps='4', pressure_class=150, face_type='RF',
            name='   ', length_unit='mm', part=host._last_part,
        )
        assert blank is None
        assert blank_field == 'name'
        assert blank_error == EMPTY_NAME
        assert blank_error == 'A feature name cannot be empty.'
        host.undo()
        assert host._source.encode() == before

    def test_non_identifier_and_reserved_part_refuse_before_write(self):
        part = _run(EMPTY_MM_SOURCE)
        before = EMPTY_MM_SOURCE.encode()
        cases = (
            ('1bad', INVALID_FEATURE_NAME),
            ('bad name!', INVALID_FEATURE_NAME),
            ('part', RESERVED_FEATURE_NAME),
        )
        for name, message in cases:
            assert message == INVALID_NAME if name != 'part' else message == RESERVED_NAME
            spec, error, field = validate_pipe_flange_input(
                nps='4', pressure_class=150, face_type='RF',
                name=name, length_unit='mm', part=part,
            )
            assert spec is None
            assert field == 'name'
            assert error == message
            if name == '1bad':
                assert error == 'A feature name must be a Python identifier.'
            if name == 'part':
                assert error == "A feature name cannot be 'part'."
            refused = apply_pipe_flange(
                EMPTY_MM_SOURCE, _spec(name=name), part=part)
            assert isinstance(refused, Refusal)
            assert refused.message == message
            assert EMPTY_MM_SOURCE.encode() == before
            assert f"name='{name}'" not in EMPTY_MM_SOURCE


class TestPreflightAndFailClosed:
    def test_preflight_catches_kernel_and_empty_message(self):
        part = _run(EMPTY_MM_SOURCE)
        before = EMPTY_MM_SOURCE.encode()

        class Boom:
            features = ()

            def __deepcopy__(self, memo):
                return self

            def flange(self, *args, **kwargs):
                raise RuntimeError('preflight boom')

        refused = apply_pipe_flange(
            EMPTY_MM_SOURCE, _spec(), part=Boom())
        assert isinstance(refused, Refusal)
        assert refused.message == 'preflight boom'
        assert refused.fix == UNCHANGED
        assert EMPTY_MM_SOURCE.encode() == before

        class EmptyBoom:
            features = ()

            def __deepcopy__(self, memo):
                return self

            def flange(self, *args, **kwargs):
                raise RuntimeError('')

        empty = apply_pipe_flange(
            EMPTY_MM_SOURCE, _spec(), part=EmptyBoom())
        assert isinstance(empty, Refusal)
        assert empty.message == UNCHANGED
        assert empty.message == 'The feature tree is unchanged.'
        assert empty.message != 'RuntimeError'
        assert EMPTY_MM_SOURCE.encode() == before
        assert preflight_pipe_flange(EmptyBoom(), _spec()) == UNCHANGED
        ok = preflight_pipe_flange(part, _spec())
        assert ok == ''

    def test_validate_and_apply_wrappers_show_plain_copy(self, monkeypatch):
        import kenforma.ui.product_pipe_flange as flange_ui

        def boom_validate(**kwargs):
            raise AttributeError()

        monkeypatch.setattr(
            flange_ui, '_validate_pipe_flange_input', boom_validate)
        spec, error, field = validate_pipe_flange_input(
            nps='4', pressure_class=150, face_type='RF',
            length_unit='mm',
        )
        assert spec is None
        assert error == UNCHANGED
        assert error == 'The feature tree is unchanged.'
        assert error != 'AttributeError'
        monkeypatch.undo()

        def boom_apply(source, spec, *, part=None):
            raise RuntimeError('')

        monkeypatch.setattr(flange_ui, '_apply_pipe_flange', boom_apply)
        source = EMPTY_MM_SOURCE
        refused = apply_pipe_flange(source, _spec(), part=_run(source))
        assert isinstance(refused, Refusal)
        assert refused.message == UNCHANGED
        assert refused.message == 'The feature tree is unchanged.'
        assert refused.message != 'RuntimeError'
        assert source.encode() == EMPTY_MM_SOURCE.encode()


def test_dialog_live_comma_and_name_disable_ok(qapp):
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost()
    apply_pipe_flange_to_window(host, _spec(name='Inlet'))
    dlg = PipeFlangeDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_clearance('2,5')
    qapp.processEvents()
    assert dlg.last_error == COMMA_HINT
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    assert dlg._ok.isEnabled() is False
    assert host.rebuilds == 1
    dlg.set_clearance('')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_name('Inlet')
    qapp.processEvents()
    assert dlg.last_error == DUPLICATE_INLET
    assert dlg.last_error == "A feature named 'Inlet' already exists in this part."
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    _teardown(dlg)


def test_dialog_star_rebound_and_bad_names_disable_ok(qapp):
    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost(STAR_REBOUND_MM_SOURCE)
    before = host._source.encode()
    dlg = PipeFlangeDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_clearance('2')
    qapp.processEvents()
    assert dlg.last_error == STAR_REBOUND_MM_MSG
    assert dlg.last_error == (
        "Unit name 'mm' is rebound before the insertion point "
        '(line 12: mm = inch).'
    )
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert host._source.encode() == before
    assert host.writes == []
    _teardown(dlg)

    host = FlangeHost()
    before = host._source.encode()
    dlg = PipeFlangeDialog(window=host)
    dlg.show()
    qapp.processEvents()
    for name, message in (
        ('1bad', INVALID_FEATURE_NAME),
        ('bad name!', INVALID_FEATURE_NAME),
        ('part', RESERVED_FEATURE_NAME),
    ):
        dlg.set_name(name)
        qapp.processEvents()
        assert dlg.last_error == message
        assert dlg._ok.isEnabled() is False
        assert dlg.commit() is False
        assert host._source.encode() == before
        assert host.writes == []
    _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
def test_14pt_refusal_fits_size_hint_without_clip_or_overpaint(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics
    from PyQt6.QtWidgets import QWIDGETSIZE_MAX

    from kenforma.ui.product_pipe_flange_dialog import PipeFlangeDialog

    host = FlangeHost()
    dlg = PipeFlangeDialog(window=host)
    font = QFont(dlg.font())
    font.setPointSize(14)
    dlg.setFont(font)
    dlg.show()
    qapp.processEvents()
    dlg.set_nps('1/2')
    dlg.set_pressure_class(150)
    dlg.set_face('RTJ')
    dlg.set_clearance('2,5')
    qapp.processEvents()
    assert dlg.spec_info_text() == RTJ_NPS_HALF_CLASS_150
    assert dlg.last_error == COMMA_HINT
    assert dlg._ok.isEnabled() is False
    assert dlg._disclosure.wordWrap() is True
    assert dlg._info.wordWrap() is True
    assert dlg._note.wordWrap() is True
    assert dlg._note.maximumHeight() == QWIDGETSIZE_MAX or (
        dlg._note.maximumHeight() >= 36)
    assert dlg.height() == dlg.sizeHint().height()
    assert dlg.height() >= dlg.sizeHint().height()
    assert dlg.width() >= dlg.sizeHint().width()
    assert dlg.width() >= 480
    for label in (dlg._disclosure, dlg._info, dlg._note):
        needed = label.heightForWidth(max(label.width(), 1))
        assert needed > 0
        assert label.height() >= needed
        flags = int(Qt.TextFlag.TextWordWrap)
        bounds = QFontMetrics(label.font()).boundingRect(
            label.contentsRect(), flags, label.text())
        assert label.height() >= bounds.height()
    widgets = (dlg._nps, dlg._class, dlg._face, dlg._clearance, dlg._name)
    tops = [w.mapTo(dlg, w.rect().topLeft()).y() for w in widgets]
    bottoms = [w.mapTo(dlg, w.rect().bottomLeft()).y() for w in widgets]
    for top, bottom, nxt in zip(tops, bottoms, tops[1:]):
        assert bottom <= nxt
        assert top < bottom
    _teardown(dlg)

