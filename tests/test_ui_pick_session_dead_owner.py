"""Dead Qt owner: pick session drops the wrapper instead of raising."""

from __future__ import annotations

import gc
import os
import weakref

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QApplication, QDialog

import kenforma.ui.pick_session as pick_session
from kenforma.ui.pick_session import (
    active,
    cancel,
    close_for_run,
    commit,
    offer_pick,
    release,
    start,
)


class _Recorder:
    def __init__(self):
        self.filter_calls = 0
        self.preview_calls = 0
        self.commit_calls = 0

    def pick_filter(self, hit):
        self.filter_calls += 1
        return None

    def on_preview(self, hit):
        self.preview_calls += 1

    def on_commit(self):
        self.commit_calls += 1


class _PickDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cancel_calls = 0
        self.close_calls = 0
        self.status = None

    def cancel(self):
        self.cancel_calls += 1
        self.reject()

    def close(self):
        self.close_calls += 1
        return super().close()

    def set_status(self, text):
        self.status = text


class _Guard:
    def __init__(self):
        self.app = QApplication.instance() or QApplication([])
        self.sheet = self.app.styleSheet()
        self.palette = QPalette(self.app.palette())
        self.live = []
        assert pick_session._current is None

    def dialog(self):
        dialog = _PickDialog()
        self.live.append(dialog)
        return dialog

    def finish(self):
        assert pick_session._current is None
        assert self.app.styleSheet() == self.sheet
        assert self.app.palette() == self.palette

    def cleanup(self):
        for dialog in self.live:
            try:
                if sip.isdeleted(dialog):
                    continue
            except (RuntimeError, TypeError, ValueError):
                continue
            try:
                dialog.close()
                dialog.deleteLater()
            except RuntimeError:
                continue
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        pick_session._current = None


@pytest.fixture
def guard():
    g = _Guard()
    try:
        yield g
        g.finish()
    finally:
        g.cleanup()


def _install(dialog, recorder=None):
    if recorder is None:
        recorder = _Recorder()
    start(
        dialog,
        pick_filter=recorder.pick_filter,
        on_preview=recorder.on_preview,
        on_commit=recorder.on_commit,
    )
    return recorder


def _silence_destroyed(dialog, session):
    callback = session._drop_if_current
    assert callback is not None
    dialog.destroyed.disconnect(callback)


def _sip_delete(dialog):
    sip.delete(dialog)


def _delete_later(guard, dialog):
    dialog.deleteLater()
    guard.app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def test_destroyed_signal_sip_delete_drops_session(guard):
    dialog = guard.dialog()
    recorder = _install(dialog)
    _sip_delete(dialog)
    assert active() is None
    assert recorder.filter_calls == 0
    assert recorder.preview_calls == 0
    assert recorder.commit_calls == 0


def test_destroyed_signal_delete_later_drops_session(guard):
    dialog = guard.dialog()
    recorder = _install(dialog)
    _delete_later(guard, dialog)
    assert active() is None
    assert recorder.filter_calls == 0
    assert recorder.preview_calls == 0
    assert recorder.commit_calls == 0


def test_offer_pick_drops_dead_owner_without_signal(guard):
    dialog = guard.dialog()
    recorder = _install(dialog)
    session = active()
    assert session is not None
    _silence_destroyed(dialog, session)
    _sip_delete(dialog)
    offer_pick({'id': 1})
    assert active() is None
    assert recorder.filter_calls == 0
    assert recorder.preview_calls == 0
    assert recorder.commit_calls == 0


def test_offer_pick_drops_delete_later_owner_without_signal(guard):
    dialog = guard.dialog()
    recorder = _install(dialog)
    session = active()
    assert session is not None
    _silence_destroyed(dialog, session)
    _delete_later(guard, dialog)
    offer_pick({'id': 1})
    assert active() is None
    assert recorder.filter_calls == 0
    assert recorder.preview_calls == 0
    assert recorder.commit_calls == 0


def test_commit_drops_dead_owner_without_signal(guard):
    dialog = guard.dialog()
    recorder = _install(dialog)
    session = active()
    assert session is not None
    _silence_destroyed(dialog, session)
    _sip_delete(dialog)
    commit()
    assert active() is None
    assert recorder.commit_calls == 0
    assert recorder.filter_calls == 0
    assert recorder.preview_calls == 0


def test_cancel_drops_dead_owner_without_signal(guard):
    dialog = guard.dialog()
    recorder = _install(dialog)
    session = active()
    assert session is not None
    _silence_destroyed(dialog, session)
    _sip_delete(dialog)
    cancel()
    assert active() is None
    assert dialog.cancel_calls == 0
    assert dialog.close_calls == 0
    assert recorder.commit_calls == 0


def test_start_replaces_dead_owner_without_closing_it(guard):
    dead = guard.dialog()
    recorder = _install(dead)
    session = active()
    assert session is not None
    _silence_destroyed(dead, session)
    _sip_delete(dead)
    live = guard.dialog()
    live_recorder = _install(live)
    installed = active()
    assert installed is not None
    assert installed.owner is live
    assert dead.cancel_calls == 0
    assert dead.close_calls == 0
    assert recorder.commit_calls == 0
    assert live_recorder.filter_calls == 0
    release(live)


def test_old_destroyed_closure_does_not_clear_newer_session(guard):
    dialog = guard.dialog()
    first = _install(dialog)
    old = active()
    assert old is not None
    old_drop = old._drop_if_current
    assert old_drop is not None
    release(dialog)
    second = _install(dialog)
    new = active()
    assert new is not None
    assert new is not old
    assert new.owner is dialog
    old_drop()
    assert active() is new
    assert first.filter_calls == 0
    assert second.filter_calls == 0
    release(dialog)


def test_live_owner_pick_filter_raises_runtime_error_still_propagates(guard):
    owner = guard.dialog()
    writes = []

    def filt(_hit):
        raise RuntimeError('filter failed')

    start(
        owner,
        pick_filter=filt,
        on_preview=lambda _h: None,
        on_commit=lambda: writes.append('wrote'),
    )
    with pytest.raises(RuntimeError, match='filter failed'):
        offer_pick({'id': 1})
    session = active()
    assert session is not None
    assert session.owner is owner
    assert writes == []
    release(owner)


def test_released_parentless_owner_is_destroyed_without_gc(guard):
    enabled = gc.isenabled()
    gc.disable()
    wrapper = None
    try:
        dialog = _PickDialog()
        _install(dialog)
        release(dialog)
        assert active() is None
        dialog.close()
        dialog.deleteLater()
        wrapper = weakref.ref(dialog)
        dialog = None
        guard.app.processEvents()
        guard.app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        guard.app.processEvents()
        assert wrapper() is None
    finally:
        leftover = wrapper() if wrapper is not None else None
        if leftover is not None:
            try:
                if sip.isdeleted(leftover) is False:
                    leftover.close()
                    leftover.deleteLater()
                    guard.app.sendPostedEvents(
                        None, QEvent.Type.DeferredDelete.value)
            except RuntimeError:
                pass
        if enabled is True:
            gc.enable()


def test_repeated_start_leaves_at_most_one_destroyed_callback(guard):
    dialog = guard.dialog()
    sessions = []
    for _ in range(5):
        _install(dialog)
        sessions.append(active())
    assert sessions[4] is not None
    assert active() is sessions[4]
    assert [s._drop_if_current is not None for s in sessions] == [
        False, False, False, False, True,
    ]
    release(dialog)
    assert sessions[4]._drop_if_current is None
    assert active() is None
    for _ in range(5):
        _install(dialog)
        release(dialog)
        assert active() is None
    _install(dialog)
    installed = active()
    assert installed is not None
    assert installed._drop_if_current is not None
    release(dialog)
    assert installed._drop_if_current is None


class _LifetimeDialog(QDialog):
    """Parentless owner whose cancel matches the live dialogs: release then reject."""

    def cancel(self):
        release(self)
        self.reject()

    def destroyed_receivers(self):
        return self.receivers(self.destroyed)


def _start_lifetime(dialog):
    start(
        dialog,
        pick_filter=lambda _h: None,
        on_preview=lambda _h: None,
        on_commit=lambda: None,
    )


def _flush_app(app):
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app.processEvents()


def _end_lifetime(path, dialog):
    if path == 'commit':
        commit()
    elif path == 'cancel':
        cancel()
    elif path == 'close_for_run':
        close_for_run()
    elif path == 'release':
        release(dialog)
    elif path == 'replace':
        other = _LifetimeDialog()
        _start_lifetime(other)
        release(other)
        other.deleteLater()
    elif path == 'dead_drop':
        session = active()
        assert session is not None
        callback = session._drop_if_current
        assert callback is not None
        dialog.destroyed.disconnect(callback)
        sip.delete(dialog)
        offer_pick({'id': 1})


_LIVE_END_PATHS = (
    'commit', 'cancel', 'close_for_run', 'release', 'replace',
)
_FREE_END_PATHS = _LIVE_END_PATHS + ('dead_drop',)


@pytest.mark.parametrize('path', _FREE_END_PATHS)
def test_wrapper_freed_without_event_loop_or_gc(path):
    app = QApplication.instance() or QApplication([])
    was = gc.isenabled()
    gc.disable()
    try:
        dialog = _LifetimeDialog()
        _start_lifetime(dialog)
        _end_lifetime(path, dialog)
        current = active()
        assert current is None or current.owner is not dialog
        wrapper = weakref.ref(dialog)
        dialog = None
        assert wrapper() is None
    finally:
        pick_session._current = None
        _flush_app(app)
        if was is True:
            gc.enable()


@pytest.mark.parametrize('path', _LIVE_END_PATHS)
def test_destroyed_receivers_return_to_baseline(path):
    app = QApplication.instance() or QApplication([])
    dialog = _LifetimeDialog()
    _start_lifetime(dialog)
    _start_lifetime(dialog)
    _flush_app(app)
    two = dialog.destroyed_receivers()
    for _ in range(3):
        _start_lifetime(dialog)
    _flush_app(app)
    five = dialog.destroyed_receivers()
    assert five == two
    _end_lifetime(path, dialog)
    _flush_app(app)
    after = dialog.destroyed_receivers()
    # One Python destroyed slot is 2 receivers in PyQt6; unbind drops both.
    assert five - after == 2
    pick_session._current = None
    dialog.deleteLater()
    _flush_app(app)
