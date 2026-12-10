"""
kenforma.ui.thr_place
=====================
What a Mark-as-thru gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.thr_emit` turns it into a
``thru=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#952 wrote named-face ``chamfer=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., thru=True)`` (#955 paints
the Y14.5 hole-callout ``THRU`` note on the 3D overlay),
the examples write it by hand, and the menu had no row
that wrote that flag. Declare dimension (#845) still
writes the size without the note. The flag composes with
the furniture the kind already uses, and is refused on
anything that is not a diametral size (``LINEAR`` /
``RADIAL`` / ``ANGULAR`` / ``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN`` / ``HOLE``) and refused together
with ``spherical=True`` (``S⌀`` / ``SR`` is not ``THRU``),
``square=True`` (``□`` is not ``THRU``), ``depth=True``
(``↧`` is not ``THRU``), ``controlled_radius=True``
(``CR`` is not ``THRU``), ``counterbore=True``
(``⌴`` is not ``THRU``), ``countersink=True``
(``⌵`` is not ``THRU``), ``spotface=True``
(``SF`` is not ``THRU``), ``taper=True``
(``⌲`` is not ``THRU``), ``slope=True``
(``⌓`` is not ``THRU``) and ``chamfer=True``
(``× 45°`` is not ``THRU``). The flag is ``thru=``,
not ``Part.hole(..., through=True)``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThruPlacement:
    """A through-hole THRU flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as thru needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """THRU — the letters ``as_text`` prints."""
        return 'THRU'
