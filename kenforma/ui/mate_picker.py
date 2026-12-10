"""
kenforma.ui.mate_picker
=======================
Which mate kinds the Ctrl+M picker lists for the current picks.

The session already decides. :meth:`MateSession.palette` returns every
kind, and a kind that does not fit is disabled with a tooltip — that
is the grey-out. This module only splits that answer: the picker shows
the enabled rows, and the disabled ones stay under one disclosure so
the reason is still there.

No Qt. The window paints what :func:`picker_rows` returns.
"""

from __future__ import annotations

from typing import Sequence

#: Shown when the session enabled nothing for this pair.
EMPTY_MATE_PICKER = 'No mate kind applies to this pair.'

#: One collapsed disclosure under the valid list. Not a mate choice.
WHY_NOT_LABEL = 'Why not …?'

#: Why-not rows are 12 px and elide to this width; the full line is the
#: tooltip. Pin both numbers — a longer grey reason must not stretch
#: the picker.
WHY_NOT_FONT_PX = 12
WHY_NOT_MAX_PX = 220


def kind_is_selectable(entry) -> bool:
    """The grey-out decision, as the menu used to paint it.

    ``enabled`` missing means the row was shown live (the menu's
    ``getattr(..., True)``), not dropped. The session always sets the
    flag; the default matches that old paint so a second rule cannot
    drift in.
    """
    return bool(getattr(entry, 'enabled', True))


def picker_rows(entries: Sequence) -> tuple[list, list]:
    """``(selectable, excluded)`` in palette order.

    Selectable rows are the kinds the session did not grey out.
    Excluded rows keep their tooltip, which is the one-line reason.
    """
    selectable: list = []
    excluded: list = []
    for entry in entries:
        if kind_is_selectable(entry):
            selectable.append(entry)
        else:
            excluded.append(entry)
    return selectable, excluded


def exclusion_line(entry) -> str:
    """``Label — reason``, one line, from the session's own tooltip."""
    label = str(getattr(entry, 'label', '') or getattr(entry, 'key', ''))
    reason = str(getattr(entry, 'tooltip', '') or '').strip()
    if not reason:
        reason = 'Does not fit this pair.'
    if label and reason.lower().startswith(label.lower()):
        return reason
    return f'{label} — {reason}'
