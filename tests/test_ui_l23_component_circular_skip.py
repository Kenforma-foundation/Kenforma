"""
tests/test_ui_l23_component_circular_skip.py
===========================================
Ctrl+K Component Circular Pattern… optional Skip field.

Writes the shipped ``skip=`` kwarg. Qt-free pins run without a
display. Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import ast
import math
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_component_circular_pattern import (
    ANGLE_HINT,
    CHECKPOINT_ENV,
    NEED_DEGREE,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    READY_HINT,
    SKIP_ALL,
    SKIP_HINT,
    SKIP_LABEL,
    SKIP_NUMBER,
    SKIP_RANGE,
    SKIP_READY,
    SKIP_TOOLTIP,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_component_circular_pattern_to_window,
    echo_skip,
    emit_pattern_circular_call,
    expected_member_count,
    parse_angle,
    parse_skip,
    plan_component_circular_pattern,
    preflight_component_circular_pattern,
    strip_zwsp,
    validate_component_circular_pattern,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_58 = UI / 'product_commands' / 'cmd_58_component_circular_pattern.py'
ADAPTER = UI / 'product_component_circular_pattern.py'
DIALOG = UI / 'product_component_circular_pattern_dialog.py'
RUNNER_SEAM_ERROR = 'Execution error: l23 circular skip boom'
RUNNER_TYPED = 'RuntimeError: Execution error: l23 circular skip boom'
SKIP_CALL = (
    "asm.pattern_circular(box_b, axis='Z', count=6, skip=[1, 3], "
    "name='Pattern1')"
)
EMPTY_SKIP_CALL = (
    "asm.pattern_circular(box_b, axis='Z', count=6, name='Pattern1')"
)
ANGLE_SKIP_CALL = (
    "asm.pattern_circular(box_b, axis='Z', count=3, "
    "angle=180.0 * degree, skip=[1], name='Pattern1')"
)
SHIPPED_CALL = (
    "asm.pattern_circular(box_b, axis='Z', count=4, name='Pattern1')"
)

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
    units_import='from kenforma.units import UnitSystem, mm, degree',
    second=True,
    components=True,
    extra='',
):
    lines = [
        f"{host} = Assembly(",
        "    name='two_box',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
    ]
    if components:
        lines.append(f"box_a = {host}.insert('box.kenforma', name='box_a')")
        lines.append("box_a.fixed()")
        if second:
            lines.append(
                f"box_b = {host}.insert('box.kenforma', name='box_b')")
            lines.append(
                "box_b.translate(100.0 * mm, 0.0 * mm, 0.0 * mm)")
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
    assert result.success and result.assembly is not None, list(
        result.errors or [])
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


def _rz(degrees: float) -> np.ndarray:
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    return np.array(
        [[cosine, -sine, 0.0],
         [sine, cosine, 0.0],
         [0.0, 0.0, 1.0]],
        dtype=float,
    )


def _copy_poses(assembly, names):
    by_name = {inst.name: inst for inst in assembly.instances}
    translations = []
    rotations = []
    for name in names:
        inst = by_name[name]
        translations.append(np.asarray(inst.transform[:3, 3], dtype=float))
        rotations.append(np.asarray(inst.transform[:3, :3], dtype=float))
    return translations, rotations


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
            str(tmp_path / 'l23_circular_skip.ini'),
            QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        from kenforma.ui.pick_session import close_for_run

        close_for_run()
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
    import importlib
    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_component_circular_pattern_dialog as dlg_mod

    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    dialog = dlg_mod.ComponentCircularPatternDialog(None, window=window)
    window._component_circular_pattern_dialog = dialog
    assert isinstance(dialog, base_mod.ClearDialogBase)
    return dialog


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


def _apply_dejavu_qss(qapp, *, kind, size):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    previous = (
        qapp.styleSheet(),
        QFont(qapp.font()),
        QPalette(qapp.palette()),
        current_theme(),
    )
    font = QFont(_dejavu_sans_or_skip())
    if kind == 'px':
        font.setPixelSize(size)
        css = f'font-size: {size}px;'
    else:
        font.setPointSize(size)
        css = f'font-size: {size}pt;'
    set_current_theme(PALETTE_A, settings=None)
    qapp.setPalette(qapp.style().standardPalette())
    qapp.setFont(font)
    qapp.setStyleSheet(
        application_stylesheet(PALETTE_A)
        + f'\nQWidget {{ font-family: "DejaVu Sans"; {css} }}'
    )
    qapp.processEvents()
    return previous, font


def _restore_dejavu_qss(qapp, previous):
    from kenforma.ui.theme import current_theme, set_current_theme

    sheet, font, palette, theme = previous
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.setPalette(palette)
    qapp.processEvents()
    assert qapp.styleSheet() == sheet
    assert current_theme() is theme


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_skip_refusals(self):
        assert SKIP_NUMBER == (
            'Skip must list copy numbers, such as 1, 3. Leave it empty '
            'to keep every copy.')
        assert SKIP_RANGE == (
            'Skip numbers must be from 1 to {last}; copy 0 is the seed. '
            'Type numbers in that range, or leave it empty.')
        assert SKIP_ALL == (
            'Skip leaves only the seed. Type fewer numbers, or leave it '
            'empty.')
        assert SKIP_HINT == 'e.g. 1, 3'
        assert SKIP_LABEL == 'Skip (1 = first copy)'
        assert SKIP_READY == (
            '1 is the first copy, not the seed. Leave empty to keep '
            'every copy.')
        assert ANGLE_HINT == (
            'Total sweep. Empty or 360 = a full circle.')
        assert READY_HINT == f'{SKIP_READY} {ANGLE_HINT}'
        assert SKIP_READY in READY_HINT
        assert ANGLE_HINT in READY_HINT
        assert SKIP_TOOLTIP == (
            'Copies to leave out, numbered from 1 around the axis. Copy '
            '0 is the seed.')

    def test_reopen_wording(self):
        assert NEED_DEGREE.endswith(
            'then reopen Component Circular Pattern…')
        blob = ' '.join((SKIP_NUMBER, SKIP_RANGE, SKIP_ALL, NEED_DEGREE))
        assert 'try again' not in blob
        assert 'press OK again' not in blob
        assert 'Fix that line' not in blob
        from kenforma.ui.product_component_circular_pattern import (
            NOT_WRITTEN, UNCHANGED, VERIFY_FAILED,
        )
        for text in (SKIP_NUMBER, SKIP_RANGE, SKIP_ALL, NOT_WRITTEN,
                     UNCHANGED, VERIFY_FAILED, NEED_DEGREE):
            assert 'try again' not in text
            assert 'press OK again' not in text
            assert 'Fix that line' not in text


class TestSkipParser:
    def test_qt_free_validator(self):
        value, error = parse_skip('10²', 6)
        assert value is None and error == SKIP_NUMBER
        value, error = parse_skip('1_0', 12)
        assert value is None and error == SKIP_NUMBER
        assert int('1_0') == 10
        value, error = parse_skip('١ ٣', 6)
        assert value == (1, 3) and error == ''
        assert echo_skip(' 1, 3 ') == '1, 3'
        value, error = parse_skip(' 1, 3 ', 6)
        assert value == (1, 3) and error == ''
        value, error = parse_skip('2,5', 6)
        assert value == (2, 5) and error == ''
        value, error = parse_skip('1.5', 6)
        assert value is None and error == SKIP_NUMBER
        value, error = parse_skip('3.0', 6)
        assert value == (3,) and error == ''
        value, error = parse_skip('0', 6)
        assert value is None and error == SKIP_RANGE.format(last=5)
        value, error = parse_skip('6', 6)
        assert value is None and error == SKIP_RANGE.format(last=5)
        value, error = parse_skip('3, 1, 3', 6)
        assert value == (1, 3) and error == ''
        value, error = parse_skip('1 2 3', 4)
        assert value is None and error == SKIP_ALL
        value, error = parse_skip('', 6)
        assert value == () and error == ''
        assert validate_component_circular_pattern(
            seed='box_b', count_text='6', angle_text='',
            skip_text='4', source='') == ''
        assert validate_component_circular_pattern(
            seed='box_b', count_text='3', angle_text='',
            skip_text='4', source='') == SKIP_RANGE.format(last=2)
        assert validate_component_circular_pattern(
            seed='box_b', count_text='12', angle_text='',
            skip_text='1_0', source='') == SKIP_NUMBER
        assert validate_component_circular_pattern(
            seed='box_b', count_text='6', angle_text='',
            skip_text='10²', source='') == SKIP_NUMBER


class TestEmit:
    def test_skip_after_angle_before_name(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        edit = plan_component_circular_pattern(
            source, 'box_b', 'Z', 6, skip=(1, 3))
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text) == SKIP_CALL
        empty = plan_component_circular_pattern(source, 'box_b', 'Z', 6)
        assert isinstance(empty, SourceEdit), empty
        assert _last_stmt(empty.text) == EMPTY_SKIP_CALL
        assert 'skip=' not in _last_stmt(empty.text)
        assert emit_pattern_circular_call(
            'box_b', 'Z', 4, 'Pattern1') == SHIPPED_CALL
        angled = plan_component_circular_pattern(
            source, 'box_b', 'Z', 3, angle=180.0, skip=(1,))
        assert isinstance(angled, SourceEdit), angled
        assert _last_stmt(angled.text) == ANGLE_SKIP_CALL
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert rebuilt.success
        names = [inst.name for inst in rebuilt.assembly.instances]
        assert names == [
            'box_a', 'box_b',
            'Pattern1.instance_2', 'Pattern1.instance_4',
            'Pattern1.instance_5',
        ]

    def test_empty_skip_is_byte_equal_to_shipped(self):
        assert emit_pattern_circular_call(
            'box_b', 'Z', 4, 'Pattern1', skip=()) == SHIPPED_CALL
        assert emit_pattern_circular_call(
            'box_b', 'Z', 4, 'Pattern1', skip=[]) == SHIPPED_CALL


class TestDeadBranch:
    def test_parse_angle_has_no_value_eq_zero(self):
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        func = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == 'parse_angle')
        for node in ast.walk(func):
            if not isinstance(node, ast.Compare):
                continue
            if ast.unparse(node.left) != 'value':
                continue
            if not any(ast.unparse(c) == '0.0' for c in node.comparators):
                continue
            assert not any(isinstance(op, ast.Eq) for op in node.ops), (
                ast.unparse(node))
        value, error = parse_angle('0')
        assert value is None and error


class TestSharedBaseAst:
    def test_dialog_subclasses_base_and_no_local_helpers(self):
        forbidden = {'_refusal_ink', '_theme_colors', '_fit_note'}
        dialog_tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [
            node for node in dialog_tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) == 1
        bases = [ast.unparse(base) for base in classes[0].bases]
        assert bases == ['ClearDialogBase']
        for path in (ADAPTER, DIALOG, CMD_58):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & forbidden), (path.name, names & forbidden)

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
    def test_cmd_58_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.'
            'cmd_58_component_circular_pattern\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "kenforma.ui.product_component_circular_pattern_dialog" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr


class TestPreflightAndVerify:
    def test_preflight_deepcopy_with_skip(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = [inst.name for inst in assembly.instances]
        assert preflight_component_circular_pattern(
            assembly, 'box_b', 'Z', 6, 'Pattern1', skip=(1, 3)) == ''
        assert [inst.name for inst in assembly.instances] == before
        assert expected_member_count(6, (1, 3)) == 4

    def test_verify_failed_rolls_back_count_four(
            self, tmp_path, monkeypatch):
        from kenforma.assembly import Assembly

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_component_circular_pattern(
            source, 'box_b', 'Z', 6, skip=(1, 3))
        real = Assembly.pattern_circular

        def ignore_skip(self, instance, *args, **kwargs):
            if os.environ.get(NO_CACHE_ENV) == '1':
                kwargs = dict(kwargs)
                kwargs.pop('skip', None)
            return real(self, instance, *args, **kwargs)

        monkeypatch.setattr(Assembly, 'pattern_circular', ignore_skip)
        env_before = dict(os.environ)
        refused = apply_component_circular_pattern_to_window(
            host, ('box_b', 'Z', '6', '', '1, 3'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        assert str(refused) == VERIFY_FAILED.format(
            name='Pattern1', count=4, line=SKIP_CALL,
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
            'kenforma.ui.product_component_circular_pattern.'
            '_verify_edited_source', boom)
        env_before = dict(os.environ)
        refused = apply_component_circular_pattern_to_window(
            host, ('box_b', 'Z', '6', '', '1, 3'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'Nothing was written' not in want
        assert 'The edit was rolled back' in want
        assert host._source.encode() == before

    def test_preflight_raise_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_component_circular_pattern.'
            'preflight_component_circular_pattern', boom)
        env_before = dict(os.environ)
        refused = apply_component_circular_pattern_to_window(
            host, ('box_b', 'Z', '6', '', '1, 3'))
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
        edit = apply_component_circular_pattern_to_window(
            host, ('box_b', 'Z', '6', '', '1, 3'))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ
        assert SKIP_CALL in host._source


def _drive_circular_pattern(
        window, qapp, monkeypatch, *, seed='box_b', axis='Z',
        count='', angle='', skip=''):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_component_circular_pattern_dialog import (
        ComponentCircularPatternDialog,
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
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'circular pattern')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def _select(combo, value):
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return

    def drive():
        dlg = getattr(window, '_component_circular_pattern_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if (isinstance(widget, ComponentCircularPatternDialog)
                        and widget.isVisible()):
                    dlg = widget
                    break
        seen['is_base'] = (
            dlg is not None
            and type(dlg).__mro__[1].__name__ == 'ClearDialogBase')
        if dlg is None:
            return
        _select(dlg._seed, seed)
        _select(dlg._axis, axis)
        if count:
            dlg._count.setFocus()
            dlg._count.clear()
            QTest.keyClicks(dlg._count, count)
        if angle:
            dlg._angle.setFocus()
            dlg._angle.clear()
            QTest.keyClicks(dlg._angle, angle)
        if skip:
            dlg._skip.setFocus()
            dlg._skip.setText(skip)
        _pump(qapp, 4)
        seen['fields'] = (
            dlg._seed.currentData(), dlg._axis.currentData(),
            dlg._count.text(), dlg._angle.text(), dlg._skip.text(),
        )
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


def _assert_skip_poses(assembly):
    copies = [
        'Pattern1.instance_2', 'Pattern1.instance_4', 'Pattern1.instance_5',
    ]
    names = [inst.name for inst in assembly.instances]
    assert names == ['box_a', 'box_b', *copies]
    translations, rotations = _copy_poses(assembly, copies)
    seed = np.array([0.1, 0.0, 0.0], dtype=float)
    for got, rot, index in zip(translations, rotations, (2, 4, 5)):
        step = _rz(60.0 * index)
        np.testing.assert_allclose(got, step @ seed, atol=1e-12)
        np.testing.assert_allclose(rot, step, atol=1e-12)
    return names


@pytest.mark.xdist_group('app_chrome')
def test_live_dialog_skip_pins(qapp, tmp_path):
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        assert isinstance(dialog, ClearDialogBase)
        assert dialog._skip.accessibleName() == SKIP_LABEL
        assert dialog._skip.placeholderText() == SKIP_HINT
        assert SKIP_HINT == dialog._skip.placeholderText()
        assert dialog._skip_label.text().replace('&', '') == SKIP_LABEL
        assert dialog._skip.toolTip() == SKIP_TOOLTIP
        assert dialog._skip_label.toolTip() == SKIP_TOOLTIP
        assert dialog._skip.text() == ''
        assert dialog._note.text() == READY_HINT
        assert SKIP_READY in dialog._note.text()
        assert ANGLE_HINT in dialog._note.text()
        assert '…' not in dialog._note.text()
        dialog._count.setText('6')
        dialog._skip.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == SKIP_NUMBER
        assert dialog._ok.isEnabled() is False
        dialog._count.setText('12')
        dialog._skip.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == SKIP_NUMBER
        dialog._count.setText('6')
        dialog._skip.setText('١ ٣')
        _pump(qapp)
        value, error = parse_skip(dialog._skip.text(), 6)
        assert value == (1, 3) and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._skip.setText(' 1, 3 ')
        _pump(qapp)
        assert dialog._skip.text() == '1, 3'
        dialog._skip.setText('2,5')
        _pump(qapp)
        value, error = parse_skip(dialog._skip.text(), 6)
        assert value == (2, 5) and error == ''
        dialog._skip.setText('1.5')
        _pump(qapp)
        assert dialog._note.text() == SKIP_NUMBER
        dialog._skip.setText('3.0')
        _pump(qapp)
        value, error = parse_skip(dialog._skip.text(), 6)
        assert value == (3,) and error == ''
        dialog._skip.setText('0')
        _pump(qapp)
        assert dialog._note.text() == SKIP_RANGE.format(last=5)
        dialog._skip.setText('6')
        _pump(qapp)
        assert dialog._note.text() == SKIP_RANGE.format(last=5)
        dialog._skip.setText('3, 1, 3')
        _pump(qapp)
        value, error = parse_skip(dialog._skip.text(), 6)
        assert value == (1, 3) and error == ''
        dialog._count.setText('4')
        dialog._skip.setText('1 2 3')
        _pump(qapp)
        assert dialog._note.text() == SKIP_ALL
        dialog._count.setText('6')
        dialog._skip.setText('')
        _pump(qapp)
        value, error = parse_skip(dialog._skip.text(), 6)
        assert value == () and error == ''
        assert dialog._note.text() == READY_HINT
        assert dialog._ok.isEnabled() is True
        dialog._skip.setText('4')
        dialog._count.setText('6')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        dialog._count.setText('3')
        _pump(qapp)
        assert dialog._note.text() == SKIP_RANGE.format(last=2)
        assert dialog._ok.isEnabled() is False
    finally:
        _teardown(dialog)


def _placeholder_shown(widget, text):
    from PyQt6.QtCore import Qt

    metrics = widget.fontMetrics()
    rect = widget.contentsRect()
    margins = widget.textMargins()
    inner = max(1, rect.width() - margins.left() - margins.right())
    return metrics.elidedText(text, Qt.TextElideMode.ElideRight, inner)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,size', [('px', 13), ('pt', 14)])
def test_skip_label_and_note_fit(qapp, tmp_path, kind, size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics, QPalette
    from PyQt6.QtWidgets import QFormLayout
    from kenforma.ui.theme import current_theme
    from ._qt import shots_dir

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous, font = _apply_dejavu_qss(qapp, kind=kind, size=size)
    snapshot = (
        app.styleSheet(), QPalette(app.palette()), app.font(),
        current_theme())
    dialog = None
    try:
        dialog = _open_dialog(host)
        dialog.setFont(font)
        dialog.show()
        _pump(qapp)
        hint = int(dialog.minimumSizeHint().width() or 0)
        width = hint if hint > 0 else 280
        dialog.resize(width, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        metrics = QFontMetrics(dialog._skip_label.font())
        label_text = dialog._skip_label.text().replace('&', '')
        assert label_text == SKIP_LABEL
        assert '1 = first copy' in label_text
        advance = metrics.horizontalAdvance(label_text)
        form = dialog._form
        skip_row = None
        for row in range(form.rowCount()):
            field = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if field is not None and field.widget() is dialog._skip:
                skip_row = row
                break
        assert skip_row is not None
        column = form.itemAt(
            skip_row, QFormLayout.ItemRole.LabelRole).geometry().width()
        assert advance <= column, (advance, column, kind, size)
        shown_label = metrics.elidedText(
            label_text, Qt.TextElideMode.ElideRight, max(1, column))
        assert shown_label == label_text
        assert '…' not in shown_label
        assert dialog._skip.width() > 0
        assert dialog._skip.placeholderText() == SKIP_HINT
        placeholder = _placeholder_shown(dialog._skip, SKIP_HINT)
        assert placeholder == SKIP_HINT, (placeholder, SKIP_HINT, kind, size)
        assert '…' not in placeholder
        shown = strip_zwsp(dialog._note.text())
        assert shown == READY_HINT
        assert SKIP_READY in shown
        assert ANGLE_HINT in shown
        assert '…' not in shown
        assert '...' not in shown
        note_bottom = dialog._note.mapTo(
            dialog, dialog._note.rect().bottomLeft()).y()
        ok_top = dialog._ok.mapTo(dialog, dialog._ok.rect().topLeft()).y()
        assert note_bottom <= ok_top, (note_bottom, ok_top, kind, size)
        shot = Path(shots_dir(tmp_path)) / (
            f'circular-skip-layout-{kind}-{size}.png')
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        assert app.styleSheet() == snapshot[0]
        assert app.palette() == snapshot[1]
        assert app.font() == snapshot[2]
        assert current_theme() is snapshot[3]
    finally:
        _teardown(dialog)
        assert app.styleSheet() == snapshot[0]
        assert current_theme() is snapshot[3]
        _restore_dejavu_qss(qapp, previous)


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
    before_names = [
        inst.name for inst in window._mate_result.assembly.instances]
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_circular_pattern(
        window, qapp, monkeypatch, seed='box_b', axis='Z', count='6',
        angle='', skip='1, 3')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert seen.get('fields') == ('box_b', 'Z', '6', '', '1, 3')
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert SKIP_CALL in text and _last_stmt(text) == SKIP_CALL
    rebuilt = window._mate_result.assembly
    names = _assert_skip_poses(rebuilt)
    call_line = len(text.splitlines())
    assert _status_text(window) == f"Added {SKIP_CALL} at line {call_line}."
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    window._run_now()
    _pump(qapp, 12)
    again = [inst.name for inst in window._mate_result.assembly.instances]
    assert again == names
    shot = Path(shots_dir(tmp_path)) / f'circular-skip-dialog-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    assy = getattr(getattr(window, '_mate_result', None), 'assembly', None)
    assert assy is not None
    after_names = [inst.name for inst in assy.instances]
    assert after_names == before_names
    assert after_names == ['box_a', 'box_b']


@pytest.mark.xdist_group('app_chrome')
def test_need_degree_reopen_then_ok_with_skip(
        window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(
        tmp_path,
        units_import='from kenforma.units import UnitSystem, mm')
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_circular_pattern(
        window, qapp, monkeypatch, seed='box_b', axis='Z', count='3',
        angle='180', skip='1')
    assert seen.get('note') == NEED_DEGREE
    assert seen.get('ok_enabled') is False
    assert writes == []
    fixed = source.replace(
        'from kenforma.units import UnitSystem, mm',
        'from kenforma.units import UnitSystem, mm, degree')
    window._replace_feature_source(fixed, label='import degree')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_circular_pattern(
        window, qapp, monkeypatch, seed='box_b', axis='Z', count='3',
        angle='180', skip='1')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == ANGLE_SKIP_CALL
    assert len(runs) == 1
