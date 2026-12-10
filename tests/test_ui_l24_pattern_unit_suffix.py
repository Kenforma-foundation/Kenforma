"""
tests.test_ui_l24_pattern_unit_suffix
====================================
Unit-suffix refusal copy for Component Linear Pattern…, Component
Circular Pattern… and Inside Mate….

Copy-only: parse is unchanged (rule a). A unit suffix such as ``50mm``
still refuses; the sentence names the field unit and the typed text.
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
from kenforma.ui._numeric_text import UNIT_SUFFIX_HINT, unit_suffix_hint
from kenforma.ui.picking import Refusal
from kenforma.ui.product_component_circular_pattern import (
    ANGLE_NUMBER,
    NEED_DEGREE as CIRCULAR_NEED_DEGREE,
    TITLE as CIRCULAR_TITLE,
    apply_component_circular_pattern_to_window,
    parse_angle,
)
from kenforma.ui.product_component_linear_pattern import (
    NEED_UNIT as LINEAR_NEED_UNIT,
    SPACING_2_NUMBER,
    SPACING_NUMBER,
    TITLE as LINEAR_TITLE,
    apply_component_linear_pattern_to_window,
    display_length_unit,
    parse_spacing,
    parse_spacing_2,
    validate_component_linear_pattern,
)
from kenforma.ui.product_inside_mate import (
    CLEARANCE_NUMBER,
    NEED_UNIT as INSIDE_NEED_UNIT,
    TITLE as INSIDE_TITLE,
    apply_inside_mate_to_window,
    display_length_unit as inside_display_length_unit,
    parse_clearance,
    validate_inside_mate,
)
from kenforma.ui.source_undo import SourceUndoStack


REPO = Path(__file__).resolve().parents[1]
UI = REPO / 'kenforma' / 'ui'
LINEAR_ADAPTER = UI / 'product_component_linear_pattern.py'
LINEAR_DIALOG = UI / 'product_component_linear_pattern_dialog.py'
CIRCULAR_ADAPTER = UI / 'product_component_circular_pattern.py'
CIRCULAR_DIALOG = UI / 'product_component_circular_pattern_dialog.py'
INSIDE_ADAPTER = UI / 'product_inside_mate.py'
INSIDE_DIALOG = UI / 'product_inside_mate_dialog.py'
WRITE_SET_KENFORMA = (LINEAR_ADAPTER, CIRCULAR_ADAPTER, INSIDE_ADAPTER)
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
HINT_50MM = 'Enter a number (mm) without the unit. Type 50, not 50mm.'
HINT_60MM = 'Enter a number (mm) without the unit. Type 60, not 60mm.'
HINT_180DEG = (
    'Enter a number (°) without the unit. Type 180, not 180deg.')
HINT_2MM = 'Enter a number (mm) without the unit. Type 2, not 2mm.'
ARABIC_TWO = '\u0662'
FORBIDDEN_INK = ('_refusal_ink', '_theme_colors', '_fit_note')
LINEAR_CALL = (
    "asm.pattern_linear(box_b, direction='+X', spacing=50.0 * mm, "
    "count=3, name='Pattern1')"
)
CIRCULAR_180_CALL = (
    "asm.pattern_circular(box_b, axis='Z', count=4, "
    "angle=180.0 * degree, name='Pattern1')"
)
INSIDE_CALL = (
    "asm.mate_hinge(box_a.face('+Z'), box_b.face('-Z'), "
    "name='inside', clearance=2.0 * mm)"
)
INCH_SOURCE = 'from kenforma.units import inch\n'
CM_SOURCE = 'from kenforma.units import cm\n'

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


def _assembly_body(*, units_import, translate_line):
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        f"{units_import}\n"
        "\n"
        "asm = Assembly(\n"
        "    name='two_box',\n"
        "    units=UnitSystem('mm', 'degree'),\n"
        ")\n"
        "box_a = asm.insert('box.kenforma', name='box_a')\n"
        "box_a.fixed()\n"
        "box_b = asm.insert('box.kenforma', name='box_b')\n"
        f"{translate_line}\n"
    )


def _linear_source(folder: Path) -> str:
    _write_parts(folder)
    return _assembly_body(
        units_import='from kenforma.units import UnitSystem, mm',
        translate_line='box_b.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)',
    )


def _circular_source(folder: Path) -> str:
    _write_parts(folder)
    return _assembly_body(
        units_import='from kenforma.units import UnitSystem, mm, degree',
        translate_line='box_b.translate(100.0 * mm, 0.0 * mm, 0.0 * mm)',
    )


def _inside_source(folder: Path) -> str:
    return _linear_source(folder)


def _write_stack(tmp_path, source_fn=_linear_source) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    source = source_fn(folder)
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
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    from ._ui_window import teardown_dialog

    teardown_dialog(dialog, window)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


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


def _call_names(node) -> list[str]:
    names = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                names.append(func.id)
            elif isinstance(func, ast.Attribute):
                names.append(func.attr)
    return names


def _function_node(path: Path, name: str):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    return next(
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == name)


def _unit_suffix_call(path: Path, name: str) -> ast.Call:
    for child in ast.walk(_function_node(path, name)):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        called = (
            func.id if isinstance(func, ast.Name)
            else getattr(func, 'attr', ''))
        if called == 'unit_suffix_hint':
            return child
    raise AssertionError(f'no unit_suffix_hint in {name}')


def _set_combo(combo, value) -> None:
    for index in range(combo.count()):
        if combo.itemData(index) == value:
            combo.setCurrentIndex(index)
            return
    raise AssertionError(f'no combo value {value!r}')


class DialogHost:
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


def _open_linear(window):
    import importlib

    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_component_linear_pattern_dialog as dlg_mod

    # Sibling import-hygiene tests pop product_clear_dialog_base from
    # sys.modules; reload so the subclass binds the live base.
    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    dialog = dlg_mod.ComponentLinearPatternDialog(None, window=window)
    window._component_linear_pattern_dialog = dialog
    assert isinstance(dialog, base_mod.ClearDialogBase)
    return dialog


def _open_circular(window):
    import importlib

    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_component_circular_pattern_dialog as dlg_mod

    # Sibling import-hygiene tests pop product_clear_dialog_base from
    # sys.modules; reload so the subclass binds the live base.
    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    dialog = dlg_mod.ComponentCircularPatternDialog(None, window=window)
    window._component_circular_pattern_dialog = dialog
    assert isinstance(dialog, base_mod.ClearDialogBase)
    return dialog


def _open_inside(window):
    import importlib

    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_inside_mate_dialog as dlg_mod

    # Sibling import-hygiene tests pop product_clear_dialog_base from
    # sys.modules; reload so the subclass binds the live base.
    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    dialog = dlg_mod.InsideMateDialog(None, window=window)
    window._inside_mate_dialog = dialog
    assert isinstance(dialog, base_mod.ClearDialogBase)
    return dialog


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


def _spy_runner_init(monkeypatch):
    constructed = []
    real_init = KenformaRunner.__init__

    def spy(self, *a, **k):
        constructed.append(1)
        return real_init(self, *a, **k)

    monkeypatch.setattr(KenformaRunner, '__init__', spy)
    return constructed


def _assert_linear_pose(assembly):
    names = [i.name for i in assembly.instances]
    assert names == [
        'box_a', 'box_b', 'Pattern1.instance_1', 'Pattern1.instance_2']
    seed = assembly.get_instance('box_b')
    one = assembly.get_instance('Pattern1.instance_1')
    two = assembly.get_instance('Pattern1.instance_2')
    np.testing.assert_allclose(
        one.transform[:3, 3], seed.transform[:3, 3] + np.array([0.05, 0, 0]),
        atol=1e-12)
    np.testing.assert_allclose(
        two.transform[:3, 3], seed.transform[:3, 3] + np.array([0.10, 0, 0]),
        atol=1e-12)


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
            str(tmp_path / 'l24_pattern_unit_suffix.ini'),
            QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


class TestLiterals:
    def test_unit_suffix_hint_literal(self):
        assert UNIT_SUFFIX_HINT == (
            'Enter a number ({unit}) without the unit. Type {number}, not {text}.')
        for phrase in ('try again', 'press OK again', 'Fix that line'):
            assert phrase not in UNIT_SUFFIX_HINT

    def test_reopen_wording(self):
        assert LINEAR_NEED_UNIT == (
            'This script imports no length unit to write the spacing in. Add mm '
            'to its from kenforma.units import line, then reopen Component '
            'Linear Pattern…')
        assert CIRCULAR_NEED_DEGREE == (
            'This script imports no degree to write the angle in. Add degree to '
            'its from kenforma.units import line, then reopen Component '
            'Circular Pattern…')
        assert INSIDE_NEED_UNIT == (
            'This script imports no length unit to write the clearance in. '
            'Add mm to its from kenforma.units import line, then reopen '
            'Inside Mate…')
        assert 'try again' not in UNIT_SUFFIX_HINT
        assert 'press OK again' not in UNIT_SUFFIX_HINT
        assert 'Fix that line' not in UNIT_SUFFIX_HINT

    def test_helper_is_imported_not_copied(self):
        for path in WRITE_SET_KENFORMA:
            src = path.read_text(encoding='utf-8')
            assert 'unit_suffix_hint' in src
            tree = ast.parse(src)
            defined = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            assert 'unit_suffix_hint' not in defined
            assert UNIT_SUFFIX_HINT not in src
            imported = False
            for node in tree.body:
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != 'kenforma.ui._numeric_text':
                    continue
                names = {alias.name for alias in node.names}
                if 'unit_suffix_hint' in names:
                    imported = True
            assert imported, path.name

    def test_write_set_does_not_copy_shared_base_helpers(self):
        dialogs = (LINEAR_DIALOG, CIRCULAR_DIALOG, INSIDE_DIALOG)
        for path in WRITE_SET_KENFORMA + dialogs:
            names = {
                node.name
                for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef))
            }
            assert not (names & set(FORBIDDEN_INK)), (path.name, names)

    def test_dialog_subclasses_base(self):
        for path in (LINEAR_DIALOG, CIRCULAR_DIALOG, INSIDE_DIALOG):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            classes = [
                node for node in tree.body if isinstance(node, ast.ClassDef)]
            assert len(classes) == 1
            bases = [ast.unparse(base) for base in classes[0].bases]
            assert bases == ['ClearDialogBase']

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

    def test_parsers_call_comma_before_suffix(self):
        specs = (
            (LINEAR_ADAPTER, 'parse_spacing'),
            (LINEAR_ADAPTER, 'parse_spacing_2'),
            (CIRCULAR_ADAPTER, 'parse_angle'),
            (INSIDE_ADAPTER, 'parse_clearance'),
        )
        for path, name in specs:
            names = _call_names(_function_node(path, name))
            assert names.index('decimal_comma_hint') < names.index(
                'unit_suffix_hint'), name

    def test_suffix_calls_pass_same_unit_only_and_field_unit(self):
        specs = (
            (LINEAR_ADAPTER, 'parse_spacing', 'unit_name'),
            (LINEAR_ADAPTER, 'parse_spacing_2', 'unit_name'),
            (INSIDE_ADAPTER, 'parse_clearance', 'unit_name'),
            (CIRCULAR_ADAPTER, 'parse_angle', "'°'"),
        )
        for path, name, unit_arg in specs:
            call = _unit_suffix_call(path, name)
            assert [ast.unparse(arg) for arg in call.args] == [
                'original', unit_arg], name
            keywords = {
                kw.arg: ast.unparse(kw.value) for kw in call.keywords}
            assert keywords['same_unit_only'] == 'True', name
            assert keywords['refusal'].endswith('_refusal'), name

    def test_same_unit_only_default_unchanged(self):
        assert unit_suffix_hint('2 in', 'mm') == (
            'Enter a number (mm) without the unit. Type 2, not 2 in.')
        assert unit_suffix_hint('2 in', 'mm', same_unit_only=True) is None
        assert unit_suffix_hint('50mm', 'mm', same_unit_only=True) == HINT_50MM

    @pytest.mark.parametrize('mod,name', [
        ('kenforma.ui.product_commands.cmd_57_component_linear_pattern',
         'cmd_57'),
        ('kenforma.ui.product_commands.cmd_58_component_circular_pattern',
         'cmd_58'),
        ('kenforma.ui.product_commands.cmd_55_inside_mate', 'cmd_55'),
    ])
    def test_cmd_import_leaves_dialog_qt_and_runner_out(self, mod, name):
        script = (
            'import sys\n'
            f'import {mod}\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, (name, proc.stderr)


class TestSpacingField:
    def test_qt_free_validator(self):
        unit = 'mm'
        number = SPACING_NUMBER.format(unit=unit)
        value, error = parse_spacing('10²', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing('1_0', unit=unit)
        assert value is None and error == number
        assert float('1_0') == 10.0
        value, error = parse_spacing('1_0mm', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing('50mm', unit=unit)
        assert value is None
        assert error == unit_suffix_hint('50mm', 'mm') == HINT_50MM
        value, error = parse_spacing(' 50 mm ', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (mm) without the unit. Type 50, not 50 mm.')
        value, error = parse_spacing(f'{ARABIC_TWO}mm', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (mm) without the unit. Type 2, not ٢mm.')
        value, error = parse_spacing('2,5mm', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing('2,5', unit=unit)
        assert value is None and error == COMMA_HINT
        value, error = parse_spacing('50 apples', unit=unit)
        assert value is None and error == 'Spacing is in mm. Type a number with no unit.'
        value, error = parse_spacing('50', unit=unit)
        assert value == 50.0 and error == ''

    @pytest.mark.xdist_group('app_chrome')
    def test_live_dialog(self, qapp, tmp_path):
        dest, source = _write_stack(tmp_path, _linear_source)
        assembly = _run(source, str(dest))
        host = DialogHost(source, assembly, file_path=dest)
        dialog = _open_linear(host)
        unit = 'mm'
        number = SPACING_NUMBER.format(unit=unit)
        try:
            dialog.show()
            _pump(qapp)
            _set_combo(dialog._seed, 'box_b')
            _set_combo(dialog._direction, '+X')
            dialog._count.setText('3')
            dialog._spacing.setText('10²')
            _pump(qapp)
            assert dialog._note.text() == number
            assert dialog._ok.isEnabled() is False
            dialog._spacing.setText('1_0')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._spacing.setText('1_0mm')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._spacing.setText('50mm')
            _pump(qapp)
            assert dialog._note.text() == HINT_50MM
            assert dialog._ok.isEnabled() is False
            dialog._spacing.setText(' 50 mm ')
            _pump(qapp)
            assert dialog._spacing.text() == '50 mm'
            assert dialog._note.text() == (
                'Enter a number (mm) without the unit. Type 50, not 50 mm.')
            dialog._spacing.setText(f'{ARABIC_TWO}mm')
            _pump(qapp)
            assert dialog._note.text() == (
                'Enter a number (mm) without the unit. Type 2, not ٢mm.')
            dialog._spacing.setText('2,5mm')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._spacing.setText('2,5')
            _pump(qapp)
            assert dialog._note.text() == COMMA_HINT
            dialog._spacing.setText('50 apples')
            _pump(qapp)
            assert dialog._note.text() == 'Spacing is in mm. Type a number with no unit.'
            dialog._spacing.setText('50')
            _pump(qapp)
            value, error = parse_spacing(dialog._spacing.text(), unit=unit)
            assert value == 50.0 and error == ''
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)


class TestSpacing2Field:
    def test_qt_free_validator(self):
        unit = 'mm'
        number = SPACING_2_NUMBER.format(unit=unit)
        value, error = parse_spacing_2('10²', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing_2('1_0', unit=unit)
        assert value is None and error == number
        assert float('1_0') == 10.0
        value, error = parse_spacing_2('1_0mm', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing_2('60mm', unit=unit)
        assert value is None
        assert error == unit_suffix_hint('60mm', 'mm') == HINT_60MM
        value, error = parse_spacing_2(' 60 mm ', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (mm) without the unit. Type 60, not 60 mm.')
        value, error = parse_spacing_2(f'{ARABIC_TWO}mm', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (mm) without the unit. Type 2, not ٢mm.')
        value, error = parse_spacing_2('2,5mm', unit=unit)
        assert value is None and error == number
        value, error = parse_spacing_2('2,5', unit=unit)
        assert value is None and error == COMMA_HINT
        value, error = parse_spacing_2('60 apples', unit=unit)
        assert value is None and error == 'Second spacing is in mm. Type a number with no unit.'
        value, error = parse_spacing_2('60', unit=unit)
        assert value == 60.0 and error == ''

    @pytest.mark.xdist_group('app_chrome')
    def test_live_dialog(self, qapp, tmp_path):
        dest, source = _write_stack(tmp_path, _linear_source)
        assembly = _run(source, str(dest))
        host = DialogHost(source, assembly, file_path=dest)
        dialog = _open_linear(host)
        unit = 'mm'
        number = SPACING_2_NUMBER.format(unit=unit)
        try:
            dialog.show()
            _pump(qapp)
            _set_combo(dialog._seed, 'box_b')
            _set_combo(dialog._direction, '+X')
            dialog._spacing.setText('50')
            dialog._count.setText('3')
            _set_combo(dialog._direction_2, '+Y')
            dialog._count_2.setText('2')
            _pump(qapp)
            dialog._spacing_2.setText('10²')
            _pump(qapp)
            assert dialog._note.text() == number
            assert dialog._ok.isEnabled() is False
            dialog._spacing_2.setText('1_0')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._spacing_2.setText('1_0mm')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._spacing_2.setText('60mm')
            _pump(qapp)
            assert dialog._note.text() == HINT_60MM
            assert dialog._ok.isEnabled() is False
            dialog._spacing_2.setText(' 60 mm ')
            _pump(qapp)
            assert dialog._spacing_2.text() == '60 mm'
            assert dialog._note.text() == (
                'Enter a number (mm) without the unit. Type 60, not 60 mm.')
            dialog._spacing_2.setText(f'{ARABIC_TWO}mm')
            _pump(qapp)
            assert dialog._note.text() == (
                'Enter a number (mm) without the unit. Type 2, not ٢mm.')
            dialog._spacing_2.setText('2,5mm')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._spacing_2.setText('2,5')
            _pump(qapp)
            assert dialog._note.text() == COMMA_HINT
            dialog._spacing_2.setText('60 apples')
            _pump(qapp)
            assert dialog._note.text() == ('Second spacing is in mm. Type a number with no unit.')
            dialog._spacing_2.setText('60')
            _pump(qapp)
            value, error = parse_spacing_2(dialog._spacing_2.text(), unit=unit)
            assert value == 60.0 and error == ''
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)


class TestAngleField:
    def test_qt_free_validator(self):
        value, error = parse_angle('10²')
        assert value is None and error == ANGLE_NUMBER
        value, error = parse_angle('1_0')
        assert value is None and error == ANGLE_NUMBER
        assert float('1_0') == 10.0
        value, error = parse_angle('1_0mm')
        assert value is None and error == ANGLE_NUMBER
        value, error = parse_angle('180deg')
        assert value is None
        assert error == unit_suffix_hint('180deg', '°') == HINT_180DEG
        value, error = parse_angle(' 180 deg ')
        assert value is None
        assert error == (
            'Enter a number (°) without the unit. Type 180, not 180 deg.')
        value, error = parse_angle(f'{ARABIC_TWO}deg')
        assert value is None
        assert error == (
            'Enter a number (°) without the unit. Type 2, not ٢deg.')
        value, error = parse_angle('2,5deg')
        assert value is None and error == ANGLE_NUMBER
        value, error = parse_angle('2,5')
        assert value is None and error == COMMA_HINT
        value, error = parse_angle('180 apples')
        assert value is None and error == (
            'Angle is in degrees. Type a number with no unit.')
        value, error = parse_angle('180')
        assert value == 180.0 and error == ''

    @pytest.mark.xdist_group('app_chrome')
    def test_live_dialog(self, qapp, tmp_path):
        dest, source = _write_stack(tmp_path, _circular_source)
        assembly = _run(source, str(dest))
        host = DialogHost(source, assembly, file_path=dest)
        dialog = _open_circular(host)
        try:
            dialog.show()
            _pump(qapp)
            _set_combo(dialog._seed, 'box_b')
            dialog._count.setText('4')
            dialog._angle.setText('10²')
            _pump(qapp)
            assert dialog._note.text() == ANGLE_NUMBER
            assert dialog._ok.isEnabled() is False
            dialog._angle.setText('1_0')
            _pump(qapp)
            assert dialog._note.text() == ANGLE_NUMBER
            dialog._angle.setText('1_0mm')
            _pump(qapp)
            assert dialog._note.text() == ANGLE_NUMBER
            dialog._angle.setText('180deg')
            _pump(qapp)
            assert dialog._note.text() == HINT_180DEG
            assert dialog._ok.isEnabled() is False
            dialog._angle.setText(' 180 deg ')
            _pump(qapp)
            assert dialog._angle.text() == '180 deg'
            assert dialog._note.text() == (
                'Enter a number (°) without the unit. '
                'Type 180, not 180 deg.')
            dialog._angle.setText(f'{ARABIC_TWO}deg')
            _pump(qapp)
            assert dialog._note.text() == (
                'Enter a number (°) without the unit. Type 2, not ٢deg.')
            dialog._angle.setText('2,5deg')
            _pump(qapp)
            assert dialog._note.text() == ANGLE_NUMBER
            dialog._angle.setText('2,5')
            _pump(qapp)
            assert dialog._note.text() == COMMA_HINT
            dialog._angle.setText('180 apples')
            _pump(qapp)
            assert dialog._note.text() == (
                'Angle is in degrees. Type a number with no unit.')
            dialog._angle.setText('180')
            _pump(qapp)
            value, error = parse_angle(dialog._angle.text())
            assert value == 180.0 and error == ''
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)


class TestClearanceField:
    def test_qt_free_validator(self):
        unit = 'mm'
        number = CLEARANCE_NUMBER.format(unit=unit)
        value, error = parse_clearance('10²', unit=unit)
        assert value is None and error == number
        value, error = parse_clearance('1_0', unit=unit)
        assert value is None and error == number
        assert float('1_0') == 10.0
        value, error = parse_clearance('1_0mm', unit=unit)
        assert value is None and error == number
        value, error = parse_clearance('2mm', unit=unit)
        assert value is None
        assert error == unit_suffix_hint('2mm', 'mm') == HINT_2MM
        value, error = parse_clearance(' 2 mm ', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (mm) without the unit. Type 2, not 2 mm.')
        value, error = parse_clearance(f'{ARABIC_TWO}mm', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (mm) without the unit. Type 2, not ٢mm.')
        value, error = parse_clearance('2,5mm', unit=unit)
        assert value is None and error == number
        value, error = parse_clearance('2,5', unit=unit)
        assert value is None and error == COMMA_HINT
        value, error = parse_clearance('2 apples', unit=unit)
        assert value is None and error == 'Clearance is in mm. Type a number with no unit.'
        value, error = parse_clearance('2', unit=unit)
        assert value == 2.0 and error == ''

    @pytest.mark.xdist_group('app_chrome')
    def test_live_dialog(self, qapp, tmp_path):
        dest, source = _write_stack(tmp_path, _inside_source)
        assembly = _run(source, str(dest))
        host = DialogHost(source, assembly, file_path=dest)
        dialog = _open_inside(host)
        unit = 'mm'
        number = CLEARANCE_NUMBER.format(unit=unit)
        try:
            dialog.show()
            _pump(qapp)
            dialog._clearance.setText('10²')
            _pump(qapp)
            assert dialog._note.text() == number
            assert dialog._ok.isEnabled() is False
            dialog._clearance.setText('1_0')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._clearance.setText('1_0mm')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._clearance.setText('2mm')
            _pump(qapp)
            assert dialog._note.text() == HINT_2MM
            assert dialog._ok.isEnabled() is False
            dialog._clearance.setText(' 2 mm ')
            _pump(qapp)
            assert dialog._clearance.text() == '2 mm'
            assert dialog._note.text() == (
                'Enter a number (mm) without the unit. Type 2, not 2 mm.')
            dialog._clearance.setText(f'{ARABIC_TWO}mm')
            _pump(qapp)
            assert dialog._note.text() == (
                'Enter a number (mm) without the unit. Type 2, not ٢mm.')
            dialog._clearance.setText('2,5mm')
            _pump(qapp)
            assert dialog._note.text() == number
            dialog._clearance.setText('2,5')
            _pump(qapp)
            assert dialog._note.text() == COMMA_HINT
            dialog._clearance.setText('2 apples')
            _pump(qapp)
            assert dialog._note.text() == 'Clearance is in mm. Type a number with no unit.'
            dialog._clearance.setText('2')
            _pump(qapp)
            value, error = parse_clearance(dialog._clearance.text(), unit=unit)
            assert value == 2.0 and error == ''
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)


class TestDocUnitAndCrossUnit:
    @pytest.mark.parametrize('fn', [
        parse_spacing, parse_spacing_2, parse_clearance])
    def test_inch_doc_names_inch(self, fn):
        unit = display_length_unit(INCH_SOURCE)
        assert unit == 'inch'
        value, error = fn('2 in', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (inch) without the unit. Type 2, not 2 in.')

    @pytest.mark.parametrize('fn', [
        parse_spacing, parse_spacing_2, parse_clearance])
    def test_cm_doc_names_cm(self, fn):
        unit = display_length_unit(CM_SOURCE)
        assert unit == 'cm'
        value, error = fn('5 cm', unit=unit)
        assert value is None
        assert error == (
            'Enter a number (cm) without the unit. Type 5, not 5 cm.')

    def test_inch_doc_live_validator_linear(self):
        error = validate_component_linear_pattern(
            seed='b', spacing_text='2in', count_text='3',
            unit=display_length_unit(INCH_SOURCE), source=INCH_SOURCE)
        assert error == (
            'Enter a number (inch) without the unit. Type 2, not 2in.')

    def test_inch_doc_live_validator_linear_spacing_2(self):
        error = validate_component_linear_pattern(
            seed='b', spacing_text='50', count_text='3',
            unit=display_length_unit(INCH_SOURCE), source=INCH_SOURCE,
            direction='+X', direction_2='+Y',
            spacing_2_text='2in', count_2_text='2')
        assert error == (
            'Enter a number (inch) without the unit. Type 2, not 2in.')

    def test_inch_doc_live_validator_inside(self):
        error = validate_inside_mate(
            inst_a='a', inst_b='b', clearance_text='2in',
            unit=inside_display_length_unit(INCH_SOURCE), source=INCH_SOURCE)
        assert error == (
            'Enter a number (inch) without the unit. Type 2, not 2in.')

    def test_cm_doc_live_validator_linear(self):
        error = validate_component_linear_pattern(
            seed='b', spacing_text='5cm', count_text='3',
            unit=display_length_unit(CM_SOURCE), source=CM_SOURCE)
        assert error == (
            'Enter a number (cm) without the unit. Type 5, not 5cm.')

    def test_cm_doc_live_validator_linear_spacing_2(self):
        error = validate_component_linear_pattern(
            seed='b', spacing_text='50', count_text='3',
            unit=display_length_unit(CM_SOURCE), source=CM_SOURCE,
            direction='+X', direction_2='+Y',
            spacing_2_text='5cm', count_2_text='2')
        assert error == (
            'Enter a number (cm) without the unit. Type 5, not 5cm.')

    def test_cm_doc_live_validator_inside(self):
        error = validate_inside_mate(
            inst_a='a', inst_b='b', clearance_text='5cm',
            unit=inside_display_length_unit(CM_SOURCE), source=CM_SOURCE)
        assert error == (
            'Enter a number (cm) without the unit. Type 5, not 5cm.')

    @pytest.mark.parametrize('fn,typed,expected', [
        (parse_spacing, '2 in', 'Spacing is in mm. Type 50.8 for 2 in.'),
        (parse_spacing_2, '5 cm', 'Second spacing is in mm. Type 50 for 5 cm.'),
        (parse_clearance, '2 in', 'Clearance is in mm. Type 50.8 for 2 in.'),
    ])
    def test_cross_unit_says_the_converted_number(self, fn, typed, expected):
        # UXC copy ruling 08:20 CT (uxc-4349-a49298f9.md:131-139): show
        # the converted number; never accept it.
        value, error = fn(typed, unit='mm')
        assert value is None
        assert error == expected
        assert not error.startswith(
            'Enter a number (mm) without the unit. Type ')

    def test_cross_unit_angle_rad(self):
        value, error = parse_angle('3 rad')
        assert value is None
        assert error == 'Angle is in degrees. Type about 171.887 for 3 rad.'

    def test_cross_unit_angle_length(self):
        value, error = parse_angle('5 mm')
        assert value is None
        assert error == 'Angle is in degrees. Type a number with no unit.'


class TestCleanCacheUnitSuffix:
    def test_linear_50mm_never_constructs_runner(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path, _linear_source)
        host = DialogHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        constructed = _spy_runner_init(monkeypatch)
        refused = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50mm', '3'))
        assert isinstance(refused, Refusal)
        assert str(refused) == HINT_50MM
        assert constructed == []
        assert host._source.encode() == before
        assert host.writes == []

    def test_circular_180deg_never_constructs_runner(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path, _circular_source)
        host = DialogHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        constructed = _spy_runner_init(monkeypatch)
        refused = apply_component_circular_pattern_to_window(
            host, ('box_b', 'Z', '4', '180deg'))
        assert isinstance(refused, Refusal)
        assert str(refused) == HINT_180DEG
        assert constructed == []
        assert host._source.encode() == before
        assert host.writes == []

    def test_inside_2mm_never_constructs_runner(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path, _inside_source)
        host = DialogHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        constructed = _spy_runner_init(monkeypatch)
        refused = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '-Z', '2mm'))
        assert isinstance(refused, Refusal)
        assert str(refused) == HINT_2MM
        assert constructed == []
        assert host._source.encode() == before
        assert host.writes == []


def _open_palette_command(window, qapp, monkeypatch, query, attr, title):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    from ._ui_window import focus_for_keys, present_active

    monkeypatch.setattr(
        QDialog, 'exec', lambda self: (self.show(), 0)[1])
    present_active(window)
    focus_for_keys(window, window._editor)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    assert pal.isVisible()
    QTest.keyClicks(pal._query, query)
    _pump(qapp)
    assert pal.visible_titles()[0] == title
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp, 12)
    dlg = getattr(window, attr, None)
    assert dlg is not None and dlg.isVisible()
    assert isinstance(dlg, ClearDialogBase)
    return dlg


@pytest.mark.xdist_group('app_chrome')
def test_linear_e2e_50mm_then_ok_and_undo(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from tests._qt import shots_dir
    from tests._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path, _linear_source)
    _load_assembly_file(window, qapp, dest)
    monkeypatch.setattr(window, '_announce_interference', lambda *a, **k: None)
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    writes = {'n': 0}
    real_write = window._replace_feature_source

    def write(*a, **k):
        writes['n'] += 1
        return real_write(*a, **k)

    window._replace_feature_source = write
    dlg = _open_palette_command(
        window, qapp, monkeypatch, 'linear pattern',
        '_component_linear_pattern_dialog', LINEAR_TITLE)
    _set_combo(dlg._seed, 'box_b')
    _set_combo(dlg._direction, '+X')
    dlg._count.setFocus()
    dlg._count.selectAll()
    QTest.keyClicks(dlg._count, '3')
    dlg._spacing.setFocus()
    dlg._spacing.selectAll()
    QTest.keyClicks(dlg._spacing, '50mm')
    _pump(qapp)
    assert dlg._note.text() == HINT_50MM
    assert dlg._ok.isEnabled() is False
    shot = Path(shots_dir(tmp_path)) / 'l24_linear_50mm.png'
    dlg.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp)
    assert writes['n'] == 0
    assert window._editor.text() == before
    dlg._spacing.selectAll()
    QTest.keyClicks(dlg._spacing, '50')
    _pump(qapp)
    assert dlg._ok.isEnabled() is True
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp, 20)
    assert dlg.committed is True, dlg._note.text()
    assert writes['n'] == 1
    assert saves == []
    text = window._editor.text()
    assert LINEAR_CALL in text and _last_stmt(text) == LINEAR_CALL
    rebuilt = window._mate_result.assembly
    _assert_linear_pose(rebuilt)
    call_line = len(text.splitlines())
    assert _status_text(window) == f'Added {LINEAR_CALL} at line {call_line}.'
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()


@pytest.mark.xdist_group('app_chrome')
def test_circular_e2e_180deg_then_ok(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from tests._qt import shots_dir

    _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path, _circular_source)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    writes = {'n': 0}
    real_write = window._replace_feature_source

    def write(*a, **k):
        writes['n'] += 1
        return real_write(*a, **k)

    window._replace_feature_source = write
    dlg = _open_palette_command(
        window, qapp, monkeypatch, 'circular pattern',
        '_component_circular_pattern_dialog', CIRCULAR_TITLE)
    _set_combo(dlg._seed, 'box_b')
    dlg._count.setFocus()
    dlg._count.selectAll()
    QTest.keyClicks(dlg._count, '4')
    dlg._angle.setFocus()
    dlg._angle.selectAll()
    QTest.keyClicks(dlg._angle, '180deg')
    _pump(qapp)
    assert dlg._note.text() == HINT_180DEG
    assert dlg._ok.isEnabled() is False
    shot = Path(shots_dir(tmp_path)) / 'l24_circular_180deg.png'
    dlg.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp)
    assert writes['n'] == 0
    assert window._editor.text() == before
    dlg._angle.selectAll()
    QTest.keyClicks(dlg._angle, '180')
    _pump(qapp)
    assert dlg._ok.isEnabled() is True
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp, 20)
    assert dlg.committed is True, dlg._note.text()
    assert writes['n'] == 1
    text = window._editor.text()
    assert CIRCULAR_180_CALL in text and _last_stmt(text) == CIRCULAR_180_CALL
    names = [inst.name for inst in window._mate_result.assembly.instances]
    assert names == [
        'box_a', 'box_b',
        'Pattern1.instance_1', 'Pattern1.instance_2', 'Pattern1.instance_3']


@pytest.mark.xdist_group('app_chrome')
def test_inside_e2e_2mm_then_ok(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from tests._qt import shots_dir

    _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path, _inside_source)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    writes = {'n': 0}
    real_write = window._replace_feature_source

    def write(*a, **k):
        writes['n'] += 1
        return real_write(*a, **k)

    window._replace_feature_source = write
    dlg = _open_palette_command(
        window, qapp, monkeypatch, 'inside mate',
        '_inside_mate_dialog', INSIDE_TITLE)
    dlg._clearance.setFocus()
    dlg._clearance.selectAll()
    QTest.keyClicks(dlg._clearance, '2mm')
    _pump(qapp)
    assert dlg._note.text() == HINT_2MM
    assert dlg._ok.isEnabled() is False
    shot = Path(shots_dir(tmp_path)) / 'l24_inside_2mm.png'
    dlg.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp)
    assert writes['n'] == 0
    assert window._editor.text() == before
    dlg._clearance.selectAll()
    QTest.keyClicks(dlg._clearance, '2')
    _pump(qapp)
    assert dlg._ok.isEnabled() is True
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp, 20)
    assert dlg.committed is True, dlg._note.text()
    assert writes['n'] == 1
    text = window._editor.text()
    assert INSIDE_CALL in text and _last_stmt(text) == INSIDE_CALL
    rebuilt = window._mate_result.assembly
    assert rebuilt.get_mate('inside') is not None


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('size', [
    ('px', 13),
    ('pt', 14),
])
def test_hint_fits_note_at_app_font_and_14pt(qapp, tmp_path, size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from tests._qt import shots_dir

    kind, value = size
    app = qapp
    app.setPalette(app.style().standardPalette())
    _pump(qapp)
    saved_ss = app.styleSheet()
    saved_pal = QPalette(app.palette())
    saved_font = QFont(app.font())
    saved_theme = current_theme()
    font = QFont(app.font())
    if kind == 'px':
        font.setPixelSize(value)
    else:
        font.setPointSize(value)
    flags = int(
        Qt.TextFlag.TextWordWrap
        | Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop)
    dest_l, source_l = _write_stack(tmp_path / 'lin', _linear_source)
    dest_c, source_c = _write_stack(tmp_path / 'cir', _circular_source)
    dest_i, source_i = _write_stack(tmp_path / 'in', _inside_source)
    linear_host = DialogHost(
        source_l, _run(source_l, str(dest_l)), file_path=dest_l)
    circular_host = DialogHost(
        source_c, _run(source_c, str(dest_c)), file_path=dest_c)
    inside_host = DialogHost(
        source_i, _run(source_i, str(dest_i)), file_path=dest_i)
    dialogs = []
    try:
        cases = (
            (_open_linear(linear_host), '50mm', HINT_50MM, '_spacing'),
            (_open_circular(circular_host), '180deg', HINT_180DEG, '_angle'),
            (_open_inside(inside_host), '2mm', HINT_2MM, '_clearance'),
        )
        for dialog, typed, hint, field in cases:
            dialogs.append(dialog)
            dialog.setFont(font)
            dialog.show()
            dialog.resize(520, dialog.height())
            _pump(qapp)
            getattr(dialog, field).setText(typed)
            _pump(qapp)
            note = dialog._note
            note.setFont(font)
            _pump(qapp)
            dialog._fit_note()
            _pump(qapp)
            assert note.text() == hint
            width = max(1, note.width())
            hfw = note.heightForWidth(width)
            bounds = QFontMetrics(note.font()).boundingRect(
                0, 0, width, 10000, flags, note.text())
            assert note.height() >= max(hfw, bounds.height(), 1)
            shot = (
                Path(shots_dir(tmp_path))
                / f'l24_pattern_note_{field}_{kind}{value}.png')
            dialog.grab().save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        assert app.styleSheet() == saved_ss
        assert app.palette() == saved_pal
        assert app.font() == saved_font
        assert current_theme() is saved_theme
    finally:
        set_current_theme(saved_theme, settings=None)
        app.setStyleSheet(saved_ss)
        app.setPalette(saved_pal)
        app.setFont(saved_font)
        for dialog in dialogs:
            _teardown(dialog)


def test_real_source_pins_kill_suffix_and_underscore_mutants():
    """Call the live parsers so a real source edit is red, not a stand-in."""
    number = SPACING_NUMBER.format(unit='mm')
    number_2 = SPACING_2_NUMBER.format(unit='mm')
    clearance = CLEARANCE_NUMBER.format(unit='mm')
    value, error = parse_spacing('1_0', unit='mm')
    assert value is None and error == number
    value, error = parse_spacing_2('1_0', unit='mm')
    assert value is None and error == number_2
    value, error = parse_angle('1_0')
    assert value is None and error == ANGLE_NUMBER
    value, error = parse_clearance('1_0', unit='mm')
    assert value is None and error == clearance
    value, error = parse_spacing('50mm', unit='mm')
    assert value is None and error == HINT_50MM
    value, error = parse_spacing_2('60mm', unit='mm')
    assert value is None and error == HINT_60MM
    value, error = parse_angle('180deg')
    assert value is None and error == HINT_180DEG
    value, error = parse_clearance('2mm', unit='mm')
    assert value is None and error == HINT_2MM
    value, error = parse_spacing_2('60 apples', unit='mm')
    assert value is None and error == ('Second spacing is in mm. Type a number with no unit.')
    assert error != number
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

