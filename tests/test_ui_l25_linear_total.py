"""
tests/test_ui_l25_linear_total.py
=================================
Ctrl+K Component Linear Pattern… live Total readout and
``(optional)`` second-direction label.

Dialog-only: the adapter, written ``pattern_linear`` call, and
refusals stay as on f3a1ade5. Qt-free pins run without a display.
Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui._pattern_total import (
    OPTIONAL_CUE,
    TOTAL_GRID,
    TOTAL_LABEL,
    TOTAL_ROW,
    TOTAL_UNKNOWN,
    total_text,
)
from kenforma.ui.product_component_linear_pattern import (
    CHECKPOINT_ENV,
    COUNT_2_NUMBER,
    COUNT_NUMBER,
    GRID_TOO_MANY,
    NEED_UNIT,
    NO_CACHE_ENV,
    SECOND_DIRECTION_LABEL,
    SECOND_NONE,
    SECOND_PARALLEL,
    SPACING_2_NUMBER,
    SPACING_NUMBER,
    TITLE,
    apply_component_linear_pattern_to_window,
    echo_count,
    echo_count_2,
    parse_count,
    parse_count_2,
    strip_zwsp,
)
from kenforma.ui.sketch_emit import SourceEdit

from ._dialog_fit import assert_note_clear_of_ok
from .test_ui_l23_component_linear_grid import (
    GRID_CALL,
    PatternHost,
    _assert_grid_pose,
    _empty_cache,
    _load_assembly_file,
    _pump,
    _run,
    _set_combo,
    _status_text,
    _teardown,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
TOTAL_MOD = UI / '_pattern_total.py'
ADAPTER = UI / 'product_component_linear_pattern.py'
DIALOG = UI / 'product_component_linear_pattern_dialog.py'
CMD_57 = UI / 'product_commands' / 'cmd_57_component_linear_pattern.py'
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
OPTIONAL_LABEL = '&' + SECOND_DIRECTION_LABEL + OPTIONAL_CUE
ROW_3 = '3 components in one row, including the seed'
GRID_3x2 = '6 components in a 3 × 2 grid, including the seed'
GRID_10x11 = '110 components in a 10 × 11 grid, including the seed'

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


def _write_stack(tmp_path) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'box.kenforma').write_text(PART_BLOCK, encoding='utf-8')
    source = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "\n"
        "asm = Assembly(\n"
        "    name='two_box',\n"
        "    units=UnitSystem('mm', 'degree'),\n"
        ")\n"
        "box_a = asm.insert('box.kenforma', name='box_a')\n"
        "box_a.fixed()\n"
        "box_b = asm.insert('box.kenforma', name='box_b')\n"
        "box_b.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)\n"
    )
    dest = folder / 'two_box.kenforma'
    dest.write_text(source, encoding='utf-8')
    return dest, source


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
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    try:
        yield app
    finally:
        # hardware.yml uses --dist worksteal, so xdist_group does not
        # isolate chrome. Drop leftover QSS / pixel-size fonts before
        # a later file on this worker (Inside Mate 13px vs 14pt grabs,
        # STL wrap labels at 14pt).
        app.setStyleSheet('')
        app.setPalette(app.style().standardPalette())
        app.setFont(QFont())
        app.processEvents()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    snapshot = _snapshot_app(qapp)
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l25_linear_total.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)
        _restore_app(qapp, *snapshot)


def _open_dialog(window):
    import importlib
    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_component_linear_pattern_dialog as dlg_mod

    # Sibling import-hygiene tests pop product_clear_dialog_base from
    # sys.modules without reloading this dialog module, so the cached
    # subclass can point at a previous ClearDialogBase object.
    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    dialog = dlg_mod.ComponentLinearPatternDialog(None, window=window)
    window._component_linear_pattern_dialog = dialog
    assert isinstance(dialog, base_mod.ClearDialogBase)
    return dialog


def _snapshot_app(app):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme

    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _restore_app(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import set_current_theme

    set_current_theme(theme, settings=None)
    app.setFont(font)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.processEvents()


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import current_theme

    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


# ── Literals and Qt-free total_text ───────────────────────────────────────────

class TestLiterals:
    def test_copy_constants(self):
        assert TOTAL_LABEL == 'Total'
        assert TOTAL_ROW == '{total} components in one row, including the seed'
        assert TOTAL_GRID == (
            '{total} components in a {count} × {count_2} grid, '
            'including the seed')
        assert TOTAL_UNKNOWN == 'Enter the counts to see the total'
        assert OPTIONAL_CUE == ' (optional)'
        assert NEED_UNIT.endswith('then reopen Component Linear Pattern…')

    def test_reopen_wording_on_new_copy(self):
        blob = ' '.join((
            TOTAL_LABEL, TOTAL_ROW, TOTAL_GRID, TOTAL_UNKNOWN, OPTIONAL_CUE,
        ))
        assert 'try again' not in blob
        assert 'press OK again' not in blob
        assert 'Fix that line' not in blob
        assert 'script' not in blob
        assert 'editor' not in blob


class TestTotalText:
    def test_row_grid_unknown_and_cap_product(self):
        assert total_text('3', 'None', '2') == ROW_3
        assert total_text('3', '+Y', '2') == GRID_3x2
        assert total_text('10', '+Y', '11') == GRID_10x11
        assert total_text('', '+Y', '2') == TOTAL_UNKNOWN
        assert total_text('3', '+Y', 'abc') == TOTAL_UNKNOWN
        assert total_text('3', 'None', 'abc') == ROW_3
        assert total_text('3', SECOND_NONE, 'abc') == ROW_3


class TestCountFields:
    def test_count_parser_and_total(self):
        value, error = parse_count('10²')
        assert value is None and error == COUNT_NUMBER
        assert total_text('10²', 'None', '2') == TOTAL_UNKNOWN
        value, error = parse_count('1_0')
        assert value is None and error == COUNT_NUMBER
        assert total_text('1_0', 'None', '2') == TOTAL_UNKNOWN
        value, error = parse_count('٣')
        assert value == 3 and error == ''
        assert total_text('٣', 'None', '2') == ROW_3
        value, error = parse_count('2,5')
        assert value is None and error == COMMA_HINT
        assert total_text('2,5', 'None', '2') == TOTAL_UNKNOWN
        assert echo_count(' 3 ') == '3'
        assert total_text(' 3 ', 'None', '2') == ROW_3
        value, error = parse_count('3mm')
        assert value is None and error == COUNT_NUMBER
        assert total_text('3mm', 'None', '2') == TOTAL_UNKNOWN

    def test_count_2_parser_and_total(self):
        value, error = parse_count_2('10²')
        assert value is None and error == COUNT_2_NUMBER
        assert total_text('3', '+Y', '10²') == TOTAL_UNKNOWN
        value, error = parse_count_2('1_0')
        assert value is None and error == COUNT_2_NUMBER
        assert total_text('3', '+Y', '1_0') == TOTAL_UNKNOWN
        value, error = parse_count_2('٣')
        assert value == 3 and error == ''
        assert total_text('3', '+Y', '٣') == (
            '9 components in a 3 × 3 grid, including the seed')
        value, error = parse_count_2('2,5')
        assert value is None and error == COMMA_HINT
        assert total_text('3', '+Y', '2,5') == TOTAL_UNKNOWN
        assert echo_count_2(' 2 ') == '2'
        assert total_text('3', '+Y', ' 2 ') == GRID_3x2
        value, error = parse_count_2('2mm')
        assert value is None and error == COUNT_2_NUMBER
        assert total_text('3', '+Y', '2mm') == TOTAL_UNKNOWN


class TestSharedBaseAst:
    def test_dialog_subclasses_base_and_no_local_helpers(self):
        dialog_tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [
            node for node in dialog_tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) == 1
        bases = [ast.unparse(base) for base in classes[0].bases]
        assert bases == ['ClearDialogBase']
        for path in (TOTAL_MOD, ADAPTER, DIALOG, CMD_57):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & FORBIDDEN_HELPERS), (
                path.name, names & FORBIDDEN_HELPERS)
        total_tree = ast.parse(TOTAL_MOD.read_text(encoding='utf-8'))
        for node in ast.walk(total_tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('PyQt6')
                    assert alias.name != 'kenforma.runner'
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('PyQt6')
                assert node.module != 'kenforma.runner'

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

    def test_open_dialog_reloads_on_identity_drift(self):
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        func = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == '_open_dialog')
        calls = []
        for child in ast.walk(func):
            if not isinstance(child, ast.Call):
                continue
            func_node = child.func
            if isinstance(func_node, ast.Name):
                calls.append(func_node.id)
            elif isinstance(func_node, ast.Attribute):
                calls.append(func_node.attr)
        assert 'reload' in calls


class TestImportHygiene:
    def test_cmd_57_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_57_component_linear_pattern\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr


class TestShippedVerifyEnv:
    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest, source = _write_stack(tmp_path)
        host = PatternHost(source, _run(source, str(dest)), file_path=dest)
        env_before = dict(os.environ)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_component_linear_pattern_to_window(
            host, ('box_b', '+X', '50', '3', '+Y', '60', '2'))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert _last_stmt(host._source) == GRID_CALL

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
            host, ('box_b', '+X', '50', '3', '+Y', '60', '2'))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ


@pytest.mark.xdist_group('app_chrome')
def test_open_dialog_reloads_stale_clear_dialog_base(qapp, tmp_path):
    import sys

    base_key = 'kenforma.ui.product_clear_dialog_base'
    dialog_key = 'kenforma.ui.product_component_linear_pattern_dialog'
    saved = {
        key: sys.modules[key]
        for key in (base_key, dialog_key)
        if key in sys.modules
    }
    dest, source = _write_stack(tmp_path)
    host = PatternHost(source, _run(source, str(dest)), file_path=dest)
    sys.modules.pop(base_key, None)
    import kenforma.ui.product_clear_dialog_base as base_mod
    dialog = None
    try:
        dialog = _open_dialog(host)
        assert isinstance(dialog, base_mod.ClearDialogBase)
        assert type(dialog).__mro__[1] is base_mod.ClearDialogBase
    finally:
        import importlib
        import kenforma.ui as ui_pkg

        _teardown(dialog)
        # Put back sys.modules *and* the package attributes, so
        # ``import kenforma.ui.x as m`` and ``from kenforma.ui.x import``
        # agree for later tests on this worker; then rebind the dialog
        # module (reloaded in place above) to the restored base.
        sys.modules.update(saved)
        for key, module in saved.items():
            setattr(ui_pkg, key.rsplit('.', 1)[1], module)
        if dialog_key in saved and base_key in saved:
            importlib.reload(saved[dialog_key])


@pytest.mark.xdist_group('app_chrome')
def test_live_dialog_total_and_optional_cue(qapp, tmp_path):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        import kenforma.ui.product_clear_dialog_base as base_mod

        dialog.show()
        _pump(qapp)
        assert isinstance(dialog, base_mod.ClearDialogBase)
        assert dialog._direction_2_label.text() == OPTIONAL_LABEL
        assert dialog._direction_2.accessibleName() == SECOND_DIRECTION_LABEL
        assert dialog._total.accessibleName() == TOTAL_LABEL
        assert dialog._total_label.text() == TOTAL_LABEL
        assert dialog._total.objectName() == 'componentLinearPatternTotal'
        assert '\u200b' not in dialog._total.text()
        assert dialog._spacing.text() == ''
        assert dialog._count.text() == '3'
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._ok.isEnabled() is False
        dialog._count.setText('')
        _pump(qapp)
        assert dialog._total.text() == TOTAL_UNKNOWN
        _set_combo(dialog._seed, 'box_b')
        dialog._spacing.setText('50')
        dialog._count.setText('3')
        _pump(qapp)
        assert dialog._total.text() == ROW_3
        assert dialog._note.text() == ''
        dialog._count.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._ok.isEnabled() is False
        dialog._count.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count.setText('٣')
        _pump(qapp)
        assert parse_count(dialog._count.text()) == (3, '')
        assert dialog._total.text() == ROW_3
        dialog._count.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == COMMA_HINT
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count.setText(' 3 ')
        _pump(qapp)
        assert dialog._count.text() == '3'
        assert dialog._total.text() == ROW_3
        dialog._count.setText('3mm')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count.setText('3')
        _pump(qapp)
        _set_combo(dialog._direction_2, '+Y')
        dialog._spacing_2.setText('60')
        dialog._count_2.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == COUNT_2_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count_2.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == COUNT_2_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count_2.setText('٣')
        _pump(qapp)
        assert parse_count_2(dialog._count_2.text()) == (3, '')
        assert dialog._total.text() == (
            '9 components in a 3 × 3 grid, including the seed')
        dialog._count_2.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == COMMA_HINT
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count_2.setText(' 2 ')
        _pump(qapp)
        assert dialog._count_2.text() == '2'
        assert dialog._total.text() == GRID_3x2
        dialog._count_2.setText('2mm')
        _pump(qapp)
        assert dialog._note.text() == COUNT_2_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        dialog._count_2.setText('2')
        _pump(qapp)
        assert dialog._total.text() == GRID_3x2
        assert dialog._note.text() == ''
        assert dialog._ok.isEnabled() is True
        dialog._count.setText('10')
        dialog._count_2.setText('11')
        _pump(qapp)
        assert dialog._note.text() == GRID_TOO_MANY
        assert dialog._total.text() == GRID_10x11
        assert dialog._ok.isEnabled() is False
        _set_combo(dialog._direction_2, SECOND_NONE)
        dialog._count.setText('3')
        dialog._count_2.setText('abc')
        _pump(qapp)
        assert dialog._total.text() == ROW_3
        assert dialog._note.text() == ''
        assert dialog._ok.isEnabled() is True
        assert '\u200b' not in dialog._total.text()
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_refusal_hides_total_except_grid_cap(qapp, tmp_path):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        _set_combo(dialog._seed, 'box_b')
        dialog._count.setText('3')
        _pump(qapp)
        assert dialog._spacing.text() == ''
        assert dialog._note.text() == SPACING_NUMBER.format(unit='mm')
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._ok.isEnabled() is False

        dialog._spacing.setText('50')
        _set_combo(dialog._direction, '+X')
        _set_combo(dialog._direction_2, '+X')
        dialog._spacing_2.setText('60')
        dialog._count_2.setText('2')
        _pump(qapp)
        assert dialog._note.text() == SECOND_PARALLEL
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._ok.isEnabled() is False

        _set_combo(dialog._direction, '+Y')
        _set_combo(dialog._direction_2, '+Y')
        _pump(qapp)
        assert dialog._note.text() == SECOND_PARALLEL
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._ok.isEnabled() is False

        _set_combo(dialog._direction, '+X')
        _set_combo(dialog._direction_2, '+Y')
        dialog._spacing_2.setText('abc')
        _pump(qapp)
        assert dialog._note.text() == SPACING_2_NUMBER.format(unit='mm')
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._total.text() != GRID_3x2
        assert dialog._ok.isEnabled() is False

        dialog._spacing_2.setText('60')
        dialog._count.setText('10')
        dialog._count_2.setText('11')
        _pump(qapp)
        assert dialog._note.text() == GRID_TOO_MANY
        assert dialog._total.text() == GRID_10x11
        assert dialog._ok.isEnabled() is False
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_readout_never_constructs_runner(qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    constructed = []
    real_init = KenformaRunner.__init__

    def spy(self, *a, **k):
        constructed.append(1)
        raise AssertionError('KenformaRunner constructed during readout')

    monkeypatch.setattr(KenformaRunner, '__init__', spy)
    try:
        dialog.show()
        _pump(qapp)
        _set_combo(dialog._seed, 'box_b')
        _set_combo(dialog._direction, '+X')
        dialog._spacing.setText('50')
        dialog._count.setText('3')
        _set_combo(dialog._direction_2, '+Y')
        dialog._spacing_2.setText('60')
        dialog._count_2.setText('2')
        _pump(qapp)
        assert dialog._total.text() == GRID_3x2
        assert constructed == []
    finally:
        monkeypatch.setattr(KenformaRunner, '__init__', real_init)
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_clean_cache_count_1_0_refuses(qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    dest, source = _write_stack(tmp_path)
    host = PatternHost(source, _run(source, str(dest)), file_path=dest)
    before = host._source.encode()
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        _set_combo(dialog._seed, 'box_b')
        dialog._spacing.setText('50')
        dialog._count.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == COUNT_NUMBER
        assert dialog._total.text() == TOTAL_UNKNOWN
        assert dialog._ok.isEnabled() is False
        assert host._source.encode() == before
    finally:
        _teardown(dialog)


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


def _font_size_css(kind, size):
    if kind == 'px':
        return f'font-size: {size}px;'
    return f'font-size: {size}pt;'


def _apply_dialog_probe_font(dialog, font, *, kind, size):
    """Size this dialog only. Face the shipped 13px rule, scoped to it.

    Hardware QSS ``QWidget { font-size: 13px }`` beat setPointSize. Both
    that rule and the probe size are scoped to this dialog's objectName
    so a leftover sheet cannot restyle later tests. The sheet stays off
    qapp (worksteal leak). ``ClearDialogBase._apply_chrome`` rewrites
    the dialog sheet on StyleChange, so both rules are re-appended.
    """
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A

    assert 'font-size: 13px;' in application_stylesheet(PALETTE_A)
    name = dialog.objectName()
    extra = (
        f'\nQDialog#{name} QWidget {{ font-size: 13px; }}\n'
        f'QDialog#{name}, QDialog#{name} QWidget {{'
        f' font-family: "DejaVu Sans"; {_font_size_css(kind, size)} }}'
    )
    real = dialog._apply_chrome
    applying = {'on': False}

    def wrapped():
        if applying['on']:
            return
        applying['on'] = True
        try:
            real()
            current = dialog.styleSheet() or ''
            if extra not in current:
                dialog.setStyleSheet(current + extra)
        finally:
            applying['on'] = False

    dialog._apply_chrome = wrapped
    wrapped()
    dialog.setFont(font)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,size', [('px', 13), ('pt', 12), ('pt', 14)])
def test_optional_label_fits_and_total_wraps(qapp, tmp_path, kind, size):
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QFont, QFontInfo, QFontMetrics
    from PyQt6.QtWidgets import QApplication, QFormLayout
    from ._qt import shots_dir

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    app = qapp
    snapshot = _snapshot_app(app)
    font = QFont(_dejavu_sans_or_skip())
    if kind == 'px':
        font.setPixelSize(size)
    else:
        font.setPointSize(size)
    dialog = None
    try:
        dialog = _open_dialog(host)
        _apply_dialog_probe_font(dialog, font, kind=kind, size=size)
        dialog.show()
        _pump(qapp)
        _set_combo(dialog._seed, 'box_b')
        _set_combo(dialog._direction, '+X')
        dialog._spacing.setText('50')
        dialog._count.setText('3')
        _set_combo(dialog._direction_2, '+Y')
        dialog._spacing_2.setText('60')
        dialog._count_2.setText('2')
        _pump(qapp)
        assert dialog._total.text() == GRID_3x2
        total = dialog._total
        info = QFontInfo(total.font())
        assert info.family() == 'DejaVu Sans'
        assert _font_size_css(kind, size) in (dialog.styleSheet() or '')
        metrics = QFontMetrics(total.font())
        assert metrics.height() > 0
        if kind == 'px':
            assert info.pixelSize() == size
        else:
            # Point-size equality is not pinned: kf-runner-gate-3 reports
            # QFontInfo.pointSize() == 10 for 12pt and 14pt (13px ≈ 10pt at
            # 96 dpi, or the mapper cannot honor the point size). Wrap/fit
            # below use the resolved QFontMetrics instead. The height
            # comparison is what proves 12pt/14pt resolved larger than
            # the shipped 13px sheet.
            baseline = QFont('DejaVu Sans')
            baseline.setPixelSize(13)
            assert metrics.height() > QFontMetrics(baseline).height()
        form = dialog._form
        column = 0
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            if item is None:
                continue
            column = max(column, int(item.geometry().width()))
        assert column > 0
        shown = dialog._direction_2_label.text().replace('&', '', 1)
        metrics = QFontMetrics(dialog._direction_2_label.font())
        assert metrics.horizontalAdvance(shown) <= column
        assert shown == 'Second direction (optional)'
        hint = int(dialog.minimumSizeHint().width() or 0)
        pin_width = hint if hint > 0 else 220
        dialog.resize(pin_width, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_total()
        _pump(qapp)
        assert int(dialog.width()) == pin_width
        span = max(int(total.width()), 1)
        hfw = total.heightForWidth(span)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop)
        bounds = QFontMetrics(total.font()).boundingRect(
            0, 0, span, 10000, flags, total.text())
        assert hfw > 0
        assert total.height() >= hfw
        assert total.height() >= bounds.height()
        assert_note_clear_of_ok(dialog, tag=(kind, size))
        spec = f'{size}{"px" if kind == "px" else "pt"}'
        shot = Path(shots_dir(tmp_path)) / f'linear-total-layout-{spec}.png'
        grabbed = dialog.grab()
        grabbed.save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        _assert_app_unchanged(app, *snapshot)
    finally:
        _teardown(dialog)
        try:
            if dialog is not None:
                dialog.deleteLater()
        except RuntimeError:
            pass
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        _restore_app(app, *snapshot)


def _drive_linear_total(window, qapp, monkeypatch):
    import importlib
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_component_linear_pattern_dialog as dlg_mod
    from ._ui_window import focus_for_keys, present_active

    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    ClearDialogBase = base_mod.ClearDialogBase
    ComponentLinearPatternDialog = dlg_mod.ComponentLinearPatternDialog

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
        seen['optional_label'] = dlg._direction_2_label.text()
        seen['direction_accessible'] = dlg._direction_2.accessibleName()
        seen['total_accessible'] = dlg._total.accessibleName()
        dlg._count.setFocus()
        dlg._count.setText('')
        _pump(qapp, 2)
        seen['total_until_valid'] = dlg._total.text()
        _set_combo(dlg._seed, 'box_b')
        dlg._spacing.setFocus()
        dlg._spacing.setText('')
        QTest.keyClicks(dlg._spacing, '50')
        dlg._count.setFocus()
        dlg._count.setText('10²')
        _pump(qapp, 2)
        seen['refused_note'] = dlg._note.text()
        seen['refused_total'] = dlg._total.text()
        seen['refused_ok'] = dlg._ok.isEnabled()
        dlg._count.setFocus()
        dlg._count.setText('')
        QTest.keyClicks(dlg._count, '3')
        _pump(qapp, 2)
        seen['total_row'] = dlg._total.text()
        seen['follow_ok'] = dlg._ok.isEnabled()
        _set_combo(dlg._direction_2, '+Y')
        dlg._spacing_2.setFocus()
        dlg._spacing_2.setText('')
        QTest.keyClicks(dlg._spacing_2, '60')
        dlg._count_2.setFocus()
        dlg._count_2.setText('')
        QTest.keyClicks(dlg._count_2, '2')
        _pump(qapp, 4)
        seen['total_grid'] = dlg._total.text()
        seen['note'] = dlg._note.text()
        seen['ok_enabled'] = dlg._ok.isEnabled()
        seen['total_zwsp'] = '\u200b' in dlg._total.text()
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
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e_total(window, qapp, tmp_path, monkeypatch, cache):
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
    seen, runs, writes, loads = _drive_linear_total(
        window, qapp, monkeypatch)
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert seen.get('optional_label') == OPTIONAL_LABEL
    assert seen.get('direction_accessible') == SECOND_DIRECTION_LABEL
    assert seen.get('total_accessible') == TOTAL_LABEL
    assert seen.get('total_until_valid') == TOTAL_UNKNOWN
    assert seen.get('refused_note') == COUNT_NUMBER
    assert seen.get('refused_total') == TOTAL_UNKNOWN
    assert seen.get('refused_ok') is False
    assert seen.get('total_row') == ROW_3
    assert seen.get('follow_ok') is True
    assert seen.get('total_grid') == GRID_3x2
    assert seen.get('note') == ''
    assert seen.get('total_zwsp') is False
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
    shot = Path(shots_dir(tmp_path)) / f'linear-total-dialog-{cache}.png'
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
