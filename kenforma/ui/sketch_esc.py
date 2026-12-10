"""
kenforma.ui.sketch_esc
======================
One Esc while a sketch is sitting. No Qt.

The ladder is the state, and each press drops one rung:

1. An entity is in progress: cancel it, write nothing, keep the tool.
2. A tool is armed and idle: return to Select.
3. Select, with a selection: clear the selection.
4. Select, with nothing selected: do nothing.

Esc never leaves the sketch. Exit Sketch, ring west, and the confirm
corner are the exits.
"""

from __future__ import annotations

SELECT = 'select'


def sketch_escape(*, in_progress: bool, tool: str, sketch_open: bool,
                  selected: bool = False) -> tuple:
    """``(in_progress, tool, selected, sketch_open)`` after one Esc.

    ``sketch_open`` stays true. A closed sketch is left as it was.
    """
    if not sketch_open:
        return (bool(in_progress), tool, bool(selected), False)
    if in_progress:
        return (False, tool, bool(selected), True)
    if tool != SELECT:
        return (False, SELECT, bool(selected), True)
    if selected:
        return (False, SELECT, False, True)
    return (False, SELECT, False, True)
