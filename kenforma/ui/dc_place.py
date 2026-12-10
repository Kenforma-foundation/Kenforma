"""
kenforma.ui.dc_place
====================
What a Mark-as-double-circle gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dc_emit` turns it into a
``all_over=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1003 wrote named-face ``all_around=True`` from a
right-click so the #998 leader-elbow circle paints.
The leftover: drawings already paint the
Y14.5 §3.3.18 **double circle on the leader elbow** when
``all_over=True`` (#1001; ``ROLE_LEADER_ELBOW_DOUBLE``,
3.2 mm outer / 1.8 mm inner, 6 mm land). #996 already writes
that same flag for the ``◎`` note. This row authors
the double-circle furniture — the flag is still
``all_over=``, not a new author switch, and not
the single leader-elbow circle. Declare dimension (#845)
still writes the size without the double circle. The flag
composes with the furniture the kind already uses —
including ``places=N``, ``equally_spaced=True``,
``typical=True``, ``continuous_feature=True``,
``between=True``, ``all_around=True``, ``thru=True``
and ``chamfer=True`` — and is refused on a location
stack or a hole callout (``ORDINATE`` / ``BASELINE``
/ ``CHAIN`` / ``ORIGIN`` / ``HOLE``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DoubleCirclePlacement:
    """A leader-elbow ⊚ double circle the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as double-circle needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """⊚ — the concentric pair #1001 paints on the leader land."""
        return '⊚'
