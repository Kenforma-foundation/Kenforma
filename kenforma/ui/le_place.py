"""
kenforma.ui.le_place
====================
What a Mark-as-leader-elbow gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.le_emit` turns it into a
``all_around=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#996 wrote named-face ``all_over=True`` from a
right-click. The leftover: drawings already paint the
Y14.5 §3.3.17 **circle on the leader elbow** when
``all_around=True`` (#998; ``ROLE_LEADER_ELBOW``,
3.2 mm open circle, 6 mm land). #989 already writes
that same flag for the ``↻`` note. This row authors
the circle furniture — the flag is still
``all_around=``, not a new author switch, and not
the all-over double circle. Declare dimension (#845)
still writes the size without the circle. The flag
composes with the furniture the kind already uses —
including ``places=N``, ``equally_spaced=True``,
``typical=True``, ``continuous_feature=True``,
``between=True``, ``all_over=True``, ``thru=True``
and ``chamfer=True`` — and is refused on a location
stack or a hole callout (``ORDINATE`` / ``BASELINE``
/ ``CHAIN`` / ``ORIGIN`` / ``HOLE``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LeaderElbowPlacement:
    """A leader-elbow ○ circle the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as leader-elbow needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """○ — the open circle #998 paints on the leader land."""
        return '○'
