"""
kenforma.ui.al_place
====================
What a Mark-as-arc-length gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.al_emit` turns it into an
``arc_length=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#887 wrote named-face ``statistical=True`` from a right-click.
The leftover: the kernel already records
``NamedFace.dimension(..., arc_length=True)`` (#888
paints the Y14.5 §1.8.11 circular-segment mark on the
3D overlay), the examples write it by hand, and the
menu had no row that wrote that flag. Declare
dimension (#845) still writes the size / location
without the mark. The flag composes with the
furniture the kind already uses, and is refused on
``ANGULAR`` (§1.8.1 letters the included angle).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ArcLengthPlacement:
    """An arc-length flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as arc length needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """ARC — the letters ``as_text`` prints."""
        return 'ARC'
