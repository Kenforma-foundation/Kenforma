"""
kenforma.ui.tp_place
====================
What a Mark-as-taper gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.tp_emit` turns it into a
``taper=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#934 wrote named-face ``spotface=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., taper=True)`` (#937 paints
the Y14.5 §2.13 ``⌲`` prefix on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the prefix. The flag composes with the
furniture the kind already uses, and is refused on
anything that is not a diametral size (``LINEAR`` /
``RADIAL`` / ``ANGULAR`` / ``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN`` / ``HOLE``) and refused together
with ``spherical=True`` (``S⌀`` / ``SR`` is not ``⌲``),
``square=True`` (``□`` is not ``⌲``), ``depth=True``
(``↧`` is not ``⌲``), ``controlled_radius=True``
(``CR`` is not ``⌲``), ``counterbore=True``
(``⌴`` is not ``⌲``), ``countersink=True``
(``⌵`` is not ``⌲``) and ``spotface=True``
(``SF`` is not ``⌲``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TaperPlacement:
    """A conical-taper flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as taper needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """TP — the letters ``as_text`` prints."""
        return 'TP'
