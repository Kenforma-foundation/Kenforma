"""
tests/test_ui_l28_component_configuration_copy.py
=================================================
Configure Component… refusal copy follows the L20 reopen ruling.

Pre-write failures use NOT_WRITTEN; post-write rolled-back failures
use UNCHANGED. Shared emit remedies are localised with a private
suffix rewrite so they end "then reopen Configure Component…".
Qt-free pins run without a display.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.ui.configuration_emit import (
    LATER_OVERRIDE,
    NEED_LITERAL_ADD,
    NO_HOST,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.product_component_configuration import (
    LATER_OVERRIDE_REOPEN,
    NEED_LITERAL_ADD_REOPEN,
    NOT_WRITTEN,
    TITLE_COMPONENT_CONFIGURATION,
    UNCHANGED,
    _map_kernel_refusal,
    _reopen_remedy,
    apply_component_configuration,
    apply_component_configuration_to_window,
    not_written_message,
    preflight_component_configuration,
    unchanged_message,
)
import kenforma.ui.product_component_configuration as pcc

from .test_ui_l17_component_configuration import (
    FAILED_STATUS,
    KEEP,
    RUNNER_SEAM_ERROR,
    AssemblyHost,
    _arm_failing_runner,
    _assembly_source,
    _pump,
    _run_assembly,
    _spec,
    _status_error,
    _teardown,
    _write_bracket,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
ADAPTER = UI / 'product_component_configuration.py'
DIALOG = UI / 'product_component_configuration_dialog.py'
CMD_44 = UI / 'product_commands' / 'cmd_44_component_configuration.py'
FORBIDDEN_REMEDY = (
    'press OK again', 'try again', 'Fix the error that follows', 'Fix that line',
)
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}
LONG_INSTANCE = 'bracket_with_a_forty_character_name_to_wrap'
WRITER_FALSE = 'the editor rejected the write'
NO_ASSEMBLY = 'the last run has no assembly'
EMPTY_KERNEL = 'the configuration call failed without a message'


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
            str(tmp_path / 'l28_component_configuration_copy.ini'),
            QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


def _snapshot_app(app):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme

    theme = current_theme()
    set_current_theme(theme, settings=None)
    app.setPalette(app.style().standardPalette())
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        theme,
    )


def _restore_app(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import set_current_theme

    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.setFont(font)


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import current_theme

    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _apply_probe_qss(app, font_spec: str):
    from PyQt6.QtGui import QFont
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    app.setPalette(app.style().standardPalette())
    sheet = application_stylesheet(PALETTE_A).replace(
        'font-size: 13px;', f'font-size: {font_spec};')
    probe = QFont(app.font().family())
    if font_spec.endswith('px'):
        probe.setPixelSize(int(font_spec[:-2]))
    else:
        probe.setPointSize(int(font_spec[:-2]))
    app.setStyleSheet(sheet)
    app.setFont(probe)
    app.processEvents()
    return probe


def _string_literals(tree) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            for part in node.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    found.append(part.value)
    return found


def _helper_add_source(tmp_path: Path) -> str:
    return (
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


def _nested_override_source(tmp_path: Path) -> str:
    return (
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


def _load_into_window(window, qapp, tmp_path, source=None) -> str:
    _write_bracket(tmp_path)
    text = source if source is not None else _assembly_source(tmp_path)
    window._editor.setText(text)
    window._dirty = False
    window._run_now_after_edit()
    _pump(qapp)
    return window._editor.text()


def _open_dialog(window, qapp):
    from kenforma.ui.product_component_configuration_dialog import (
        open_component_configuration_dialog,
    )

    dlg = open_component_configuration_dialog(window, exec_dialog=False)
    assert dlg is not None
    dlg.show()
    _pump(qapp)
    return dlg


def _fill_form(dlg, qapp, *, part='Thin', suppressed='Suppressed'):
    dlg.set_configuration('Light')
    dlg.set_instance('bracket')
    dlg.set_part_configuration(part)
    dlg.set_suppressed_choice(suppressed)
    _pump(qapp)


def _click_ok(dlg, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp, 12)


def _maybe_volume(part, *, use_cache: bool) -> None:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return
    from .test_ui_l17_component_configuration import _solid_props

    valid, vol = _solid_props(part, use_cache)
    assert valid and vol == pytest.approx(400.0, abs=1e-3)


class TestLiterals:
    def test_refusal_copy(self):
        assert NOT_WRITTEN == (
            'The configuration was not changed: {error}. Nothing was written. '
            'Close this dialog, then reopen Configure Component…')
        assert UNCHANGED == (
            'The configuration was not changed: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Configure Component…')
        assert NEED_LITERAL_ADD_REOPEN == (
            'Move add_configuration({name!r}) out of the helper function to the '
            'top level of the script, then reopen Configure Component…')
        assert LATER_OVERRIDE_REOPEN == (
            'A later configuration override for {name!r} in {config!r} is not a '
            'top-level literal. Move it to top level, or delete it in the script, '
            'then reopen Configure Component…')
        assert 'NOT_WRITTEN' in pcc.__all__
        assert 'NEED_LITERAL_ADD_REOPEN' in pcc.__all__
        assert 'LATER_OVERRIDE_REOPEN' in pcc.__all__
        assert 'unchanged_message' in pcc.__all__
        assert 'not_written_message' in pcc.__all__
        assert unchanged_message('') == UNCHANGED.format(error='rebuild failed')
        assert not_written_message('') == NOT_WRITTEN.format(
            error='rebuild failed')
        assert FAILED_STATUS == UNCHANGED.format(error=RUNNER_SEAM_ERROR)

    def test_reopen_wording(self):
        assert NOT_WRITTEN.endswith('then reopen Configure Component…')
        assert UNCHANGED.endswith('then reopen Configure Component…')
        assert NEED_LITERAL_ADD_REOPEN.endswith(
            'then reopen Configure Component…')
        assert LATER_OVERRIDE_REOPEN.endswith(
            'then reopen Configure Component…')
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED

    def test_no_forbidden_phrases_in_adapter_or_dialog(self):
        for path in (ADAPTER, DIALOG):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for text in _string_literals(tree):
                for phrase in FORBIDDEN_REMEDY:
                    assert phrase not in text, (path.name, phrase, text)

    def test_shared_emit_still_says_press_ok_again(self):
        assert NEED_LITERAL_ADD.endswith('then press OK again.')
        assert LATER_OVERRIDE.endswith('then press OK again.')
        assert NEED_LITERAL_ADD == (
            'Move add_configuration({name!r}) out of the helper function to the '
            'top level of the script, then press OK again.')
        assert LATER_OVERRIDE == (
            'A later configuration override for {name!r} in {config!r} is not a '
            'top-level literal. Move it to top level, or delete it, then press OK '
            'again.')

    def test_reopen_remedy_rewrites_shared_emit(self):
        assert _reopen_remedy(NEED_LITERAL_ADD.format(name='Light')) == (
            NEED_LITERAL_ADD_REOPEN.format(name='Light'))
        assert _reopen_remedy(LATER_OVERRIDE.format(
            name='bracket', config='Light')) == LATER_OVERRIDE_REOPEN.format(
            name='bracket', config='Light')
        assert _reopen_remedy(NO_HOST) == NO_HOST
        assert _reopen_remedy('Syntax error: unexpected indent') == (
            'Syntax error: unexpected indent')


class TestSharedBaseAst:
    def test_dialog_is_not_a_clear_dialog(self):
        from kenforma.ui.product_component_configuration_dialog import (
            ComponentConfigurationDialog,
        )

        tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [
            node for node in tree.body if isinstance(node, ast.ClassDef)]
        assert [node.name for node in classes] == [
            'ComponentConfigurationDialog']
        assert classes[0].bases
        imported = [
            node.module for node in tree.body
            if isinstance(node, ast.ImportFrom)
        ]
        assert 'kenforma.ui.product_clear_dialog_base' not in imported
        try:
            from PyQt6.QtWidgets import QDialog
        except ImportError:
            return
        assert issubclass(ComponentConfigurationDialog, QDialog) is True
        from kenforma.ui.product_clear_dialog_base import ClearDialogBase
        assert issubclass(ComponentConfigurationDialog, ClearDialogBase) is False

    def test_no_local_dialog_helpers_in_adapter(self):
        for path in (ADAPTER, CMD_44):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & FORBIDDEN_HELPERS), (
                path.name, names & FORBIDDEN_HELPERS)
        top = [
            node.module for node in
            ast.parse(ADAPTER.read_text(encoding='utf-8')).body
            if isinstance(node, ast.ImportFrom)
        ]
        assert 'kenforma.ui.product_clear_dialog_base' not in top
        assert 'kenforma.runner' not in top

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

    def test_cmd_44_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_44_component_configuration\n'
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


class TestPathPins:
    def test_preflight_no_assembly(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        env_before = dict(os.environ)
        refused = preflight_component_configuration(None, _spec())
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_WRITTEN.format(error=NO_ASSEMBLY)

    def test_kernel_refusal_text(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        env_before = dict(os.environ)
        refused = _map_kernel_refusal(Exception('x'), _spec())
        assert dict(os.environ) == env_before
        assert str(refused) == NOT_WRITTEN.format(error='x')
        empty = _map_kernel_refusal(Exception(''), _spec())
        assert str(empty) == NOT_WRITTEN.format(error=EMPTY_KERNEL)

    def test_writer_false_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        assembly, source = _run_assembly(tmp_path)
        host = AssemblyHost(source, assembly)
        before = host._source.encode()
        dirty = host._dirty
        host.replace_ok = False
        env_before = dict(os.environ)
        refused = apply_component_configuration_to_window(host, _spec())
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_WRITTEN.format(error=WRITER_FALSE)
        assert host._source.encode() == before
        assert host._dirty is dirty
        assert host.writes == []

    def test_helper_add_reopen_copy(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        assembly, source = _run_assembly(tmp_path, _helper_add_source(tmp_path))
        env_before = dict(os.environ)
        refused = apply_component_configuration(
            source, _spec(), assembly=assembly)
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == NEED_LITERAL_ADD_REOPEN.format(name='Light')
        assert source == _helper_add_source(tmp_path)

    def test_later_override_reopen_copy(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        assembly, source = _run_assembly(
            tmp_path, _nested_override_source(tmp_path))
        env_before = dict(os.environ)
        refused = apply_component_configuration(
            source, _spec(suppressed=None), assembly=assembly)
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == LATER_OVERRIDE_REOPEN.format(
            name='bracket', config='Light')


def test_dialog_apply_edit_false_not_written(qapp, tmp_path, monkeypatch):
    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )

    _empty_cache(tmp_path, monkeypatch)
    assembly, source = _run_assembly(tmp_path)
    env_before = dict(os.environ)
    dlg = ComponentConfigurationDialog(
        source=source, assembly=assembly, apply_edit=lambda _edit: False)
    try:
        dlg.show()
        _pump(qapp)
        _fill_form(dlg, qapp)
        assert dlg.commit() is False
        want = NOT_WRITTEN.format(error=WRITER_FALSE)
        assert dlg.last_error == want
        assert '\u200b' not in dlg.last_error
        assert dlg._note.toolTip() == want
        assert dlg._note.accessibleDescription() == want
        assert dlg._note.text().replace('\u200b', '') == want
        assert dict(os.environ) == env_before
    finally:
        _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['off', 'on'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog
    import kenforma.ui.runner as kur
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    monkeypatch.setattr(
        QDialog, 'exec', lambda self: (self.show(), 0)[1])
    before = _load_into_window(window, qapp, tmp_path)
    assert window._mate_result.assembly is not None
    env_before = dict(os.environ)
    runs, writes = [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    saves = count_saves(window, monkeypatch)
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    runs.clear()
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'configure component')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE_COMPONENT_CONFIGURATION
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp)
    dlg = window._component_configuration_dialog
    assert dlg is not None and dlg.isVisible()
    _fill_form(dlg, qapp)
    assert dlg._ok.isEnabled(), dlg.last_error
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp)
    assert dlg.committed is True, dlg.last_error
    text = window._editor.text()
    lines = text.splitlines()
    comp = "asm.set_component_configuration('Light', 'bracket', 'Thin')"
    supp = "asm.set_configuration_suppressed('Light', 'bracket', True)"
    assert writes == ['Configured bracket in Light']
    assert text.count('set_component_configuration(') == 1
    assert text.count('set_configuration_suppressed(') == 1
    assert lines.index(comp) > lines.index("asm.add_configuration('Light')")
    assert lines.index(supp) == lines.index(comp) + 1
    rebuilt = window._mate_result.assembly
    rebuilt.activate_configuration('Light')
    assert rebuilt.resolved_component_configuration('bracket') == 'Thin'
    assert rebuilt.resolved_suppressed('bracket') is True
    _maybe_volume(
        rebuilt.get_instance('bracket').part, use_cache=(cache == 'on'))
    assert len(runs) == 1 and saves == []
    assert dict(os.environ) == env_before
    shot = Path(shots_dir(tmp_path)) / f'l28-component-configuration-e2e-{cache}.png'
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
def test_helper_add_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    source = _helper_add_source(tmp_path)
    before = _load_into_window(window, qapp, tmp_path, source)
    dirty = window._dirty
    env_before = dict(os.environ)
    dlg = _open_dialog(window, qapp)
    try:
        _fill_form(dlg, qapp, suppressed=KEEP)
        assert dlg._ok.isEnabled(), dlg.last_error
        _click_ok(dlg, qapp)
        want = NEED_LITERAL_ADD_REOPEN.format(name='Light')
        assert dlg.last_error == want
        assert dlg.committed is False
        assert window._editor.text().encode() == before.encode()
        assert window._dirty is dirty
        assert dict(os.environ) == env_before
    finally:
        _teardown(dlg, window)
    followed = before.replace(
        "    a.add_configuration('Light')\n",
        "    pass\n",
    ).replace(
        "add_light(asm)\n",
        "asm.add_configuration('Light')\n"
        "add_light(asm)\n",
    )
    assert followed.count("add_configuration('Light')") == 1
    window._editor.setText(followed)
    window._dirty = False
    window._run_now_after_edit()
    _pump(qapp)
    dlg2 = _open_dialog(window, qapp)
    try:
        _fill_form(dlg2, qapp, suppressed=KEEP)
        assert dlg2._ok.isEnabled() is True
        _click_ok(dlg2, qapp)
        assert dlg2.committed is True, dlg2.last_error
        text = window._editor.text()
        assert text.count("set_component_configuration(") == 1
        assert "asm.set_component_configuration('Light', 'bracket', 'Thin')" in (
            text.splitlines())
    finally:
        _teardown(dlg2, window)


@pytest.mark.xdist_group('app_chrome')
def test_runner_seam_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    import kenforma.ui.runner as kur

    _empty_cache(tmp_path, monkeypatch)
    before = _load_into_window(window, qapp, tmp_path)
    assembly = window._mate_result.assembly
    real_run = kur.run_editor_buffer
    _arm_failing_runner(monkeypatch, before, assembly)
    env_before = dict(os.environ)
    refused = apply_component_configuration_to_window(window, _spec())
    assert dict(os.environ) == env_before
    assert isinstance(refused, Refusal)
    want = UNCHANGED.format(error=RUNNER_SEAM_ERROR)
    assert str(refused) == want
    assert _status_error(window) == want
    assert window._editor.text().encode() == before.encode()
    monkeypatch.setattr(kur, 'run_editor_buffer', real_run)
    dlg = _open_dialog(window, qapp)
    try:
        _fill_form(dlg, qapp)
        assert dlg._ok.isEnabled() is True
        _click_ok(dlg, qapp)
        assert dlg.committed is True, dlg.last_error
        text = window._editor.text()
        assert "asm.set_component_configuration('Light', 'bracket', 'Thin')" in (
            text.splitlines())
        assert "asm.set_configuration_suppressed('Light', 'bracket', True)" in (
            text.splitlines())
    finally:
        _teardown(dlg, window)


@pytest.mark.xdist_group('app_chrome')
def test_refusal_notes_fit_at_13px_and_14pt(qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontInfo, QFontMetrics
    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )
    from ._qt import shots_dir

    assembly, source = _run_assembly(tmp_path)
    host = AssemblyHost(source, assembly)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pixel_sizes = {}
    dialog = None
    notes = (
        UNCHANGED.format(error='Execution error: ' + 'x' * 80),
        LATER_OVERRIDE_REOPEN.format(
            name=LONG_INSTANCE, config='Light'),
    )
    flags = int(
        Qt.TextFlag.TextWordWrap
        | Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop)
    try:
        for font_spec in ('13px', '14pt'):
            probe = _apply_probe_qss(app, font_spec)
            if dialog is not None:
                _teardown(dialog)
            dialog = ComponentConfigurationDialog(
                window=host, source=source, assembly=assembly)
            dialog.setFont(probe)
            dialog.show()
            _pump(qapp)
            for note_text in notes:
                dialog.set_status(note_text)
                _pump(qapp)
                dialog.resize(
                    max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
                _pump(qapp)
                note = dialog._note
                pixel_sizes[font_spec] = QFontInfo(note.font()).pixelSize()
                width = max(int(note.width()), 1)
                shown = note.text()
                metrics = QFontMetrics(note.font())
                wrapped = metrics.boundingRect(
                    0, 0, width, 10000, flags, shown)
                hfw = note.heightForWidth(width)
                assert int(hfw or 0) >= wrapped.height() or (
                    note.height() >= wrapped.height())
                assert note.rect().height() >= int(hfw or 0)
                note_bottom = note.mapTo(
                    dialog, note.rect().bottomLeft()).y()
                ok_top = dialog._ok.mapTo(
                    dialog, dialog._ok.rect().topLeft()).y()
                assert note_bottom < ok_top, (
                    font_spec, note_text[:40], note_bottom, ok_top)
            grabbed = dialog.grab()
            assert not grabbed.isNull()
            shot = Path(shots_dir(tmp_path)) / (
                f'l28-component-configuration-refusals-{font_spec}.png')
            grabbed.save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        assert pixel_sizes['13px'] != pixel_sizes['14pt'], pixel_sizes
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_palette_first_row_is_configure_component(window, qapp, tmp_path):
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_command_loader import _clear_product_command_cache

    _load_into_window(window, qapp, tmp_path)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pal = None
    try:
        _clear_product_command_cache()
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        QTest.keyClicks(pal._query, 'configure component')
        _pump(qapp)
        assert pal.visible_titles()[0] == TITLE_COMPONENT_CONFIGURATION
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        if pal is not None:
            pal.hide()
        _restore_app(app, sheet, palette, font, theme)
