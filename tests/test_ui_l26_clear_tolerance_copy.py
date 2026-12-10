"""
tests/test_ui_l26_clear_tolerance_copy.py
========================================
Clear Tolerance… refusal copy follows the L20 reopen ruling.

Pre-write failures use NOT_WRITTEN; post-write rolled-back failures
use UNCHANGED. The leftover refusal names the face and says to reopen
Clear Tolerance…. Qt-free pins run without a display.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_tolerance import (
    CHECKPOINT_ENV,
    LEFTOVER,
    LEFTOVER_PREVIEW,
    NEED_ROW,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    TITLE_CLEAR_TOLERANCE,
    UNCHANGED,
    apply_clear_tolerance,
    apply_clear_tolerance_to_window,
    leftover_message,
    not_written_message,
    plan_clear_tolerance,
    unchanged_message,
)
import kenforma.ui.product_clear_tolerance as pct
from kenforma.ui.sketch_emit import SourceEdit

from ._dialog_fit import assert_note_clear_of_ok
from .test_ui_l18_clear_tolerance import (
    BOX_SOURCE,
    BOX_TOP_FLATNESS,
    CLEAR_CALL,
    CLEAR_STATUS,
    ClearHost,
    RUNNER_SEAM_ERROR,
    _arm_failing_runner,
    _last_stmt,
    _leftover,
    _load_part,
    _load_source,
    _ok_result,
    _pump,
    _run,
    _spec,
    _status_error,
    _teardown,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
ADAPTER = UI / 'product_clear_tolerance.py'
DIALOG = UI / 'product_clear_tolerance_dialog.py'
CMD_48 = UI / 'product_commands' / 'cmd_48_clear_tolerance.py'
LONG_FACE = 'Bracket.a_forty_character_face_name_to_wrap'
FORBIDDEN_REMEDY = (
    'press OK again', 'try again', 'Fix the error that follows', 'UNCHANGED:',
)
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}
REFUSAL_CONSTANTS = (UNCHANGED, NOT_WRITTEN, LEFTOVER, LEFTOVER_PREVIEW, NEED_ROW)


def _leftover_preview() -> str:
    return LEFTOVER_PREVIEW.format(name='Flatness', face='Box.top')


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
            str(tmp_path / 'l26_clear_tolerance_copy.ini'),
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
    """Load the app QSS at ``font_spec`` so the size reaches child widgets."""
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


def _keep_row(_part, spec):
    return ((spec.face_id, spec.characteristic),)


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


def _open_clear_dialog(window, qapp):
    from kenforma.ui.product_clear_tolerance_dialog import ClearDialogBase
    from kenforma.ui.product_clear_tolerance_dialog import (
        open_clear_tolerance_dialog,
    )

    dlg = open_clear_tolerance_dialog(window, exec_dialog=False)
    dlg.show()
    _pump(qapp)
    assert isinstance(dlg, ClearDialogBase)
    return dlg


def _choose_flatness(dlg, qapp):
    combo = dlg._combo
    for index in range(combo.count()):
        if combo.itemText(index) == BOX_TOP_FLATNESS:
            combo.setCurrentIndex(index)
            break
    else:
        raise AssertionError(f'no row {BOX_TOP_FLATNESS!r}')
    _pump(qapp)
    assert dlg.selected_label() == BOX_TOP_FLATNESS


def _click_ok(dlg, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp, 12)


class TestLiterals:
    def test_refusal_copy(self):
        assert UNCHANGED == (
            'The tolerance was not cleared: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Clear Tolerance…')
        assert NOT_WRITTEN == (
            'The tolerance was not cleared: {error}. Nothing was written. '
            'Close this dialog, then reopen Clear Tolerance…')
        assert LEFTOVER == (
            '{name} on {face} is still declared after line {line}. The edit was '
            'rolled back. Check how {face} declares {name} in the editor, then '
            'reopen Clear Tolerance…')
        assert LEFTOVER_PREVIEW == (
            '{name} on {face} would still be declared. Nothing was written. '
            'Check how {face} declares {name} in the editor, then reopen '
            'Clear Tolerance…')
        assert 'line ' not in LEFTOVER_PREVIEW
        assert 'line {line}' in LEFTOVER
        assert NEED_ROW == 'Choose a tolerance to clear.'
        assert 'NOT_WRITTEN' in pct.__all__
        assert 'LEFTOVER' in pct.__all__
        assert 'LEFTOVER_PREVIEW' in pct.__all__
        assert 'NEED_ROW' in pct.__all__
        assert 'unchanged_message' in pct.__all__
        assert 'not_written_message' in pct.__all__
        assert unchanged_message('') == UNCHANGED.format(error='rebuild failed')
        assert not_written_message('') == NOT_WRITTEN.format(
            error='rebuild failed')
        assert CLEAR_STATUS == UNCHANGED.format(error=RUNNER_SEAM_ERROR)

    def test_reopen_wording(self):
        assert UNCHANGED.endswith('then reopen Clear Tolerance…')
        assert NOT_WRITTEN.endswith('then reopen Clear Tolerance…')
        assert LEFTOVER.endswith('then reopen Clear Tolerance…')
        assert LEFTOVER_PREVIEW.endswith('then reopen Clear Tolerance…')
        assert 'line ' not in LEFTOVER_PREVIEW
        assert 'line ' in LEFTOVER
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
        blob = ' '.join(REFUSAL_CONSTANTS)
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob


class TestSharedBaseAst:
    def test_dialog_subclasses_clear_dialog_base(self):
        from kenforma.ui.product_clear_tolerance_dialog import ClearDialogBase
        from kenforma.ui.product_clear_tolerance_dialog import (
            ClearToleranceDialog,
        )

        tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [
            node for node in tree.body if isinstance(node, ast.ClassDef)]
        assert [node.name for node in classes] == ['ClearToleranceDialog']
        assert issubclass(ClearToleranceDialog, ClearDialogBase) is True
        # The class the dialog was built on, not a re-import after another
        # test dropped the base module from sys.modules (l34_01).
        assert ClearDialogBase.__module__ == 'kenforma.ui.product_clear_dialog_base'
        assert ClearDialogBase.__qualname__ == 'ClearDialogBase'

    def test_no_local_dialog_helpers_in_adapter(self):
        for path in (ADAPTER, CMD_48):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & FORBIDDEN_HELPERS), (
                path.name, names & FORBIDDEN_HELPERS)
        dialog = ast.parse(DIALOG.read_text(encoding='utf-8'))
        names = {
            node.name for node in ast.walk(dialog)
            if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                 ast.AsyncFunctionDef))
        }
        assert '_refusal_ink' not in names
        assert '_theme_colors' not in names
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

    def test_cmd_48_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_48_clear_tolerance\n'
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
    def test_replace_fn_missing_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = ClearHost()
        before = host._source.encode()
        dirty = host._dirty
        host._replace_feature_source = None
        refused = apply_clear_tolerance_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_WRITTEN.format(
            error='this window cannot edit the script')
        assert host._source.encode() == before
        assert host._dirty is dirty
        assert host.writes == []

    def test_writer_false_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = ClearHost()
        before = host._source.encode()
        host._replace_feature_source = lambda *_a, **_k: False
        refused = apply_clear_tolerance_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_WRITTEN.format(
            error='the editor rejected the write')
        assert host._source.encode() == before
        assert host.writes == []

    def test_leftover_preview_apply(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        planned = plan_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(planned, SourceEdit)
        monkeypatch.setattr(pct, '_chosen_still_present', _keep_row)
        env_before = dict(os.environ)
        result = apply_clear_tolerance(BOX_SOURCE, _spec())
        assert dict(os.environ) == env_before
        assert isinstance(result, Refusal)
        want = _leftover_preview()
        assert want == (
            'Flatness on Box.top would still be declared. Nothing was written. '
            'Check how Box.top declares Flatness in the editor, then reopen '
            'Clear Tolerance…')
        assert 'line ' not in want
        assert str(result) == want

    def test_leftover_after_rebuild_rolls_back(
            self, window, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        part = _run(BOX_SOURCE)
        before = _load_source(window, BOX_SOURCE, part)
        planned = plan_clear_tolerance(BOX_SOURCE, _spec())

        def stale(src, **k):
            return _ok_result(part=part, success=True)

        monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', stale)
        env_before = dict(os.environ)
        refused = apply_clear_tolerance_to_window(window, _spec())
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == _leftover(planned.call_line)
        assert str(refused) == LEFTOVER.format(
            name='Flatness', face='Box.top', line=planned.call_line)
        assert window._editor.text().encode() == before.encode()

    def test_preview_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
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
        edit = apply_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert seen
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ

    def test_preview_run_restores_env_on_raise(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        env_before = dict(os.environ)

        def boom(*_a, **_k):
            raise RuntimeError('l26 preview boom')

        monkeypatch.setattr(KenformaRunner, 'run_source', boom)
        with pytest.raises(RuntimeError, match='l26 preview boom'):
            pct._preview_run(BOX_SOURCE, use_cache=False)
        assert dict(os.environ) == env_before
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_no_checkpoint_leak_on_success(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        env_before = dict(os.environ)
        edit = apply_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert dict(os.environ) == env_before
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_leftover_message_written_flag(self):
        part = _run(BOX_SOURCE)
        assert leftover_message(part, _spec(), 31, written=True) == (
            LEFTOVER.format(name='Flatness', face='Box.top', line=31))
        assert leftover_message(part, _spec(), 31, written=False) == (
            LEFTOVER_PREVIEW.format(name='Flatness', face='Box.top'))
        assert 'line ' not in leftover_message(
            part, _spec(), 31, written=False)
        cleared = _run(plan_clear_tolerance(BOX_SOURCE, _spec()).text)
        assert leftover_message(cleared, _spec(), 31) == ''


def test_dialog_no_row_chosen_need_row(qapp):
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    dlg = ClearToleranceDialog(source=BOX_SOURCE, part=None)
    try:
        dlg.show()
        _pump(qapp)
        assert dlg.commit() is False
        assert dlg.last_error == NEED_ROW
        assert dlg._note.text() == NEED_ROW
        assert dlg._ok.isEnabled() is False
    finally:
        _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['off', 'on'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    from kenforma.ui.product_clear_tolerance_dialog import ClearDialogBase
    import kenforma.ui.runner as kur
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    assert [t.face_id for t in window._last_part.tolerances] == [
        'Box.top', 'Box.side_0']
    before = window._editor.text()
    env_before = dict(os.environ)
    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    real_load = window._viewport.load_part
    window._viewport.load_part = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    saves = count_saves(window, monkeypatch)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'clear tolerance')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE_CLEAR_TOLERANCE
    seen = {}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_clear_tolerance_dialog', None)
        seen['dlg'] = type(dlg).__name__ if dlg else None
        seen['is_base'] = isinstance(dlg, ClearDialogBase)
        if dlg is None:
            return
        _choose_flatness(dlg, qapp)
        seen['label'] = dlg.selected_label()
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed

    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    assert seen.get('dlg') == 'ClearToleranceDialog' and 'failsafe' not in seen
    assert seen.get('is_base') is True
    assert seen['label'] == BOX_TOP_FLATNESS and seen['committed'] is True
    assert writes == ['Cleared Flatness on Box.top']
    assert len(runs) == 1 and len(loads) >= 1 and saves == []
    text = window._editor.text()
    assert text.count(CLEAR_CALL) == 1
    assert _last_stmt(text) == CLEAR_CALL
    assert [t.face_id for t in window._last_part.tolerances] == ['Box.side_0']
    assert _status_ok(window).startswith(
        "Added part.clear_tolerance('Box.top', Characteristic.FLATNESS) "
        'at line ')
    assert dict(os.environ) == env_before
    shot = Path(shots_dir(tmp_path)) / f'clear-tolerance-copy-e2e-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    rows = [(t.face_id, t.characteristic.name)
            for t in window._last_part.tolerances]
    assert window._editor.text().encode() == before.encode()
    assert rows == [('Box.top', 'FLATNESS'), ('Box.side_0', 'PERPENDICULARITY')]


def _status_ok(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✓ '):
        return raw[2:]
    return raw


@pytest.mark.xdist_group('app_chrome')
def test_leftover_preview_reopen_then_ok(
        window, qapp, tmp_path, monkeypatch):
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    _empty_cache(tmp_path, monkeypatch)
    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    before = window._editor.text()
    original_present = pct._chosen_still_present
    monkeypatch.setattr(pct, '_chosen_still_present', _keep_row)
    dlg = ClearToleranceDialog(
        source=before, part=window._last_part)
    try:
        dlg.show()
        _pump(qapp)
        _choose_flatness(dlg, qapp)
        assert dlg.commit() is False
        want = _leftover_preview()
        assert 'line ' not in want
        assert dlg.last_error == want
        assert dlg._note.text() == want
        assert window._editor.text().encode() == before.encode()
    finally:
        _teardown(dlg)
    monkeypatch.setattr(pct, '_chosen_still_present', original_present)
    dlg2 = _open_clear_dialog(window, qapp)
    try:
        _choose_flatness(dlg2, qapp)
        assert dlg2._ok.isEnabled() is True
        _click_ok(dlg2, qapp)
        assert dlg2.committed is True, dlg2.last_error
        assert _last_stmt(window._editor.text()) == CLEAR_CALL
        assert [t.face_id for t in window._last_part.tolerances] == [
            'Box.side_0']
    finally:
        _teardown(dlg2, window)


@pytest.mark.xdist_group('app_chrome')
def test_runner_seam_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    import kenforma.ui.runner as kur

    part = window._last_part
    before = window._editor.text()
    real_run = kur.run_editor_buffer
    _arm_failing_runner(window, monkeypatch, before, part)
    env_before = dict(os.environ)
    refused = apply_clear_tolerance_to_window(window, _spec())
    assert dict(os.environ) == env_before
    assert isinstance(refused, Refusal)
    want = UNCHANGED.format(error=RUNNER_SEAM_ERROR)
    assert str(refused) == want
    assert _status_error(window) == want
    assert window._editor.text().encode() == before.encode()
    monkeypatch.setattr(kur, 'run_editor_buffer', real_run)
    dlg = _open_clear_dialog(window, qapp)
    try:
        _choose_flatness(dlg, qapp)
        assert dlg._ok.isEnabled() is True
        _click_ok(dlg, qapp)
        assert dlg.committed is True, dlg.last_error
        assert _last_stmt(window._editor.text()) == CLEAR_CALL
        assert [t.face_id for t in window._last_part.tolerances] == [
            'Box.side_0']
    finally:
        _teardown(dlg, window)


@pytest.mark.xdist_group('app_chrome')
def test_leftover_notes_fit_at_13px_and_14pt(qapp, tmp_path):
    from PyQt6.QtGui import QFontInfo
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog
    from ._qt import shots_dir

    part = _run(BOX_SOURCE)
    host = ClearHost()
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pixel_sizes = {}
    dialog = None
    notes = (
        LEFTOVER.format(
            name='Flatness', face=LONG_FACE, line=31),
        LEFTOVER_PREVIEW.format(
            name='Flatness', face=LONG_FACE),
        NEED_ROW,
        UNCHANGED.format(error='rebuild failed'),
        NOT_WRITTEN.format(error='rebuild failed'),
    )
    try:
        for font_spec in ('13px', '14pt'):
            probe = _apply_probe_qss(app, font_spec)
            if dialog is not None:
                _teardown(dialog)
            dialog = ClearToleranceDialog(
                source=BOX_SOURCE, part=part, window=host)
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
                hfw = note.heightForWidth(width)
                assert note.rect().height() >= int(hfw or 0)
                assert_note_clear_of_ok(
                    dialog, strict=True, tag=(font_spec, note_text[:40]))
            grabbed = dialog.grab()
            assert not grabbed.isNull()
            shot = Path(shots_dir(tmp_path)) / (
                f'clear-tolerance-copy-refusals-{font_spec}.png')
            grabbed.save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        assert pixel_sizes['13px'] != pixel_sizes['14pt'], pixel_sizes
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_palette_first_row_is_clear_tolerance(window, qapp, tmp_path):
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_command_loader import _clear_product_command_cache

    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pal = None
    try:
        _clear_product_command_cache()
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        QTest.keyClicks(pal._query, 'clear tolerance')
        _pump(qapp)
        assert pal.visible_titles()[0] == TITLE_CLEAR_TOLERANCE
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        if pal is not None:
            pal.hide()
        _restore_app(app, sheet, palette, font, theme)
