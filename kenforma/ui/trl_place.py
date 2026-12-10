"""
kenforma.ui.trl_place
=====================
What a Mark-as-translation gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.trl_emit` turns it into a
``translation=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1074 wrote named-face ``unequally_disposed=True`` from a
right-click so the Wave 170 ``Ⓤ`` note paints. The
leftover Planner lock: Y14.5 **translation** modifier
(the filled triangle that lets a datum feature
simulator translate). This row authors
``translation=True`` on the last size or angle.
Declare dimension still writes the size without the
note. It is a note on ``LINEAR`` / ``RADIAL`` /
``DIAMETER`` / ``DIAMETRAL`` / ``ANGULAR``, not a
competing tolerance form. A location stack or a hole
callout is refused. The flag composes with the
furniture the kind already uses — ``places=N``,
``typical=True``, ``equally_spaced=True``,
``all_over=True``, ``thru=True``,
``statistical=True``, ``envelope=True``,
``free_state=True``, ``projected=True``,
``independency=True``, ``tangent_plane=True``,
``unequally_disposed=True``, and the rest — and is
refused when the last dimension already carries
``translation=``. An FCF-cell translation triangle
on ``NamedFace.tolerance`` stays later. Reference
parentheses are not this row.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TranslationPlacement:
    """A Y14.5 translation-modifier flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as translation needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """▶ — the Y14.5 translation-modifier triangle."""
        return '\u25B6'
