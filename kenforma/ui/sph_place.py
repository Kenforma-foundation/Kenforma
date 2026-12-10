"""
kenforma.ui.sph_place
=====================
What a Mark-as-spherical gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.sph_emit` turns it into a
``spherical=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#892 wrote named-face ``arc_length=True`` from a right-click.
The leftover: the kernel already records
``NamedFace.dimension(..., spherical=True)`` (#894
paints the Y14.5 §1.8.1 / §1.8.2.5 ``S⌀`` / ``SR``
prefix on the 3D overlay), the examples write it by
hand, and the menu had no row that wrote that flag.
Declare dimension (#845) still writes the size /
location without the prefix. The flag composes with
the furniture the kind already uses, and is refused
on anything that is not a diameter or radius
(``LINEAR`` / ``ANGULAR`` / ``ORDINATE`` /
``BASELINE`` / ``CHAIN`` / ``ORIGIN`` / ``HOLE``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SphericalPlacement:
    """A spherical-size flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as spherical needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """SPH — the letters ``as_text`` prints."""
        return 'SPH'
