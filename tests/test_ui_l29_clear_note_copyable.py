"""
tests/test_ui_l29_clear_note_copyable.py
=======================================
ClearDialogBase.set_status keeps U+200B in the note for wrapping and
strips it from ``_error`` / last_error / tooltip / accessible
description (Delete Mate… MATE_OVERRIDDEN copy surfaces).
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.ui.product_delete_mate import KEY, MATE_OVERRIDDEN, TITLE

from .test_ui_l20_delete_mate import (
    GAP_CALL,
    GAP_LABEL,
    DeleteHost,
    _apply_dejavu_qss,
    _combo_dialog,
    _drive_delete_mate,
    _empty_cache,
    _last_stmt,
    _load_assembly_file,
    _pump,
    _restore_dejavu_qss,
    _teardown,
    _wrapped_note_lines,
    _write_stack,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
BASE = UI / 'product_clear_dialog_base.py'
ADAPTER = UI / 'product_delete_mate.py'
CMD_54 = UI / 'product_commands' / 'cmd_54_delete_mate.py'
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}
MATE_OVERRIDDEN_COPYABLE = (
    'Configuration {config!r} overrides {name!r}. Delete its '
    'set_mate_override / set_mate_suppressed lines in the editor, '
    'then reopen Delete Mate…'
)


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
            str(tmp_path / 'l29_clear_note_copyable.ini'),
            QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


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


def _combo_probe(host):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    def rows(_so_far):
        return (('Alpha', 'a'),)

    fields = (ComboField('Letter', 'Letter', rows),)
    return ComboClearDialog(
        window=host, object_name='comboClearProbe', title='Clear Probe…',
        fields=fields, note_fn=lambda sel: '', apply_fn=lambda *_a: None,
        ok_tooltip='Apply',
    )


def _copyable_want(config='Light', name='gap'):
    return MATE_OVERRIDDEN_COPYABLE.format(config=config, name=name)


def _assert_copyable_surfaces(dialog, *, config='Light', name='gap'):
    displayed = MATE_OVERRIDDEN.format(config=config, name=name)
    copyable = _copyable_want(config, name)
    assert dialog._note.text() == displayed
    assert '\u200b' in dialog._note.text()
    assert dialog.last_error == copyable
    assert dialog._note.toolTip() == copyable
    assert dialog._note.accessibleDescription() == copyable
    assert '\u200b' not in dialog.last_error
    assert '\u200b' not in dialog._error
    assert '\u200b' not in dialog._note.toolTip()
    assert '\u200b' not in dialog._note.accessibleDescription()
    assert MATE_OVERRIDDEN.replace('\u200b', '') == MATE_OVERRIDDEN_COPYABLE


def _spy_ok_copy_surfaces(window, monkeypatch):
    from PyQt6.QtTest import QTest

    captured = {}
    real = QTest.mouseClick

    def wrapped(widget, *a, **k):
        dlg = getattr(window, '_delete_mate_dialog', None)
        if dlg is not None and widget is getattr(dlg, '_ok', None):
            note = getattr(dlg, '_note', None)
            captured['last_error'] = dlg.last_error
            captured['error'] = dlg._error
            captured['note'] = note.text() if note is not None else ''
            captured['tooltip'] = note.toolTip() if note is not None else ''
            captured['accessible'] = (
                note.accessibleDescription() if note is not None else '')
        return real(widget, *a, **k)

    monkeypatch.setattr(QTest, 'mouseClick', wrapped)
    return captured


class TestLiterals:
    def test_copyable_refusal(self):
        assert KEY == 'delete_mate'
        assert TITLE == 'Delete Mate…'
        assert MATE_OVERRIDDEN_COPYABLE == (
            'Configuration {config!r} overrides {name!r}. Delete its '
            'set_mate_override / set_mate_suppressed lines in the editor, '
            'then reopen Delete Mate…')
        assert MATE_OVERRIDDEN.replace('\u200b', '') == MATE_OVERRIDDEN_COPYABLE
        assert MATE_OVERRIDDEN_COPYABLE.endswith('then reopen Delete Mate…')
        for phrase in ('try again', 'press OK again', 'Fix that line'):
            assert phrase not in MATE_OVERRIDDEN_COPYABLE


class TestSharedBaseAst:
    def test_adapter_uses_combo_clear_dialog(self):
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        classes = [
            node for node in adapter.body if isinstance(node, ast.ClassDef)]
        assert classes == []
        names = {
            node.name for node in ast.walk(adapter)
            if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                 ast.AsyncFunctionDef))
        }
        assert not (names & FORBIDDEN_HELPERS)
        found = False
        for node in ast.walk(adapter):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                imported = {alias.name for alias in node.names}
                if 'ComboClearDialog' in imported:
                    found = True
        assert found is True
        base = ast.parse(BASE.read_text(encoding='utf-8'))
        class_defs = {
            node.name: node for node in base.body
            if isinstance(node, ast.ClassDef)
        }
        combo = class_defs['ComboClearDialog']
        bases = [
            ast.unparse(item) if hasattr(ast, 'unparse') else getattr(item, 'id', '')
            for item in combo.bases
        ]
        assert 'ClearDialogBase' in bases
        methods = {
            node.name for node in combo.body
            if isinstance(node, ast.FunctionDef)
        }
        assert not (methods & FORBIDDEN_HELPERS)
        clear = class_defs['ClearDialogBase']
        clear_methods = {
            node.name for node in clear.body
            if isinstance(node, ast.FunctionDef)
        }
        assert '_copyable' in clear_methods
        assert 'set_status' in clear_methods
        assert '_fit_note' in clear_methods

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

    def test_cmd_54_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_54_delete_mate\n'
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


def test_base_set_status_strips_zwsp_from_copy_surfaces(qapp):
    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    dialog = _combo_probe(host)
    try:
        dialog.set_status('a\u200bb')
        assert dialog.last_error == 'ab'
        assert dialog._note.text() == 'a\u200bb'
        assert dialog._note.toolTip() == 'ab'
        assert dialog._note.accessibleDescription() == 'ab'
        dialog.set_status('a\u200bb', informational=True)
        assert dialog.last_error == ''
        assert dialog._note.text() == 'a\u200bb'
        assert dialog._note.toolTip() == 'ab'
        assert dialog._note.accessibleDescription() == 'ab'
        dialog.set_status('')
        assert dialog.last_error == ''
        assert dialog._note.text() == ''
        assert dialog._note.toolTip() == ''
        assert dialog._note.accessibleDescription() == ''
        dialog.set_status('plain copy')
        assert dialog.last_error == 'plain copy'
        assert dialog._note.text() == 'plain copy'
        assert dialog._note.toolTip() == 'plain copy'
        assert dialog._note.accessibleDescription() == 'plain copy'
    finally:
        _teardown(dialog)


def test_overridden_copyable_surfaces(qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    env_before = dict(os.environ)
    dest, source = _write_stack(tmp_path, override=True)
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run_source(source, str(dest))
    assert result.success and result.assembly is not None
    host = DeleteHost(source, result.assembly, file_path=dest)
    dialog = _combo_dialog(host, result.assembly)
    try:
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        _pump(qapp)
        _assert_copyable_surfaces(dialog)
        assert dialog._ok.isEnabled() is False
        assert host.writes == []
        assert dict(os.environ) == env_before
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['off', 'on'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from ._qt import shots_dir
    from ._ui_window import focus_for_keys, present_active

    if cache == 'on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    assembly = window._mate_result.assembly
    n_before = assembly.n_mates
    before = window._editor.text()
    env_before = dict(os.environ)
    captured = _spy_ok_copy_surfaces(window, monkeypatch)
    seen, runs, writes, loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_combo') is True and 'failsafe' not in seen
    dlg = getattr(window, '_delete_mate_dialog', None)
    assert dlg is not None and isinstance(dlg, ComboClearDialog)
    assert seen.get('note') == ''
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert captured.get('last_error') == ''
    assert captured.get('note') == ''
    assert '\u200b' not in (dlg.last_error or '')
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    text = window._editor.text()
    assert text.count(GAP_CALL) == 1
    assert _last_stmt(text) == GAP_CALL
    rebuilt = window._mate_result.assembly
    assert rebuilt.n_mates == n_before - 1
    assert dict(os.environ) == env_before
    shot = Path(shots_dir(tmp_path)) / f'l29-clear-note-e2e-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    restored = window._mate_result.assembly
    names = [m.name for m in restored.mates if m.name in ('face_on', 'gap')]
    assert names == ['face_on', 'gap']
    assert restored.n_mates == n_before


@pytest.mark.xdist_group('app_chrome')
def test_overridden_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    env_before = dict(os.environ)
    dest, source = _write_stack(tmp_path, override=True)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    dlg = getattr(window, '_delete_mate_dialog', None)
    assert dlg is not None
    want = MATE_OVERRIDDEN.format(config='Light', name='gap')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    _assert_copyable_surfaces(dlg)
    cleaned = '\n'.join(
        line for line in source.splitlines(keepends=True)
        if 'set_mate_override' not in line)
    window._replace_feature_source(cleaned, label='drop override')
    window._run_now_after_edit()
    _pump(qapp)
    captured = _spy_ok_copy_surfaces(window, monkeypatch)
    seen, runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    dlg = getattr(window, '_delete_mate_dialog', None)
    assert seen.get('drive_error') is None, seen
    assert seen.get('ok_enabled') is True, seen
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == GAP_CALL
    assert len(runs) == 1
    assert dlg is not None
    assert captured.get('last_error') == ''
    assert '\u200b' not in (dlg.last_error or '')
    assert dict(os.environ) == env_before


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_overridden_note_wraps_at_220(qapp, tmp_path, point_size):
    from PyQt6.QtGui import QFont, QFontMetrics
    from kenforma.ui.theme import current_theme

    dest, source = _write_stack(tmp_path, override=True)
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run_source(source, str(dest))
    assert result.success and result.assembly is not None
    host = DeleteHost(source, result.assembly, file_path=dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    previous = font_applied = None
    dialog = None
    try:
        if point_size == 14:
            previous, font_applied, _theme = _apply_dejavu_qss(
                qapp, 'futuristic_blue', kind='pt', size=14)
        dialog = _combo_dialog(host, result.assembly)
        if point_size == 14 and font_applied is not None:
            dialog.setFont(font_applied)
        elif point_size is None:
            dialog.setFont(QFont(app.font()))
        dialog.show()
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        note = dialog._note
        shown = note.text()
        assert shown == MATE_OVERRIDDEN.format(config='Light', name='gap')
        _assert_copyable_surfaces(dialog)
        width = max(1, int(note.contentsRect().width()))
        metrics = QFontMetrics(note.font())
        lines = _wrapped_note_lines(shown, note.font(), width)
        assert lines
        for line in lines:
            visible = line.replace('\n', '').replace('\u200b', '')
            if not visible.strip():
                continue
            assert metrics.horizontalAdvance(visible.rstrip()) <= width
        assert note.minimumHeight() >= note.heightForWidth(note.width())
        if previous is None:
            _assert_app_unchanged(app, sheet, palette, font, theme)
        else:
            assert current_theme().name == 'futuristic_blue'
    finally:
        _teardown(dialog)
        if previous is not None:
            _restore_dejavu_qss(qapp, previous)
        else:
            _restore_app(app, sheet, palette, font, theme)
            _assert_app_unchanged(app, sheet, palette, font, theme)
