"""
kenforma.ui.fs_place
====================
What a Mark-as-free-state gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.fs_emit` turns it into a
``free_state=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1044 wrote named-face ``envelope=True`` from a
right-click so the #1038 ``Ⓔ`` note paints. The
leftover: drawings already paint the Y14.5 **free-state**
form when ``NamedFace.dimension(..., free_state=True)``
is set (#1046; ``Ⓕ`` after a size or angle). Declare
dimension still writes the size without the note. This
row authors the flag. It is a note on ``LINEAR`` /
``RADIAL`` / ``DIAMETER`` / ``DIAMETRAL`` / ``ANGULAR``,
not a competing tolerance form. A location stack or a
hole callout is refused. The flag composes with the
furniture the kind already uses — ``places=N``,
``typical=True``, ``equally_spaced=True``,
``all_over=True``, ``thru=True``, ``statistical=True``,
``envelope=True``, and the rest — and is refused when
the last dimension already carries ``free_state=``.
Independency ``Ⓘ`` stays later. An FCF-cell ``Ⓕ``
on ``NamedFace.tolerance`` stays later.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FreeStatePlacement:
    """A Y14.5 free-state flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as free state needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """Ⓕ — the glyph ``as_text`` / the overlay print."""
        return '\u24BB'
