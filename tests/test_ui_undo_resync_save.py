"""
#3087: undo/redo re-sync save flags during a live Run.

Pins the Auto-off / Auto-on save contract when Ctrl+Z lands mid-Run,
and that a flush during a live Run must not lose its no-save intent.
Also pins UXC M5: the status bar must not keep saying OK once the
error panel is stale.

Offscreen. The runner is stubbed so a Run can be held live; the save
function is a counter. No display marker — these methods do not need
a shown window.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.ui.error_panel_sync import (
    apply_auto_sync_without_save,
    consume_sync_without_save,
    defer_resync_if_run_in_progress,
    is_closing,
    mark_closing,
    mark_status_stale_like_panel,
    should_rearm_or_save,
    stop_run_and_sync_timers,
)
from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.runner import Classification, RunResult         # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402


SOURCE = '# Classification: UNCONTROLLED\n# pad\n'


def _ok_result() -> RunResult:
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=True,
        run_time=0.0,
    )


class TestHelperPolicy:
    """The consume / defer helpers, on a stand-in. No window."""

    def test_consume_clears_the_no_save_flag(self):
        window = SimpleNamespace(_error_panel_sync_without_save=True)
        assert consume_sync_without_save(window) is True
        assert window._error_panel_sync_without_save is False
        assert consume_sync_without_save(window) is False

    def test_auto_off_sets_no_save_and_auto_on_clears_it(self):
        window = SimpleNamespace(_auto_run_cb=SimpleNamespace(isChecked=lambda: False))
        apply_auto_sync_without_save(window)
        assert window._error_panel_sync_without_save is True
        window._auto_run_cb = SimpleNamespace(isChecked=lambda: True)
        apply_auto_sync_without_save(window)
        assert window._error_panel_sync_without_save is False

    def test_defer_during_a_live_run_does_not_consume_the_flag(self):
        window = SimpleNamespace(
            _run_in_progress=True,
            _rerun_after_source_edit=False,
            _error_panel_sync_without_save=True,
        )
        assert defer_resync_if_run_in_progress(window) is True
        assert window._rerun_after_source_edit is True
        assert window._error_panel_sync_without_save is True

    def test_defer_is_a_no_op_when_no_run_is_live(self):
        window = SimpleNamespace(
            _run_in_progress=False,
            _rerun_after_source_edit=False,
        )
        assert defer_resync_if_run_in_progress(window) is False
        assert window._rerun_after_source_edit is False

    def test_status_copies_the_panel_stale_wording(self):
        shown = []
        window = SimpleNamespace(
            _error_panel=SimpleNamespace(
                _state='stale',
                _title=SimpleNamespace(text=lambda: 'stale'),
            ),
            _statusbar=SimpleNamespace(show_message=shown.append),
        )
        mark_status_stale_like_panel(window)
        assert shown == ['stale']

    def test_status_stays_put_when_the_panel_is_still_ok(self):
        shown = []
        window = SimpleNamespace(
            _error_panel=SimpleNamespace(
                _state='ok',
                _title=SimpleNamespace(text=lambda: ''),
            ),
            _statusbar=SimpleNamespace(show_message=shown.append),
        )
        mark_status_stale_like_panel(window)
        assert shown == []

    def test_status_stays_put_when_a_tool_message_is_held(self):
        shown = []
        window = SimpleNamespace(
            _error_panel=SimpleNamespace(
                _state='stale',
                _title=SimpleNamespace(text=lambda: 'stale'),
            ),
            _statusbar=SimpleNamespace(
                show_message=shown.append,
                _held=True,
                _hold_error=False,
            ),
        )
        mark_status_stale_like_panel(window)
        assert shown == []

    def test_closing_refuses_rearm_and_save(self):
        window = SimpleNamespace(_closing=False)
        assert should_rearm_or_save(window) is True
        assert is_closing(window) is False
        mark_closing(window)
        assert window._closing is True
        assert is_closing(window) is True
        assert should_rearm_or_save(window) is False

    def test_stop_close_timers_stops_all_three(self):
        class _T:
            def __init__(self):
                self.stopped = False

            def stop(self):
                self.stopped = True

        run, rec, sync = _T(), _T(), _T()
        window = SimpleNamespace(
            _run_timer=run,
            _recovery_timer=rec,
            _error_panel_sync_timer=sync,
        )
        stop_run_and_sync_timers(window)
        assert run.stopped and rec.stopped and sync.stopped


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'
    home = tmp_path / 'home'
    home.mkdir()
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    s = QSettings(str(settings_file), QSettings.Format.IniFormat)
    s.setValue('projectsDir', str(projects))
    s.sync()
    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built, destroy=True)


@pytest.fixture
def saves(window, monkeypatch):
    calls = []

    def counted(*, modal=True):
        calls.append(modal)
        window._dirty = False
        return None

    monkeypatch.setattr(window, 'save_document', counted)
    return calls


def _named_dirty(window, tmp_path, text=SOURCE):
    path = tmp_path / 'block.kenforma'
    path.write_text(text, encoding='utf-8')
    window._file_path = path
    window._editor.setText(text + '# edit\n')
    window._dirty = True
    return path


def _stub_runner(monkeypatch, fn):
    import kenforma.ui.runner as runner
    monkeypatch.setattr(runner, 'run_editor_buffer', fn)


def _flush_deferred(window):
    window._flush_error_panel_after_source_edit()


class TestUndoResyncSaveFlags:
    """Real ``_run`` / ``_sync`` / ``_flush`` flag flow."""

    def test_auto_off_undo_during_f5_saves_once_and_resync_does_not(
            self, window, tmp_path, saves, monkeypatch):
        window._auto_run_cb.setChecked(False)
        _named_dirty(window, tmp_path)

        def mid_undo(source, **kwargs):
            window._editor.setText(source + '# undone\n')
            window._dirty = True
            window._sync_error_panel_after_source_edit()
            return _ok_result()

        _stub_runner(monkeypatch, mid_undo)
        window._run_now()
        assert len(saves) == 1
        _flush_deferred(window)
        assert len(saves) == 1

    def test_auto_off_undo_during_undo_sync_saves_nothing(
            self, window, tmp_path, saves, monkeypatch):
        window._auto_run_cb.setChecked(False)
        _named_dirty(window, tmp_path)
        hits = {'n': 0}

        def mid_undo(source, **kwargs):
            hits['n'] += 1
            if hits['n'] == 1:
                window._editor.setText(source + '# undone\n')
                window._dirty = True
                window._sync_error_panel_after_source_edit()
            return _ok_result()

        _stub_runner(monkeypatch, mid_undo)
        window._flush_error_panel_after_source_edit()
        _flush_deferred(window)
        assert hits['n'] == 2
        assert saves == []

    def test_auto_on_undo_during_a_live_run_resync_saves(
            self, window, tmp_path, saves, monkeypatch):
        window._auto_run_cb.setChecked(True)
        _named_dirty(window, tmp_path)

        def mid_undo(source, **kwargs):
            window._editor.setText(source + '# undone\n')
            window._dirty = True
            window._sync_error_panel_after_source_edit()
            return _ok_result()

        _stub_runner(monkeypatch, mid_undo)
        window._run_now()
        before = len(saves)
        _flush_deferred(window)
        assert len(saves) == before + 1

    def test_flush_during_a_live_run_does_not_lose_no_save(
            self, window, tmp_path, saves, monkeypatch):
        """An undo-sync flush while a Run is live keeps Auto-off."""
        window._auto_run_cb.setChecked(False)
        _named_dirty(window, tmp_path)
        seen = {}

        def mid_flush(source, **kwargs):
            window._flush_error_panel_after_source_edit()
            seen['flag'] = bool(getattr(
                window, '_error_panel_sync_without_save', False))
            seen['rerun'] = bool(getattr(
                window, '_rerun_after_source_edit', False))
            return _ok_result()

        _stub_runner(monkeypatch, mid_flush)
        window._run_now()
        assert len(saves) == 1
        assert seen['rerun'] is True
        assert seen['flag'] is False
        window._dirty = True
        _flush_deferred(window)
        assert len(saves) == 1

    def test_reentered_run_does_not_consume_the_no_save_flag(
            self, window, tmp_path, saves, monkeypatch):
        window._auto_run_cb.setChecked(False)
        _named_dirty(window, tmp_path)
        leftover = {}

        def mid_reenter(source, **kwargs):
            window._error_panel_sync_without_save = True
            window._run()
            leftover['flag'] = bool(getattr(
                window, '_error_panel_sync_without_save', False))
            return _ok_result()

        _stub_runner(monkeypatch, mid_reenter)
        window._run_now()
        assert leftover['flag'] is True
        assert len(saves) == 1


class TestStaleStatusBar:
    """UXC M5: status bar must not keep saying OK for a stale result."""

    def test_undo_sync_clears_ok_from_the_status_bar(
            self, window, monkeypatch):
        _stub_runner(monkeypatch, lambda source, **k: _ok_result())
        window._editor.setText(SOURCE)
        window._run_now()
        assert window._error_panel._state == 'ok'
        assert window._statusbar._msg_label.text() == 'OK'
        window._sync_error_panel_after_source_edit()
        assert window._error_panel._state == 'stale'
        assert window._error_panel._title.text() == 'stale'
        assert window._statusbar._msg_label.text() == 'stale'
        window._stop_error_panel_sync_timer()

    def test_an_error_panel_keeps_its_status_sentence(self, window):
        window._error_panel.show_error('must be positive')
        window._statusbar.show_error('must be positive')
        before = window._statusbar._msg_label.text()
        window._sync_error_panel_after_source_edit()
        assert window._error_panel._state == 'error'
        assert window._statusbar._msg_label.text() == before
        window._stop_error_panel_sync_timer()


@pytest.fixture
def dialogs(monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    class _Dialogs:
        def __init__(self):
            self.answer = None

        def question(self, *args, **kwargs):
            return self.answer

    trap = _Dialogs()
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(trap.question))
    return trap


def _named_clean(window, tmp_path, text=SOURCE):
    path = tmp_path / 'block.kenforma'
    path.write_text(text, encoding='utf-8')
    window._file_path = path
    window._editor.setText(text)
    window._dirty = False
    return path


def _named_clean_with_buffer_undo(window, tmp_path, text=SOURCE):
    """Disk stays ``text``; Ctrl+Z restores a dirty suffix."""
    extra = '# undone\n'
    path = tmp_path / 'block.kenforma'
    path.write_text(text, encoding='utf-8')
    window._file_path = path
    window._editor.setText(text + extra)
    err = window._editor.replace_span(
        len(text), len(text) + len(extra), extra, '',
        label='trim',
    )
    assert err is None
    assert window._editor.text() == text
    assert window._editor.isUndoAvailable()
    window._dirty = False
    return path, extra


def _wrap_real_save(window, monkeypatch):
    """Count ``save_document`` but still write. C2."""
    calls = []
    real_save = window.save_document

    def counted(*, modal=True):
        calls.append(modal)
        return real_save(modal=modal)

    monkeypatch.setattr(window, 'save_document', counted)
    return calls


def _send_ctrl_z(editor) -> None:
    """ShortcutOverride then KeyPress, the real editor Ctrl+Z."""
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    mods = Qt.KeyboardModifier.ControlModifier
    for kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
        QApplication.sendEvent(
            editor, QKeyEvent(kind, Qt.Key.Key_Z, mods, '', False, 1))


def _timers_inactive(window) -> bool:
    for name in ('_run_timer', '_recovery_timer', '_error_panel_sync_timer'):
        timer = getattr(window, name, None)
        if timer is not None and timer.isActive():
            return False
    return True


class TestDiscardDoesNotSaveAfterLateFinally:
    """#3212: Discard, then a late Run finally, must not write."""

    def test_discard_then_late_finally_does_not_write(
            self, window, tmp_path, monkeypatch, dialogs):
        from PyQt6.QtWidgets import QApplication, QMessageBox

        window._auto_run_cb.setChecked(True)
        path, extra = _named_clean_with_buffer_undo(window, tmp_path)
        original = path.read_text(encoding='utf-8')
        window._run_timer.stop()
        saves = _wrap_real_save(window, monkeypatch)
        writes = []
        real_write = window._write_file

        def counted_write(p, *, modal=True):
            writes.append(p)
            return real_write(p, modal=modal)

        monkeypatch.setattr(window, '_write_file', counted_write)

        def mid_undo_then_close(source, **kwargs):
            _send_ctrl_z(window._editor)
            assert window._editor.text() == source + extra
            dialogs.answer = QMessageBox.StandardButton.Discard
            window.close()
            return _ok_result()

        _stub_runner(monkeypatch, mid_undo_then_close)
        window._run_now()
        QApplication.processEvents()
        _flush_deferred(window)
        window._run_now()
        assert path.read_text(encoding='utf-8') == original
        assert writes == []
        assert saves == []
        assert _timers_inactive(window)
        assert should_rearm_or_save(window) is False

    def test_run_finishes_then_discard_does_not_write(
            self, window, tmp_path, monkeypatch, dialogs):
        from PyQt6.QtGui import QCloseEvent
        from PyQt6.QtWidgets import QApplication, QMessageBox

        window._auto_run_cb.setChecked(True)
        path = _named_clean(window, tmp_path)
        original = path.read_text(encoding='utf-8')
        saves = _wrap_real_save(window, monkeypatch)

        def mid_undo(source, **kwargs):
            window._editor.setText(source + '# undone\n')
            window._dirty = True
            window._sync_error_panel_after_source_edit()
            return _ok_result()

        _stub_runner(monkeypatch, mid_undo)
        window._run_now()
        dialogs.answer = QMessageBox.StandardButton.Discard
        event = QCloseEvent()
        window.closeEvent(event)
        assert event.isAccepted()
        QApplication.processEvents()
        _flush_deferred(window)
        assert path.read_text(encoding='utf-8') == original
        assert saves == []
        assert _timers_inactive(window)

    def test_save_then_late_finally_saves_once(
            self, window, tmp_path, monkeypatch, dialogs):
        from PyQt6.QtGui import QCloseEvent
        from PyQt6.QtWidgets import QMessageBox

        window._auto_run_cb.setChecked(True)
        path = _named_clean(window, tmp_path)
        saves = _wrap_real_save(window, monkeypatch)
        writes = []
        real_write = window._write_file

        def counted_write(p, *, modal=True):
            writes.append(p)
            return real_write(p, modal=modal)

        monkeypatch.setattr(window, '_write_file', counted_write)

        def mid_undo_then_save(source, **kwargs):
            window._editor.setText(source + '# undone\n')
            window._dirty = True
            window._sync_error_panel_after_source_edit()
            dialogs.answer = QMessageBox.StandardButton.Save
            event = QCloseEvent()
            window.closeEvent(event)
            assert event.isAccepted()
            return _ok_result()

        _stub_runner(monkeypatch, mid_undo_then_save)
        window._run_now()
        _flush_deferred(window)
        assert saves == [True]
        assert len(writes) == 1
        assert path.read_text(encoding='utf-8') == SOURCE + '# undone\n'
        assert _timers_inactive(window)

    def test_cancel_keeps_auto_save(
            self, window, tmp_path, saves, monkeypatch, dialogs):
        from PyQt6.QtGui import QCloseEvent
        from PyQt6.QtWidgets import QMessageBox

        window._auto_run_cb.setChecked(True)
        _named_dirty(window, tmp_path)
        _stub_runner(monkeypatch, lambda source, **k: _ok_result())
        dialogs.answer = QMessageBox.StandardButton.Cancel
        event = QCloseEvent()
        window.closeEvent(event)
        assert event.isAccepted() is False
        assert should_rearm_or_save(window) is True
        window._run_now()
        assert len(saves) == 1

    def test_normal_run_with_no_close_still_saves(
            self, window, tmp_path, saves, monkeypatch):
        window._auto_run_cb.setChecked(True)
        _named_dirty(window, tmp_path)
        _stub_runner(monkeypatch, lambda source, **k: _ok_result())
        window._run_now()
        assert len(saves) == 1
