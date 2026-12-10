"""
kenforma.ui.st_place
====================
What a Mark-as-ST gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.st_emit` turns it into a
``statistical=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#880 wrote named-face ``places=N`` from a right-click.
The leftover: the kernel already records
``NamedFace.dimension(..., statistical=True)`` (#883
letters ``ST`` on the 3D overlay; Y14.5 §2.17), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size / location without the suffix. The mark needs
a plus-minus band and composes with ``places=``,
``limit=True``, and ``not_to_scale=True``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StatisticalPlacement:
    """A statistical-tolerancing flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as ST needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """ST — the letters the overlay paints."""
        return 'ST'
