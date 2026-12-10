"""
kenforma.ui.ao_place
====================
What a Mark-as-all-over gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ao_emit` turns it into a
``all_over=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#989 wrote named-face ``all_around=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., all_over=True)`` (#991 paints
the Y14.5 §3.3.18 ``◎`` note on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the note. The flag composes with the
furniture the kind already uses — including
``places=N``, ``equally_spaced=True``, ``typical=True``,
``continuous_feature=True``, ``between=True``,
``all_around=True``, ``thru=True`` and ``chamfer=True``
— and is refused on a location stack or a hole callout
(``ORDINATE`` / ``BASELINE`` / ``CHAIN`` / ``ORIGIN`` /
``HOLE``). The flag is ``all_over=``. The 3D
overlay paints the double circle on the
leader elbow.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AllOverPlacement:
    """An all-over ◎ flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as all over needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """◎ — the glyph ``as_text`` prints on the overlay."""
        return '◎'
