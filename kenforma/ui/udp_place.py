"""
kenforma.ui.udp_place
=====================
What a Mark-as-unequally-disposed gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.udp_emit` turns it into an
``unequally_disposed=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1069 wrote named-face ``tangent_plane=True`` from a
right-click so the #1062 ``Ⓣ`` note paints. The
leftover: drawings Wave 170 paint the Y14.5 **unequally
disposed** profile form when ``NamedFace.dimension(...,
unequally_disposed=True)`` is set (``Ⓤ`` after a size
or angle — the tolerance zone is not equally disposed
about the true profile). Declare dimension still writes
the size without the note. This row authors the flag.
It is a note on ``LINEAR`` / ``RADIAL`` / ``DIAMETER`` /
``DIAMETRAL`` / ``ANGULAR``, not a competing tolerance
form. A location stack or a hole callout is refused.
The flag composes with the furniture the kind already
uses — ``places=N``, ``typical=True``,
``equally_spaced=True``, ``all_over=True``,
``thru=True``, ``statistical=True``,
``envelope=True``, ``free_state=True``,
``projected=True``, ``independency=True``,
``tangent_plane=True``, and the rest — and is refused
when the last dimension already carries
``unequally_disposed=``. An FCF-cell ``Ⓤ`` on
``NamedFace.tolerance`` stays later.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UnequallyDisposedPlacement:
    """A Y14.5 unequally-disposed flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as unequally disposed needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """Ⓤ — the glyph ``as_text`` / the overlay print."""
        return '\u24CA'
