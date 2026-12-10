"""
tests/test_ui_l25_delete_mate_copy.py
====================================
Delete Mate… refusal copy follows the L20 reopen ruling.

Pre-write failures use NOT_WRITTEN; post-write rolled-back failures
use UNCHANGED. No refusal says try again / press OK again / Fix that
line / delete it here. Qt-free pins run without a display.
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
from kenforma.ui.product_delete_mate import (
    ASSEMBLY_ONLY,
    CHECKPOINT_ENV,
    DUPLICATE_NAME,
    KEY,
    MATE_OVERRIDDEN,
    NEED_NAMED_MATE,
    NO_CACHE_ENV,
    NO_MATES,
    NOT_WRITTEN,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_delete_mate_to_window,
    not_written_message,
    plan_delete_mate,
    unchanged_message,
)
import kenforma.ui.product_delete_mate as pdm
from kenforma.ui.sketch_emit import SourceEdit

from .test_ui_l20_delete_mate import (
    DELETE_MATE,
    GAP_CALL,
    GAP_LABEL,
    DeleteHost,
    _combo_dialog,
    _drive_delete_mate,
    _empty_cache,
    _last_stmt,
    _load_assembly_file,
    _pump,
    _row_item,
    _status_text,
    _teardown,
    _write_stack,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_54 = UI / 'product_commands' / 'cmd_54_delete_mate.py'
ADAPTER = UI / 'product_delete_mate.py'
LONG_NAME = 'a_forty_character_mate_name_for_wrapping'
FORBIDDEN_REMEDY = (
    'try again', 'press OK again', 'Fix that line', 'delete it here',
)
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}
REFUSAL_CONSTANTS = (
    NEED_NAMED_MATE, DUPLICATE_NAME, MATE_OVERRIDDEN, VERIFY_FAILED,
    UNCHANGED, NOT_WRITTEN, NO_MATES, ASSEMBLY_ONLY,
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
            str(tmp_path / 'l25_delete_mate_copy.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        from kenforma.ui.pick_session import close_for_run

        close_for_run()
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


def _refusal_texts():
    return (
        NEED_NAMED_MATE,
        DUPLICATE_NAME.format(name=LONG_NAME),
        MATE_OVERRIDDEN.format(config='Light', name=LONG_NAME),
        VERIFY_FAILED.format(name=LONG_NAME, line=GAP_CALL, lineno=12),
        UNCHANGED.format(error=LONG_NAME),
        NOT_WRITTEN.format(error=LONG_NAME),
    )


class TestLiterals:
    def test_refusal_copy(self):
        assert NEED_NAMED_MATE == (
            'No mate in this assembly has a name. Give the mate a name= in '
            'the script, then reopen Delete Mate…')
        assert DUPLICATE_NAME == (
            'Two mates are named {name!r}. Rename one in the script, then '
            'reopen Delete Mate…')
        assert MATE_OVERRIDDEN.replace('\u200b', '') == (
            'Configuration {config!r} overrides {name!r}. Delete its '
            'set_mate_override / set_mate_suppressed lines in the editor, '
            'then reopen Delete Mate…')
        assert VERIFY_FAILED == (
            'Mate {name!r} is still in the assembly after {line!r} at line '
            '{lineno}. The edit was rolled back. Close this dialog, then reopen '
            'Delete Mate…')
        assert UNCHANGED == (
            'The mate was not deleted: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Delete Mate…')
        assert NOT_WRITTEN == (
            'The mate was not deleted: {error}. Nothing was written. '
            'Close this dialog, then reopen Delete Mate…')
        assert 'NOT_WRITTEN' in pdm.__all__
        assert 'not_written_message' in pdm.__all__

    def test_reopen_wording(self):
        assert NEED_NAMED_MATE.endswith('then reopen Delete Mate…')
        assert DUPLICATE_NAME.endswith('then reopen Delete Mate…')
        assert MATE_OVERRIDDEN.endswith('then reopen Delete Mate…')
        assert VERIFY_FAILED.endswith('then reopen Delete Mate…')
        assert UNCHANGED.endswith('then reopen Delete Mate…')
        assert NOT_WRITTEN.endswith('then reopen Delete Mate…')
        assert NO_MATES.endswith('then reopen Delete Mate…')
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED
        assert '(line {lineno})' not in UNCHANGED
        assert '(line {lineno})' not in NOT_WRITTEN

    def test_no_forbidden_phrases_in_adapter_constants(self):
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for phrase in FORBIDDEN_REMEDY:
                    assert phrase not in node.value, (phrase, node.value)
        blob = ' '.join(REFUSAL_CONSTANTS)
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob

    def test_zwsp_stays_in_overridden_constant(self):
        assert 'set_mate_\u200boverride' in MATE_OVERRIDDEN
        assert 'set_mate_\u200bsuppressed' in MATE_OVERRIDDEN
        assert '/\u200b ' in MATE_OVERRIDDEN
        assert MATE_OVERRIDDEN.replace('\u200b', '') == (
            'Configuration {config!r} overrides {name!r}. Delete its '
            'set_mate_override / set_mate_suppressed lines in the editor, '
            'then reopen Delete Mate…')


class TestSharedBaseAst:
    def test_no_local_dialog_helpers(self):
        for path in (ADAPTER, CMD_54):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & FORBIDDEN_HELPERS), (
                path.name, names & FORBIDDEN_HELPERS)
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        classes = [
            node for node in adapter.body if isinstance(node, ast.ClassDef)]
        assert classes == []
        found = False
        for node in ast.walk(adapter):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                names = {alias.name for alias in node.names}
                if 'ComboClearDialog' in names:
                    found = True
        assert found is True
        top = [
            node.module for node in adapter.body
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
        assert 'close_for_run' in calls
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


class TestPathPins:
    def test_preflight_not_written(self, tmp_path, monkeypatch):
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run_stack(source, dest), file_path=dest)
        before = host._source.encode()
        monkeypatch.setattr(
            'kenforma.ui.product_delete_mate.preflight_delete_mate',
            lambda *_a, **_k: 'boom')
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_WRITTEN.format(error='boom')
        assert host._source.encode() == before
        assert host.writes == []

    def test_editor_rejected_not_written(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run_stack(source, dest), file_path=dest)
        before = host._source.encode()
        host._replace_feature_source = lambda *_a, **_k: False
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_WRITTEN.format(
            error='the editor rejected the write')
        assert host._source.encode() == before

    def test_verify_raised_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run_stack(source, dest), file_path=dest)
        before = host._source.encode()
        planned = plan_delete_mate(source, 'gap')
        assert isinstance(planned, SourceEdit)

        def boom(*_a, **_k):
            raise RuntimeError('boom')

        monkeypatch.setattr(
            'kenforma.ui.product_delete_mate._verify_edited_source', boom)
        env_before = dict(os.environ)
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error='boom', lineno=planned.call_line)
        assert want == (
            'The mate was not deleted: boom. The edit was rolled back. '
            'Close this dialog, then reopen Delete Mate…')
        assert str(refused) == want
        assert host._source.encode() == before

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        from kenforma.assembly import Assembly

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run_stack(source, dest), file_path=dest)
        before = host._source.encode()
        planned = plan_delete_mate(source, 'gap')
        real_verify = pdm._verify_edited_source
        real_delete = Assembly.delete_mate

        def verify_with_noop(text, **kwargs):
            Assembly.delete_mate = lambda *x, **y: None
            try:
                return real_verify(text, **kwargs)
            finally:
                Assembly.delete_mate = real_delete

        monkeypatch.setattr(pdm, '_verify_edited_source', verify_with_noop)
        env_before = dict(os.environ)
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == VERIFY_FAILED.format(
            name='gap', line=GAP_CALL, lineno=planned.call_line)
        assert host._source.encode() == before

    def test_refuse_fallback_not_written(self):
        assert str(pdm._refuse('')) == NOT_WRITTEN.format(error='rebuild failed')
        assert not_written_message('') == NOT_WRITTEN.format(
            error='rebuild failed')
        assert unchanged_message('', 0) == UNCHANGED.format(
            error='rebuild failed', lineno=0)

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run_stack(source, dest), file_path=dest)
        env_before = dict(os.environ)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(edit, SourceEdit), edit
        assert dict(os.environ) == env_before
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run_stack(source, dest), file_path=dest)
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
        edit = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(edit, SourceEdit), edit
        assert seen
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ


def _run_stack(source, dest):
    result = KenformaRunner().run_source(source, str(dest))
    assert result.success and result.assembly is not None, list(
        result.errors or [])
    return result.assembly


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    from ._qt import shots_dir
    from ._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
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
    seen, runs, writes, loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_combo') is True and 'failsafe' not in seen
    dlg = getattr(window, '_delete_mate_dialog', None)
    assert dlg is not None and isinstance(dlg, ClearDialogBase)
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    text = window._editor.text()
    assert text.count(GAP_CALL) == 1
    assert _last_stmt(text) == GAP_CALL
    rebuilt = window._mate_result.assembly
    assert rebuilt.n_mates == n_before - 1
    call_line = len(text.splitlines())
    assert _status_text(window) == f"Added {GAP_CALL} at line {call_line}."
    assert dict(os.environ) == env_before
    shot = Path(shots_dir(tmp_path)) / f'delete-mate-copy-e2e-{cache}.png'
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
def test_duplicate_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, duplicate=True)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    assert seen.get('note') == DUPLICATE_NAME.format(name='gap')
    assert seen.get('ok_enabled') is False
    assert writes == []
    idx = source.rfind("name='gap'")
    cleaned = source[:idx] + "name='gap2'" + source[idx + len("name='gap'"):]
    window._replace_feature_source(cleaned, label='rename duplicate')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == GAP_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_need_named_mate_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    from kenforma.ui.primary_chrome import spec_should_grey
    from kenforma.ui.product_command_loader import _clear_product_command_cache

    dest, source = _write_stack(
        tmp_path, coincident=False, gap=False, unnamed=True)
    _load_assembly_file(window, qapp, dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pal = None
    try:
        _clear_product_command_cache()
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal._query.setText('delete mate')
        _pump(qapp)
        item, row = _row_item(pal, KEY)
        assert item.toolTip() == NEED_NAMED_MATE
        assert spec_should_grey(row.spec, window) is True
        pal.hide()
        _pump(qapp)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        if pal is not None:
            pal.hide()
        _restore_app(app, sheet, palette, font, theme)
    named = source.replace(
        "    plate.face('+X'),\n)",
        "    plate.face('+X'),\n    name='gap',\n)",
        1)
    window._replace_feature_source(named, label='name the mate')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, 'gap — Coincident (bracket ↔ plate)')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == GAP_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_overridden_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, override=True)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    want = MATE_OVERRIDDEN.format(config='Light', name='gap')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    cleaned = '\n'.join(
        line for line in source.splitlines(keepends=True)
        if 'set_mate_override' not in line)
    window._replace_feature_source(cleaned, label='drop override')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    assert seen.get('drive_error') is None, seen
    assert seen.get('ok_enabled') is True, seen
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == GAP_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_zwsp_copyable_surfaces(qapp, tmp_path):
    dest, source = _write_stack(tmp_path, override=True)
    assembly = _run_stack(source, dest)
    host = DeleteHost(source, assembly, file_path=dest)
    dialog = _combo_dialog(host, assembly)
    try:
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        _pump(qapp)
        want = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert dialog._note.text() == want
        assert '\u200b' not in dialog._error
        assert dialog.last_error == want.replace('\u200b', '')
        assert dialog._note.toolTip() == want.replace('\u200b', '')
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_need_named_mate_grey_row_fits_at_520px(
        window, qapp, tmp_path, monkeypatch, point_size):
    from PyQt6.QtGui import QFont, QFontMetrics
    from kenforma.ui.product_command_loader import _clear_product_command_cache
    from ._qt import shots_dir

    dest, _source = _write_stack(
        tmp_path, coincident=False, gap=False, unnamed=True)
    _load_assembly_file(window, qapp, dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pal = None
    try:
        if point_size is not None:
            probe = QFont(window.font())
            probe.setPointSize(point_size)
            window.setFont(probe)
            app.setFont(probe)
        _clear_product_command_cache()
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        pal._query.setText('delete mate')
        _pump(qapp)
        item, _row = _row_item(pal, KEY)
        assert item.toolTip() == NEED_NAMED_MATE
        full = f'{TITLE}    {NEED_NAMED_MATE}'
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        shown = item.text()
        if metrics.horizontalAdvance(full) <= available:
            assert shown == full
        else:
            assert metrics.horizontalAdvance(full) > available
            assert shown.endswith('…') or shown.endswith('...')
        shot = Path(shots_dir(tmp_path)) / (
            f'delete-mate-copy-need-named-520-{point_size or "app"}.png')
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        if pal is not None:
            pal.hide()
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_new_refusals_fit_note(qapp, tmp_path):
    from PyQt6.QtGui import QFontInfo
    from ._qt import shots_dir

    assert len(LONG_NAME) == 40
    dest, source = _write_stack(tmp_path)
    assembly = _run_stack(source, dest)
    host = DeleteHost(source, assembly, file_path=dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    pixel_sizes = {}
    dialog = None
    try:
        for font_spec in ('13px', '14pt'):
            probe = _apply_probe_qss(app, font_spec)
            if dialog is not None:
                _teardown(dialog)
            dialog = _combo_dialog(host, assembly)
            dialog.setFont(probe)
            dialog.show()
            _pump(qapp)
            for note_text in _refusal_texts():
                dialog.set_status(note_text)
                _pump(qapp)
                dialog.resize(max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
                _pump(qapp)
                note = dialog._note
                pixel_sizes[font_spec] = QFontInfo(note.font()).pixelSize()
                width = max(int(note.width()), 1)
                hfw = note.heightForWidth(width)
                assert note.rect().height() >= int(hfw or 0)
                note_bottom = note.mapTo(dialog, note.rect().bottomLeft()).y()
                ok_top = dialog._ok.mapTo(dialog, dialog._ok.rect().topLeft()).y()
                assert note_bottom < ok_top, (font_spec, note_text[:40],
                                              note_bottom, ok_top)
            grabbed = dialog.grab()
            assert not grabbed.isNull()
            shot = Path(shots_dir(tmp_path)) / (
                f'delete-mate-copy-refusals-{font_spec}.png')
            grabbed.save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        assert pixel_sizes['13px'] != pixel_sizes['14pt'], pixel_sizes
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)
