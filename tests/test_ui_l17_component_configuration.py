"""
tests/test_ui_l17_component_configuration.py
===========================================
Ctrl+K Configure Component… — discovery, emit, dialog, rebuild seam.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots land under ``tmp_path``.
Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.configuration_emit import (
    LATER_OVERRIDE,
    MATE_DEFINITION_ATTRS,
    MATE_OVERRIDE_ATTRS,
    NEED_LITERAL_ADD,
    insert_after_line,
    later_override_conflict,
    relocate_early_overrides,
    top_level_insert_after,
)
from kenforma.ui.product_component_configuration import (
    ASSEMBLY_ONLY,
    COMPONENT_CONFIGURATION_KEYWORDS,
    INSTANCE_NOT_FOUND,
    KEEP,
    KEY_COMPONENT_CONFIGURATION,
    LATER_OVERRIDE_REOPEN,
    NEED_CONFIGURATION,
    NEED_INSTANCE,
    NEED_LITERAL_ADD_REOPEN,
    NOT_SUPPRESSED_LABEL,
    NOTHING_TO_WRITE,
    PART_CONFIG_UNKNOWN,
    SUPPRESS_ATTR,
    SUPPRESSED_LABEL,
    TITLE_COMPONENT_CONFIGURATION,
    UNCHANGED,
    UNSAVED_ASSEMBLY,
    ComponentConfigurationSpec,
    apply_component_configuration,
    apply_component_configuration_to_window,
    bind_component_configuration,
    component_configuration_command_enabled,
    component_configuration_disabled_reason,
    emit_component_configuration_calls,
    preflight_component_configuration,
    validate_component_configuration_input,
    wrap_code_tokens,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_component_configuration_dialog'
RUNNER_SEAM_ERROR = 'Execution error: l17 component boom'
FAILED_STATUS = (
    'The configuration was not changed: Execution error: l17 component boom. '
    'The edit was rolled back. Close this dialog, then reopen Configure '
    'Component…'
)

_BRACKET_PART = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='bracket',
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
part.add_configuration('Thin')
part.configure('Thin', overrides={'Pad': {'depth': 4.0 * mm}})
"""


def _assembly_source(base_path: Path) -> str:
    return f"""\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

asm = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
    base_path={str(base_path)!r},
)
bracket = asm.insert('bracket.kenforma', name='bracket')
bracket.fixed()
pin = asm.insert('bracket.kenforma', name='pin')
asm.add_configuration('Light')
"""


def _write_bracket(tmp_path: Path) -> Path:
    path = tmp_path / 'bracket.kenforma'
    path.write_text(_BRACKET_PART, encoding='utf-8')
    return path


def _run_assembly(tmp_path: Path, source: str | None = None):
    _write_bracket(tmp_path)
    text = source if source is not None else _assembly_source(tmp_path)
    result = KenformaRunner().run_source(text)
    assert result.success and result.assembly is not None, list(
        result.errors or [])
    return result.assembly, text


def _spec(**kwargs) -> ComponentConfigurationSpec:
    values = dict(
        configuration='Light', instance='bracket',
        part_configuration='Thin', suppressed=True,
    )
    values.update(kwargs)
    return ComponentConfigurationSpec(**values)


def _ok_result(*, assembly=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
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


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


class AssemblyHost:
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
        self._mate_result = SimpleNamespace(
            assembly=assembly, success=True, part=None, errors=[])
        self._dirty = False
        self._last_part = None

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
        self._assembly, _ = _run_assembly(Path('.'), self._source)
        self._mate_result = SimpleNamespace(
            assembly=self._assembly, success=True, part=None, errors=[])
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

    settings_file = tmp_path / 'l17-component-configuration.ini'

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
    window._mate_result = _ok_result(assembly=assembly)
    window._last_part = None
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _real(window, monkeypatch) -> None:
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda src, **k: KenformaRunner().run_source(src))


def _arm_failing_runner(monkeypatch, before: str, assembly=None) -> None:
    def fake_run(src, **kwargs):
        if src != before:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return _ok_result(assembly=assembly)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)


def _feature_stack(window):
    getter = getattr(window, '_feature_source_undo', None)
    marked = getter() if callable(getter) else None
    if callable(getattr(marked, 'peek_redo', None)):
        return marked
    return getattr(window, '_source_undo', None)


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


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_COMPONENT_CONFIGURATION == 'component_configuration'
        assert TITLE_COMPONENT_CONFIGURATION == 'Configure Component…'
        assert COMPONENT_CONFIGURATION_KEYWORDS == (
            'component configuration',
            'configure component',
            'instance configuration',
            'suppress instance',
            'configuration',
        )
        assert ASSEMBLY_ONLY == (
            'Configure Component works on an assembly. '
            'Open an assembly document first.')
        assert NEED_CONFIGURATION == (
            'Add a configuration first: right-click in the Configurations '
            'dock and choose Add….')
        assert NEED_INSTANCE == 'Insert a part first, then configure it.'
        assert UNSAVED_ASSEMBLY == (
            'Save the assembly first, then configure a component.')
        assert INSTANCE_NOT_FOUND == (
            'No instance is named {name!r}. Pick one from the list.')
        assert INSTANCE_NOT_FOUND.format(name='missing') == (
            "No instance is named 'missing'. Pick one from the list.")
        assert NOTHING_TO_WRITE == (
            'Pick a part configuration or choose Thin or Suppressed, '
            'then press OK.')
        assert UNCHANGED == (
            'The configuration was not changed: {error}. The edit was '
            'rolled back. Close this dialog, then reopen Configure Component…')
        assert PART_CONFIG_UNKNOWN == (
            "{instance}'s part has no configuration named {name}. "
            'Pick one from the list.')
        assert NEED_LITERAL_ADD == (
            'Move add_configuration({name!r}) out of the helper function to the '
            'top level of the script, then press OK again.')
        assert NEED_LITERAL_ADD.format(name='Light') == (
            "Move add_configuration('Light') out of the helper function to the "
            'top level of the script, then press OK again.')
        shown = wrap_code_tokens(NEED_LITERAL_ADD.format(name='Light'))
        assert shown.replace('\u200b', '') == NEED_LITERAL_ADD.format(
            name='Light')
        assert "add_configuration(\u200b'Light')" in shown
        assert LATER_OVERRIDE == (
            'A later configuration override for {name!r} in {config!r} is not a '
            'top-level literal. Move it to top level, or delete it, then press OK '
            'again.')
        assert KEEP == '(keep)'
        assert SUPPRESSED_LABEL == 'Suppressed'
        assert NOT_SUPPRESSED_LABEL == 'Not suppressed'


class TestDiscovery:
    def test_exactly_one_component_configuration_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [
            cmd for cmd in found if cmd.spec.key == 'component_configuration']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.key == KEY_COMPONENT_CONFIGURATION
        assert cmd.spec.title == TITLE_COMPONENT_CONFIGURATION
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == COMPONENT_CONFIGURATION_KEYWORDS
        assert cmd.spec.enabled is component_configuration_command_enabled
        assert cmd.disabled_reason is component_configuration_disabled_reason
        assert cmd.origin.endswith('.cmd_44_component_configuration')


class TestGreyRows:
    def test_assembly_part_drawing_reasons(self):
        ready_asm = SimpleNamespace(
            configurations=('Default', 'Light'),
            instances=(SimpleNamespace(name='bracket'),),
            active_configuration='Default',
        )
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=ready_asm),
            _last_part=None,
        )
        empty_instances = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=SimpleNamespace(
                configurations=('Default', 'Light'),
                instances=(),
                active_configuration='Default',
            )),
            _last_part=None,
            _file_path='/tmp/stack.kenforma',
        )
        unsaved_empty = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=SimpleNamespace(
                configurations=('Default', 'Light'),
                instances=(),
                active_configuration='Default',
            )),
            _last_part=None,
        )
        empty_configs = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=SimpleNamespace(
                configurations=(),
                instances=(SimpleNamespace(name='bracket'),),
                active_configuration='Default',
            )),
            _last_part=None,
        )
        part = SimpleNamespace(_last_part=object(), _mate_result=None)
        assert component_configuration_disabled_reason(None) == ASSEMBLY_ONLY
        assert component_configuration_command_enabled(None) is False
        assert component_configuration_disabled_reason(part) == ASSEMBLY_ONLY
        assert component_configuration_command_enabled(part) is False
        assert component_configuration_disabled_reason(empty_instances) == (
            NEED_INSTANCE)
        assert component_configuration_disabled_reason(unsaved_empty) == (
            UNSAVED_ASSEMBLY)
        assert component_configuration_disabled_reason(unsaved_empty) == (
            'Save the assembly first, then configure a component.')
        assert component_configuration_disabled_reason(empty_configs) == (
            NEED_CONFIGURATION)
        assert component_configuration_disabled_reason(assembly) == ''
        assert component_configuration_command_enabled(assembly) is True
        found = discover_product_commands()
        cmd = next(c for c in found if c.spec.key == KEY_COMPONENT_CONFIGURATION)
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, empty_instances) is True
        assert spec_should_grey(cmd.spec, unsaved_empty) is True
        assert spec_should_grey(cmd.spec, empty_configs) is True
        assert spec_should_grey(cmd.spec, assembly) is False


class TestEmit:
    def test_both_statements_and_keep_suppress(self, tmp_path):
        both = emit_component_configuration_calls(_spec())
        assert both == [
            "asm.set_component_configuration('Light', 'bracket', 'Thin')",
            "asm.set_configuration_suppressed('Light', 'bracket', True)",
        ]
        keep = emit_component_configuration_calls(_spec(suppressed=None))
        assert keep == [
            "asm.set_component_configuration('Light', 'bracket', 'Thin')",
        ]
        assert KEEP not in keep[0]
        empty = emit_component_configuration_calls(_spec(
            part_configuration=None, suppressed=None))
        assert empty == []
        kept = emit_component_configuration_calls(_spec(
            part_configuration=KEEP, suppressed=True))
        assert kept == [
            "asm.set_configuration_suppressed('Light', 'bracket', True)",
        ]
        assert KEEP not in ''.join(kept)

    def test_writes_after_add_and_replaces_existing(self, tmp_path):
        assembly, source = _run_assembly(tmp_path)
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert edit.summary == 'Configured bracket in Light'
        light = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        suppress = "asm.set_configuration_suppressed('Light', 'bracket', True)"
        assert light in edit.text
        assert suppress in edit.text
        add_at = edit.text.splitlines().index("asm.add_configuration('Light')")
        comp_at = edit.text.splitlines().index(light)
        assert comp_at == add_at + 2
        assert edit.text.splitlines().index(suppress) == comp_at + 1

        again = apply_component_configuration(
            edit.text, _spec(part_configuration='Default', suppressed=False),
            assembly=assembly)
        assert isinstance(again, SourceEdit), again
        assert again.text.count("asm.set_component_configuration(") == 1
        assert again.text.count("asm.set_configuration_suppressed(") == 1
        assert "asm.set_component_configuration('Light', 'bracket', 'Default')" in (
            again.text)
        assert "asm.set_configuration_suppressed('Light', 'bracket', False)" in (
            again.text)

        keep_suppress = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(keep_suppress, SourceEdit), keep_suppress
        assert light in keep_suppress.text
        assert SUPPRESS_ATTR not in keep_suppress.text

    def test_default_inserts_after_last_instance(self, tmp_path):
        assembly, source = _run_assembly(tmp_path)
        edit = apply_component_configuration(
            source,
            _spec(configuration='Default', suppressed=None),
            assembly=assembly,
        )
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        last_insert = max(
            i for i, line in enumerate(lines) if 'asm.insert(' in line)
        last_add = max(
            i for i, line in enumerate(lines) if 'add_configuration' in line)
        call = "asm.set_component_configuration('Default', 'bracket', 'Thin')"
        assert lines.index(call) > last_insert
        assert lines.index(call) > last_add

    def test_other_instance_call_left_untouched(self, tmp_path):
        assembly, source = _run_assembly(tmp_path)
        source = source + (
            "asm.set_component_configuration('Light', 'pin', 'Default')\n")
        assembly, source = _run_assembly(tmp_path, source)
        pin_line = "asm.set_component_configuration('Light', 'pin', 'Default')"
        assert pin_line in source
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert pin_line in edit.text
        assert edit.text.count(pin_line) == 1
        assert edit.text.count("asm.set_component_configuration(") == 2
        assert "asm.set_component_configuration('Light', 'bracket', 'Thin')" in (
            edit.text)
        pin_at = edit.text.splitlines().index(pin_line)
        bracket_at = edit.text.splitlines().index(
            "asm.set_component_configuration('Light', 'bracket', 'Thin')")
        assert pin_at != bracket_at

    def test_h1_placement_three_cases(self, tmp_path):
        _write_bracket(tmp_path)
        head = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
        )
        before_inserts = (
            head
            + "asm.add_configuration('Light')\n"
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "pin = asm.insert('bracket.kenforma', name='pin')\n"
        )
        loop_built = (
            head
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "pin = asm.insert('bracket.kenforma', name='pin')\n"
            + "for cfg in ('Light', 'Heavy'):\n"
            + "    asm.add_configuration(cfg)\n"
        )
        normal = _assembly_source(tmp_path)

        assembly, source = _run_assembly(tmp_path, before_inserts)
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        last_insert = max(
            i for i, line in enumerate(lines) if 'asm.insert(' in line)
        add_at = lines.index("asm.add_configuration('Light')")
        comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(comp) > last_insert
        assert lines.index(comp) > add_at
        assert top_level_insert_after(source, 'Light', ('bracket',)) is None

        assembly, source = _run_assembly(tmp_path, loop_built)
        edit = apply_component_configuration(
            source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert top_level_insert_after(source, 'Light', ('bracket',)) is None
        lines = edit.text.splitlines()
        loop_end = max(
            i for i, line in enumerate(lines) if 'add_configuration' in line)
        comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(comp) > loop_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None, list(
            rebuilt.errors or [])
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

        assembly, source = _run_assembly(tmp_path, normal)
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        add_at = lines.index("asm.add_configuration('Light')")
        last_insert = max(
            i for i, line in enumerate(lines) if 'asm.insert(' in line)
        comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(comp) > add_at
        assert lines.index(comp) > last_insert
        assert top_level_insert_after(source, 'Light', ('bracket',)) is None

    def test_h2_later_loop_writes_after_so_dialog_wins(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "asm.add_configuration('Light')\n"
            "for i in ('bracket',):\n"
            "    asm.set_component_configuration('Light', i, 'Default')\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        assert later_override_conflict(source, 'Light', ('bracket',)) is None
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        loop_at = next(
            i for i, line in enumerate(lines)
            if line.startswith('for i in'))
        loop_end = loop_at + 1
        comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(comp) > loop_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'
        assert rebuilt.assembly.resolved_suppressed('bracket') is True

    def test_h2r_deletes_existing_and_reinserts_after_later_loop(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "asm.add_configuration('Light')\n"
            "asm.set_component_configuration('Light', 'bracket', 'Default')\n"
            "for i in ('bracket',):\n"
            "    asm.set_component_configuration('Light', i, 'Default')\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        early = "asm.set_component_configuration('Light', 'bracket', 'Default')"
        assert source.count(early) == 1
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert early not in edit.text
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert edit.text.count(thin) == 1
        lines = edit.text.splitlines()
        loop_end = next(
            i for i, line in enumerate(lines)
            if "set_component_configuration('Light', i, 'Default')" in line)
        assert lines.index(thin) > loop_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

    def test_h2r_if_suppression_false_reinserts_after(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "asm.add_configuration('Light')\n"
            "asm.set_configuration_suppressed('Light', 'bracket', True)\n"
            "if True:\n"
            "    asm.set_configuration_suppressed('Light', 'bracket', False)\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        early = "asm.set_configuration_suppressed('Light', 'bracket', True)"
        edit = apply_component_configuration(
            source, _spec(part_configuration=None, suppressed=True),
            assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        assert lines.count(early) == 1
        if_end = next(
            i for i, line in enumerate(lines)
            if "set_configuration_suppressed('Light', 'bracket', False)" in line)
        assert lines.index(early) > if_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_suppressed('bracket') is True

    def test_r1b_both_early_lines_deleted(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "asm.add_configuration('Light')\n"
            "asm.set_component_configuration('Light', 'bracket', 'Default')\n"
            "asm.set_configuration_suppressed('Light', 'bracket', False)\n"
            "for i in ('bracket',):\n"
            "    asm.set_component_configuration('Light', i, 'Default')\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        early_comp = (
            "asm.set_component_configuration('Light', 'bracket', 'Default')")
        early_supp = (
            "asm.set_configuration_suppressed('Light', 'bracket', False)")
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert early_comp not in edit.text
        assert early_supp not in edit.text
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        supp = "asm.set_configuration_suppressed('Light', 'bracket', True)"
        lines = edit.text.splitlines()
        loop_end = next(
            i for i, line in enumerate(lines)
            if "set_component_configuration('Light', i, 'Default')" in line)
        assert lines.index(thin) > loop_end
        assert lines.index(supp) > loop_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'
        assert rebuilt.assembly.resolved_suppressed('bracket') is True

    def test_h1r_comprehension_and_host_arg_insert(self, tmp_path):
        _write_bracket(tmp_path)
        head = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
        )
        comp_src = (
            head
            + "asm.add_configuration('Light')\n"
            + "_ = [asm.insert('bracket.kenforma', name=n) "
            + "for n in ('bracket', 'pin')]\n"
        )
        assembly, source = _run_assembly(tmp_path, comp_src)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        last_insert = max(
            i for i, line in enumerate(lines) if 'asm.insert(' in line)
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(thin) > last_insert
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

        host_arg = (
            head
            + "def build(a):\n"
            + "    a.insert('bracket.kenforma', name='bracket')\n"
            + "    a.insert('bracket.kenforma', name='pin')\n"
            + "asm.add_configuration('Light')\n"
            + "build(asm)\n"
        )
        assembly, source = _run_assembly(tmp_path, host_arg)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        build_at = lines.index('build(asm)')
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(thin) > build_at
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

        zero_arg = (
            head
            + "def build():\n"
            + "    asm.insert('bracket.kenforma', name='bracket')\n"
            + "    asm.insert('bracket.kenforma', name='pin')\n"
            + "asm.add_configuration('Light')\n"
            + "build()\n"
        )
        assembly, source = _run_assembly(tmp_path, zero_arg)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        build_at = lines.index('build()')
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(thin) > build_at
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

        kw_arg = (
            head
            + "def build(*, a):\n"
            + "    a.insert('bracket.kenforma', name='bracket')\n"
            + "    a.insert('bracket.kenforma', name='pin')\n"
            + "asm.add_configuration('Light')\n"
            + "build(a=asm)\n"
        )
        assembly, source = _run_assembly(tmp_path, kw_arg)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        build_at = lines.index('build(a=asm)')
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(thin) > build_at
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

    def test_n6_loop_inserts_at_end(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "asm.add_configuration('Light')\n"
            "for n in ('bracket', 'pin'):\n"
            "    asm.insert('bracket.kenforma', name=n)\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.splitlines()
        loop_end = max(
            i for i, line in enumerate(lines) if 'asm.insert(' in line)
        thin = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        assert lines.index(thin) > loop_end
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None, list(
            rebuilt.errors or [])
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

    def test_n2_apply_calls_later_override_conflict(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "asm.add_configuration('Light')\n"
            "def tweak():\n"
            "    asm.set_component_configuration('Light', 'bracket', 'Default')\n"
            "tweak()\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        refused = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert isinstance(refused, Refusal)
        assert str(refused) == LATER_OVERRIDE_REOPEN.format(
            name='bracket', config='Light')

    def test_helper_add_refusal_then_follow(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "def add_light(a):\n"
            "    a.add_configuration('Light')\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "add_light(asm)\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        copy = NEED_LITERAL_ADD_REOPEN.format(name='Light')
        assert copy == (
            "Move add_configuration('Light') out of the helper function to the "
            'top level of the script, then reopen Configure Component…')
        refused = apply_component_configuration(
            source, _spec(), assembly=assembly)
        assert isinstance(refused, Refusal)
        assert str(refused) == copy
        # Follow the copy: move the line, do not duplicate it.
        followed = source.replace(
            "    a.add_configuration('Light')\n",
            "    pass\n",
        ).replace(
            "add_light(asm)\n",
            "asm.add_configuration('Light')\n"
            "add_light(asm)\n",
        )
        assert followed.count("add_configuration('Light')") == 1
        assert "    a.add_configuration('Light')" not in followed
        assembly, followed = _run_assembly(tmp_path, followed)
        edit = apply_component_configuration(
            followed, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None, list(
            rebuilt.errors or [])
        assert not any(
            'already exists' in str(err).lower()
            for err in (rebuilt.errors or []))
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'

    def test_nonliteral_add_writes_and_wins(self, tmp_path):
        _write_bracket(tmp_path)
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
            "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            "pin = asm.insert('bracket.kenforma', name='pin')\n"
            "cfg = 'Light'\n"
            "asm.add_configuration(cfg)\n"
        )
        assembly, source = _run_assembly(tmp_path, source)
        assert top_level_insert_after(source, 'Light', ('bracket',)) is None
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success and rebuilt.assembly is not None
        rebuilt.assembly.activate_configuration('Light')
        assert rebuilt.assembly.resolved_component_configuration(
            'bracket') == 'Thin'
        assert rebuilt.assembly.resolved_suppressed('bracket') is True

    def test_nothing_to_write(self):
        spec, error = validate_component_configuration_input(
            configuration='Light', instance='bracket',
            part_configuration=KEEP, suppressed=KEEP)
        assert spec is None
        assert error == NOTHING_TO_WRITE
        assert error == (
            'Pick a part configuration or choose Thin or Suppressed, '
            'then press OK.')
        refused = apply_component_configuration(
            'asm = Assembly(name="x")\n',
            ComponentConfigurationSpec(
                configuration='Light', instance='bracket'))
        assert isinstance(refused, Refusal)
        assert str(refused) == NOTHING_TO_WRITE


class TestPreflight:
    def test_maps_unknown_part_configuration(self, tmp_path):
        assembly, _source = _run_assembly(tmp_path)
        spec = _spec(part_configuration='Nope', suppressed=None)
        refused = preflight_component_configuration(assembly, spec)
        assert isinstance(refused, Refusal)
        assert str(refused) == PART_CONFIG_UNKNOWN.format(
            instance='bracket', name='Nope')
        assert str(refused) == (
            "bracket's part has no configuration named Nope. "
            'Pick one from the list.')
        applied = apply_component_configuration(
            _source, spec, assembly=assembly)
        assert isinstance(applied, Refusal)
        assert str(applied) == str(refused)

    def test_maps_unknown_instance(self, tmp_path):
        assembly, source = _run_assembly(tmp_path)
        spec = _spec(instance='missing', suppressed=None)
        refused = preflight_component_configuration(assembly, spec)
        assert isinstance(refused, Refusal)
        assert str(refused) == INSTANCE_NOT_FOUND.format(name='missing')
        assert str(refused) == (
            "No instance is named 'missing'. Pick one from the list.")
        assert str(refused) != NEED_INSTANCE
        applied = apply_component_configuration(
            source, spec, assembly=assembly)
        assert isinstance(applied, Refusal)
        assert str(applied) == INSTANCE_NOT_FOUND.format(name='missing')


class TestSharedGuard:
    def test_top_level_insert_after_and_later_override(self, tmp_path):
        _write_bracket(tmp_path)
        head = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
        )
        before_inserts = (
            head
            + "asm.add_configuration('Light')\n"
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "pin = asm.insert('bracket.kenforma', name='pin')\n"
        )
        loop_built = (
            head
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "pin = asm.insert('bracket.kenforma', name='pin')\n"
            + "for cfg in ('Light', 'Heavy'):\n"
            + "    asm.add_configuration(cfg)\n"
        )
        later_loop = (
            head
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "pin = asm.insert('bracket.kenforma', name='pin')\n"
            + "asm.add_configuration('Light')\n"
            + "for i in ('bracket',):\n"
            + "    asm.set_component_configuration('Light', i, 'Default')\n"
        )
        nested_fn = (
            head
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "asm.add_configuration('Light')\n"
            + "def apply():\n"
            + "    asm.set_component_configuration('Light', 'bracket', 'Default')\n"
            + "apply()\n"
        )
        normal = _assembly_source(tmp_path)

        assert top_level_insert_after(before_inserts, 'Light', ('bracket',)) is None
        line = insert_after_line(before_inserts, 'Light', ('bracket',))
        lines = before_inserts.splitlines()
        last_insert = max(
            i + 1 for i, row in enumerate(lines) if 'asm.insert(' in row)
        add_at = lines.index("asm.add_configuration('Light')") + 1
        assert line >= last_insert
        assert line >= add_at

        assert top_level_insert_after(loop_built, 'Light', ('bracket',)) is None
        loop_line = insert_after_line(loop_built, 'Light', ('bracket',))
        loop_lines = loop_built.splitlines()
        add_loop_end = max(
            i + 1 for i, row in enumerate(loop_lines)
            if 'add_configuration' in row)
        assert loop_line >= add_loop_end

        helper_add = (
            head
            + "def add_light(a):\n"
            + "    a.add_configuration('Light')\n"
            + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
            + "add_light(asm)\n"
        )
        assert top_level_insert_after(helper_add, 'Light', ('bracket',)) == (
            NEED_LITERAL_ADD.format(name='Light'))
        assert top_level_insert_after(helper_add, 'Light', ('gap',)) == (
            NEED_LITERAL_ADD.format(name='Light'))

        assert top_level_insert_after(normal, 'Light', ('bracket',)) is None
        assert later_override_conflict(later_loop, 'Light', ('bracket',)) is None
        later_line = insert_after_line(later_loop, 'Light', ('bracket',))
        later_lines = later_loop.splitlines()
        loop_end = max(
            i + 1 for i, row in enumerate(later_lines)
            if 'set_component_configuration' in row)
        assert later_line >= loop_end

        refused = later_override_conflict(nested_fn, 'Light', ('bracket',))
        assert refused == LATER_OVERRIDE.format(name='bracket', config='Light')
        assert refused == (
            "A later configuration override for 'bracket' in 'Light' is not a "
            'top-level literal. Move it to top level, or delete it, then press OK '
            'again.')

    def test_mate_definition_and_override_attrs(self):
        source = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            "asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'))\n"
            "a = asm.insert('p.kenforma', name='a')\n"
            "b = asm.insert('p.kenforma', name='b')\n"
            "asm.add_configuration('Light')\n"
            "gap = asm.mate_offset(a, b, offset=1 * mm, name='gap')\n"
        )
        later = source + (
            "for _ in (0,):\n"
            "    asm.clear_mate_override('Light', 'gap', 'offset')\n"
        )
        lines = source.splitlines()
        mate_at = next(
            i + 1 for i, row in enumerate(lines) if 'mate_offset' in row)
        add_at = next(
            i + 1 for i, row in enumerate(lines) if 'add_configuration' in row)
        default_line = insert_after_line(source, 'Light', ('gap',))
        assert default_line == add_at or default_line < mate_at
        mate_line = insert_after_line(
            source, 'Light', ('gap',),
            definition_attrs=MATE_DEFINITION_ATTRS,
            override_attrs=MATE_OVERRIDE_ATTRS)
        assert mate_line >= mate_at
        assert 'clear_mate_override' in MATE_OVERRIDE_ATTRS
        assert 'mate_offset' in MATE_DEFINITION_ATTRS
        later_line = insert_after_line(
            later, 'Light', ('gap',),
            definition_attrs=MATE_DEFINITION_ATTRS,
            override_attrs=MATE_OVERRIDE_ATTRS)
        later_lines = later.splitlines()
        clear_at = max(
            i + 1 for i, row in enumerate(later_lines)
            if 'clear_mate_override' in row)
        assert later_line >= clear_at
        assert later_override_conflict(
            later, 'Light', ('gap',),
            definition_attrs=MATE_DEFINITION_ATTRS,
            override_attrs=MATE_OVERRIDE_ATTRS) is None

    def test_relocate_early_overrides_and_zero_arg_helper(self, tmp_path):
        from kenforma.ui.sketch_emit import _parse

        source = (
            "a()\n"
            "b()\n"
            "c()\n"
        )
        tree = _parse(source)
        first, second, third = tree.body
        text, relocated = relocate_early_overrides(
            source, [first, second], third.lineno)
        assert relocated is True
        assert 'a()' not in text
        assert 'b()' not in text
        assert 'c()' in text
        same, unchanged = relocate_early_overrides(
            source, [third], third.lineno)
        assert unchanged is False
        assert same == source
        empty, noop = relocate_early_overrides(source, (), 2)
        assert noop is False
        assert empty == source

        head = (
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
            f"base_path={str(tmp_path)!r})\n"
        )
        zero_arg = (
            head
            + "def build():\n"
            + "    asm.insert('bracket.kenforma', name='bracket')\n"
            + "    asm.insert('bracket.kenforma', name='pin')\n"
            + "asm.add_configuration('Light')\n"
            + "build()\n"
        )
        line = insert_after_line(zero_arg, 'Light', ('bracket',))
        lines = zero_arg.splitlines()
        build_at = lines.index('build()') + 1
        assert line >= build_at
        kw_arg = (
            head
            + "def build(*, a):\n"
            + "    a.insert('bracket.kenforma', name='bracket')\n"
            + "asm.add_configuration('Light')\n"
            + "build(a=asm)\n"
        )
        kw_line = insert_after_line(kw_arg, 'Light', ('bracket',))
        kw_lines = kw_arg.splitlines()
        kw_at = kw_lines.index('build(a=asm)') + 1
        assert kw_line >= kw_at


class TestImportHygiene:
    def test_cmd_44_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_44_component_configuration\n'
            'from types import SimpleNamespace\n'
            'from kenforma.ui.product_component_configuration import '
            'bind_component_configuration\n'
            'bind_component_configuration(SimpleNamespace())\n'
            'assert "kenforma.ui.product_component_configuration_dialog" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'kenforma.ui.product_component_configuration_dialog' not in (
            proc.stdout)
        assert 'PyQt6.QtWidgets' not in proc.stdout

    def test_bind_is_lazy_in_process(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        found = discover_product_commands(force=True)
        cmd = next(c for c in found if c.spec.key == KEY_COMPONENT_CONFIGURATION)
        trigger = cmd.bind(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules


def test_drawing_context_omits_command():
    from kenforma.ui.command_palette import bind_catalog

    rows = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_COMPONENT_CONFIGURATION for row in rows)
    assert all(row.spec.title != TITLE_COMPONENT_CONFIGURATION for row in rows)


def test_dialog_keep_disables_ok(qapp, tmp_path):
    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )

    assembly, source = _run_assembly(tmp_path)
    dlg = ComponentConfigurationDialog(
        window=AssemblyHost(source, assembly),
        source=source,
        assembly=assembly,
    )
    dlg.show()
    qapp.processEvents()
    assert dlg.selected_part_configuration() == KEEP
    assert dlg.selected_suppressed() == KEEP
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == NOTHING_TO_WRITE
    assert dlg.last_error == (
        'Pick a part configuration or choose Thin or Suppressed, '
        'then press OK.')
    dlg.set_part_configuration('Thin')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_part_configuration(KEEP)
    qapp.processEvents()
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == NOTHING_TO_WRITE
    _teardown(dlg)


def _solid_props(part, use_cache):
    from kenforma.export._step.surfaces import shape_has_solid
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    compound, shapes = FeatureEvaluator(part, posed=False).evaluate(
        use_cache=use_cache)
    solid = next(s for s in list(shapes or []) + [compound]
                 if s is not None and shape_has_solid(s))
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return bool(BRepCheck_Analyzer(solid).IsValid()), float(props.Mass())


@pytest.mark.occ
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
@pytest.mark.parametrize('undo_via', ['ctrl_z_key', 'undo_action'])
def test_probe_e2e(qapp, tmp_path, monkeypatch, cache, undo_via):
    pytest.importorskip('OCC')
    from PyQt6.QtCore import QSettings, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import dispose_window, without_gl

    _require_editor_qt()
    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: QSettings(
        str(tmp_path / 'p.ini'), QSettings.Format.IniFormat))
    _write_bracket(tmp_path)
    source = _assembly_source(tmp_path)
    with without_gl():
        window = KenformaMainWindow()
    window._auto_run_cb.setChecked(False)
    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(kur, 'run_editor_buffer',
                        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(a[0]), real_write(*a, **k))[1])
    real_load = window._viewport.load_assembly
    window._viewport.load_assembly = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    try:
        window._editor.setText(source)
        window._dirty = False
        window._run_now_after_edit()
        before = window._editor.text()
        assert window._mate_result.assembly is not None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        runs.clear()
        loads.clear()
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        QTest.keyClicks(pal._query, 'configure component')
        _pump(qapp)
        assert pal.visible_titles()[0] == TITLE_COMPONENT_CONFIGURATION
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp)
        dlg = window._component_configuration_dialog
        assert dlg.isVisible()
        dlg.set_configuration('Light')
        dlg.set_instance('bracket')
        dlg.set_part_configuration('Thin')
        dlg.set_suppressed_choice('Suppressed')
        _pump(qapp)
        assert dlg._ok.isEnabled(), dlg.last_error
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp)
        assert dlg.committed is True, dlg.last_error
        assert not dlg.isVisible()
        text = window._editor.text()
        lines = text.splitlines()
        comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        supp = "asm.set_configuration_suppressed('Light', 'bracket', True)"
        assert len(writes) == 1, len(writes)
        assert text.count('set_component_configuration(') == 1
        assert text.count('set_configuration_suppressed(') == 1
        assert lines.index(comp) > lines.index("asm.add_configuration('Light')")
        assert lines.index(supp) == lines.index(comp) + 1
        rebuilt = window._mate_result.assembly
        assert rebuilt is not None
        rebuilt.activate_configuration('Light')
        assert rebuilt.resolved_component_configuration('bracket') == 'Thin'
        assert rebuilt.resolved_suppressed('bracket') is True
        uc = cache == 'cache_off'
        valid, vol = _solid_props(
            rebuilt.get_instance('bracket').part, use_cache=not uc)
        pv, pvol = _solid_props(
            rebuilt.get_instance('pin').part, use_cache=not uc)
        assert valid and vol == pytest.approx(400.0, abs=1e-3)
        assert pv and pvol == pytest.approx(1000.0, abs=1e-3)
        assert len(runs) == 1, len(runs)
        if undo_via == 'ctrl_z_key':
            from tests._ui_window import present_active, focus_for_keys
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
        after_undo = window._mate_result.assembly
        after_undo.activate_configuration('Light')
        rc = after_undo.resolved_component_configuration('bracket')
        rs = after_undo.resolved_suppressed('bracket')
        _valid2, vol2 = _solid_props(
            after_undo.get_instance('bracket').part, use_cache=not uc)
        assert rs is False
        assert rc in (None, 'Default')
        assert vol2 == pytest.approx(1000.0, abs=1e-3)
    finally:
        dispose_window(window)


HEADQ = """from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), base_path={bp!r})
"""
ORDER_CASES = {
    'config_before_insert': (
        "asm.add_configuration('Light')\n"
        "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        "pin = asm.insert('bracket.kenforma', name='pin')\n"
    ),
    'config_in_loop': (
        "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        "pin = asm.insert('bracket.kenforma', name='pin')\n"
        "for cfg in ('Light', 'Heavy'):\n"
        "    asm.add_configuration(cfg)\n"
    ),
    'later_loop_call_shadows': (
        "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        "pin = asm.insert('bracket.kenforma', name='pin')\n"
        "asm.add_configuration('Light')\n"
        "for i in ('bracket',):\n"
        "    asm.set_component_configuration('Light', i, 'Default')\n"
    ),
    'normal_order': (
        "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        "pin = asm.insert('bracket.kenforma', name='pin')\n"
        "asm.add_configuration('Light')\n"
    ),
    'helper_add': (
        "def add_light(a):\n"
        "    a.add_configuration('Light')\n"
        "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        "pin = asm.insert('bracket.kenforma', name='pin')\n"
        "add_light(asm)\n"
    ),
}


@pytest.mark.parametrize('case', sorted(ORDER_CASES))
def test_probe_order_cases_window(qapp, tmp_path, monkeypatch, case):
    from PyQt6.QtCore import QSettings, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog

    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.product_component_configuration_dialog import (
        open_component_configuration_dialog,
    )
    from tests._ui_window import dispose_window, without_gl

    _require_editor_qt()
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: QSettings(
        str(tmp_path / 'p.ini'), QSettings.Format.IniFormat))
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    _write_bracket(tmp_path)
    source = HEADQ.format(bp=str(tmp_path)) + ORDER_CASES[case]
    with without_gl():
        window = KenformaMainWindow()
    window._viewport.load_assembly = lambda *a, **k: None
    window._auto_run_cb.setChecked(False)
    try:
        window._editor.setText(source)
        window._dirty = False
        window._run_now_after_edit()
        before = window._editor.text()
        dlg = open_component_configuration_dialog(window)
        dlg.set_configuration('Light')
        dlg.set_instance('bracket')
        dlg.set_part_configuration('Thin')
        dlg.set_suppressed_choice('Suppressed')
        _pump(qapp)
        enabled = dlg._ok.isEnabled()
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp)
        a = window._mate_result.assembly
        res = None
        if a is not None:
            try:
                a.activate_configuration('Light')
                res = (
                    a.resolved_component_configuration('bracket'),
                    a.resolved_suppressed('bracket'),
                )
            except Exception as exc:
                res = repr(exc)
        if case == 'helper_add':
            assert enabled is True
            assert dlg.committed is False
            assert window._editor.text() == before
            assert window._dirty is False
            assert dlg.last_error == NEED_LITERAL_ADD_REOPEN.format(name='Light')
            assert dlg.last_error == (
                "Move add_configuration('Light') out of the helper function to the "
                'top level of the script, then reopen Configure Component…')
            assert dlg._note.text().replace('\u200b', '') == dlg.last_error
            assert "add_configuration(\u200b'Light')" in dlg._note.text()
            # Follow the copy: move the line, do not duplicate it.
            followed = before.replace(
                "    a.add_configuration('Light')\n",
                "    pass\n",
            ).replace(
                "add_light(asm)\n",
                "asm.add_configuration('Light')\n"
                "add_light(asm)\n",
            )
            assert followed.count("add_configuration('Light')") == 1
            assert "    a.add_configuration('Light')" not in followed
            window._editor.setText(followed)
            window._dirty = False
            window._run_now_after_edit()
            dlg2 = open_component_configuration_dialog(window)
            dlg2.set_configuration('Light')
            dlg2.set_instance('bracket')
            dlg2.set_part_configuration('Thin')
            dlg2.set_suppressed_choice('Suppressed')
            _pump(qapp)
            QTest.mouseClick(dlg2._ok, Qt.MouseButton.LeftButton)
            _pump(qapp)
            assert dlg2.committed is True, dlg2.last_error
            a2 = window._mate_result.assembly
            a2.activate_configuration('Light')
            assert a2.resolved_component_configuration('bracket') == 'Thin'
            assert a2.resolved_suppressed('bracket') is True
            assert not any(
                'already exists' in str(err).lower()
                for err in (getattr(window._mate_result, 'errors', None) or []))
        else:
            assert enabled is True
            assert dlg.committed is True, dlg.last_error
            assert window._editor.text() != before
            assert res == ('Thin', True)
            text = window._editor.text()
            lines = text.splitlines()
            comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
            last_insert = max(
                i for i, line in enumerate(lines) if 'asm.insert(' in line)
            if case == 'config_in_loop':
                add_at = max(
                    i for i, line in enumerate(lines)
                    if 'add_configuration' in line)
            else:
                add_at = lines.index("asm.add_configuration('Light')")
            assert lines.index(comp) > last_insert
            assert lines.index(comp) > add_at
            if case == 'later_loop_call_shadows':
                loop_end = next(
                    i for i, line in enumerate(lines)
                    if "set_component_configuration('Light', i, 'Default')"
                    in line)
                assert lines.index(comp) > loop_end
    finally:
        dispose_window(window)


def test_failed_rebuild_rolls_back_clean_and_dirty(
        window, tmp_path, monkeypatch):
    from ._ui_auto_off_no_save import arm_dirty_named, count_saves

    assembly, source = _run_assembly(tmp_path)
    before = _load_assembly(window, source, assembly)
    preview = apply_component_configuration(
        before, _spec(), assembly=assembly)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(monkeypatch, before, assembly)
    saves = count_saves(window, monkeypatch)
    refused = apply_component_configuration_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert UNCHANGED == (
        'The configuration was not changed: {error}. The edit was rolled back. '
        'Close this dialog, then reopen Configure Component…')
    assert _status_error(window) == FAILED_STATUS
    assert _status_error(window) == (
        'The configuration was not changed: Execution error: l17 component boom. '
        'The edit was rolled back. Close this dialog, then reopen Configure '
        'Component…')
    assert window._editor.text() == before
    assert window._editor.text().encode() == before.encode()
    assert window._dirty is False
    assert saves == []

    arm_dirty_named(window, tmp_path, source, name='stack.kenforma')
    window._mate_result = _ok_result(assembly=assembly)
    before = window._editor.text()
    _arm_failing_runner(monkeypatch, before, assembly)
    saves = count_saves(window, monkeypatch)
    refused = apply_component_configuration_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FAILED_STATUS
    assert window._editor.text() == before
    assert window._editor.text().encode() == before.encode()
    assert window._dirty is True
    assert saves == []
    stack = _feature_stack(window)
    command = stack.peek_undo()
    assert command is None or command.after != after


@pytest.mark.xdist_group('app_chrome')
def test_grey_rows_fit_at_520px_12px(window, qapp, tmp_path):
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
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        cases = (
            ('part', ASSEMBLY_ONLY, lambda: (
                setattr(window, '_last_part', object()),
                setattr(window, '_mate_result', None))),
            ('need_instance', NEED_INSTANCE, lambda: (
                setattr(window, '_file_path', tmp_path / 'stack.kenforma'),
                setattr(window, '_mate_result', _ok_result(
                    assembly=SimpleNamespace(
                        configurations=('Default', 'Light'),
                        instances=(),
                        active_configuration='Default',
                    ))))),
            ('unsaved', UNSAVED_ASSEMBLY, lambda: (
                setattr(window, '_file_path', None),
                setattr(window, '_mate_result', _ok_result(
                    assembly=SimpleNamespace(
                        configurations=('Default', 'Light'),
                        instances=(),
                        active_configuration='Default',
                    ))))),
            ('need_configuration', NEED_CONFIGURATION, lambda: setattr(
                window, '_mate_result', _ok_result(assembly=SimpleNamespace(
                    configurations=(),
                    instances=(SimpleNamespace(name='bracket'),),
                    active_configuration='Default',
                )))),
        )
        for name, reason, prep in cases:
            prep()
            window._open_command_palette()
            _pump(qapp)
            pal = window._command_palette
            pal.resize(520, pal.height())
            _pump(qapp)
            previous = _apply_list_font(
                pal, qapp, css='12px', pixel=12, point=None)
            try:
                pal._query.setText('configure component')
                _pump(qapp)
                item, row = _row_item(pal, KEY_COMPONENT_CONFIGURATION)
                assert row.spec.title == TITLE_COMPONENT_CONFIGURATION
                shown, full, available = _assert_full_or_elided_fill(
                    item, pal, title=TITLE_COMPONENT_CONFIGURATION,
                    reason=reason, expect_full=True if name == 'need_instance'
                    else None)
                if name == 'need_instance':
                    assert shown == full
                    assert shown == (
                        f'{TITLE_COMPONENT_CONFIGURATION}    {NEED_INSTANCE}')
                shot = (
                    Path(shots_dir(tmp_path))
                    / f'l17-palette-520-12px-{name}.png')
                pal.grab().save(str(shot))
                assert shot.is_file() and shot.stat().st_size > 0
            finally:
                _restore_list_font(pal, qapp, *previous)
                pal.hide()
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
def test_dialog_screenshot(qapp, tmp_path):
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    from ._qt import shots_dir

    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        assembly, source = _run_assembly(tmp_path)
        dialog = ComponentConfigurationDialog(
            window=AssemblyHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        dialog.show()
        dialog.set_configuration('Light')
        dialog.set_instance('bracket')
        dialog.set_part_configuration('Thin')
        dialog.set_suppressed_choice(SUPPRESSED_LABEL)
        qapp.processEvents()
        shot = Path(shots_dir(tmp_path)) / 'l17-configure-component-dialog.png'
        grabbed = dialog.grab()
        assert not grabbed.isNull()
        assert grabbed.save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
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
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        _ = QApplication.instance()


@pytest.mark.xdist_group('app_chrome')
def test_code_token_visible_at_12pt_220_and_14pt(qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette

    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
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
        assembly, source = _run_assembly(tmp_path)
        dialog = ComponentConfigurationDialog(
            window=AssemblyHost(source, assembly),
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
        assert token not in dialog._note.text() or '\u200b' in dialog._note.text()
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


def _note_font_metric_min_height(note) -> int:
    """Expected note min height: live QFontMetrics plus contents margins.

    Wrap width is the label width minus those margins so a 13px face, a
    12pt face and a 14pt face each pin what that widget actually paints,
    not a snapshot pixel height from another runner.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics

    flags = int(
        Qt.TextFlag.TextWordWrap
        | Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop)
    try:
        metrics = QFontMetrics(note.font(), note)
    except TypeError:
        metrics = QFontMetrics(note.font())
    margins = note.contentsMargins()
    inner = max(1, int(note.width()) - margins.left() - margins.right())
    bounds = metrics.boundingRect(
        0, 0, inner, 10000, flags, note.text() or '')
    return max(int(bounds.height()), 0) + margins.top() + margins.bottom()


def _apply_note_probe_qss(qapp, font_spec: str):
    from PyQt6.QtGui import QFont, QPalette

    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    previous = (
        qapp.styleSheet(),
        QPalette(qapp.palette()),
        QFont(qapp.font()),
        current_theme(),
    )
    set_current_theme(PALETTE_A, settings=None)
    qapp.setPalette(qapp.style().standardPalette())
    sheet = application_stylesheet(PALETTE_A).replace(
        'font-size: 13px;', f'font-size: {font_spec};')
    probe = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        probe.setPixelSize(int(font_spec[:-2]))
    else:
        probe.setPointSize(int(font_spec[:-2]))
    qapp.setStyleSheet(sheet)
    qapp.setFont(probe)
    qapp.processEvents()
    return previous, probe


def _restore_note_probe_qss(qapp, previous) -> None:
    from kenforma.ui.theme import current_theme, set_current_theme

    sheet, palette, font, theme = previous
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(sheet)
    qapp.setPalette(palette)
    qapp.setFont(font)
    qapp.processEvents()
    assert qapp.styleSheet() == sheet
    assert qapp.palette() == palette
    assert qapp.font() == font
    assert current_theme() is theme


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ('13px', '12pt', '14pt'))
def test_note_min_height_shrinks_after_long_refusal(qapp, tmp_path, font_spec):
    from PyQt6.QtGui import QFontInfo

    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )

    app = qapp
    previous, probe = _apply_note_probe_qss(app, font_spec)
    dialog = None
    try:
        assembly, source = _run_assembly(tmp_path)
        dialog = ComponentConfigurationDialog(
            window=AssemblyHost(source, assembly),
            source=source,
            assembly=assembly,
        )
        dialog.setFont(probe)
        dialog.show()
        dialog.setMinimumWidth(0)
        dialog.resize(340, max(dialog.height(), 1))
        qapp.processEvents()
        note = dialog._note
        info = QFontInfo(note.font())
        if font_spec.endswith('px'):
            assert abs(info.pixelSize() - int(font_spec[:-2])) <= 1
        else:
            assert abs(info.pointSizeF() - int(font_spec[:-2])) < 0.6

        def height_after(text):
            dialog.set_status(text)
            qapp.processEvents()
            layout = dialog.layout()
            if layout is not None:
                layout.activate()
            note.updateGeometry()
            qapp.processEvents()
            return (
                note.height(),
                note.minimumHeight(),
                _note_font_metric_min_height(note),
            )

        short = NEED_INSTANCE
        long = NEED_LITERAL_ADD.format(name='Light')
        short_h, short_min, short_expected = height_after(short)
        _, empty_min, empty_expected = height_after('')
        long_h, long_min, long_expected = height_after(long)
        assert short_min == short_expected
        assert empty_min == empty_expected
        assert long_min == long_expected
        assert long_expected > short_expected
        assert long_expected > empty_expected
        assert long_min > short_min
        assert long_min > empty_min
        assert long_h > short_h
        after_short_h, after_short_min, after_short_expected = height_after(
            short)
        assert after_short_expected == short_expected
        assert after_short_min == after_short_expected
        assert after_short_min < long_min
        assert after_short_h < long_h
        _, after_empty_min, after_empty_expected = height_after('')
        assert after_empty_expected == empty_expected
        assert after_empty_min == after_empty_expected
        assert after_empty_min < long_min

        real_set = note.setMinimumHeight

        def skip_shrink(value):
            if int(value) < int(note.minimumHeight()):
                return None
            return real_set(value)

        note.setMinimumHeight = skip_shrink
        try:
            height_after(long)
            _, stuck_short_min, stuck_short_expected = height_after(short)
            _, stuck_empty_min, stuck_empty_expected = height_after('')
            try:
                assert stuck_short_min == stuck_short_expected
                assert stuck_short_min < long_min
                assert stuck_empty_min == stuck_empty_expected
            except AssertionError:
                pass
            else:
                raise AssertionError(
                    'min-height pin must fail when the note cannot shrink')
        finally:
            note.setMinimumHeight = real_set
        after_fix_h, after_fix_min, after_fix_expected = height_after(short)
        assert after_fix_min == after_fix_expected
        assert after_fix_min == short_expected
        assert after_fix_min < long_min
        assert after_fix_h < long_h
        _restore_note_probe_qss(app, previous)
    finally:
        _restore_note_probe_qss(app, previous)
        _teardown(dialog)


def test_mutation_evidence_placement_override_instance_copy(tmp_path):
    import kenforma.ui.configuration_emit as emit
    import kenforma.ui.product_component_configuration as product

    counts = {
        'placement': 0,
        'helper_add': 0,
        'later_override': 0,
        'n2_conflict': 0,
        'n6_loop_insert': 0,
        'h2r_reinsert': 0,
        'instance_copy': 0,
        'other_instance': 0,
        'nothing_to_write': 0,
    }
    _write_bracket(tmp_path)
    head = (
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"asm = Assembly(name='stack', units=UnitSystem('mm', 'degree'), "
        f"base_path={str(tmp_path)!r})\n"
    )
    before_inserts = (
        head
        + "asm.add_configuration('Light')\n"
        + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        + "pin = asm.insert('bracket.kenforma', name='pin')\n"
    )
    helper_add = (
        head
        + "def add_light(a):\n"
        + "    a.add_configuration('Light')\n"
        + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        + "pin = asm.insert('bracket.kenforma', name='pin')\n"
        + "add_light(asm)\n"
    )
    loop_inserts = (
        head
        + "asm.add_configuration('Light')\n"
        + "for n in ('bracket', 'pin'):\n"
        + "    asm.insert('bracket.kenforma', name=n)\n"
    )
    existing_then_loop = (
        head
        + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        + "pin = asm.insert('bracket.kenforma', name='pin')\n"
        + "asm.add_configuration('Light')\n"
        + "asm.set_component_configuration('Light', 'bracket', 'Default')\n"
        + "for i in ('bracket',):\n"
        + "    asm.set_component_configuration('Light', i, 'Default')\n"
    )
    nested_fn = (
        head
        + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        + "pin = asm.insert('bracket.kenforma', name='pin')\n"
        + "asm.add_configuration('Light')\n"
        + "def tweak():\n"
        + "    asm.set_component_configuration('Light', 'bracket', 'Default')\n"
        + "tweak()\n"
    )
    later_loop = (
        head
        + "bracket = asm.insert('bracket.kenforma', name='bracket')\n"
        + "pin = asm.insert('bracket.kenforma', name='pin')\n"
        + "asm.add_configuration('Light')\n"
        + "for i in ('bracket',):\n"
        + "    asm.set_component_configuration('Light', i, 'Default')\n"
    )

    assembly, source = _run_assembly(tmp_path, before_inserts)
    original_insert = emit.insert_after_line

    def add_only(src, config_name, mate_names=(), **_k):
        tree = emit._parse(src)
        host = emit._host_name(tree)
        add = emit._add_for_name(tree, host, config_name)
        return add.end_lineno or add.lineno or 0

    emit.insert_after_line = add_only
    product.insert_after_line = add_only
    try:
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        lines = edit.text.splitlines()
        last_insert = max(
            i for i, line in enumerate(lines) if 'asm.insert(' in line)
        comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
        try:
            assert lines.index(comp) > last_insert
        except AssertionError:
            counts['placement'] += 1
        else:
            raise AssertionError(
                'placement pin must fail when insert_after_line ignores inserts')
    finally:
        emit.insert_after_line = original_insert
        product.insert_after_line = original_insert

    assembly, source = _run_assembly(tmp_path, before_inserts)
    edit = apply_component_configuration(source, _spec(), assembly=assembly)
    lines = edit.text.splitlines()
    last_insert = max(
        i for i, line in enumerate(lines) if 'asm.insert(' in line)
    assert lines.index(
        "asm.set_component_configuration('Light', 'bracket', 'Thin')"
    ) > last_insert

    original_top = emit.top_level_insert_after
    emit.top_level_insert_after = lambda *a, **k: None
    product.top_level_insert_after = lambda *a, **k: None
    try:
        assembly, source = _run_assembly(tmp_path, helper_add)
        result = apply_component_configuration(
            source, _spec(), assembly=assembly)
        try:
            assert isinstance(result, Refusal)
            assert str(result) == NEED_LITERAL_ADD_REOPEN.format(name='Light')
        except AssertionError:
            counts['helper_add'] += 1
        else:
            raise AssertionError(
                'helper-add pin must fail when top_level_insert_after is dropped')
    finally:
        emit.top_level_insert_after = original_top
        product.top_level_insert_after = original_top

    assembly, source = _run_assembly(tmp_path, helper_add)
    refused = apply_component_configuration(source, _spec(), assembly=assembly)
    assert isinstance(refused, Refusal)
    assert str(refused) == NEED_LITERAL_ADD_REOPEN.format(name='Light')

    original_later_end = emit._last_later_override_end
    emit._last_later_override_end = lambda *a, **k: 0
    try:
        assembly, source = _run_assembly(tmp_path, later_loop)
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        rebuilt = KenformaRunner().run_source(edit.text)
        rebuilt.assembly.activate_configuration('Light')
        try:
            assert rebuilt.assembly.resolved_component_configuration(
                'bracket') == 'Thin'
        except AssertionError:
            counts['later_override'] += 1
        else:
            raise AssertionError(
                'later-override pin must fail when the loop is not sat after')
    finally:
        emit._last_later_override_end = original_later_end

    assembly, source = _run_assembly(tmp_path, later_loop)
    edit = apply_component_configuration(source, _spec(), assembly=assembly)
    rebuilt = KenformaRunner().run_source(edit.text)
    rebuilt.assembly.activate_configuration('Light')
    assert rebuilt.assembly.resolved_component_configuration('bracket') == 'Thin'

    original_conflict = product.later_override_conflict
    product.later_override_conflict = lambda *a, **k: None
    try:
        assembly, source = _run_assembly(tmp_path, nested_fn)
        result = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        try:
            assert isinstance(result, Refusal)
            assert str(result) == LATER_OVERRIDE_REOPEN.format(
                name='bracket', config='Light')
        except AssertionError:
            counts['n2_conflict'] += 1
        else:
            raise AssertionError(
                'N2 pin must fail when later_override_conflict is not called')
    finally:
        product.later_override_conflict = original_conflict

    assembly, source = _run_assembly(tmp_path, nested_fn)
    refused = apply_component_configuration(
        source, _spec(suppressed=None), assembly=assembly)
    assert isinstance(refused, Refusal)

    original_last_attr = emit._last_attr_statement_end

    def direct_inserts_only(tree, host, attrs, *, host_as_arg=False):
        last = 0
        for stmt in getattr(tree, 'body', ()):
            call = emit._expr_call(stmt)
            if call is not None and emit._is_host_attr_call(call, host, attrs):
                last = max(last, stmt.end_lineno or stmt.lineno or 0)
        return last

    emit._last_attr_statement_end = direct_inserts_only
    try:
        assembly, source = _run_assembly(tmp_path, loop_inserts)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        rebuilt = KenformaRunner().run_source(edit.text)
        try:
            assert rebuilt.success and rebuilt.assembly is not None
            rebuilt.assembly.activate_configuration('Light')
            assert rebuilt.assembly.resolved_component_configuration(
                'bracket') == 'Thin'
        except AssertionError:
            counts['n6_loop_insert'] += 1
        else:
            raise AssertionError(
                'N6 pin must fail when loop inserts are ignored')
    finally:
        emit._last_attr_statement_end = original_last_attr

    assembly, source = _run_assembly(tmp_path, loop_inserts)
    edit = apply_component_configuration(
        source, _spec(suppressed=None), assembly=assembly)
    rebuilt = KenformaRunner().run_source(edit.text)
    assert rebuilt.success and rebuilt.assembly is not None
    rebuilt.assembly.activate_configuration('Light')
    assert rebuilt.assembly.resolved_component_configuration('bracket') == 'Thin'

    original_relocate = emit.relocate_early_overrides

    def keep_early(src, _nodes, _after):
        return src, False

    emit.relocate_early_overrides = keep_early
    product.relocate_early_overrides = keep_early
    try:
        assembly, source = _run_assembly(tmp_path, existing_then_loop)
        edit = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        rebuilt = KenformaRunner().run_source(edit.text)
        rebuilt.assembly.activate_configuration('Light')
        try:
            assert "asm.set_component_configuration('Light', 'bracket', 'Default')" not in (
                edit.text)
            assert rebuilt.assembly.resolved_component_configuration(
                'bracket') == 'Thin'
        except AssertionError:
            counts['h2r_reinsert'] += 1
        else:
            raise AssertionError(
                'H-2r pin must fail when the early line is not deleted')
    finally:
        emit.relocate_early_overrides = original_relocate
        product.relocate_early_overrides = original_relocate

    assembly, source = _run_assembly(tmp_path, existing_then_loop)
    edit = apply_component_configuration(
        source, _spec(suppressed=None), assembly=assembly)
    assert "asm.set_component_configuration('Light', 'bracket', 'Default')" not in (
        edit.text)
    rebuilt = KenformaRunner().run_source(edit.text)
    rebuilt.assembly.activate_configuration('Light')
    assert rebuilt.assembly.resolved_component_configuration('bracket') == 'Thin'

    original_map = product._map_kernel_refusal

    def drop_instance_mapping(exc, spec, assembly=None):
        text = '' if exc is None else str(exc).strip()
        from kenforma.assembly.configuration import INSTANCE_UNKNOWN
        kernel_inst = INSTANCE_UNKNOWN.format(name=spec.instance)
        if text == kernel_inst:
            return Refusal(NEED_INSTANCE)
        return original_map(exc, spec, assembly)

    product._map_kernel_refusal = drop_instance_mapping
    try:
        assembly, source = _run_assembly(tmp_path)
        spec = _spec(instance='missing', suppressed=None)
        refused = preflight_component_configuration(assembly, spec)
        try:
            assert str(refused) == INSTANCE_NOT_FOUND.format(name='missing')
        except AssertionError:
            counts['instance_copy'] += 1
        else:
            raise AssertionError(
                'INSTANCE_NOT_FOUND pin must fail when mapping is dropped')
    finally:
        product._map_kernel_refusal = original_map

    assembly, source = _run_assembly(tmp_path)
    refused = preflight_component_configuration(
        assembly, _spec(instance='missing', suppressed=None))
    assert str(refused) == INSTANCE_NOT_FOUND.format(name='missing')

    original_existing = product._existing_calls

    def match_config_only(tree, host, configuration, instance):
        found = {}
        for attr in ('set_component_configuration', 'set_configuration_suppressed'):
            for node, call in product._attr_calls(tree, host, {attr}):
                pair = product._call_pair(call)
                if pair is not None and pair[0] == configuration:
                    found[attr] = node
        return found

    product._existing_calls = match_config_only
    try:
        assembly, source = _run_assembly(tmp_path)
        source = source + (
            "asm.set_component_configuration('Light', 'pin', 'Default')\n")
        assembly, source = _run_assembly(tmp_path, source)
        pin_line = "asm.set_component_configuration('Light', 'pin', 'Default')"
        edit = apply_component_configuration(source, _spec(), assembly=assembly)
        try:
            assert pin_line in edit.text
            assert edit.text.count("asm.set_component_configuration(") == 2
        except AssertionError:
            counts['other_instance'] += 1
        else:
            raise AssertionError(
                'M-1 pin must fail when another instance call is replaced')
    finally:
        product._existing_calls = original_existing

    assembly, source = _run_assembly(tmp_path)
    source = source + (
        "asm.set_component_configuration('Light', 'pin', 'Default')\n")
    assembly, source = _run_assembly(tmp_path, source)
    pin_line = "asm.set_component_configuration('Light', 'pin', 'Default')"
    edit = apply_component_configuration(source, _spec(), assembly=assembly)
    assert pin_line in edit.text
    assert edit.text.count("asm.set_component_configuration(") == 2

    original_nothing = product.NOTHING_TO_WRITE
    product.NOTHING_TO_WRITE = (
        'Pick a part configuration or tick Suppressed, then press OK.')
    try:
        try:
            assert product.NOTHING_TO_WRITE == (
                'Pick a part configuration or choose Thin or Suppressed, '
                'then press OK.')
        except AssertionError:
            counts['nothing_to_write'] += 1
        else:
            raise AssertionError(
                'NOTHING_TO_WRITE pin must fail on the old tick copy')
    finally:
        product.NOTHING_TO_WRITE = original_nothing

    assert product.NOTHING_TO_WRITE == NOTHING_TO_WRITE
    assert counts == {
        'placement': 1,
        'helper_add': 1,
        'later_override': 1,
        'n2_conflict': 1,
        'n6_loop_insert': 1,
        'h2r_reinsert': 1,
        'instance_copy': 1,
        'other_instance': 1,
        'nothing_to_write': 1,
    }
