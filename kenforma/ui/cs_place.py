"""
kenforma.ui.cs_place
====================
What a Mark-as-countersink gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.cs_emit` turns it into a
``countersink=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#921 wrote named-face ``counterbore=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., countersink=True)`` (#920 paints
the Y14.5 §6.3.13 ``⌵`` prefix on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the prefix. The flag composes with the
furniture the kind already uses, and is refused on
anything that is not a diametral size (``LINEAR`` /
``RADIAL`` / ``ANGULAR`` / ``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN`` / ``HOLE``) and refused together
with ``spherical=True`` (``S⌀`` / ``SR`` is not ``⌵``),
``square=True`` (``□`` is not ``⌵``), ``depth=True``
(``↧`` is not ``⌵``), ``controlled_radius=True``
(``CR`` is not ``⌵``) and ``counterbore=True``
(``⌴`` is not ``⌵``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CountersinkPlacement:
    """A countersink flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as countersink needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """CS — the letters ``as_text`` prints."""
        return 'CS'
