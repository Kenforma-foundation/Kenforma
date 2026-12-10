"""
kenforma.ui.chf_place
=====================
What a Mark-as-chamfer gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.chf_emit` turns it into a
``chamfer=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#948 wrote named-face ``slope=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., chamfer=True)`` (#950 paints
the Y14.5 §4.5.16.1 ``× 45°`` note on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the note. The flag composes with the
furniture the kind already uses, and is refused on
anything that is not a linear size (``DIAMETER`` /
``DIAMETRAL`` / ``RADIAL`` / ``ANGULAR`` /
``ORDINATE`` / ``BASELINE`` / ``CHAIN`` / ``ORIGIN`` /
``HOLE``) and refused together with ``spherical=True``
(``S⌀`` / ``SR`` is not ``× 45°``), ``square=True``
(``□`` is not ``× 45°``), ``depth=True`` (``↧`` is not
``× 45°``), ``controlled_radius=True`` (``CR`` is not
``× 45°``), ``counterbore=True`` (``⌴`` is not ``× 45°``),
``countersink=True`` (``⌵`` is not ``× 45°``),
``spotface=True`` (``SF`` is not ``× 45°``),
``taper=True`` (``⌲`` is not ``× 45°``) and
``slope=True`` (``⌓`` is not ``× 45°``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChamferPlacement:
    """A 45° chamfer-note flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as chamfer needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """CH — the letters ``as_text`` prints."""
        return 'CH'
