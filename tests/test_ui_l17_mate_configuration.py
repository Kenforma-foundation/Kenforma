"""
tests/test_ui_l17_mate_configuration.py
======================================
Ctrl+K Configure Mate… — discovery, emit, dialog, rebuild seam.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots land under ``tmp_path``.
Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.assembly.configuration import MATE_UNKNOWN, MATE_UNKNOWN_PARAM
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands, spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.configuration_emit import (
    INSERT_ATTRS,
    MATE_OVERRIDE_ATTRS,
    later_override_conflict,
    top_level_insert_after,
)
from kenforma.ui.product_mate_configuration import (
    ASSEMBLY_ONLY,
    BAD_ANGLE,
    BAD_LENGTH,
    BAD_RADIUS,
    CTX_MATE_CONFIGURATION,
    GROUP_MATE_CONFIGURATION,
    KEY_MATE_CONFIGURATION,
    LATER_OVERRIDE,
    MATE_CONFIGURATION_KEYWORDS,
    MATE_PLACE_ATTRS,
    NEED_CONFIGURATION,
    NEED_LITERAL_ADD,
    NEED_MATE,
    NO_PARAMETER,
    SUPPRESSED_KEEP,
    SUPPRESSED_NO,
    SUPPRESSED_YES,
    TITLE_MATE_CONFIGURATION,
    UNCHANGED,
    MateConfigurationSpec,
    apply_mate_configuration,
    apply_mate_configuration_to_window,
    bad_radius_message,
    default_mate_selection,
    echoed_numeric_text,
    emit_mate_configuration_calls,
    emit_mate_override_call,
    emit_mate_suppress_call,
    mate_configuration_command_enabled,
    mate_configuration_disabled_reason,
    parse_value_text,
    preflight_mate_configuration,
    radius_is_positive,
    should_clear_stale_value,
    validate_mate_configuration_input,
    value_unit_label,
    wrap_code_tokens,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack
from kenforma.units import UnitSystem, mm


DIALOG = 'kenforma.ui.product_mate_configuration_dialog'
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
RUNNER_SEAM_ERROR = 'Execution error: l17 mate boom'
MATE_STATUS = (
    'The configuration was not changed. Fix the error that follows, '
    'then press OK again. Execution error: l17 mate boom'
)

_PART_BLOCK = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

INSERTS_BLOCK = """block_1 = assembly.insert('block.kenforma', name='block_1')
block_1.fixed()
block_2 = assembly.insert('block.kenforma', name='block_2')
block_2.translate(11.0 * mm, 0.0 * mm, 0.0 * mm)
"""
GAP_BLOCK = """assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
    name='gap',
)
"""
TILT_BLOCK = """assembly.mate_angle(
    block_1.face('+Z'),
    block_2.face('+Z'),
    45 * degree,
    name='tilt',
)
"""
FLUSH_BLOCK = """assembly.mate_coincident(
    block_1.face('+Y'),
    block_2.face('+Y'),
    name='flush',
)
"""
CFG_BLOCK = "assembly.add_configuration('Light')\n"


def _src_body(tmp_path, body, *, lu='mm', au='degree') -> str:
    (tmp_path / 'block.kenforma').write_text(_PART_BLOCK, encoding='utf-8')
    return (
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, degree, mm\n"
        "\n"
        "assembly = Assembly(\n"
        "    name='stack',\n"
        f"    units=UnitSystem({lu!r}, {au!r}),\n"
        f"    base_path={str(tmp_path)!r},\n"
        ")\n"
        + body
    )


def _src_config_before_mates(tmp_path) -> str:
    return _src_body(
        tmp_path, CFG_BLOCK + INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK)


def _assembly_source(tmp_path, *, coincident=False, angle=False) -> str:
    (tmp_path / 'block.kenforma').write_text(_PART_BLOCK, encoding='utf-8')
    extra = ''
    if coincident:
        extra += (
            "assembly.mate_coincident(\n"
            "    block_1.face('+Y'),\n"
            "    block_2.face('+Y'),\n"
            "    name='flush',\n"
            ")\n"
        )
    if angle:
        extra += (
            "assembly.mate_angle(\n"
            "    block_1.face('+Z'),\n"
            "    block_2.face('+Z'),\n"
            "    90 * degree,\n"
            "    name='tilt',\n"
            ")\n"
        )
    units_import = 'from kenforma.units import UnitSystem, mm'
    if angle:
        units_import = 'from kenforma.units import UnitSystem, degree, mm'
    return f"""\
from kenforma.assembly import Assembly
{units_import}

assembly = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
    base_path={str(tmp_path)!r},
)
block_1 = assembly.insert('block.kenforma', name='block_1')
block_1.fixed()
block_2 = assembly.insert('block.kenforma', name='block_2')
block_2.translate(11.0 * mm, 0.0 * mm, 0.0 * mm)
assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
    name='gap',
)
{extra}assembly.add_configuration('Light')
"""


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


def _spec(**kwargs) -> MateConfigurationSpec:
    values = dict(
        configuration='Light', mate='gap', suppressed=None,
        param='offset', value=2.0, length_unit='mm', angle_unit='degree',
    )
    values.update(kwargs)
    return MateConfigurationSpec(**values)


def _ok_result(*, assembly=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=None,
        assembly=assembly,
        errors=list(errors),
    )


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✗ '):
        return raw[2:]
    return raw


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


def _dejavu_sans_or_skip():
    from PyQt6.QtGui import QFont, QFontDatabase, QFontInfo

    try:
        families = set(QFontDatabase.families())
    except TypeError:
        families = set(QFontDatabase().families())
    if 'DejaVu Sans' not in families:
        pytest.skip('DejaVu Sans is not installed')
    font = QFont('DejaVu Sans')
    font.setPointSize(14)
    if QFontInfo(font).family() != 'DejaVu Sans':
        pytest.skip('DejaVu Sans is not installed')
    return font


def _apply_typist_14pt_qss(qapp):
    from PyQt6.QtGui import QFont, QPalette

    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    previous = (
        qapp.styleSheet(),
        QFont(qapp.font()),
        QPalette(qapp.palette()),
        current_theme(),
    )
    font = _dejavu_sans_or_skip()
    set_current_theme(PALETTE_A, settings=None)
    qapp.setFont(font)
    qapp.setStyleSheet(
        application_stylesheet(PALETTE_A)
        + '\nQWidget { font-family: "DejaVu Sans"; font-size: 14pt; }'
    )
    qapp.processEvents()
    return previous


def _restore_typist_qss(qapp, previous) -> None:
    from kenforma.ui.theme import set_current_theme

    sheet, font, palette, theme = previous
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.setPalette(palette)
    qapp.processEvents()


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


class MateHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str, assembly, *, document_id='doc-a'):
        self._source = source
        self._assembly = assembly
        self._warm_document_id = document_id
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
        self._mate_result = SimpleNamespace(assembly=assembly)
        self._last_part = None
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
        if not result.success or result.assembly is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._assembly = result.assembly
        self._mate_result = result

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._assembly = _run(self._source)
        self._mate_result = SimpleNamespace(assembly=self._assembly)
        return command


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    settings_file = tmp_path / 'l17-mate-configuration.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def fake_run(source, **kwargs):
        return _ok_result()

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    yield built
    dispose_window(built)


def _load_assembly(window, source: str, assembly) -> str:
    window._editor.setText(source)
    window._mate_result = SimpleNamespace(assembly=assembly)
    window._last_part = None
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _poison_run(src: str):
    poisoned = src.rstrip('\n') + "\nraise ValueError('l17 mate boom')\n"
    return KenformaRunner().run_source(poisoned)


def _arm_real_failing_rebuild(window, monkeypatch, before: str) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    viewport.load_assembly = KenformaViewport.load_assembly.__get__(
        viewport, KenformaViewport)
    real = KenformaRunner().run_source

    def runner(src, **kwargs):
        if src != before and window._editor.text() == src:
            return _poison_run(src)
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', runner)


def _feature_stack(window):
    getter = getattr(window, '_feature_source_undo', None)
    marked = getter() if callable(getter) else None
    if callable(getattr(marked, 'peek_redo', None)):
        return marked
    return getattr(window, '_source_undo', None)


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_MATE_CONFIGURATION == 'mate_configuration'
        assert TITLE_MATE_CONFIGURATION == 'Configure Mate…'
        assert MATE_CONFIGURATION_KEYWORDS == (
            'mate configuration', 'configure mate', 'suppress mate',
            'mate override', 'configuration',
        )
        assert GROUP_MATE_CONFIGURATION == 'Assembly'
        assert CTX_MATE_CONFIGURATION == 'assembly'
        assert ASSEMBLY_ONLY == (
            'Configure Mate works on an assembly. '
            'Open an assembly document first.')
        assert NEED_CONFIGURATION == (
            'Add a configuration first: right-click in the Configurations '
            'dock and choose Add….')
        assert NEED_MATE == 'Add a mate first, then configure it.'
        assert NO_PARAMETER == (
            '{mate} has no value to override. Choose Suppressed instead, '
            'or pick a Distance, Angle or Tangent mate.')
        assert BAD_RADIUS == 'Radius must be greater than 0 {length_unit}'
        assert BAD_RADIUS.format(length_unit='mm') == (
            'Radius must be greater than 0 mm')
        assert NEED_LITERAL_ADD == (
            'Move add_configuration({name!r}) out of the helper function to the '
            'top level of the script, then press OK again.')
        assert NEED_LITERAL_ADD.format(name='Light') == (
            "Move add_configuration('Light') out of the helper function to the "
            'top level of the script, then press OK again.')
        assert LATER_OVERRIDE == (
            'A later configuration override for {name!r} in {config!r} is not a '
            'top-level literal. Move it to top level, or delete it, then press OK '
            'again.')
        assert BAD_LENGTH == (
            'Value must be a number in {length_unit}. '
            'Type a distance such as 2.')
        assert BAD_ANGLE == (
            'Value must be a number in {angle_unit}. '
            'Type an angle such as 30.')
        assert UNCHANGED == (
            'The configuration was not changed. Fix the error that follows, '
            'then press OK again.')
        assert MATE_UNKNOWN == 'No mate is named {name!r}.'
        assert MATE_UNKNOWN_PARAM == 'Mate {mate!r} has no parameter {param!r}.'


class TestDiscovery:
    def test_exactly_one_mate_configuration_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'mate_configuration']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.key == KEY_MATE_CONFIGURATION
        assert cmd.spec.title == TITLE_MATE_CONFIGURATION
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == MATE_CONFIGURATION_KEYWORDS
        assert cmd.spec.enabled is mate_configuration_command_enabled
        assert cmd.disabled_reason is mate_configuration_disabled_reason
        assert cmd.origin.endswith('.cmd_45_mate_configuration')


class TestGreyRows:
    def test_part_no_config_no_mate(self, tmp_path):
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        ready = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=assembly),
            _last_part=None,
        )
        part = SimpleNamespace(_last_part=object(), _mate_result=None)
        empty = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=None,
        )
        no_mates = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=SimpleNamespace(
                configurations=('Default', 'Light'),
                mates=(),
                active_configuration='Default',
            )),
            _last_part=None,
        )
        assert mate_configuration_disabled_reason(None) == ASSEMBLY_ONLY
        assert mate_configuration_command_enabled(None) is False
        assert mate_configuration_disabled_reason(part) == ASSEMBLY_ONLY
        assert mate_configuration_command_enabled(part) is False
        assert mate_configuration_disabled_reason(empty) == NEED_CONFIGURATION
        assert mate_configuration_disabled_reason(no_mates) == NEED_MATE
        assert mate_configuration_disabled_reason(ready) == ''
        assert mate_configuration_command_enabled(ready) is True
        found = discover_product_commands()
        cmd = next(c for c in found if c.spec.key == KEY_MATE_CONFIGURATION)
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, empty) is True
        assert spec_should_grey(cmd.spec, no_mates) is True
        assert spec_should_grey(cmd.spec, ready) is False


class TestNumericRuling:
    def test_value_field_pins_length(self, tmp_path):
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        bad = BAD_LENGTH.format(length_unit='mm')
        assert bad == 'Value must be a number in mm. Type a distance such as 2.'
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='10²',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == bad
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='1_0',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == bad
        assert echoed_numeric_text(' 2 ') == '2'
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text=' 2 ',
            assembly=assembly)
        assert error == ''
        assert spec is not None
        assert spec.value == 2.0
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='٢٫٥',
            assembly=assembly)
        assert error == ''
        assert spec is not None
        assert spec.value == 2.5
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='2,5',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == COMMA_HINT
        assert error == 'Use a point for decimals: 2.5, not 2,5.'
        parsed, msg = parse_value_text('1_0', bad_message=bad)
        assert parsed is None
        assert msg == bad

    def test_value_field_pins_angle(self, tmp_path):
        source = _assembly_source(tmp_path, angle=True)
        assembly = _run(source)
        bad = BAD_ANGLE.format(angle_unit='degree')
        assert bad == (
            'Value must be a number in degree. Type an angle such as 30.')
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='tilt', value_text='10²',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == bad

    def test_coincident_value_is_no_parameter(self, tmp_path):
        source = _assembly_source(tmp_path, coincident=True)
        assembly = _run(source)
        message = NO_PARAMETER.format(mate='flush')
        assert message == (
            'flush has no value to override. Choose Suppressed instead, '
            'or pick a Distance, Angle or Tangent mate.')
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='flush', value_text='2',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == message
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='flush',
            suppressed_choice=SUPPRESSED_YES, assembly=assembly)
        assert error == ''
        assert spec is not None
        assert spec.suppressed is True
        assert spec.value is None
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='flush', value_text='2',
            suppressed_choice=SUPPRESSED_YES, assembly=assembly)
        assert error == ''
        assert spec is not None
        assert spec.suppressed is True
        assert spec.value is None

    def test_tangent_radius_must_be_positive(self):
        from kenforma.units import UnitSystem

        roll = SimpleNamespace(name='roll', kind=SimpleNamespace(name='TANGENT'))
        assembly = SimpleNamespace(
            configurations=('Default', 'Light'),
            active_configuration='Default',
            _units=UnitSystem('mm', 'degree'),
            mates=(roll,),
            set_mate_suppressed=lambda *a, **k: None,
            set_mate_override=lambda *a, **k: None,
        )
        pin = 'Radius must be greater than 0 mm'
        assert bad_radius_message('mm') == pin
        assert BAD_RADIUS.format(length_unit='mm') == pin
        assert value_unit_label('radius', 'mm', 'degree') == 'radius (mm)'
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='roll', value_text='0',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == pin
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='roll', value_text='-3',
            assembly=assembly)
        assert spec is None
        assert field == 'value'
        assert error == pin
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='roll', value_text='2',
            assembly=assembly)
        assert error == ''
        assert spec is not None
        assert spec.param == 'radius'
        assert spec.value == 2.0


class TestEmit:
    def test_suppress_override_and_both(self):
        suppress = emit_mate_suppress_call(_spec(suppressed=True, value=None, param=None))
        assert suppress == "assembly.set_mate_suppressed('Light', 'gap', True)"
        override = emit_mate_override_call(_spec())
        assert override == (
            "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)")
        both = emit_mate_configuration_calls(_spec(suppressed=True))
        assert both == (
            "assembly.set_mate_suppressed('Light', 'gap', True)",
            "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)",
        )
        unsuppress = emit_mate_suppress_call(
            _spec(suppressed=False, value=None, param=None))
        assert unsuppress == (
            "assembly.set_mate_suppressed('Light', 'gap', False)")

    def test_replace_keeps_one_call_per_key(self, tmp_path):
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        first = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(first, SourceEdit), first
        assert first.text.count("set_mate_override('Light', 'gap', 'offset'") == 1
        second = apply_mate_configuration(
            first.text, _spec(value=3.0), assembly=assembly)
        assert isinstance(second, SourceEdit), second
        assert second.text.count("set_mate_override('Light', 'gap', 'offset'") == 1
        assert "3 * mm" in second.text
        assert "2 * mm" not in [
            ln for ln in second.text.splitlines() if 'set_mate_override' in ln][0]
        both = apply_mate_configuration(
            second.text, _spec(suppressed=True, value=3.0), assembly=assembly)
        assert isinstance(both, SourceEdit), both
        assert both.text.count("set_mate_suppressed('Light', 'gap'") == 1
        assert both.text.count("set_mate_override('Light', 'gap', 'offset'") == 1
        again = apply_mate_configuration(
            both.text, _spec(suppressed=False, value=4.0), assembly=assembly)
        assert isinstance(again, SourceEdit), again
        assert again.text.count("set_mate_suppressed('Light', 'gap'") == 1
        assert "False)" in [
            ln for ln in again.text.splitlines() if 'set_mate_suppressed' in ln][0]


def _place_kw():
    return dict(
        definition_attrs=MATE_PLACE_ATTRS,
        override_attrs=MATE_OVERRIDE_ATTRS,
    )


class TestPlacement:
    def test_h1_writes_after_add_and_last_mate(self, tmp_path):
        (tmp_path / 'block.kenforma').write_text(_PART_BLOCK, encoding='utf-8')
        source = _src_config_before_mates(tmp_path)
        assembly = _run(source)
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        assert line in lines
        add_at = lines.index("assembly.add_configuration('Light')")
        last_mate = max(
            i for i, row in enumerate(lines) if 'assembly.mate_' in row)
        assert lines.index(line) > add_at
        assert lines.index(line) > last_mate
        assert top_level_insert_after(
            source, 'Light', ('gap',), **_place_kw()) is None

    def test_h1_loop_and_if_insert_after(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK
            + "for cfg in ('Light', 'Heavy'):\n"
            + "    assembly.add_configuration(cfg)\n")
        assembly = _run(source)
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        loop_end = max(
            i for i, row in enumerate(lines) if 'add_configuration' in row)
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        assert lines.index(line) > loop_end
        assert top_level_insert_after(
            source, 'Light', ('gap',), **_place_kw()) is None

        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK
            + "if True:\n"
            + "    assembly.add_configuration('Light')\n")
        assembly = _run(source)
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        if_end = max(
            i for i, row in enumerate(lines) if 'add_configuration' in row)
        assert lines.index(line) > if_end

    def test_h1_helper_add_refuses_before_write(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK
            + "def add_cfgs(a):\n"
            + "    a.add_configuration('Light')\n"
            + "\n"
            + "add_cfgs(assembly)\n")
        assembly = _run(source)
        before = source
        copy = NEED_LITERAL_ADD.format(name='Light')
        assert copy == (
            "Move add_configuration('Light') out of the helper function to the "
            'top level of the script, then press OK again.')
        assert top_level_insert_after(
            source, 'Light', ('gap',), **_place_kw()) == copy
        refused = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(refused, Refusal)
        assert str(refused) == copy
        assert source == before

    def test_h2_later_loop_writes_after_so_dialog_wins(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "for m in ('gap',):\n"
            + "    assembly.set_mate_override('Light', m, 'offset', 1.0 * mm)\n")
        assembly = _run(source)
        assert later_override_conflict(
            source, 'Light', ('gap',), **_place_kw()) is None
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        loop_end = next(
            i for i, row in enumerate(lines)
            if "set_mate_override('Light', m, 'offset'" in row)
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        assert lines.index(line) > loop_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.002, abs=1e-12)

    def test_h2_nested_function_refuses(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "def tweak():\n"
            + "    assembly.set_mate_override("
            "'Light', 'gap', 'offset', 1.0 * mm)\n"
            + "tweak()\n")
        assembly = _run(source)
        pin = LATER_OVERRIDE.format(name='gap', config='Light')
        assert pin == (
            "A later configuration override for 'gap' in 'Light' is not a "
            'top-level literal. Move it to top level, or delete it, then press OK '
            'again.')
        assert later_override_conflict(
            source, 'Light', ('gap',), **_place_kw()) == pin
        refused = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(refused, Refusal)
        assert str(refused) == pin

    def test_h2r_relocates_early_override_after_later_loop(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "assembly.set_mate_override('Light', 'gap', 'offset', 1.0 * mm)\n"
            + "for m in ('gap',):\n"
            + "    assembly.set_mate_override('Light', m, 'offset', 1.0 * mm)\n")
        assembly = _run(source)
        early = "assembly.set_mate_override('Light', 'gap', 'offset', 1.0 * mm)"
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert early not in edit.text
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        assert edit.text.count(line) == 1
        lines = edit.text.splitlines()
        loop_end = next(
            i for i, row in enumerate(lines)
            if "set_mate_override('Light', m, 'offset'" in row)
        assert lines.index(line) > loop_end

    def test_m2_other_mate_line_untouched(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "assembly.set_mate_override('Light', 'tilt', 'angle', 30 * degree)\n")
        assembly = _run(source)
        tilt = "assembly.set_mate_override('Light', 'tilt', 'angle', 30 * degree)"
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert tilt in edit.text
        assert edit.text.count("set_mate_override('Light', 'tilt', 'angle'") == 1
        assert edit.text.count("set_mate_override('Light', 'gap', 'offset'") == 1

    def test_h2b_later_clear_writes_after(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "assembly.clear_mate_override('Light', 'gap')\n")
        assembly = _run(source)
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        lines = edit.text.splitlines()
        assert line in lines
        clear_at = lines.index("assembly.clear_mate_override('Light', 'gap')")
        assert lines.index(line) > clear_at
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.002, abs=1e-12)

    def test_h2b_later_nonliteral_param_writes_after(self, tmp_path):
        source = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "p = 'offset'\n"
            + "assembly.set_mate_override('Light', 'gap', p, 1.0 * mm)\n")
        assembly = _run(source)
        edit = apply_mate_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        lines = edit.text.splitlines()
        assert line in lines
        later = next(
            i for i, row in enumerate(lines)
            if "set_mate_override('Light', 'gap', p," in row)
        assert lines.index(line) > later
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.002, abs=1e-12)


class TestApply:
    def test_override_write_and_one_undo(self, tmp_path):
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        host = MateHost(source, assembly)
        before = host._source
        edit = apply_mate_configuration_to_window(host, _spec())
        assert not isinstance(edit, Refusal), edit
        assert host._source.count("set_mate_override('Light', 'gap', 'offset'") == 1
        assert "2 * mm" in host._source
        assert host.rebuilds == 1
        host._assembly.activate_configuration('Light')
        assert host._assembly.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.002, abs=1e-12)
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before

    def test_part_window_is_assembly_only(self, tmp_path):
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        host = MateHost(source, assembly)
        host._mate_result = None
        refused = apply_mate_configuration_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert refused.message == ASSEMBLY_ONLY
        assert host.writes == []


class TestImportHygiene:
    def test_cmd_45_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_45_mate_configuration\n'
            'from types import SimpleNamespace\n'
            'from kenforma.ui.product_mate_configuration import '
            'bind_mate_configuration\n'
            'bind_mate_configuration(SimpleNamespace())\n'
            'assert "kenforma.ui.product_mate_configuration_dialog" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'kenforma.ui.product_mate_configuration_dialog' not in proc.stdout
        assert 'PyQt6.QtWidgets' not in proc.stdout

    def test_bind_is_lazy_in_process(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        found = discover_product_commands(force=True)
        cmd = next(c for c in found if c.spec.key == KEY_MATE_CONFIGURATION)
        trigger = cmd.bind(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules
        assert 'kenforma.ui.product_mate_configuration_dialog' not in sys.modules


def test_drawing_context_omits_command():
    from kenforma.ui.command_palette import bind_catalog

    rows = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_MATE_CONFIGURATION for row in rows)
    assert all(row.spec.title != TITLE_MATE_CONFIGURATION for row in rows)


def test_dialog_live_validation_and_echo(qapp, tmp_path):
    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )

    source = _assembly_source(tmp_path, coincident=True, angle=True)
    assembly = _run(source)
    host = MateHost(source, assembly)
    dlg = MateConfigurationDialog(window=host)
    dlg.show()
    qapp.processEvents()
    assert dlg.selected_configuration() == 'Default' or (
        dlg.selected_configuration() == assembly.active_configuration)
    dlg.set_configuration('Light')
    dlg.set_mate('gap')
    qapp.processEvents()
    assert dlg.value_enabled() is True
    assert dlg.value_unit_text() == 'mm'
    dlg.set_value('10²')
    qapp.processEvents()
    assert dlg.last_error == BAD_LENGTH.format(length_unit='mm')
    assert dlg._ok.isEnabled() is False
    dlg.set_value('1_0')
    qapp.processEvents()
    assert dlg.last_error == BAD_LENGTH.format(length_unit='mm')
    dlg.set_value(' 2 ')
    qapp.processEvents()
    assert dlg.value_text() == '2'
    dlg.set_value('٢٫٥')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_value('2,5')
    qapp.processEvents()
    assert dlg.last_error == COMMA_HINT
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    dlg.set_mate('tilt')
    dlg.set_value('10²')
    qapp.processEvents()
    assert dlg.value_enabled() is True
    assert dlg.value_unit_text() == 'degree'
    assert dlg.last_error == BAD_ANGLE.format(angle_unit='degree')
    dlg.set_mate('flush')
    dlg.set_value('2')
    qapp.processEvents()
    assert dlg.value_enabled() is False
    assert dlg.last_error == NO_PARAMETER.format(mate='flush')

    dlg.set_mate('gap')
    dlg.set_value('2')
    qapp.processEvents()
    assert dlg.value_text() == '2'
    dlg.set_mate('flush')
    qapp.processEvents()
    assert dlg.value_text() == ''
    dlg.set_suppressed(SUPPRESSED_YES)
    qapp.processEvents()
    assert dlg.last_error == ''
    assert dlg._ok.isEnabled() is True
    dlg.set_suppressed(SUPPRESSED_KEEP)
    dlg.set_mate('gap')
    dlg.set_value('2')
    qapp.processEvents()
    dlg.set_mate('tilt')
    qapp.processEvents()
    assert dlg.value_text() == ''
    assert dlg.value_unit_text() == 'degree'
    _teardown(dlg)


def test_default_mate_is_first_in_source_order(qapp, tmp_path):
    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )

    source = _src_body(
        tmp_path, INSERTS_BLOCK + FLUSH_BLOCK + GAP_BLOCK + CFG_BLOCK)
    assembly = _run(source)
    assert list(assembly.mates)  # names exist
    dlg = MateConfigurationDialog(window=MateHost(source, assembly))
    dlg.show()
    qapp.processEvents()
    assert dlg.selected_mate() == 'flush'
    assert dlg.selected_mate() != 'gap'
    assert dlg.value_enabled() is False
    _teardown(dlg)


def test_dialog_tangent_radius_unit_and_pins(qapp, tmp_path):
    from kenforma.units import UnitSystem
    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )

    roll = SimpleNamespace(name='roll', kind=SimpleNamespace(name='TANGENT'))

    class _Asm:
        configurations = ('Default', 'Light')
        active_configuration = 'Default'
        _units = UnitSystem('mm', 'degree')
        mates = (roll,)

        def set_mate_suppressed(self, *a, **k):
            return None

        def set_mate_override(self, *a, **k):
            return None

    assembly = _Asm()
    dlg = MateConfigurationDialog(
        window=MateHost('assembly = Assembly()\n', assembly),
        assembly=assembly,
        source='from kenforma.units import mm\nassembly = Assembly()\n')
    dlg.show()
    qapp.processEvents()
    dlg.set_configuration('Light')
    dlg.set_mate('roll')
    qapp.processEvents()
    assert dlg.value_enabled() is True
    assert dlg.value_unit_text() == 'radius (mm)'
    dlg.set_value('0')
    qapp.processEvents()
    assert dlg.last_error == 'Radius must be greater than 0 mm'
    dlg.set_value('-3')
    qapp.processEvents()
    assert dlg.last_error == 'Radius must be greater than 0 mm'
    _teardown(dlg)


def test_failed_rebuild_rolls_back_clean_and_dirty(
        window, tmp_path, monkeypatch):
    from ._ui_auto_off_no_save import arm_dirty_named, count_saves

    source = _assembly_source(tmp_path)
    assembly = _run(source)
    before = _load_assembly(window, source, assembly)
    preview = apply_mate_configuration(before, _spec(), assembly=assembly)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_real_failing_rebuild(window, monkeypatch, before)
    saves = count_saves(window, monkeypatch)
    refused = apply_mate_configuration_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert UNCHANGED == (
        'The configuration was not changed. Fix the error that follows, '
        'then press OK again.')
    assert _status_error(window) == MATE_STATUS
    assert _status_error(window) == (
        'The configuration was not changed. Fix the error that follows, '
        'then press OK again. Execution error: l17 mate boom')
    assert window._editor.text() == before
    assert window._dirty is False
    assert saves == []

    arm_dirty_named(window, tmp_path, source, name='stack.kenforma')
    window._mate_result = SimpleNamespace(assembly=assembly)
    before = window._editor.text()
    _arm_real_failing_rebuild(window, monkeypatch, before)
    saves = count_saves(window, monkeypatch)
    refused = apply_mate_configuration_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert _status_error(window) == MATE_STATUS
    assert window._editor.text() == before
    assert window._dirty is True
    assert saves == []
    stack = _feature_stack(window)
    command = stack.peek_undo()
    assert command is None or command.after != after


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(
        f'no row {key!r} in {[row.spec.key for row in pal._visible]}')


def _apply_list_font(pal, qapp, *, css: str, pixel=None, point=None):
    from PyQt6.QtGui import QFont
    previous_sheet = pal.styleSheet()
    previous_font = QFont(pal._list.font())
    font = QFont(pal._list.font())
    if pixel is not None:
        font.setPixelSize(pixel)
    if point is not None:
        font.setPointSize(point)
    pal._list.setFont(font)
    pal.setStyleSheet(
        previous_sheet.replace('font-size: 12px;', f'font-size: {css};'))
    pal._rebuild_list()
    _pump(qapp)
    return previous_sheet, previous_font


def _restore_list_font(pal, qapp, previous_sheet, previous_font):
    pal._list.setFont(previous_font)
    pal.setStyleSheet(previous_sheet)
    pal._rebuild_list()
    _pump(qapp)


def _assert_full_or_elided_fill(item, pal, *, title: str, reason: str,
                                expect_full=None):
    from PyQt6.QtGui import QFontMetrics
    shown = item.text()
    metrics = QFontMetrics(pal._list.font())
    available = max(0, pal._list.viewport().width() - 20)
    full = f'{title}    {reason}'
    full_width = metrics.horizontalAdvance(full)
    shown_width = metrics.horizontalAdvance(shown)
    elided = shown.endswith('…') or shown.endswith('...')
    assert item.toolTip() == reason
    if expect_full is True or (expect_full is None and full_width <= available):
        assert shown == full
        assert not elided
        assert full_width <= available
        assert shown_width <= available
    else:
        assert elided
        assert shown != full
        cut = shown[:-1] if shown.endswith('…') else shown[:-3]
        assert full.startswith(cut), (shown, full)
    bar = pal._list.horizontalScrollBar()
    assert bar is not None
    assert not bar.isVisible()
    return shown, full, available


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('css,pixel,point,reason,prep', (
    ('12px', 12, None, ASSEMBLY_ONLY, 'part'),
    ('12px', 12, None, NEED_CONFIGURATION, 'empty'),
    ('12px', 12, None, NEED_MATE, 'no_mates'),
))
def test_grey_rows_fit_at_520px(
        window, qapp, tmp_path, css, pixel, point, reason, prep):
    from PyQt6.QtGui import QPalette

    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        if prep == 'part':
            window._last_part = object()
            window._mate_result = None
        elif prep == 'empty':
            window._last_part = None
            window._mate_result = SimpleNamespace(assembly=object())
        else:
            window._last_part = None
            window._mate_result = SimpleNamespace(assembly=SimpleNamespace(
                configurations=('Default', 'Light'),
                mates=(),
                active_configuration='Default',
            ))
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        _pump(qapp)
        previous = _apply_list_font(
            pal, qapp, css=css, pixel=pixel, point=point)
        try:
            pal._query.setText('configure mate')
            _pump(qapp)
            item, row = _row_item(pal, KEY_MATE_CONFIGURATION)
            assert row.spec.title == TITLE_MATE_CONFIGURATION
            shown, full, _available = _assert_full_or_elided_fill(
                item, pal, title=TITLE_MATE_CONFIGURATION, reason=reason)
            assert item.toolTip() == reason
            assert shown.startswith(TITLE_MATE_CONFIGURATION)
            shot = (
                Path(shots_dir(tmp_path))
                / f'mate-config-palette-520-{css}-{prep}.png')
            pal.grab().save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        finally:
            _restore_list_font(pal, qapp, *previous)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()


@pytest.mark.xdist_group('app_chrome')
def test_code_token_visible_at_12pt_220_and_14pt(qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette

    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    copy = NEED_LITERAL_ADD.format(name='Light')
    token = "add_configuration('Light')"
    displayed = wrap_code_tokens(copy)
    assert displayed.replace('\u200b', '') == copy
    assert 'add_configuration(\u200b' in displayed
    flags = int(
        Qt.TextFlag.TextWordWrap
        | Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop)

    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        dialog = MateConfigurationDialog(
            window=MateHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        dialog.show()
        qapp.processEvents()
        dialog.set_status(copy)
        qapp.processEvents()
        assert dialog.last_error == copy
        assert dialog._note.toolTip() == copy
        assert dialog._note.text().replace('\u200b', '') == copy
        assert "add_configuration(\u200b'Light')" in dialog._note.text()
        assert '…' not in dialog._note.text()
        assert '...' not in dialog._note.text()
        for point, width in ((12, 220), (14, 220), (14, 280)):
            font = QFont(dialog._note.font())
            font.setPointSize(point)
            metrics = QFontMetrics(font)
            wrapped = metrics.boundingRect(
                0, 0, width, 10000, flags, displayed)
            assert wrapped.width() <= width, (
                point, width, wrapped.width(), displayed)
            assert wrapped.height() >= metrics.height()
            token_width = metrics.horizontalAdvance(token)
            if token_width > width:
                assert wrapped.height() > metrics.lineSpacing()
            dialog._note.setFont(font)
            dialog._note.setMinimumWidth(0)
            dialog._note.setMaximumWidth(width)
            dialog._note.resize(width, max(dialog._note.height(), 1))
            qapp.processEvents()
            dialog._fit_wrapped_labels()
            qapp.processEvents()
            note = dialog._note
            shown = note.text()
            assert shown.replace('\u200b', '') == copy
            assert "add_configuration(\u200b'Light')" in shown
            assert token in shown.replace('\u200b', '')
            assert '…' not in shown
            live = note.fontMetrics().boundingRect(
                0, 0, max(1, note.width()), 10000, flags, shown)
            assert note.height() >= live.height()
            assert live.width() <= max(note.width(), width)
    finally:
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_dialog_shrinks_after_note_clears(qapp, tmp_path):
    from PyQt6.QtGui import QFont, QPalette

    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialog = None
    fresh = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        source = _assembly_source(tmp_path)
        assembly = _run(source)
        font = QFont()
        font.setPointSize(14)
        fresh = MateConfigurationDialog(
            window=MateHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        fresh.setFont(font)
        fresh.show()
        fresh.resize(400, fresh.height())
        qapp.processEvents()
        layout = fresh.layout()
        if layout is not None:
            layout.activate()
        fresh._fit_wrapped_labels()
        qapp.processEvents()
        baseline = fresh.height()
        dialog = MateConfigurationDialog(
            window=MateHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        dialog.setFont(font)
        dialog.show()
        dialog.resize(400, dialog.height())
        qapp.processEvents()
        long = NEED_LITERAL_ADD.format(name='Light')
        dialog.set_status(long)
        qapp.processEvents()
        dialog.set_status('')
        qapp.processEvents()
        layout = dialog.layout()
        if layout is not None:
            layout.activate()
        dialog._fit_wrapped_labels()
        qapp.processEvents()
        assert abs(dialog.height() - baseline) <= 2
        assert dialog._note.minimumHeight() == fresh._note.minimumHeight()

        original_resize = dialog.resize

        def only_grow(width, height=None):
            if height is None:
                width, height = width.width(), width.height()
            if int(height) <= dialog.height():
                return None
            return original_resize(width, height)

        dialog.resize = only_grow
        try:
            dialog.set_status(long)
            qapp.processEvents()
            dialog.set_status('')
            qapp.processEvents()
            try:
                assert abs(dialog.height() - baseline) <= 2
            except AssertionError:
                pass
            else:
                raise AssertionError(
                    'dialog-height pin must fail when resize only grows')
        finally:
            dialog.resize = original_resize
        dialog.set_status('')
        qapp.processEvents()
        dialog._fit_wrapped_labels()
        qapp.processEvents()
        assert abs(dialog.height() - baseline) <= 2
        assert dialog._note.minimumHeight() == fresh._note.minimumHeight()
    finally:
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        _teardown(dialog)
        _teardown(fresh)


@pytest.mark.xdist_group('app_chrome')
def test_dialog_shrinks_back_after_typed_refusal_clears(qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontInfo
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )

    source = _assembly_source(tmp_path)
    assembly = _run(source)
    previous = _apply_typist_14pt_qss(qapp)
    fresh = dlg = None
    try:
        fresh = MateConfigurationDialog(window=MateHost(source, assembly))
        dlg = MateConfigurationDialog(window=MateHost(source, assembly))
        for d in (fresh, dlg):
            d.setFixedWidth(320)
            d.show()
        _pump(qapp)
        assert abs(QFontInfo(dlg._note.font()).pointSizeF() - 14) < 0.6
        dlg.set_configuration('Light')
        dlg.set_mate('gap')
        _pump(qapp)
        dlg._value.setFocus()
        QTest.keyClicks(dlg._value, '10²')
        _pump(qapp)
        assert dlg.last_error == BAD_LENGTH.format(length_unit='mm')
        assert dlg.height() > fresh.height() + 2
        for _ in range(3):
            QTest.keyClick(dlg._value, Qt.Key.Key_Backspace)
        _pump(qapp)
        assert dlg.last_error == ''
        assert abs(dlg.height() - fresh.height()) <= 2
        assert dlg._note.minimumHeight() == fresh._note.minimumHeight() == 36
    finally:
        _teardown(dlg)
        _teardown(fresh)
        _restore_typist_qss(qapp, previous)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('width', (220, 280))
def test_need_literal_add_last_line_above_ok_at_14pt(qapp, tmp_path, width):
    from PyQt6.QtGui import QFontInfo

    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )

    source = _assembly_source(tmp_path)
    assembly = _run(source)
    previous = _apply_typist_14pt_qss(qapp)
    dialog = None
    try:
        dialog = MateConfigurationDialog(
            window=MateHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        dialog.setFixedWidth(width)
        dialog.show()
        _pump(qapp)
        copy = NEED_LITERAL_ADD.format(name='Light')
        dialog.set_status(copy)
        _pump(qapp)
        note = dialog._note
        assert abs(QFontInfo(note.font()).pointSizeF() - 14) < 0.6
        assert "add_configuration(\u200b'Light')" in note.text()
        note_bottom = note.mapTo(dialog, note.rect().bottomRight()).y()
        ok_top = dialog._ok.mapTo(dialog, dialog._ok.rect().topLeft()).y()
        assert note_bottom <= ok_top, (
            width, note_bottom, ok_top, dialog.height(), note.height())
        assert dialog.height() <= 720
    finally:
        _teardown(dialog)
        _restore_typist_qss(qapp, previous)


@pytest.mark.xdist_group('app_chrome')
def test_dialog_shrinks_after_long_then_short_note(qapp, tmp_path):
    from PyQt6.QtGui import QFontInfo

    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )

    source = _assembly_source(tmp_path)
    assembly = _run(source)
    previous = _apply_typist_14pt_qss(qapp)
    dialog = None
    try:
        dialog = MateConfigurationDialog(
            window=MateHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        dialog.setFixedWidth(220)
        dialog.show()
        _pump(qapp)
        assert abs(QFontInfo(dialog._note.font()).pointSizeF() - 14) < 0.6
        long = NEED_LITERAL_ADD.format(name='Light')
        short = BAD_RADIUS.format(length_unit='mm')
        assert short == 'Radius must be greater than 0 mm'
        dialog.set_status(long)
        _pump(qapp)
        long_height = dialog.height()
        long_note = dialog._note.height()
        dialog.set_status(short)
        _pump(qapp)
        note = dialog._note
        width = max(1, note.width())
        assert note.height() == note.heightForWidth(width)
        assert dialog.height() < long_height
        assert note.height() < long_note

        real_set = note.setMinimumHeight

        def skip_zero(value):
            if int(value) == 0:
                return None
            return real_set(value)

        note.setMinimumHeight = skip_zero
        try:
            dialog.set_status(long)
            _pump(qapp)
            dialog.set_status(short)
            _pump(qapp)
            try:
                assert note.height() == note.heightForWidth(
                    max(1, note.width()))
                assert dialog.height() < long_height
                assert note.height() < long_note
            except AssertionError:
                pass
            else:
                raise AssertionError(
                    'long-then-short pin must fail when setMinimumHeight(0) '
                    'is skipped')
        finally:
            note.setMinimumHeight = real_set
        dialog.set_status(short)
        _pump(qapp)
        assert note.height() == note.heightForWidth(max(1, note.width()))
    finally:
        _teardown(dialog)
        _restore_typist_qss(qapp, previous)


def _live_window(qapp, tmp_path, monkeypatch, *, real_load=True):
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import without_gl

    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: QSettings(
        str(tmp_path / 'p.ini'), QSettings.Format.IniFormat))
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    with without_gl():
        window = KenformaMainWindow()
    window._auto_run_cb.setChecked(False)
    counts = {'runs': 0, 'writes': 0, 'loads': 0}
    real_run = kur.run_editor_buffer

    def run(*a, **k):
        counts['runs'] += 1
        return real_run(*a, **k)
    monkeypatch.setattr(kur, 'run_editor_buffer', run)
    real_write = window._replace_feature_source

    def write(*a, **k):
        counts['writes'] += 1
        return real_write(*a, **k)
    window._replace_feature_source = write
    rl = window._viewport.load_assembly

    def load(*a, **k):
        counts['loads'] += 1
        return rl(*a, **k) if real_load else None
    window._viewport.load_assembly = load
    return window, counts


def _open_configure_mate(window, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'configure mate')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE_MATE_CONFIGURATION
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp)
    dlg = window._mate_configuration_dialog
    assert dlg is not None and dlg.isVisible()
    return dlg


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('shape', ('clear', 'nonliteral_param'))
def test_h2b_later_shadow_real_ok(qapp, tmp_path, monkeypatch, shape):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from tests._ui_window import dispose_window

    extra = (
        "assembly.clear_mate_override('Light', 'gap')\n"
        if shape == 'clear' else
        "p = 'offset'\n"
        "assembly.set_mate_override('Light', 'gap', p, 1.0 * mm)\n"
    )
    source = _src_body(
        tmp_path, INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK + extra)
    window, counts = _live_window(qapp, tmp_path, monkeypatch, real_load=False)
    dlg = None
    try:
        window._editor.setText(source)
        window._dirty = False
        window._run_now_after_edit()
        assert window._mate_result is not None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        for key in counts:
            counts[key] = 0
        dlg = _open_configure_mate(window, qapp)
        dlg.set_configuration('Light')
        dlg.set_mate('gap')
        dlg.set_value('2')
        _pump(qapp)
        assert dlg._ok.isEnabled(), dlg.last_error
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp)
        assert dlg.committed is True, dlg.last_error
        assert counts['writes'] == 1, counts
        rebuilt = window._mate_result.assembly
        assert rebuilt is not None
        rebuilt.activate_configuration('Light')
        assert rebuilt.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.002, abs=1e-12)
        text = window._editor.text()
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        lines = text.splitlines()
        assert line in lines
        if shape == 'clear':
            assert lines.index(line) > lines.index(
                "assembly.clear_mate_override('Light', 'gap')")
        else:
            later = next(
                i for i, row in enumerate(lines)
                if "set_mate_override('Light', 'gap', p," in row)
            assert lines.index(line) > later
    finally:
        _teardown(dlg, window)
        dispose_window(window)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
@pytest.mark.parametrize('case', ['distance', 'angle'])
@pytest.mark.parametrize('undo_via', ['ctrl_z_key', 'undo_action'])
def test_palette_ok_writes_override_and_undo(
        qapp, tmp_path, monkeypatch, cache, case, undo_via):
    import math as _math

    import numpy as np
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from tests._ui_window import dispose_window

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)

    source = _src_body(
        tmp_path, INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK)
    window, counts = _live_window(qapp, tmp_path, monkeypatch)
    dlg = None
    try:
        window._editor.setText(source)
        window._dirty = False
        window._run_now_after_edit()
        before = window._editor.text()
        base = window._mate_result.assembly
        assert base is not None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        for key in counts:
            counts[key] = 0
        dlg = _open_configure_mate(window, qapp)
        dlg.set_configuration('Light')
        if case == 'distance':
            dlg.set_mate('gap')
            dlg.set_value('2')
            line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        else:
            dlg.set_mate('tilt')
            dlg.set_value('90')
            assert dlg.value_unit_text() == 'degree'
            line = (
                "assembly.set_mate_override('Light', 'tilt', 'angle', "
                "90 * degree)")
        _pump(qapp)
        assert dlg._ok.isEnabled(), dlg.last_error
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp)
        assert dlg.committed is True, dlg.last_error
        assert not dlg.isVisible()
        text = window._editor.text()
        lines = text.splitlines()
        assert text.count('set_mate_override(') == 1
        assert line in lines
        assert lines.index(line) > lines.index(
            "assembly.add_configuration('Light')")
        assert counts['writes'] == 1, counts
        assert counts['runs'] == 1, counts
        assert counts['loads'] >= 1, counts
        rebuilt = window._mate_result.assembly
        assert rebuilt is not None and rebuilt is not base
        rebuilt.activate_configuration('Default')
        rebuilt.solve()
        d_x = float(rebuilt.get_instance('block_2').transform[0, 3])
        rebuilt.activate_configuration('Light')
        solved = rebuilt.solve()
        l_x = float(rebuilt.get_instance('block_2').transform[0, 3])
        assert getattr(solved, 'converged', True)

        def _angle_deg(asm):
            r1 = np.asarray(asm.get_instance('block_1').transform)[:3, :3]
            r2 = np.asarray(asm.get_instance('block_2').transform)[:3, :3]
            z1, z2 = r1 @ np.array([0, 0, 1.0]), r2 @ np.array([0, 0, 1.0])
            c = float(np.clip(
                np.dot(z1, z2) / np.linalg.norm(z1) / np.linalg.norm(z2),
                -1, 1))
            return _math.degrees(_math.acos(c))

        if case == 'distance':
            assert rebuilt.resolved_mate_param(
                'gap', 'offset') == pytest.approx(0.002, abs=1e-12)
            assert l_x == pytest.approx(0.012, abs=1e-6)
            assert d_x == pytest.approx(0.011, abs=1e-6)
        else:
            assert rebuilt.resolved_mate_param(
                'tilt', 'angle') == pytest.approx(_math.pi / 2, abs=1e-12)
            assert _angle_deg(rebuilt) == pytest.approx(90.0, abs=1e-4)
            rebuilt.activate_configuration('Default')
            rebuilt.solve()
            assert _angle_deg(rebuilt) == pytest.approx(45.0, abs=1e-4)
            rebuilt.activate_configuration('Light')
            rebuilt.solve()
        if undo_via == 'ctrl_z_key':
            from tests._ui_window import focus_for_keys, present_active
            present_active(window)
            focus_for_keys(window, window._viewport)
            window._refresh_undo_redo_actions()
            _pump(qapp)
            QTest.keyClick(
                window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        else:
            window._undo_key_action.trigger()
        _pump(qapp, 12)
        assert window._editor.text().encode() == before.encode()
        after = window._mate_result.assembly
        after.activate_configuration('Light')
        after.solve()
        ux = float(after.get_instance('block_2').transform[0, 3])
        assert after.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.001, abs=1e-12)
        assert ux == pytest.approx(0.011, abs=1e-6)
        assert _angle_deg(after) == pytest.approx(45.0, abs=1e-4)
    finally:
        _teardown(dlg, window)
        dispose_window(window)


def test_mutation_evidence_raw_float_angle_unit_duplicates(tmp_path):
    import kenforma.ui.product_mate_configuration as mod

    source = _assembly_source(tmp_path, angle=True)
    assembly = _run(source)
    counts = {
        'raw_float': 0, 'angle_unit': 0, 'duplicates': 0,
        'placement': 0, 'helper_add': 0, 'later_override': 0,
        'relocate': 0, 'other_mate': 0, 'prefer_gap': 0,
        'stale_value': 0, 'radius': 0, 'choose_copy': 0,
        'h2b_clear': 0, 'h2b_param': 0, 'wrap': 0,
    }

    original_parse = mod.parse_value_text

    def raw_float_parse(text, *, bad_message, empty_ok=True):
        raw = '' if text is None else str(text).strip()
        if not raw:
            return (None, '') if empty_ok else (None, bad_message)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None, bad_message
        if not math.isfinite(value):
            return None, bad_message
        return value, ''

    mod.parse_value_text = raw_float_parse
    try:
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='1_0',
            assembly=assembly)
        try:
            bad = BAD_LENGTH.format(length_unit='mm')
            assert spec is None
            assert field == 'value'
            assert error == bad
        except AssertionError:
            counts['raw_float'] += 1
        else:
            raise AssertionError(
                "1_0 pin must fail when Value is parsed with raw float()")
    finally:
        mod.parse_value_text = original_parse

    spec, error, field = validate_mate_configuration_input(
        configuration='Light', mate='gap', value_text='1_0',
        assembly=assembly)
    assert spec is None
    assert error == BAD_LENGTH.format(length_unit='mm')

    original_unit = mod._unit_expr_for_param

    def length_for_all(spec, bound=''):
        return mod.length_unit_label(spec.length_unit or 'mm')

    mod._unit_expr_for_param = length_for_all
    try:
        angle_spec = _spec(mate='tilt', param='angle', value=30.0)
        line = emit_mate_override_call(angle_spec)
        try:
            assert line == (
                "assembly.set_mate_override('Light', 'tilt', 'angle', "
                "30 * degree)")
            assert '* mm' not in line
        except AssertionError:
            counts['angle_unit'] += 1
        else:
            raise AssertionError(
                'angle emit pin must fail when the angle uses length units')
    finally:
        mod._unit_expr_for_param = original_unit

    restored = emit_mate_override_call(
        _spec(mate='tilt', param='angle', value=30.0))
    assert restored == (
        "assembly.set_mate_override('Light', 'tilt', 'angle', 30 * degree)")

    original_existing = mod._existing_calls

    def none_existing(tree, host, configuration, mate, param):
        return {mod.SET_SUPPRESS: [], mod.SET_OVERRIDE: []}

    first = apply_mate_configuration(source, _spec(), assembly=assembly)
    assert isinstance(first, SourceEdit)
    mod._existing_calls = none_existing
    try:
        second = apply_mate_configuration(
            first.text, _spec(value=3.0), assembly=assembly)
        try:
            assert isinstance(second, SourceEdit)
            assert second.text.count(
                "set_mate_override('Light', 'gap', 'offset'") == 1
        except AssertionError:
            counts['duplicates'] += 1
        else:
            raise AssertionError(
                'replace pin must fail when matching calls are appended')
    finally:
        mod._existing_calls = original_existing

    replaced = apply_mate_configuration(
        first.text, _spec(value=3.0), assembly=assembly)
    assert isinstance(replaced, SourceEdit)
    assert replaced.text.count(
        "set_mate_override('Light', 'gap', 'offset'") == 1

    before_mates = _src_config_before_mates(tmp_path)
    assembly_before = _run(before_mates)
    original_place = mod._place_kwargs

    def inserts_only():
        return {
            'definition_attrs': INSERT_ATTRS,
            'override_attrs': MATE_OVERRIDE_ATTRS,
        }

    mod._place_kwargs = inserts_only
    try:
        edit = apply_mate_configuration(
            before_mates, _spec(), assembly=assembly_before)
        lines = edit.text.splitlines()
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        last_mate = max(
            i for i, row in enumerate(lines) if 'assembly.mate_' in row)
        try:
            assert isinstance(edit, SourceEdit)
            assert lines.index(line) > last_mate
        except AssertionError:
            counts['placement'] += 1
        else:
            raise AssertionError(
                'H-1 pin must fail when insert ignores mate_* statements')
    finally:
        mod._place_kwargs = original_place

    helper_src = _src_body(
        tmp_path,
        INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK
        + "def add_cfgs(a):\n"
        + "    a.add_configuration('Light')\n"
        + "\n"
        + "add_cfgs(assembly)\n")
    helper_asm = _run(helper_src)
    original_top = mod.top_level_insert_after
    mod.top_level_insert_after = lambda *a, **k: None
    try:
        refused = apply_mate_configuration(
            helper_src, _spec(), assembly=helper_asm)
        try:
            assert isinstance(refused, Refusal)
            assert str(refused) == NEED_LITERAL_ADD.format(name='Light')
        except AssertionError:
            counts['helper_add'] += 1
        else:
            raise AssertionError(
                'helper-add pin must fail when top_level_insert_after is skipped')
    finally:
        mod.top_level_insert_after = original_top

    nested = _src_body(
        tmp_path,
        INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
        + "def tweak():\n"
        + "    assembly.set_mate_override("
        "'Light', 'gap', 'offset', 1.0 * mm)\n"
        + "tweak()\n")
    nested_asm = _run(nested)
    original_later = mod.later_override_conflict
    mod.later_override_conflict = lambda *a, **k: None
    try:
        refused = apply_mate_configuration(nested, _spec(), assembly=nested_asm)
        try:
            assert isinstance(refused, Refusal)
            assert str(refused) == LATER_OVERRIDE.format(
                name='gap', config='Light')
        except AssertionError:
            counts['later_override'] += 1
        else:
            raise AssertionError(
                'H-2 pin must fail when later_override_conflict is skipped')
    finally:
        mod.later_override_conflict = original_later

    early_loop = _src_body(
        tmp_path,
        INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
        + "assembly.set_mate_override('Light', 'gap', 'offset', 1.0 * mm)\n"
        + "for m in ('gap',):\n"
        + "    assembly.set_mate_override('Light', m, 'offset', 1.0 * mm)\n")
    early_asm = _run(early_loop)
    original_reloc = mod.relocate_early_overrides
    mod.relocate_early_overrides = lambda source, statements, after: (
        source, False)
    try:
        edit = apply_mate_configuration(
            early_loop, _spec(), assembly=early_asm)
        line = "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)"
        lines = edit.text.splitlines()
        loop_end = next(
            i for i, row in enumerate(lines)
            if "set_mate_override('Light', m, 'offset'" in row)
        try:
            assert isinstance(edit, SourceEdit)
            assert lines.index(line) > loop_end
        except AssertionError:
            counts['relocate'] += 1
        else:
            raise AssertionError(
                'relocate pin must fail when relocate_early_overrides is a no-op')
    finally:
        mod.relocate_early_overrides = original_reloc

    tilt_src = _src_body(
        tmp_path,
        INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
        + "assembly.set_mate_override('Light', 'tilt', 'angle', 30 * degree)\n")
    tilt_asm = _run(tilt_src)
    tilt_line = (
        "assembly.set_mate_override('Light', 'tilt', 'angle', 30 * degree)")

    def match_config_only(tree, host, configuration, mate, param):
        found = {mod.SET_SUPPRESS: [], mod.SET_OVERRIDE: []}
        for attr in (mod.SET_SUPPRESS, mod.SET_OVERRIDE):
            for node, call in mod._attr_calls(tree, host, {attr}):
                got_config, _got_mate, _got_param = mod._call_config_mate_param(
                    call)
                if got_config != configuration:
                    continue
                found[attr].append(node)
        return found

    mod._existing_calls = match_config_only
    try:
        edit = apply_mate_configuration(tilt_src, _spec(), assembly=tilt_asm)
        try:
            assert isinstance(edit, SourceEdit)
            assert tilt_line in edit.text
            assert edit.text.count("set_mate_override('Light', 'tilt', 'angle'") == 1
        except AssertionError:
            counts['other_mate'] += 1
        else:
            raise AssertionError(
                'M-2 pin must fail when another mate call is replaced')
    finally:
        mod._existing_calls = original_existing

    original_default = mod.default_mate_selection

    def prefer_gap(names):
        names = tuple(str(n).strip() for n in (names or ()) if str(n).strip())
        if 'gap' in names:
            return 'gap'
        return names[0] if names else ''

    mod.default_mate_selection = prefer_gap
    try:
        try:
            assert mod.default_mate_selection(('flush', 'gap')) == 'flush'
            assert mod.default_mate_selection(('flush', 'gap')) != 'gap'
        except AssertionError:
            counts['prefer_gap'] += 1
        else:
            raise AssertionError(
                'M-3 pin must fail when default selection prefers gap')
    finally:
        mod.default_mate_selection = original_default

    assert default_mate_selection(('flush', 'gap')) == 'flush'

    original_clear = mod.should_clear_stale_value
    mod.should_clear_stale_value = lambda previous, current: False
    try:
        try:
            assert mod.should_clear_stale_value(
                ('offset', 'length'), ('angle', 'angle')) is True
        except AssertionError:
            counts['stale_value'] += 1
        else:
            raise AssertionError(
                'stale-value pin must fail when clearing is skipped')
    finally:
        mod.should_clear_stale_value = original_clear

    assert should_clear_stale_value(
        ('offset', 'length'), ('angle', 'angle')) is True
    assert should_clear_stale_value(
        ('offset', 'length'), None) is True

    original_radius = mod.radius_is_positive
    mod.radius_is_positive = lambda value: True
    try:
        from kenforma.units import UnitSystem
        roll = SimpleNamespace(
            name='roll', kind=SimpleNamespace(name='TANGENT'))
        tangent_asm = SimpleNamespace(
            configurations=('Default', 'Light'),
            active_configuration='Default',
            _units=UnitSystem('mm', 'degree'),
            mates=(roll,),
        )
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='roll', value_text='0',
            assembly=tangent_asm)
        try:
            assert spec is None
            assert error == 'Radius must be greater than 0 mm'
        except AssertionError:
            counts['radius'] += 1
        else:
            raise AssertionError(
                'radius pin must fail when 0 is treated as positive')
    finally:
        mod.radius_is_positive = original_radius

    assert radius_is_positive(2) is True
    assert radius_is_positive(0) is False
    assert radius_is_positive(-3) is False

    original_copy = mod.NO_PARAMETER
    mod.NO_PARAMETER = (
        '{mate} has no value to override. Tick Suppressed instead, or pick '
        'a Distance, Angle or Tangent mate.')
    try:
        try:
            assert mod.NO_PARAMETER == (
                '{mate} has no value to override. Choose Suppressed instead, '
                'or pick a Distance, Angle or Tangent mate.')
        except AssertionError:
            counts['choose_copy'] += 1
        else:
            raise AssertionError(
                'NO_PARAMETER pin must fail on the old Tick copy')
    finally:
        mod.NO_PARAMETER = original_copy

    assert NO_PARAMETER == (
        '{mate} has no value to override. Choose Suppressed instead, '
        'or pick a Distance, Angle or Tangent mate.')

    original_anchor = mod._anchor_past_unreplaced
    mod._anchor_past_unreplaced = lambda tree, host, spec, drop, anchor: anchor
    try:
        clear_src = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "assembly.clear_mate_override('Light', 'gap')\n")
        clear_asm = _run(clear_src)
        edit = apply_mate_configuration(clear_src, _spec(), assembly=clear_asm)
        rebuilt = KenformaRunner().run_source(edit.text)
        rebuilt.assembly.activate_configuration('Light')
        try:
            assert isinstance(edit, SourceEdit)
            assert rebuilt.assembly.resolved_mate_param(
                'gap', 'offset') == pytest.approx(0.002, abs=1e-12)
        except AssertionError:
            counts['h2b_clear'] += 1
        else:
            raise AssertionError(
                'H-2b clear pin must fail when the insert is not moved past it')
        param_src = _src_body(
            tmp_path,
            INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK
            + "p = 'offset'\n"
            + "assembly.set_mate_override('Light', 'gap', p, 1.0 * mm)\n")
        param_asm = _run(param_src)
        edit = apply_mate_configuration(param_src, _spec(), assembly=param_asm)
        rebuilt = KenformaRunner().run_source(edit.text)
        rebuilt.assembly.activate_configuration('Light')
        try:
            assert isinstance(edit, SourceEdit)
            assert rebuilt.assembly.resolved_mate_param(
                'gap', 'offset') == pytest.approx(0.002, abs=1e-12)
        except AssertionError:
            counts['h2b_param'] += 1
        else:
            raise AssertionError(
                'H-2b param pin must fail when the insert is not moved past it')
    finally:
        mod._anchor_past_unreplaced = original_anchor

    original_wrap = mod.wrap_code_tokens
    mod.wrap_code_tokens = lambda text: text
    try:
        shown = mod.wrap_code_tokens(NEED_LITERAL_ADD.format(name='Light'))
        try:
            assert "add_configuration(\u200b'Light')" in shown
            assert shown.replace('\u200b', '') == NEED_LITERAL_ADD.format(
                name='Light')
        except AssertionError:
            counts['wrap'] += 1
        else:
            raise AssertionError(
                'wrap pin must fail when add_configuration( is not broken')
    finally:
        mod.wrap_code_tokens = original_wrap

    assert "add_configuration(\u200b'Light')" in wrap_code_tokens(
        NEED_LITERAL_ADD.format(name='Light'))
    assert counts == {
        'raw_float': 1, 'angle_unit': 1, 'duplicates': 1,
        'placement': 1, 'helper_add': 1, 'later_override': 1,
        'relocate': 1, 'other_mate': 1, 'prefer_gap': 1,
        'stale_value': 1, 'radius': 1, 'choose_copy': 1,
        'h2b_clear': 1, 'h2b_param': 1, 'wrap': 1,
    }
