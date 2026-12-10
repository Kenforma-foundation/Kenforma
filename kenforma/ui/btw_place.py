"""
kenforma.ui.btw_place
=====================
What a Mark-as-between gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.btw_emit` turns it into a
``between=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#977 wrote named-face ``continuous_feature=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., between=True)`` (#980 paints
the Y14.5 §3.3.19 ``↔`` note on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the note. The flag composes with the
furniture the kind already uses — including
``places=N``, ``equally_spaced=True``, ``typical=True``,
``continuous_feature=True``, ``thru=True`` and
``chamfer=True`` — and is refused on a location stack
or a hole callout (``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN`` / ``HOLE``). Named
extremities after ``↔`` are ``between_from`` /
``between_to`` on the declaration.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BetweenPlacement:
    """A between ↔ flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as between needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """↔ — the glyph ``as_text`` prints on the overlay."""
        return '↔'
