"""
tests/test_ui_l22_component_linear_pattern.py
=============================================
Ctrl+K Component Linear Pattern…

Always-append ``asm.pattern_linear`` at end of script. Qt-free pins
run without a display. Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    CommandSpec,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_component_linear_pattern import (
    ASSEMBLY_ONLY,
    CHECKPOINT_ENV,
    COUNT_LABEL,
    COUNT_NUMBER,
    COUNT_TOO_MANY,
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    NEED_COMPONENT,
    NEED_UNIT,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    OBJECT_NAME,
    SPACING_NUMBER,
    SPACING_POSITIVE,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_component_linear_pattern_to_window,
    bind_component_linear_pattern,
    component_linear_pattern_command_enabled,
    component_linear_pattern_disabled_reason,
    echo_count,
    echo_spacing,
    emit_pattern_linear_call,
    next_pattern_name,
    parse_count,
    parse_spacing,
    plan_component_linear_pattern,
    preflight_component_linear_pattern,
    strip_zwsp,
    validate_component_linear_pattern,
    wrap_note_breaks,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_57 = UI / 'product_commands' / 'cmd_57_component_linear_pattern.py'
ADAPTER = UI / 'product_component_linear_pattern.py'
DIALOG = UI / 'product_component_linear_pattern_dialog.py'
RUNNER_SEAM_ERROR = 'Execution error: l22 linear boom'
RUNNER_TYPED = 'RuntimeError: Execution error: l22 linear boom'
PATTERN_CALL = (
    "asm.pattern_linear(box_b, direction='+X', spacing=50.0 * mm, "
    "count=3, name='Pattern1')"
)
LONG_INSTANCE = 'comp_' + ('x' * 35)
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'

PART_BLOCK = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='box_outline',
    )
    return sk

part.extrude(outline, depth=side, name='Box')
"""


def _write_parts(folder: Path) -> None:
    (folder / 'box.kenforma').write_text(PART_BLOCK, encoding='utf-8')


def _assembly_body(
    *,
    host='asm',
    units_import='from kenforma.units import UnitSystem, mm',
    second=True,
    translate=True,
    extra='',
    inch=False,
    assign_inserts=True,
    seed_var='box_b',
    seed_name='box_b',
):
    unit = 'inch' if inch else 'mm'
    z = '3.0' if inch else '80.0'
    lines = [
        f"{host} = Assembly(",
        "    name='two_box',",
        f"    units=UnitSystem('{unit}', 'degree'),",
        ")",
    ]
    if assign_inserts:
        lines.append(f"box_a = {host}.insert('box.kenforma', name='box_a')")
        lines.append("box_a.fixed()")
    else:
        lines.append(f"{host}.insert('box.kenforma', name='box_a')")
    if second:
        if seed_var != seed_name:
            lines.append(
                f"{seed_var} = {host}.insert('box.kenforma', name={seed_name!r})")
        elif assign_inserts:
            lines.append(
                f"{seed_var} = {host}.insert('box.kenforma', name={seed_name!r})")
        else:
            lines.append(f"{host}.insert('box.kenforma', name={seed_name!r})")
        if translate:
            lines.append(
                f"{seed_var}.translate("
                f"0.0 * {unit}, 0.0 * {unit}, {z} * {unit})")
    body = '\n'.join(lines) + '\n'
    if extra:
        body += extra if extra.endswith('\n') else extra + '\n'
    header = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        f"{units_import}\n"
        "\n"
    )
    return header + body


def _assembly_source(folder: Path, **kwargs) -> str:
    _write_parts(folder)
    return _assembly_body(**kwargs)


def _write_stack(tmp_path, **kwargs) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    source = _assembly_source(folder, **kwargs)
    dest = folder / 'two_box.kenforma'
    dest.write_text(source, encoding='utf-8')
    return dest, source


def _run(source: str, file_path: str = '<unsaved>'):
    result = KenformaRunner().run_source(source, file_path)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


def _status_text(window) -> str:
    bar = getattr(window, '_statusbar', None)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    raw = str(label.text() or '') if label is not None else ''
    if raw.startswith('✗ ') or raw.startswith('✓ '):
        return raw[2:]
    return raw


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


def _every_dot_wrap(text: str) -> str:
    """Old wrap_note_breaks: ZWSP after every '.' including decimals."""
    clean = strip_zwsp(text)
    if 'pattern_linear(' not in clean:
        return clean
    return (
        clean.replace(', ', ',' + '\u200b' + ' ')
             .replace('(', '(' + '\u200b')
             .replace('.', '.' + '\u200b')
    )


def _wrapped_note_lines(text, font, width):
    from PyQt6.QtGui import QTextLayout, QTextOption

    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WordWrap)
    layout = QTextLayout(text, font)
    layout.setTextOption(option)
    layout.beginLayout()
    lines = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1, int(width)))
        chunk = text[line.textStart():line.textStart() + line.textLength()]
        lines.append(chunk)
    layout.endLayout()
    return lines


def _broken_decimal_lines(lines):
    """Wrap-opportunity segments that split a decimal (``50.`` / ``0``).

    QLabel word-wraps at U+200B, so a rendered line is a QTextLayout
    line further split on ZWSP. A mutant that inserts ZWSP after every
    dot splits ``50.0`` even when both halves still fit on one layout
    line.
    """
    segments = []
    for line in lines:
        segments.extend(line.split('\u200b'))
    broken = []
    for i, seg in enumerate(segments):
        shown = seg.rstrip()
        if not (len(shown) >= 2 and shown[-1] == '.' and shown[-2].isdigit()):
            continue
        nxt = segments[i + 1].lstrip() if i + 1 < len(segments) else ''
        if nxt[:1].isdigit():
            broken.append((seg, nxt))
    return broken


class PatternHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str, assembly, file_path=None):
        self._source = source
        self._assembly = assembly
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        messages, errors = [], []
        self._statusbar = SimpleNamespace(
            errors=errors,
            messages=messages,
            show_error=lambda m: errors.append(m),
            show_message=lambda m, **k: messages.append(m),
        )
        self._mate_result = SimpleNamespace(assembly=assembly)
        self._last_part = None
        self._dirty = False
        self._file_path = file_path

    def _replace_feature_source(self, after, *, label):
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        path = str(self._file_path) if self._file_path else '<unsaved>'
        result = KenformaRunner().run_source(self._source, path)
        if not result.success or result.assembly is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._assembly = result.assembly
        self._mate_result = result
        return result

    def _feature_source_undo(self):
        return self.stack


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def app_font_restored(qapp):
    """Put the application font back after a test that sets it.

    The 14 pt grey-row pins below call ``qapp.setFont``; without this the
    14 pt font leaked to every later test on the same xdist worker
    (``app_chrome`` group), e.g. the suggest_dims styled_fonts 14pt-200/320
    and plain-header pins (hw quick flake, #4379 FU).
    """
    from PyQt6.QtGui import QFont
    before = QFont(qapp.font())
    yield
    qapp.setFont(before)
    qapp.processEvents()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l22_linear_pattern.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def _load_assembly_file(window, qapp, dest):
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(getattr(window, '_mate_result', None), 'assembly', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    return dest


def _open_dialog(window):
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    from kenforma.ui.product_component_linear_pattern_dialog import (
        ComponentLinearPatternDialog,
    )

    dialog = ComponentLinearPatternDialog(None, window=window)
    window._component_linear_pattern_dialog = dialog
    assert isinstance(dialog, ClearDialogBase)
    return dialog


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_spec_constants(self):
        assert KEY == 'component_linear_pattern'
        assert TITLE == 'Component Linear Pattern…'
        assert KEYWORDS == (
            'linear pattern', 'component pattern', 'pattern', 'array',
            'repeat component',
        )
        assert GROUP == 'Assembly' and CTX == 'assembly'
        assert OBJECT_NAME == 'componentLinearPatternDialog'
        assert ASSEMBLY_ONLY == (
            'Component Linear Pattern works on an assembly. Open an assembly '
            'document first.')
        assert NEED_COMPONENT == (
            'This assembly has no components with their own variable. Insert a '
            'part with name= and its own variable in the script, then reopen '
            'Component Linear Pattern…')
        assert SPACING_NUMBER == (
            'Spacing must be a number of {unit}. Type 50 for 50 {unit} between '
            'copies.')
        assert SPACING_POSITIVE == (
            'Spacing must be more than 0. Type the distance between copies, '
            'such as 50.')
        assert NEED_UNIT == (
            'This script imports no length unit to write the spacing in. Add mm '
            'to its from kenforma.units import line, then reopen Component '
            'Linear Pattern…')
        assert COUNT_LABEL == 'Count (incl. seed)'
        assert COUNT_NUMBER == (
            'Count must be a whole number of 2 or more, counting the original. '
            'Type 3 for two copies.')
        assert COUNT_TOO_MANY == (
            'Count must be 100 or fewer from this dialog. Type a smaller count, '
            'or write the pattern call in the editor for more.')
        assert VERIFY_FAILED == (
            'Pattern {name!r} did not build {count} components after {line!r} '
            'at line {lineno}. The edit was rolled back. Close this dialog, '
            'check the seed component in the editor, then reopen Component '
            'Linear Pattern…')
        assert NOT_WRITTEN == (
            'The pattern was not added: {error}. Nothing was written. '
            'Close this dialog, then reopen Component Linear Pattern…')
        assert UNCHANGED == (
            'The pattern was not added: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Component Linear Pattern…')

    def test_reopen_wording(self):
        assert NEED_COMPONENT.endswith('then reopen Component Linear Pattern…')
        assert NEED_UNIT.endswith('then reopen Component Linear Pattern…')
        assert VERIFY_FAILED.endswith('then reopen Component Linear Pattern…')
        assert NOT_WRITTEN.endswith('then reopen Component Linear Pattern…')
        assert UNCHANGED.endswith('then reopen Component Linear Pattern…')
        blob = ' '.join((
            ASSEMBLY_ONLY, NEED_COMPONENT, SPACING_NUMBER, SPACING_POSITIVE,
            NEED_UNIT, COUNT_NUMBER, COUNT_TOO_MANY, VERIFY_FAILED,
            UNCHANGED, NOT_WRITTEN,
        ))
        assert 'try again' not in blob
        assert 'press OK again' not in blob
        assert 'Fix that line' not in blob
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' in VERIFY_FAILED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED


class TestDiscovery:
    def test_exactly_one_component_linear_pattern_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == KEY]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_57_component_linear_pattern')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('linear pattern', specs)[0].title == TITLE
        assert any(s.title == TITLE for s in filter_commands('array', specs))
        assert any(
            s.title == TITLE for s in filter_commands('repeat component', specs))
        ours = next(s for s in specs if s.key == KEY)
        recent = CommandSpec(
            'linear_recent', 'Linear Recent', ('linear recent',), group='File')
        ranked = [
            c.title for c in filter_commands('linear pattern', (ours, recent))]
        assert ranked[0] == TITLE


def test_hidden_in_part_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY for row in drawing)
    part_window = SimpleNamespace(
        _mate_result=None,
        _last_part=object(),
        _file_path=None,
    )
    part = bind_catalog(part_window, context='part')
    rows = [row for row in part if row.spec.key == KEY]
    assert rows
    assert spec_should_grey(rows[0].spec, part_window) is True
    assert component_linear_pattern_disabled_reason(part_window) == ASSEMBLY_ONLY


class TestGreyRows:
    def test_assembly_only_need_component_and_ready(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        ready_asm = _run(source, str(dest))
        none_dest, none_src = _write_stack(tmp_path / 'none', assign_inserts=False,
                                          second=False)
        none_asm = _run(none_src, str(none_dest))
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=ready_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: source),
        )
        missing = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=none_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: none_src),
        )
        part = SimpleNamespace(
            _last_part=object(), _mate_result=None,
            _editor=SimpleNamespace(text=lambda: PART_BLOCK),
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'),
            _editor=SimpleNamespace(text=lambda: ''),
        )
        assert component_linear_pattern_disabled_reason(None) == ASSEMBLY_ONLY
        assert component_linear_pattern_disabled_reason(part) == ASSEMBLY_ONLY
        assert component_linear_pattern_disabled_reason(drawing) == ASSEMBLY_ONLY
        assert component_linear_pattern_disabled_reason(missing) == NEED_COMPONENT
        assert component_linear_pattern_disabled_reason(assembly) == ''
        assert component_linear_pattern_command_enabled(assembly) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY)
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, assembly) is False


class TestSpacingField:
    def test_qt_free_validator(self):
        unit = 'mm'
        number = SPACING_NUMBER.format(unit=unit)
        value, error = parse_spacing('10²', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing('1_0', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing('٥٠', unit=unit)
        assert value == 50.0 and error == ''
        value, error = parse_spacing('2,5', unit=unit)
        assert value is None and error == COMMA_HINT
        assert echo_spacing(' 50 ') == '50'
        value, error = parse_spacing(' 50 ', unit=unit)
        assert value == 50.0 and error == ''
        value, error = parse_spacing('0', unit=unit)
        assert value is None and error == SPACING_POSITIVE
        value, error = parse_spacing('-5', unit=unit)
        assert value is None and error == SPACING_POSITIVE
        value, error = parse_spacing('', unit=unit)
        assert value is None and error == number


class TestCountField:
    def test_qt_free_validator(self):
        value, error = parse_count('10²')
        assert value is None and error == COUNT_NUMBER
        value, error = parse_count('1_0')
        assert value is None and error == COUNT_NUMBER
        value, error = parse_count('٣')
        assert value == 3 and error == ''
        value, error = parse_count('2,5')
        assert value is None and error == COMMA_HINT
        assert echo_count(' 3 ') == '3'
        value, error = parse_count(' 3 ')
        assert value == 3 and error == ''
        value, error = parse_count('2.5')
        assert value is None and error == COUNT_NUMBER
        value, error = parse_count('1')
        assert value is None and error == COUNT_NUMBER
        value, error = parse_count('101')
        assert value is None and error == COUNT_TOO_MANY
        value, error = parse_count('3.0')
        assert value == 3 and error == ''


def test_count_zero_and_negative_refuse():
    for text in ('0', '-1', '-5', '-2.0'):
        value, error = parse_count(text)
        assert value is None, text
        assert error == COUNT_NUMBER, (text, error)


class TestEmit:
    def test_appended_line_and_second_name(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        edit = plan_component_linear_pattern(
            source, 'box_b', '+X', 50.0, 3, unit='mm')
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(PATTERN_CALL) == 1
        assert _last_stmt(edit.text) == PATTERN_CALL
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert rebuilt.success
        assert rebuilt.assembly.pattern('Pattern1') is not None

        again = plan_component_linear_pattern(
            edit.text, 'box_b', '+X', 50.0, 3, unit='mm')
        assert "name='Pattern2'" in _last_stmt(again.text)
        assert next_pattern_name(edit.text) == 'Pattern2'

    def test_host_a_and_seed_variable(self, tmp_path):
        dest, source = _write_stack(tmp_path, host='a')
        edit = plan_component_linear_pattern(
            source, 'box_b', '+X', 50.0, 3, unit='mm')
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text).startswith('a.pattern_linear(')
        rod_dest, rod_src = _write_stack(
            tmp_path / 'rod', seed_var='rod', seed_name='push_rod')
        rod_edit = plan_component_linear_pattern(
            rod_src, 'push_rod', '+X', 50.0, 3, unit='mm')
        assert isinstance(rod_edit, SourceEdit), rod_edit
        assert 'pattern_linear(rod,' in _last_stmt(rod_edit.text)
        assert "name='push_rod'" not in _last_stmt(rod_edit.text).split('(')[1]
        rebuilt = KenformaRunner().run_source(rod_edit.text, str(rod_dest))
        assert rebuilt.success
        names = [i.name for i in rebuilt.assembly.instances]
        assert 'push_rod' in names
        assert 'Pattern1.instance_1' in names

    def test_inch_file_writes_inch(self, tmp_path):
        dest, source = _write_stack(
            tmp_path,
            units_import='from kenforma.units import UnitSystem, inch',
            inch=True)
        edit = plan_component_linear_pattern(
            source, 'box_b', '+X', 2.0, 3, unit='inch')
        assert isinstance(edit, SourceEdit), edit
        assert "spacing=2.0 * inch" in _last_stmt(edit.text)
        assert emit_pattern_linear_call(
            'box_b', '+X', 2.0, 3, 'Pattern1',
            unit='inch').endswith("name='Pattern1')")
        assert '2.0 * inch' in emit_pattern_linear_call(
            'box_b', '+X', 2.0, 3, 'Pattern1', unit='inch')


class TestSharedBaseAst:
    def test_dialog_subclasses_base_and_no_local_helpers(self):
        forbidden = {'_refusal_ink', '_theme_colors', '_fit_note'}
        dialog_tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [node for node in dialog_tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) == 1
        bases = [ast.unparse(base) for base in classes[0].bases]
        assert bases == ['ClearDialogBase']
        for path in (ADAPTER, DIALOG, CMD_57):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & forbidden), (path.name, names & forbidden)
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        top = [
            node.module for node in adapter.body
            if isinstance(node, ast.ImportFrom)
        ]
        assert 'kenforma.ui.product_clear_dialog_base' not in top
        assert 'kenforma.runner' not in top
        assert not any(
            (node.module or '').startswith('kenforma.export')
            for node in adapter.body if isinstance(node, ast.ImportFrom)
        )

    def test_window_fixture_uses_dispose_window(self):
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        fixture = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == 'window')
        calls = [
            getattr(child.func, 'id', '')
            for child in ast.walk(fixture)
            if isinstance(child, ast.Call)
        ]
        assert 'dispose_window' in calls
        assert 'closing' not in calls


class TestImportHygiene:
    def test_cmd_57_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_57_component_linear_pattern\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "kenforma.ui.product_component_linear_pattern_dialog" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr

    def test_bind_does_not_import_dialog(self, monkeypatch):
        monkeypatch.delitem(sys.modules, 'kenforma.ui.product_clear_dialog_base', raising=False)
        sys.modules.pop(
            'kenforma.ui.product_component_linear_pattern_dialog', None)
        trigger = bind_component_linear_pattern(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules
        assert (
            'kenforma.ui.product_component_linear_pattern_dialog'
            not in sys.modules)


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = [inst.name for inst in assembly.instances]
        assert preflight_component_linear_pattern(
            assembly, 'box_b', '+X', 50.0, 3, 'Pattern1',
            unit='mm') == ''
        assert [inst.name for inst in assembly.instances] == before
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        from kenforma.assembly import Assembly
        from kenforma.ui import product_component_linear_pattern as adapter

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_component_linear_pattern(
            source, 'box_b', '+X', 50.0, 3, unit='mm')
        real_verify = adapter._verify_edited_source
        real_pl = Assembly.pattern_linear

        def verify_skip(*a, **k):
            def no_clone(self, *args, **kwargs):
                return None
            monkeypatch.setattr(Assembly, 'pattern_linear', no_clone)
            try:
                return real_verify(*a, **k)
            finally:
                monkeypatch.setattr(Assembly, 'pattern_linear', real_pl)

        monkeypatch.setattr(adapter, '_verify_edited_source', verify_skip)
        env_before = dict(os.environ)
        refused = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        assert str(refused) == VERIFY_FAILED.format(
            name='Pattern1', count=3, line=PATTERN_CALL,
            lineno=planned.call_line)
        assert host._source.encode() == before

    def test_post_write_raise_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_component_linear_pattern._verify_edited_source',
            boom)
        env_before = dict(os.environ)
        refused = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'Nothing was written' not in want
        assert 'The edit was rolled back' in want
        assert host._source.encode() == before

    def test_pre_write_raise_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_component_linear_pattern'
            '.preflight_component_linear_pattern', boom)
        env_before = dict(os.environ)
        refused = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_WRITTEN.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'The edit was rolled back' not in want
        assert 'Nothing was written' in want
        assert host._source.encode() == before
        assert host.writes == []

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3'))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        monkeypatch.setenv(CHECKPOINT_ENV, '1')
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        seen = []
        real = KenformaRunner.run_source

        def spy(self, text, *a, **k):
            seen.append((
                os.environ.get(CHECKPOINT_ENV),
                os.environ.get(NO_CACHE_ENV),
            ))
            return real(self, text, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run_source', spy)
        real_run = KenformaRunner.run

        def spy_run(self, path, *a, **k):
            seen.append((
                os.environ.get(CHECKPOINT_ENV),
                os.environ.get(NO_CACHE_ENV),
            ))
            return real_run(self, path, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run', spy_run)
        edit = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3'))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ

    def test_wrap_note_breaks_strip_for_copy(self):
        note = VERIFY_FAILED.format(
            name='Pattern1', count=3, line=PATTERN_CALL, lineno=13)
        wrapped = wrap_note_breaks(note)
        assert '\u200b' in wrapped
        assert ', ' in note
        assert ',\u200b ' in wrapped
        assert strip_zwsp(wrapped) == note
        assert '\u200b' not in strip_zwsp(wrapped)

    def test_wrap_note_breaks_keeps_decimal_not_attr_dot(self):
        decimal = wrap_note_breaks('spacing=50.0 * mm')
        assert '50.0' in decimal
        assert '\u200b' not in decimal[decimal.find('50.0'):decimal.find('50.0') + 4]
        text = 'asm.pattern_linear(box_b, spacing=50.0 * mm)'
        wrapped = wrap_note_breaks(text)
        assert '50.0' in wrapped
        assert '50.\u200b0' not in wrapped
        assert 'asm.\u200bpattern_linear' in wrapped
        mutant = _every_dot_wrap(text)
        assert '50.\u200b0' in mutant
        assert '50.0' not in mutant


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ['13px', '14pt'])
def test_verify_failed_wrap_keeps_decimal_at_min_width(qapp, tmp_path, font_spec):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = _open_dialog(host)
    try:
        font = QFont(dialog.font())
        if font_spec.endswith('px'):
            font.setPixelSize(int(font_spec[:-2]))
        else:
            font.setPointSize(int(font_spec[:-2]))
        dialog.setFont(font)
        dialog.show()
        _pump(qapp)
        note_text = VERIFY_FAILED.format(
            name='Pattern1', count=3, line=PATTERN_CALL, lineno=13)
        assert '50.0' in note_text
        dialog.set_status(note_text)
        _pump(qapp)
        note = dialog._note
        note.setFont(font)
        dialog.resize(max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
        dialog._fit_note()
        _pump(qapp)
        width = max(int(note.width()), 1)
        wrapped = note.text()
        lines = _wrapped_note_lines(wrapped, note.font(), width)
        assert lines
        assert _broken_decimal_lines(lines) == []
        joined = ''.join(line.replace('\u200b', '') for line in lines)
        assert '50.0' in joined
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in dialog._error
        assert '\u200b' not in note.toolTip()
        assert strip_zwsp(wrapped) == note_text
        mutant = _every_dot_wrap(note_text)
        mutant_lines = _wrapped_note_lines(mutant, note.font(), width)
        assert _broken_decimal_lines(mutant_lines), (
            font_spec, width, mutant_lines)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


def _grey_reason_fits(window, qapp, tmp_path, reason, query, shot_name):
    from PyQt6.QtGui import QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        pal._query.setText(query)
        _pump(qapp)
        item, _row = _row_item(pal, KEY)
        assert item.toolTip() == reason
        full = f'{TITLE}    {reason}'
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        shown = item.text()
        if metrics.horizontalAdvance(full) <= available:
            assert shown == full
        else:
            assert metrics.horizontalAdvance(full) > available
            assert shown.endswith('…') or shown.endswith('...')
        shot = Path(shots_dir(tmp_path)) / shot_name
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
        return str(shot)
    finally:
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_need_component_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest, _source = _write_stack(tmp_path, assign_inserts=False, second=False)
    _load_assembly_file(window, qapp, dest)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, NEED_COMPONENT, 'linear pattern',
        f'linear-pattern-need-component-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_assembly_only_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest = tmp_path / 'box.kenforma'
    dest.write_text(PART_BLOCK, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, ASSEMBLY_ONLY, 'linear pattern',
        f'linear-pattern-assembly-only-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_long_instance_elides_in_seed_combo(qapp, tmp_path, point_size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.product_component_linear_pattern_dialog import (
        ComponentLinearPatternDialog,
    )
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = ComponentLinearPatternDialog(None, window=host)
    try:
        if point_size is not None:
            font = QFont(dialog.font())
            font.setPointSize(point_size)
            dialog.setFont(font)
        dialog.show()
        dialog.resize(280, max(dialog.height(), 1))
        _pump(qapp)
        dialog._seed.blockSignals(True)
        dialog._seed.clear()
        dialog._seed.addItem(LONG_INSTANCE, LONG_INSTANCE)
        dialog._seed.blockSignals(False)
        dialog.resize(280, max(dialog.height(), 1))
        _pump(qapp)
        combo = dialog._seed
        full = combo.currentText()
        field = combo._edit_field_width()
        expected = combo.fontMetrics().elidedText(
            full, Qt.TextElideMode.ElideRight, field)
        assert combo.displayed_text() == expected
        assert combo.fontMetrics().horizontalAdvance(full) > field
        assert combo.displayed_text() != full
        assert len(full) == 40
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
def test_live_dialog_spacing_and_count_pins(qapp, tmp_path):
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        assert isinstance(dialog, ClearDialogBase)
        assert dialog._count.accessibleName() == COUNT_LABEL
        assert dialog._seed.currentData() == 'box_a'
        assert dialog._direction.currentData() == '+X'
        assert dialog._spacing.text() == ''
        assert dialog._count.text() == '3'
        assert dialog._ok.isEnabled() is False
        number = SPACING_NUMBER.format(unit='mm')
        dialog._spacing.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == number
        assert dialog._ok.isEnabled() is False
        dialog._spacing.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == number
        dialog._spacing.setText('٥٠')
        _pump(qapp)
        value, error = parse_spacing(dialog._spacing.text(), unit='mm')
        assert value == 50.0 and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._spacing.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == COMMA_HINT
        dialog._spacing.setText(' 50 ')
        _pump(qapp)
        assert dialog._spacing.text() == '50'
        dialog._spacing.setText('0')
        _pump(qapp)
        assert dialog._note.text() == SPACING_POSITIVE
        dialog._spacing.setText('-5')
        _pump(qapp)
        assert dialog._note.text() == SPACING_POSITIVE
        dialog._spacing.setText('')
        _pump(qapp)
        assert dialog._note.text() == number
        dialog._spacing.setText('50')
        _pump(qapp)
        dialog._count.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        dialog._count.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        dialog._count.setText('٣')
        _pump(qapp)
        value, error = parse_count(dialog._count.text())
        assert value == 3 and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._count.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == COMMA_HINT
        dialog._count.setText(' 3 ')
        _pump(qapp)
        assert dialog._count.text() == '3'
        dialog._count.setText('2.5')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        dialog._count.setText('1')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        dialog._count.setText('101')
        _pump(qapp)
        assert dialog._note.text() == COUNT_TOO_MANY
        dialog._count.setText('3.0')
        _pump(qapp)
        value, error = parse_count(dialog._count.text())
        assert value == 3 and error == ''
        assert dialog._ok.isEnabled() is True
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_need_unit_live_dialog(qapp, tmp_path):
    dest, source = _write_stack(
        tmp_path,
        units_import='from kenforma.units import UnitSystem',
        translate=False)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        dialog._spacing.setText('50')
        _pump(qapp)
        assert dialog._note.text() == NEED_UNIT
        assert dialog._ok.isEnabled() is False
        assert validate_component_linear_pattern(
            seed='box_b', spacing_text='50', count_text='3',
            unit='mm', source=source) == NEED_UNIT
    finally:
        _teardown(dialog)


def _drive_linear_pattern(
        window, qapp, monkeypatch, *, spacing='50', count='3', seed='box_b'):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    from kenforma.ui.product_component_linear_pattern_dialog import (
        ComponentLinearPatternDialog,
    )
    from ._ui_window import focus_for_keys, present_active

    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    real_load = window._viewport.load_assembly
    window._viewport.load_assembly = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    present_active(window)
    focus_for_keys(window, window._editor)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'linear pattern')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_component_linear_pattern_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if (isinstance(widget, ComponentLinearPatternDialog)
                        and widget.isVisible()):
                    dlg = widget
                    break
        seen['is_base'] = isinstance(dlg, ClearDialogBase)
        if dlg is None:
            return
        seen['seeds'] = (
            dlg._seed.currentData(), dlg._direction.currentData(),
            dlg._spacing.text(), dlg._count.text(),
        )
        for index in range(dlg._seed.count()):
            if dlg._seed.itemData(index) == seed:
                dlg._seed.setCurrentIndex(index)
                break
        plus_x = None
        for index in range(dlg._direction.count()):
            if dlg._direction.itemData(index) == '+X':
                plus_x = index
                break
        if plus_x is not None:
            dlg._direction.setCurrentIndex(plus_x)
        dlg._spacing.setFocus()
        dlg._spacing.setText('')
        QTest.keyClicks(dlg._spacing, spacing)
        dlg._count.setFocus()
        dlg._count.setText('')
        QTest.keyClicks(dlg._count, count)
        _pump(qapp, 4)
        seen['note'] = dlg._note.text()
        seen['ok_enabled'] = dlg._ok.isEnabled()
        if dlg._ok.isEnabled():
            QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        else:
            dlg.reject()
        seen['committed'] = getattr(dlg, 'committed', None)

    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    return seen, runs, writes, loads


def _assert_pattern_pose(assembly):
    names = [i.name for i in assembly.instances]
    assert names == [
        'box_a', 'box_b', 'Pattern1.instance_1', 'Pattern1.instance_2']
    pattern = assembly.pattern('Pattern1')
    assert pattern is not None
    seed = assembly.get_instance('box_b')
    one = assembly.get_instance('Pattern1.instance_1')
    two = assembly.get_instance('Pattern1.instance_2')
    np.testing.assert_allclose(
        one.transform[:3, 3], seed.transform[:3, 3] + np.array([0.05, 0, 0]),
        atol=1e-12)
    np.testing.assert_allclose(
        two.transform[:3, 3], seed.transform[:3, 3] + np.array([0.10, 0, 0]),
        atol=1e-12)
    np.testing.assert_allclose(
        one.transform[:3, :3], seed.transform[:3, :3], atol=1e-12)
    np.testing.assert_allclose(
        two.transform[:3, :3], seed.transform[:3, :3], atol=1e-12)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_linear_pattern(
        window, qapp, monkeypatch, spacing='50', count='3', seed='box_b')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert PATTERN_CALL in text and _last_stmt(text) == PATTERN_CALL
    rebuilt = window._mate_result.assembly
    _assert_pattern_pose(rebuilt)
    call_line = len(text.splitlines())
    assert _status_text(window) == f"Added {PATTERN_CALL} at line {call_line}."
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    window._run_now()
    _pump(qapp)
    _assert_pattern_pose(window._mate_result.assembly)
    shot = Path(shots_dir(tmp_path)) / f'linear-pattern-dialog-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()


@pytest.mark.xdist_group('app_chrome')
def test_ctrl_z_restores_model(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._ui_window import focus_for_keys, present_active

    _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    before_names = [i.name for i in window._mate_result.assembly.instances]
    seen, _runs, writes, _loads = _drive_linear_pattern(
        window, qapp, monkeypatch, spacing='50', count='3', seed='box_b')
    assert seen.get('committed') is True
    assert writes
    assert window._mate_result.assembly.pattern('Pattern1') is not None
    assert [i.name for i in window._mate_result.assembly.instances] == (
        before_names + ['Pattern1.instance_1', 'Pattern1.instance_2'])
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    assy = window._mate_result.assembly
    assert [i.name for i in assy.instances] == before_names
    with pytest.raises(KeyError):
        assy.pattern('Pattern1')


@pytest.mark.xdist_group('app_chrome')
def test_need_component_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, assign_inserts=False, second=False)
    _load_assembly_file(window, qapp, dest)
    assert component_linear_pattern_disabled_reason(window) == NEED_COMPONENT
    added = (
        source.rstrip() + "\n"
        "box_b = asm.insert('box.kenforma', name='box_b')\n"
        "box_b.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)\n"
    )
    window._replace_feature_source(added, label='insert seed part')
    window._run_now_after_edit()
    _pump(qapp)
    assert component_linear_pattern_disabled_reason(window) == ''
    seen, runs, writes, _loads = _drive_linear_pattern(
        window, qapp, monkeypatch, spacing='50', count='3', seed='box_b')
    assert seen.get('first') == TITLE
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == PATTERN_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_need_unit_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(
        tmp_path,
        units_import='from kenforma.units import UnitSystem',
        translate=False)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_linear_pattern(
        window, qapp, monkeypatch, spacing='50', count='3')
    assert seen.get('note') == NEED_UNIT
    assert seen.get('ok_enabled') is False
    assert writes == []
    fixed = source.replace(
        'from kenforma.units import UnitSystem',
        'from kenforma.units import UnitSystem, mm')
    window._replace_feature_source(fixed, label='import mm')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_linear_pattern(
        window, qapp, monkeypatch, spacing='50', count='3')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert "spacing=50.0 * mm" in _last_stmt(window._editor.text())
    assert len(runs) == 1
