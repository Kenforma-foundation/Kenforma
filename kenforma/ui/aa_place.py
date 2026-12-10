"""
kenforma.ui.aa_place
====================
What a Mark-as-all-around gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.aa_emit` turns it into a
``all_around=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#983 wrote named-face ``between=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., all_around=True)`` (#985 paints
the Y14.5 §3.3.17 ``↻`` note on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the note. The flag composes with the
furniture the kind already uses — including
``places=N``, ``equally_spaced=True``, ``typical=True``,
``continuous_feature=True``, ``between=True``,
``thru=True`` and ``chamfer=True`` — and is refused on a
location stack or a hole callout (``ORDINATE`` /
``BASELINE`` / ``CHAIN`` / ``ORIGIN`` / ``HOLE``). The
flag is ``all_around=``. The 3D overlay
paints the circle on the leader elbow;
the all-over double circle (Y14.5 §3.3.18)
sits beside this single circle when
``all_over=True``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AllAroundPlacement:
    """An all-around ↻ flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as all around needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """↻ — the glyph ``as_text`` prints on the overlay."""
        return '↻'
