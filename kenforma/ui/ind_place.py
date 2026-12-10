"""
kenforma.ui.ind_place
=====================
What a Mark-as-independency gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ind_emit` turns it into an
``independency=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1055 wrote named-face ``projected=True`` from a
right-click so the #1052 ``Ⓟ`` note paints. The
leftover: drawings already paint the Y14.5
**independency** form when ``NamedFace.dimension(...,
independency=True)`` is set (#1057; ``Ⓘ`` after a
feature of size — Rule #1 does not apply). Declare
dimension still writes the size without the note. This
row authors the flag. It is a note on ``LINEAR`` /
``RADIAL`` / ``DIAMETER`` / ``DIAMETRAL``, not a
competing tolerance form. An angle is not a feature of
size, so ``ANGULAR`` is refused. A location stack or a
hole callout is refused. The flag composes with the
furniture the kind already uses — ``places=N``,
``typical=True``, ``equally_spaced=True``,
``all_over=True``, ``thru=True``,
``statistical=True``, ``envelope=True``,
``free_state=True``, ``projected=True``, and the rest
— and is refused when the last dimension already
carries ``independency=``. An FCF-cell ``Ⓘ`` on
``NamedFace.tolerance`` stays later.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IndependencyPlacement:
    """A Y14.5 independency flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as independency needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """Ⓘ — the glyph ``as_text`` / the overlay print."""
        return '\u24BE'
