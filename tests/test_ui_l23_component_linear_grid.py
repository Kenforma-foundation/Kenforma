"""
tests/test_ui_l23_component_linear_grid.py
==========================================
Ctrl+K Component Linear Pattern… optional second direction.

Writes the shipped ``direction_2`` / ``spacing_2`` / ``count_2`` kwargs.
Qt-free pins run without a display. Real-window e2e uses Ctrl+K / OK /
Ctrl+Z.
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
from kenforma.ui.product_component_linear_pattern import (
    CHECKPOINT_ENV,
    COUNT_2_LABEL,
    COUNT_2_NUMBER,
    GRID_TOO_MANY,
    NEED_UNIT,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    SECOND_NONE,
    SECOND_PARALLEL,
    SPACING_2_HINT,
    SPACING_2_NUMBER,
    SPACING_2_POSITIVE,
    SPACING_HINT,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_component_linear_pattern_to_window,
    bind_component_linear_pattern,
    echo_count_2,
    echo_spacing_2,
    emit_pattern_linear_call,
    parse_count,
    parse_count_2,
    parse_spacing_2,
    plan_component_linear_pattern,
    preflight_component_linear_pattern,
    second_axis_on,
    strip_zwsp,
    validate_component_linear_pattern,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack

from ._dialog_fit import assert_form_labels_fit, assert_note_clear_of_ok


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_57 = UI / 'product_commands' / 'cmd_57_component_linear_pattern.py'
ADAPTER = UI / 'product_component_linear_pattern.py'
DIALOG = UI / 'product_component_linear_pattern_dialog.py'
RUNNER_SEAM_ERROR = 'Execution error: l23 linear grid boom'
RUNNER_TYPED = 'RuntimeError: Execution error: l23 linear grid boom'
PATTERN_1D = (
    "asm.pattern_linear(box_b, direction='+X', spacing=50.0 * mm, "
    "count=3, name='Pattern1')"
)
GRID_CALL = (
    "asm.pattern_linear(box_b, direction='+X', spacing=50.0 * mm, "
    "count=3, direction_2='+Y', spacing_2=60.0 * mm, count_2=2, "
    "name='Pattern1')"
)
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
GRID_OFFSETS = (
    (0.05, 0.0, 0.0),
    (0.10, 0.0, 0.0),
    (0.0, 0.06, 0.0),
    (0.05, 0.06, 0.0),
    (0.10, 0.06, 0.0),
)
GRID_NAMES = [
    'box_a', 'box_b',
    'Pattern1.instance_1', 'Pattern1.instance_2', 'Pattern1.instance_3',
    'Pattern1.instance_4', 'Pattern1.instance_5',
]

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
        if assign_inserts or seed_var != seed_name:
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


def _set_combo(combo, value) -> None:
    for index in range(combo.count()):
        if combo.itemData(index) == value:
            combo.setCurrentIndex(index)
            return
    raise AssertionError(f'no combo value {value!r}')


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
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l23_linear_grid.ini'), QSettings.Format.IniFormat))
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


def _grid_selection(
        seed='box_b', direction='+X', spacing='50', count='3',
        direction_2='+Y', spacing_2='60', count_2='2'):
    return (seed, direction, spacing, count, direction_2, spacing_2, count_2)


def _assert_grid_pose(assembly):
    names = [i.name for i in assembly.instances]
    assert names == GRID_NAMES
    pattern = assembly.pattern('Pattern1')
    assert pattern is not None
    seed = assembly.get_instance('box_b')
    for index, offset in enumerate(GRID_OFFSETS, start=1):
        inst = assembly.get_instance(f'Pattern1.instance_{index}')
        np.testing.assert_allclose(
            inst.transform[:3, 3],
            seed.transform[:3, 3] + np.array(offset),
            atol=1e-12)
        np.testing.assert_allclose(
            inst.transform[:3, :3], seed.transform[:3, :3], atol=1e-12)


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_second_axis_refusals(self):
        assert SECOND_PARALLEL == (
            'The second direction runs along the first. Pick a direction at '
            'right angles to it, such as +Y.')
        assert SPACING_2_NUMBER == (
            'Second spacing must be a number of {unit}. Type 60 for 60 {unit} '
            'between rows.')
        assert SPACING_2_POSITIVE == (
            'Second spacing must be more than 0. Type the distance between '
            'rows, such as 60.')
        assert COUNT_2_NUMBER == (
            'Second count must be a whole number of 2 or more, counting the '
            'first row. Type 2 for one more row.')
        assert GRID_TOO_MANY == (
            'Count times second count must be 100 or fewer from this dialog. '
            'Type smaller counts, such as 10 and 10.')
        assert SPACING_HINT == 'Distance between copies, such as 50'
        assert SPACING_2_HINT == 'Distance between rows, such as 60'
        assert COUNT_2_LABEL == 'Second count (incl. first row)'
        assert NEED_UNIT.endswith('then reopen Component Linear Pattern…')

    def test_reopen_wording_on_new_refusals(self):
        blob = ' '.join((
            SECOND_PARALLEL, SPACING_2_NUMBER, SPACING_2_POSITIVE,
            COUNT_2_NUMBER, GRID_TOO_MANY, NEED_UNIT, NOT_WRITTEN, UNCHANGED,
            VERIFY_FAILED,
        ))
        assert 'try again' not in blob
        assert 'press OK again' not in blob
        assert 'Fix that line' not in blob


class TestSpacing2Field:
    def test_qt_free_validator(self):
        unit = 'mm'
        number = SPACING_2_NUMBER.format(unit=unit)
        value, error = parse_spacing_2('10²', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing_2('1_0', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing_2('٦٠', unit=unit)
        assert value == 60.0 and error == ''
        value, error = parse_spacing_2('2,5', unit=unit)
        assert value is None and error == COMMA_HINT
        assert echo_spacing_2(' 60 ') == '60'
        value, error = parse_spacing_2(' 60 ', unit=unit)
        assert value == 60.0 and error == ''
        value, error = parse_spacing_2('0', unit=unit)
        assert value is None and error == SPACING_2_POSITIVE
        value, error = parse_spacing_2('', unit=unit)
        assert value is None and error == number


class TestCount2Field:
    def test_qt_free_validator(self):
        value, error = parse_count_2('10²')
        assert value is None and error == COUNT_2_NUMBER
        value, error = parse_count_2('1_0')
        assert value is None and error == COUNT_2_NUMBER
        value, error = parse_count_2('٢')
        assert value == 2 and error == ''
        value, error = parse_count_2('2,5')
        assert value is None and error == COMMA_HINT
        assert echo_count_2(' 2 ') == '2'
        value, error = parse_count_2(' 2 ')
        assert value == 2 and error == ''
        value, error = parse_count_2('1')
        assert value is None and error == COUNT_2_NUMBER
        value, error = parse_count_2('2.0')
        assert value == 2 and error == ''


class TestValidateGrid:
    def test_parallel_and_grid_cap(self, tmp_path):
        _dest, source = _write_stack(tmp_path)
        kwargs = dict(
            seed='box_b', spacing_text='50', count_text='3', unit='mm',
            source=source, direction='+X', spacing_2_text='60',
            count_2_text='2')
        assert validate_component_linear_pattern(
            direction_2='+X', **kwargs) == SECOND_PARALLEL
        assert validate_component_linear_pattern(
            direction_2='-X', **kwargs) == SECOND_PARALLEL
        assert validate_component_linear_pattern(
            direction_2='+Z', **kwargs) == ''
        assert validate_component_linear_pattern(
            seed='box_b', spacing_text='50', count_text='10', unit='mm',
            source=source, direction='+X', direction_2='+Y',
            spacing_2_text='60', count_2_text='11') == GRID_TOO_MANY
        assert validate_component_linear_pattern(
            seed='box_b', spacing_text='50', count_text='10', unit='mm',
            source=source, direction='+X', direction_2='+Y',
            spacing_2_text='60', count_2_text='10') == ''
        assert parse_count('10') == (10, '')
        assert parse_count_2('10') == (10, '')

    def test_none_ignores_second_fields(self, tmp_path):
        _dest, source = _write_stack(tmp_path)
        assert validate_component_linear_pattern(
            seed='box_b', spacing_text='50', count_text='3', unit='mm',
            source=source, direction='+X', direction_2=SECOND_NONE,
            spacing_2_text='abc', count_2_text='nope') == ''
        assert second_axis_on(SECOND_NONE) is False
        assert second_axis_on(None) is False
        assert second_axis_on('+Y') is True


class TestEmit:
    def test_grid_kwarg_order_and_1d_byte_equal(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        one = emit_pattern_linear_call(
            'box_b', '+X', 50.0, 3, 'Pattern1')
        ignored = emit_pattern_linear_call(
            'box_b', '+X', 50.0, 3, 'Pattern1',
            direction_2=SECOND_NONE, spacing_2=60.0, count_2=2)
        assert one == PATTERN_1D
        assert ignored == one
        grid = emit_pattern_linear_call(
            'box_b', '+X', 50.0, 3, 'Pattern1',
            direction_2='+Y', spacing_2=60.0, count_2=2)
        assert grid == GRID_CALL
        assert grid.index("direction='+X'") < grid.index('spacing=')
        assert grid.index('spacing=') < grid.index('count=3')
        assert grid.index('count=3') < grid.index("direction_2='+Y'")
        assert grid.index("direction_2='+Y'") < grid.index('spacing_2=')
        assert grid.index('spacing_2=') < grid.index('count_2=2')
        assert grid.index('count_2=2') < grid.index("name='Pattern1'")
        edit = plan_component_linear_pattern(
            source, 'box_b', '+X', 50.0, 3, unit='mm',
            direction_2='+Y', spacing_2=60.0, count_2=2)
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text) == GRID_CALL
        none_edit = plan_component_linear_pattern(
            source, 'box_b', '+X', 50.0, 3, unit='mm',
            direction_2=SECOND_NONE, spacing_2=60.0, count_2=2)
        assert _last_stmt(none_edit.text) == PATTERN_1D
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert rebuilt.success
        _assert_grid_pose(rebuilt.assembly)

    def test_inch_file_writes_spacing_2(self, tmp_path):
        dest, source = _write_stack(
            tmp_path,
            units_import='from kenforma.units import UnitSystem, inch',
            inch=True)
        edit = plan_component_linear_pattern(
            source, 'box_b', '+X', 2.0, 3, unit='inch',
            direction_2='+Y', spacing_2=2.0, count_2=2)
        assert isinstance(edit, SourceEdit), edit
        assert "spacing_2=2.0 * inch" in _last_stmt(edit.text)
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert rebuilt.success
        assert rebuilt.assembly.pattern('Pattern1') is not None


class TestSharedBaseAst:
    def test_dialog_subclasses_base_and_no_local_helpers(self):
        forbidden = {'_refusal_ink', '_theme_colors', '_fit_note'}
        dialog_tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [
            node for node in dialog_tree.body if isinstance(node, ast.ClassDef)]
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
    def test_preflight_2d_deepcopy_not_export(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = [inst.name for inst in assembly.instances]
        assert preflight_component_linear_pattern(
            assembly, 'box_b', '+X', 50.0, 3, 'Pattern1',
            unit='mm', direction_2='+Y', spacing_2=60.0, count_2=2) == ''
        assert [inst.name for inst in assembly.instances] == before
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_count_6_first_row_only(self, tmp_path, monkeypatch):
        from kenforma.assembly import Assembly
        from kenforma.ui import product_component_linear_pattern as adapter

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_component_linear_pattern(
            source, 'box_b', '+X', 50.0, 3, unit='mm',
            direction_2='+Y', spacing_2=60.0, count_2=2)
        real_verify = adapter._verify_edited_source
        real_pl = Assembly.pattern_linear

        def verify_skip(*a, **k):
            def first_row(self, instance, direction='+X', spacing=None,
                          count=2, direction_2=None, spacing_2=None,
                          count_2=None, name=None):
                return real_pl(
                    self, instance, direction=direction, spacing=spacing,
                    count=count, name=name)
            monkeypatch.setattr(Assembly, 'pattern_linear', first_row)
            try:
                return real_verify(*a, **k)
            finally:
                monkeypatch.setattr(Assembly, 'pattern_linear', real_pl)

        monkeypatch.setattr(adapter, '_verify_edited_source', verify_skip)
        env_before = dict(os.environ)
        refused = apply_component_linear_pattern_to_window(
            host, _grid_selection())
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        assert str(refused) == VERIFY_FAILED.format(
            name='Pattern1', count=6, line=GRID_CALL,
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
            host, _grid_selection())
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error=RUNNER_TYPED)
        assert str(refused) == want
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
            host, _grid_selection())
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_WRITTEN.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert host._source.encode() == before
        assert host.writes == []

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        env_before = dict(os.environ)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_component_linear_pattern_to_window(
            host, _grid_selection())
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)

    def test_none_writes_1d_byte_equal(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        edit = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3', SECOND_NONE, 'abc', '2'))
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(host._source) == PATTERN_1D
        assert emit_pattern_linear_call(
            'box_b', '+X', 50.0, 3, 'Pattern1') == PATTERN_1D


def _drive_linear_grid(
        window, qapp, monkeypatch, *, spacing='50', count='3', seed='box_b',
        direction='+X', direction_2='+Y', spacing_2='60', count_2='2'):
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
        _set_combo(dlg._seed, seed)
        _set_combo(dlg._direction, direction)
        dlg._spacing.setFocus()
        dlg._spacing.setText('')
        QTest.keyClicks(dlg._spacing, spacing)
        dlg._count.setFocus()
        dlg._count.setText('')
        QTest.keyClicks(dlg._count, count)
        _set_combo(dlg._direction_2, direction_2)
        if spacing_2 is not None:
            dlg._spacing_2.setFocus()
            dlg._spacing_2.setText('')
            if dlg._spacing_2.isEnabled():
                QTest.keyClicks(dlg._spacing_2, spacing_2)
            else:
                dlg._spacing_2.setText(spacing_2)
        if count_2 is not None:
            dlg._count_2.setFocus()
            dlg._count_2.setText('')
            if dlg._count_2.isEnabled():
                QTest.keyClicks(dlg._count_2, count_2)
            else:
                dlg._count_2.setText(count_2)
        _pump(qapp, 4)
        seen['note'] = dlg._note.text()
        seen['ok_enabled'] = dlg._ok.isEnabled()
        seen['second'] = (
            dlg._direction_2.currentData(), dlg._spacing_2.text(),
            dlg._count_2.text(), dlg._spacing_2.isEnabled())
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


@pytest.mark.xdist_group('app_chrome')
def test_live_dialog_placeholders_and_second_axis(qapp, tmp_path):
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        assert isinstance(dialog, ClearDialogBase)
        assert dialog._spacing.placeholderText() == SPACING_HINT
        assert dialog._spacing_2.placeholderText() == SPACING_2_HINT
        assert dialog._spacing.text() == ''
        assert dialog._count_2.accessibleName() == COUNT_2_LABEL
        assert dialog._direction_2.currentData() == SECOND_NONE
        assert dialog._spacing_2.isEnabled() is False
        assert dialog._count_2.isEnabled() is False
        assert dialog._count_2.text() == '2'
        _set_combo(dialog._seed, 'box_b')
        dialog._spacing.setText('50')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        dialog._spacing_2.setText('abc')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        assert dialog._note.text() == ''
        _set_combo(dialog._direction_2, '+Y')
        _pump(qapp)
        assert dialog._spacing_2.isEnabled() is True
        assert dialog._count_2.isEnabled() is True
        number = SPACING_2_NUMBER.format(unit='mm')
        dialog._spacing_2.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == number
        assert dialog._ok.isEnabled() is False
        dialog._spacing_2.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == number
        dialog._spacing_2.setText('٦٠')
        _pump(qapp)
        value, error = parse_spacing_2(dialog._spacing_2.text(), unit='mm')
        assert value == 60.0 and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._spacing_2.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == COMMA_HINT
        dialog._spacing_2.setText(' 60 ')
        _pump(qapp)
        assert dialog._spacing_2.text() == '60'
        dialog._spacing_2.setText('0')
        _pump(qapp)
        assert dialog._note.text() == SPACING_2_POSITIVE
        dialog._spacing_2.setText('')
        _pump(qapp)
        assert dialog._note.text() == number
        dialog._spacing_2.setText('60')
        _pump(qapp)
        dialog._count_2.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == COUNT_2_NUMBER
        dialog._count_2.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == COUNT_2_NUMBER
        dialog._count_2.setText('٢')
        _pump(qapp)
        value, error = parse_count_2(dialog._count_2.text())
        assert value == 2 and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._count_2.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == COMMA_HINT
        dialog._count_2.setText(' 2 ')
        _pump(qapp)
        assert dialog._count_2.text() == '2'
        dialog._count_2.setText('1')
        _pump(qapp)
        assert dialog._note.text() == COUNT_2_NUMBER
        dialog._count_2.setText('2.0')
        _pump(qapp)
        value, error = parse_count_2(dialog._count_2.text())
        assert value == 2 and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._count.setText('10')
        dialog._count_2.setText('11')
        _pump(qapp)
        assert dialog._note.text() == GRID_TOO_MANY
        assert dialog._ok.isEnabled() is False
        dialog._count_2.setText('10')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        _set_combo(dialog._direction, '+X')
        _set_combo(dialog._direction_2, '+X')
        dialog._count.setText('3')
        dialog._count_2.setText('2')
        _pump(qapp)
        assert dialog._note.text() == SECOND_PARALLEL
        _set_combo(dialog._direction_2, '-X')
        _pump(qapp)
        assert dialog._note.text() == SECOND_PARALLEL
        _set_combo(dialog._direction_2, '+Z')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        _set_combo(dialog._direction_2, SECOND_NONE)
        dialog._spacing_2.setText('abc')
        _pump(qapp)
        assert dialog._spacing_2.isEnabled() is False
        assert dialog._ok.isEnabled() is True
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ['13px', '14pt'])
def test_new_widgets_fit_and_note_above_ok(qapp, tmp_path, font_spec):
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from PyQt6.QtWidgets import QFormLayout
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_font = QFont(app.font())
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
        _set_combo(dialog._direction_2, '+Y')
        dialog.set_status(GRID_TOO_MANY)
        dialog.adjustSize()
        _pump(qapp)
        widgets = (
            dialog._direction_2, dialog._spacing_2, dialog._count_2,
            dialog._spacing)
        for widget in widgets:
            assert widget.isVisible()
        labels = (
            dialog._direction_2_label, dialog._spacing_2_label,
            dialog._count_2_label, dialog._spacing_label)
        form = dialog._form
        column = 0
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            if item is None:
                continue
            column = max(column, int(item.geometry().width()))
        assert column > 0
        assert_form_labels_fit(dialog, form, labels, column)
        assert_note_clear_of_ok(dialog, tag=(font_spec,))
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.setFont(previous_font)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
        assert app.font() == previous_font
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.setFont(previous_font)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e_grid(window, qapp, tmp_path, monkeypatch, cache):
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
    seen, runs, writes, loads = _drive_linear_grid(
        window, qapp, monkeypatch)
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert GRID_CALL in text and _last_stmt(text) == GRID_CALL
    rebuilt = window._mate_result.assembly
    _assert_grid_pose(rebuilt)
    call_line = len(text.splitlines())
    assert _status_text(window) == f'Added {GRID_CALL} at line {call_line}.'
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    window._run_now()
    _pump(qapp)
    _assert_grid_pose(window._mate_result.assembly)
    shot = Path(shots_dir(tmp_path)) / f'linear-grid-dialog-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    assert [i.name for i in window._mate_result.assembly.instances] == [
        'box_a', 'box_b']


@pytest.mark.xdist_group('app_chrome')
def test_need_unit_reopen_then_ok_grid(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(
        tmp_path,
        units_import='from kenforma.units import UnitSystem',
        translate=False)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_linear_grid(
        window, qapp, monkeypatch)
    assert seen.get('note') == NEED_UNIT
    assert seen.get('ok_enabled') is False
    assert writes == []
    fixed = source.replace(
        'from kenforma.units import UnitSystem',
        'from kenforma.units import UnitSystem, mm')
    window._replace_feature_source(fixed, label='import mm')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_linear_grid(
        window, qapp, monkeypatch)
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == GRID_CALL
    assert len(runs) == 1
