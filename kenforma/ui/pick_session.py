"""
kenforma.ui.pick_session
========================
The one modeless pick session.

U1 (Hole Wizard), U3 (Fillet), and U4 (Shell) share this module.
One session is installed at a time, so exactly one dialog receives
viewport clicks. A second ``start`` cancels the first and writes
nothing. If that cancel starts another session, the nested start
keeps ownership; the outer start does not overwrite it.
``commit`` is the only path that calls ``on_commit``.
"""

from __future__ import annotations

import weakref

from kenforma.ui.qt_alive import qt_alive


class _Session:
    def __init__(self, owner, pick_filter, on_preview, on_commit):
        self.owner = owner
        self.pick_filter = pick_filter
        self.on_preview = on_preview
        self.on_commit = on_commit
        self._drop_if_current = None
        self._destroyed_conn = None


_current: _Session | None = None


def active():
    """The installed session, or None."""
    return _current


def start(owner, *, pick_filter, on_preview, on_commit) -> None:
    """Install ``owner`` as the only pick session.

    ``pick_filter(hit)`` returns None to accept or a status string
    to refuse. ``on_preview(hit)`` does not write source.
    ``on_commit()`` is the owner's write and runs inside ``commit``.
    A second start cancels the previous owner with no source write.

    Nested starts during that cancel keep the more recent session:
    this call does not overwrite a session the previous owner's
    close already installed. There is still exactly one owner.
    """
    global _current
    incoming = _Session(owner, pick_filter, on_preview, on_commit)
    if _current is not None:
        previous_session = _current
        previous = previous_session.owner
        _unbind_owner_destroyed(previous_session)
        _current = None
        if qt_alive(previous):
            _close_owner(previous)
            if _current is not None:
                return
    _current = incoming
    _bind_owner_destroyed(incoming)


def offer_pick(hit) -> None:
    """Viewport entry. A refused hit does not call ``on_preview``.

    Dispatch belongs to the session that accepted the hit. If the
    filter cancels or replaces that session, this hit is not
    delivered to a later owner and a missing session is not
    dereferenced.
    """
    global _current
    session = _current
    if session is None:
        return
    if not qt_alive(session.owner):
        if _current is session:
            _unbind_owner_destroyed(session)
            _current = None
        return
    message = session.pick_filter(hit)
    if _current is not session:
        return
    if message:
        setter = getattr(session.owner, 'set_status', None)
        if callable(setter):
            setter(message)
        return
    session.on_preview(hit)


def commit() -> None:
    """Call ``on_commit`` once, then end the session."""
    global _current
    if _current is None:
        return
    session = _current
    if not qt_alive(session.owner):
        _unbind_owner_destroyed(session)
        _current = None
        return
    callback = session.on_commit
    _unbind_owner_destroyed(session)
    _current = None
    callback()


def cancel() -> None:
    """Esc or Cancel. Write nothing. End the session."""
    global _current
    if _current is None:
        return
    session = _current
    owner = session.owner
    _unbind_owner_destroyed(session)
    _current = None
    if not qt_alive(owner):
        return
    _close_owner(owner)


def close_for_run() -> None:
    """Run while the dialog is open. Close it. Write nothing."""
    cancel()


def release(owner) -> None:
    """Drop the session when ``owner`` closes without a commit.

    Esc, Cancel, and the window close call this from ``done``. It does
    not close the owner again and it does not call ``on_commit``.
    A newer owner is left installed.
    """
    global _current
    if _current is not None and _current.owner is owner:
        _unbind_owner_destroyed(_current)
        _current = None


def _bind_owner_destroyed(session: _Session) -> None:
    destroyed = getattr(session.owner, 'destroyed', None)
    if destroyed is None:
        return
    session_ref = weakref.ref(session)

    def _drop_if_current(*_args):
        global _current
        held = session_ref()
        if held is not None and _current is held:
            _current = None

    try:
        conn = destroyed.connect(_drop_if_current)
    except (TypeError, RuntimeError, AttributeError):
        return
    session._drop_if_current = _drop_if_current
    session._destroyed_conn = conn


def _unbind_owner_destroyed(session: _Session | None) -> None:
    if session is None:
        return
    callback = session._drop_if_current
    conn = session._destroyed_conn
    session._drop_if_current = None
    session._destroyed_conn = None
    if callback is None and conn is None:
        return
    if conn is not None:
        try:
            from PyQt6.QtCore import QObject
            QObject.disconnect(conn)
        except (TypeError, RuntimeError, AttributeError, ImportError):
            pass
    try:
        destroyed = getattr(session.owner, 'destroyed', None)
    except (TypeError, RuntimeError, AttributeError):
        return
    if destroyed is None or callback is None:
        return
    try:
        destroyed.disconnect(callback)
    except (TypeError, RuntimeError, AttributeError):
        return


def _close_owner(owner) -> None:
    closer = getattr(owner, 'cancel', None)
    if callable(closer) and closer is not cancel:
        closer()
        return
    reject = getattr(owner, 'close', None)
    if callable(reject):
        reject()
