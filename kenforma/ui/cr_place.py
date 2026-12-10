"""
kenforma.ui.cr_place
====================
What a Mark-as-CR gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.cr_emit` turns it into a
``controlled_radius=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#898 wrote named-face ``spherical=True`` from a right-click.
The leftover: the kernel already records
``NamedFace.dimension(..., controlled_radius=True)`` (#899
paints the Y14.5 §1.8.2.1 ``CR`` prefix on the 3D overlay),
the examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes the
size without the prefix. The flag composes with the
furniture the kind already uses, and is refused on anything
that is not a radius (``DIAMETER`` / ``DIAMETRAL`` /
``LINEAR`` / ``ANGULAR`` / ``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN`` / ``HOLE``) and refused together
with ``spherical=True`` (``SR`` and ``CR`` are different
letters).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ControlledRadiusPlacement:
    """A controlled-radius flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as CR needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """CR — the letters ``as_text`` prints."""
        return 'CR'
