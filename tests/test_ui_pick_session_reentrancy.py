"""Reentrant pick-session lifecycle: dispatch, nested start, and cleanup.

Filter/preview/commit/close may cancel, replace, or raise. Hits and
status stay with the session that accepted them. A nested start during
another start keeps the more recent owner. Cancel, Esc, and Run write
nothing. Complements ``tests/test_ui_pick_session.py``.
"""

from __future__ import annotations

import pytest

from kenforma.ui.pick_session import (
    active,
    cancel,
    close_for_run,
    commit,
    offer_pick,
    release,
    start,
)


class _Owner:
    def __init__(self):
        self.closed = 0
        self.status = None

    def close(self):
        self.closed += 1

    def cancel(self):
        self.closed += 1

    def set_status(self, text):
        self.status = text


def _drop_session():
    """Clear the module singleton without leaking it across tests/xdist."""
    for _ in range(8):
        session = active()
        if session is None:
            return
        owner = session.owner
        try:
            close_for_run()
        except Exception:
            release(owner)
        if active() is session:
            release(owner)


def setup_function(_fn):
    _drop_session()


def teardown_function(_fn):
    _drop_session()


def _install(owner, *, pick_filter=None, on_preview=None, on_commit=None):
    start(
        owner,
        pick_filter=pick_filter if pick_filter is not None else (lambda _h: None),
        on_preview=on_preview if on_preview is not None else (lambda _h: None),
        on_commit=on_commit if on_commit is not None else (lambda: None),
    )
    return owner


def test_filter_that_cancels_does_not_crash_or_write():
    owner = _Owner()
    writes = []
    previews = []

    def filt(_hit):
        cancel()
        return None

    _install(owner, pick_filter=filt, on_preview=previews.append,
             on_commit=lambda: writes.append('wrote'))
    offer_pick({'id': 'stale'})
    assert previews == []
    assert writes == []
    assert owner.status is None
    assert active() is None


def test_filter_that_replaces_does_not_deliver_the_hit_to_the_new_owner():
    first = _Owner()
    second = _Owner()
    writes = []
    first_previews = []
    second_previews = []

    def filt(_hit):
        _install(
            second,
            on_preview=second_previews.append,
            on_commit=lambda: writes.append('second'),
        )
        return None

    _install(first, pick_filter=filt, on_preview=first_previews.append,
             on_commit=lambda: writes.append('first'))
    hit = {'id': 'stale'}
    offer_pick(hit)
    assert first_previews == []
    assert second_previews == []
    assert writes == []
    assert second.status is None
    session = active()
    assert session is not None
    assert session.owner is second


def test_filter_that_releases_does_not_crash_or_write():
    owner = _Owner()
    writes = []
    previews = []

    def filt(_hit):
        release(owner)
        return None

    _install(owner, pick_filter=filt, on_preview=previews.append,
             on_commit=lambda: writes.append('wrote'))
    offer_pick({'id': 'stale'})
    assert previews == []
    assert writes == []
    assert owner.status is None
    assert active() is None


def test_filter_refusal_after_replacement_does_not_status_the_new_owner():
    first = _Owner()
    second = _Owner()
    writes = []
    second_previews = []

    def filt(_hit):
        _install(
            second,
            on_preview=second_previews.append,
            on_commit=lambda: writes.append('second'),
        )
        return 'stale-refuse'

    _install(first, pick_filter=filt, on_preview=lambda _h: None,
             on_commit=lambda: writes.append('first'))
    offer_pick({'ok': False})
    assert first.status is None
    assert second.status is None
    assert second_previews == []
    assert writes == []
    session = active()
    assert session is not None
    assert session.owner is second


def test_replacement_session_still_refuses_its_own_later_hits():
    first = _Owner()
    second = _Owner()
    second_previews = []

    def filt(_hit):
        _install(
            second,
            pick_filter=lambda hit: None if hit.get('ok') else 'refused',
            on_preview=second_previews.append,
        )
        return 'stale-refuse'

    _install(first, pick_filter=filt)
    offer_pick({'ok': False})
    assert second.status is None
    offer_pick({'ok': False})
    assert second.status == 'refused'
    assert second_previews == []
    offer_pick({'ok': True})
    assert second_previews == [{'ok': True}]


def test_nested_start_during_previous_close_keeps_the_newer_owner():
    """A nested start during cancel is more recent; the outer start does not overwrite it."""
    nested = _Owner()
    outer = _Owner()
    nested_writes = []
    outer_writes = []

    class Previous(_Owner):
        def cancel(self):
            super().cancel()
            _install(nested, on_commit=lambda: nested_writes.append('nested'))

    previous = Previous()
    _install(previous)
    _install(outer, on_commit=lambda: outer_writes.append('outer'))
    session = active()
    assert session is not None
    assert session.owner is nested
    assert previous.closed == 1
    commit()
    assert nested_writes == ['nested']
    assert outer_writes == []
    assert active() is None


def test_nested_start_during_previous_close_method_keeps_the_newer_owner():
    nested = _Owner()
    outer = _Owner()
    nested_writes = []
    outer_writes = []

    class Previous:
        def close(self):
            _install(nested, on_commit=lambda: nested_writes.append('nested'))

    previous = Previous()
    _install(previous)
    _install(outer, on_commit=lambda: outer_writes.append('outer'))
    session = active()
    assert session is not None
    assert session.owner is nested
    commit()
    assert nested_writes == ['nested']
    assert outer_writes == []


def test_repeated_start_cancel_release_and_wrong_owner_are_idempotent():
    first = _Owner()
    second = _Owner()
    writes = []
    _install(first, on_commit=lambda: writes.append('first'))
    _install(first, on_commit=lambda: writes.append('first-again'))
    cancel()
    cancel()
    release(first)
    release(second)
    assert active() is None
    _install(first, on_commit=lambda: writes.append('first'))
    _install(second, on_commit=lambda: writes.append('second'))
    release(first)
    session = active()
    assert session is not None
    assert session.owner is second
    release(second)
    assert active() is None
    release(second)
    assert active() is None
    assert writes == []


def test_recursive_commit_runs_the_old_callback_once():
    owner = _Owner()
    writes = []

    def on_commit():
        commit()
        writes.append('old')

    _install(owner, on_commit=on_commit)
    commit()
    assert writes == ['old']
    assert active() is None
    commit()
    assert writes == ['old']


def test_commit_that_starts_another_session_then_raises_leaves_the_new_session():
    old = _Owner()
    new = _Owner()
    writes = []

    def on_commit():
        writes.append('old')
        _install(new, on_commit=lambda: writes.append('new'))
        raise RuntimeError('commit failed')

    _install(old, on_commit=on_commit)
    with pytest.raises(RuntimeError, match='commit failed'):
        commit()
    assert writes == ['old']
    session = active()
    assert session is not None
    assert session.owner is new


def test_preview_exception_leaves_the_session_and_does_not_write():
    owner = _Owner()
    writes = []

    def preview(_hit):
        raise RuntimeError('preview failed')

    _install(owner, on_preview=preview, on_commit=lambda: writes.append('wrote'))
    with pytest.raises(RuntimeError, match='preview failed'):
        offer_pick({'id': 1})
    session = active()
    assert session is not None
    assert session.owner is owner
    assert writes == []


def test_preview_that_starts_another_session_then_raises_leaves_the_new_session():
    old = _Owner()
    new = _Owner()
    writes = []

    def preview(_hit):
        _install(new, on_commit=lambda: writes.append('new'))
        raise RuntimeError('preview failed')

    _install(old, on_preview=preview, on_commit=lambda: writes.append('old'))
    with pytest.raises(RuntimeError, match='preview failed'):
        offer_pick({'id': 1})
    assert writes == []
    session = active()
    assert session is not None
    assert session.owner is new


def test_filter_exception_after_replacement_leaves_the_new_session():
    first = _Owner()
    second = _Owner()
    writes = []

    def filt(_hit):
        _install(second, on_commit=lambda: writes.append('second'))
        raise RuntimeError('filter failed')

    _install(first, pick_filter=filt, on_commit=lambda: writes.append('first'))
    with pytest.raises(RuntimeError, match='filter failed'):
        offer_pick({'id': 1})
    assert writes == []
    session = active()
    assert session is not None
    assert session.owner is second


def test_close_exception_after_nested_start_keeps_the_nested_session():
    nested = _Owner()
    outer = _Owner()
    nested_writes = []
    outer_writes = []

    class Previous(_Owner):
        def cancel(self):
            super().cancel()
            _install(nested, on_commit=lambda: nested_writes.append('nested'))
            raise RuntimeError('close failed')

    previous = Previous()
    _install(previous)
    with pytest.raises(RuntimeError, match='close failed'):
        _install(outer, on_commit=lambda: outer_writes.append('outer'))
    session = active()
    assert session is not None
    assert session.owner is nested
    commit()
    assert nested_writes == ['nested']
    assert outer_writes == []


def test_qdialog_escape_window_close_and_run_write_nothing(request):
    """A real QDialog owner: Esc, window-close, and Run commit nothing."""
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    qtbot = request.getfixturevalue('qtbot')

    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QDialog

    class PickDialog(QDialog):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setWindowTitle('Pick')
            self.writes = []

        def done(self, result):
            release(self)
            super().done(result)

        def cancel(self):
            self.reject()

    def open_session():
        dialog = PickDialog()
        qtbot.addWidget(dialog)
        dialog.show()
        _install(dialog, on_commit=lambda: dialog.writes.append('wrote'))
        return dialog

    by_escape = open_session()
    qtbot.keyClick(by_escape, Qt.Key.Key_Escape)
    assert by_escape.writes == []
    assert active() is None

    by_close = open_session()
    by_close.close()
    assert by_close.writes == []
    assert active() is None

    by_run = open_session()
    close_for_run()
    assert by_run.writes == []
    assert active() is None
    assert not by_run.isVisible()
