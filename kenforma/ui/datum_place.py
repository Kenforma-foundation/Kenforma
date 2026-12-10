"""
kenforma.ui.datum_place
=======================
What a Mark-as-datum gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.datum_emit` turns it into a
``part.named_face(...).as_datum`` insertion. The viewport is an
editor for the file, so this is the payload, not a second model.

#822 wrote named-face draft / shell from a right-click. Edit
already names the selectors those rewrites leave put. The leftover:
the kernel already records ``NamedFace.as_datum`` on a handle, the
examples write it by hand, and the menu had no row that wrote
that call.
"""

from __future__ import annotations

import string
from dataclasses import dataclass


#: Y14.5 single-letter sequence, I/O/Q reserved (they read as 1 and 0).
DATUM_LETTERS: tuple[str, ...] = tuple(
    letter for letter in string.ascii_uppercase
    if letter not in {'I', 'O', 'Q'}
)


def next_datum_letter(used) -> str:
    """The next unused Y14.5 letter, or raise when A–Z minus I/O/Q is full."""
    taken = {str(letter).strip().upper() for letter in (used or ())}
    for letter in DATUM_LETTERS:
        if letter not in taken:
            return letter
    raise ValueError(
        'Every Y14.5 datum letter is already used. '
        'A part cannot declare more than 23 datums.')


@dataclass(frozen=True)
class DatumPlacement:
    """A datum the user asked to write on a named face."""

    face: str
    letter: str = 'A'

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as datum needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'letter', _validate_letter(self.letter))


def _validate_letter(letter) -> str:
    """The shared Y14.5 rule — a letter legal to declare is legal here."""
    from kenforma.drawing.annotation.gdt import validate_datum_letter

    return validate_datum_letter(letter)
