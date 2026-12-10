"""
kenforma.ui.cb_place
====================
What a Mark-as-counterbore gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.cb_emit` turns it into a
``counterbore=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#914 wrote named-face ``depth=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., counterbore=True)`` (#918 paints
the Y14.5 §6.3.12 ``⌴`` prefix on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the prefix. The flag composes with the
furniture the kind already uses, and is refused on
anything that is not a diametral size (``LINEAR`` /
``RADIAL`` / ``ANGULAR`` / ``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN`` / ``HOLE``) and refused together
with ``spherical=True`` (``S⌀`` / ``SR`` is not ``⌴``),
``square=True`` (``□`` is not ``⌴``), ``depth=True``
(``↧`` is not ``⌴``) and ``controlled_radius=True``
(``CR`` is not ``⌴``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CounterborePlacement:
    """A counterbore flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as counterbore needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """CB — the letters ``as_text`` prints."""
        return 'CB'
