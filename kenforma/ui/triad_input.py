"""
kenforma.ui.triad_input
=======================
Start, type, and commit a Move. The window stays a thin caller.

Digits, ``-``, and ``.`` are consumed here while a session is active
so they do not open the viewport ``S`` palette.
"""

from __future__ import annotations

from kenforma.ui.triad_commit import (
    BODY_MOVED,
    MOVE_START,
    ROLLBACK_REFUSAL,
    SELECT_COMPONENT,
    SKETCH_SITTING_REFUSAL,
    commit_body_move,
    commit_move,
    mate_pull_warning,
    part_move_refusal,
)
from kenforma.ui.triad_session import TriadSession


def begin_move(host, *, assembly, instance, part=None,
               sketch_active=False, rollback_active=False) -> str:
    """Start a triad, or refuse a part solid.

    ``host`` is the GL widget (or a stand-in with ``_triad_session``).
    A body session needs ``part`` and no sitting sketch / rollback bar.
    """
    if assembly is None:
        if sketch_active:
            if host is not None:
                host._triad_session = None
            return SKETCH_SITTING_REFUSAL
        if rollback_active:
            if host is not None:
                host._triad_session = None
            return ROLLBACK_REFUSAL
        if part is None:
            if host is not None:
                host._triad_session = None
            return part_move_refusal()
        origin = _part_origin(part)
        session = TriadSession(name='', origin=origin, kind='body')
        host._triad_session = session
        return MOVE_START
    if instance is None:
        if host is not None:
            host._triad_session = None
        return SELECT_COMPONENT
    name = getattr(instance, 'name', None) or 'component'
    transform = getattr(instance, 'transform', None)
    if transform is None:
        origin = (0.0, 0.0, 0.0)
    else:
        origin = (
            float(transform[0][3]), float(transform[1][3]),
            float(transform[2][3]))
    session = TriadSession(name=str(name), origin=origin, kind='instance')
    host._triad_session = session
    warning = mate_pull_warning(assembly, session.name)
    if warning:
        return warning
    return MOVE_START


def _part_origin(part) -> tuple[float, float, float]:
    pose = getattr(part, '_pose', None)
    if pose is None:
        return (0.0, 0.0, 0.0)
    return (float(pose[0][3]), float(pose[1][3]), float(pose[2][3]))


def type_into_triad(host, text: str) -> bool:
    """True when the triad took the character."""
    session = getattr(host, '_triad_session', None)
    if session is None or not getattr(session, 'active', False):
        return False
    return bool(session.type_numeric(text))


def cancel_move(host) -> None:
    session = getattr(host, '_triad_session', None)
    if session is not None:
        session.cancel()
    if host is not None:
        host._triad_session = None


def commit_active(host, source: str, editor, *, assembly=None,
                  auto_run: bool = False, run_now=None,
                  source_undo=None) -> str | None:
    """Enter. One ``replace_spans`` call. ``run_now`` only when Auto is off.

    The window passes ``_run_now_after_edit`` so Auto off does not save.
    """
    session = getattr(host, '_triad_session', None)
    if session is None or not getattr(session, 'active', False):
        return None
    if not session.moved:
        cancel_move(host)
        return None
    if getattr(session, 'kind', 'instance') == 'body':
        result = commit_body_move(
            source, session.name,
            translate_mm=session.translate_mm,
            rotate_deg=session.rotate_deg if session.rotate_axis else None,
            rotate_axis=session.rotate_axis,
            rotation=getattr(session, 'pending_rotation', None))
        if result.refusal:
            return result.refusal
        if result.edits and editor is not None:
            from kenforma.ui.source_undo import apply_replace_spans
            refusal = apply_replace_spans(
                editor.replace_spans, list(result.edits),
                label='Move', source_undo=source_undo)
            if refusal:
                return refusal
            if not auto_run and callable(run_now):
                run_now()
        cancel_move(host)
        return BODY_MOVED
    result = commit_move(
        source, session.name,
        translate_mm=session.translate_mm,
        rotate_deg=session.rotate_deg if session.rotate_axis else None,
        rotate_axis=session.rotate_axis,
        assembly=assembly,
        rotation=getattr(session, 'pending_rotation', None),
        pivot=session.origin)
    if result.refusal:
        return result.refusal
    if result.edits and editor is not None:
        from kenforma.ui.source_undo import apply_replace_spans
        refusal = apply_replace_spans(
            editor.replace_spans, list(result.edits),
            label='Move', source_undo=source_undo)
        if refusal:
            return refusal
        if not auto_run and callable(run_now):
            run_now()
    cancel_move(host)
    return result.warning
