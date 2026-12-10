"""
kenforma.ui.shortcut_registry
=============================
Contexts and reserved chords for the keyboard sheet.

The painted list is :data:`kenforma.ui.primary_chrome.HELP_CHORDS`.
This module does not copy that tuple. ``primary_chrome`` does not
import this module.
"""

from __future__ import annotations

#: One live binding each. ``F`` then ``Home``.
CONTEXT_BRANCHES: tuple[str, ...] = ('F', 'Home', 'S')

#: The Home row the conflict test pins. ``activate_home`` is unchanged.
HOME_SHEET_ACTION = (
    'Restore the camera in the 3D view, or fit the sheet on the Drawing tab'
)

#: Bound to Suppress on the window QAction.
RESERVED_SUPPRESS_CHORD = 'Ctrl+Shift+B'

#: Checked one letter at a time. One sheet row, and only once armed.
SKETCH_LETTER_COMMANDS: tuple[tuple[str, str], ...] = (
    ('L', 'line'),
    ('R', 'rectangle'),
    ('C', 'circle'),
    ('A', 'arc'),
    ('D', 'dimension'),
    ('T', 'trim'),
    ('E', 'extend'),
)
SKETCH_ROW_CHORD = 'L / R / C / A / D / T / E'
SKETCH_ROW_ACTION = (
    'Line, Rectangle, Circle, Arc, Dimension, Trim, Extend, while sketching'
)

#: Two chords, one command. Both stay.
REDO_CHORDS: tuple[str, ...] = ('Ctrl+Y', 'Ctrl+Shift+Z')


def explicit_standard_chords() -> dict[str, tuple[str, ...]]:
    """Sheet chords bound as written, not via the platform keymap.

    ``QKeySequence.StandardKey.Redo`` is only Ctrl+Shift+Z on X11/GNOME.
    The sheet also promises Ctrl+Y. The same list is what the window
    actions consume.
    """
    from kenforma.ui.primary_chrome import (
        CHORD_NEW, CHORD_OPEN, CHORD_REDO, CHORD_REDO_ALT, CHORD_SAVE,
        CHORD_UNDO,
    )

    return {
        'New': (CHORD_NEW,),
        'Open': (CHORD_OPEN,),
        'Save': (CHORD_SAVE,),
        'Undo': (CHORD_UNDO,),
        'Redo': (CHORD_REDO, CHORD_REDO_ALT),
    }


def shortcut_sequences(chords, standard=None):
    """Explicit chords first, then extra platform bindings, no duplicates.

    ``standard`` is optional. Its ``keyBindings`` are extras. A platform
    that omits a sheet chord still keeps that chord, because the explicit
    list is applied first.
    """
    from PyQt6.QtGui import QKeySequence

    sequences = []
    seen: set[str] = set()

    def add(seq) -> None:
        text = seq.toString()
        if text and text not in seen:
            seen.add(text)
            sequences.append(seq)

    for chord in chords:
        add(QKeySequence(chord))
    if standard is not None:
        for seq in QKeySequence.keyBindings(standard):
            add(seq)
    return sequences


def sheet_rows():
    """The painted sheet. The ``HELP_CHORDS`` tuple itself."""
    from kenforma.ui.primary_chrome import HELP_CHORDS

    return HELP_CHORDS


__all__ = (
    'CONTEXT_BRANCHES',
    'HOME_SHEET_ACTION',
    'REDO_CHORDS',
    'explicit_standard_chords',
    'shortcut_sequences',
    'RESERVED_SUPPRESS_CHORD',
    'SKETCH_LETTER_COMMANDS',
    'SKETCH_ROW_ACTION',
    'SKETCH_ROW_CHORD',
    'sheet_rows',
)
