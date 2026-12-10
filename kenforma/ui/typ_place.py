"""
kenforma.ui.typ_place
=====================
What a Mark-as-TYP gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.typ_emit` turns it into a
``typical=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#960 wrote named-face ``thru=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., typical=True)`` (#961 paints
the Y14.5 §1.8.13 ``TYP`` note on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the note. The flag composes with the
furniture the kind already uses — including
``places=N``, ``thru=True`` and ``chamfer=True`` —
and is refused on a location stack or a hole callout
(``ORDINATE`` / ``BASELINE`` / ``CHAIN`` / ``ORIGIN`` /
``HOLE``). The flag is ``typical=``, not a second
``places=`` count.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TypicalPlacement:
    """A typical TYP flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as TYP needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """TYP — the letters ``as_text`` prints."""
        return 'TYP'
