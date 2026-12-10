"""
kenforma.ui.cfh_place
=====================
What a Mark-as-CF-hexagon gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.cfh_emit` turns it into a
``continuous_feature=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#977 wrote named-face ``continuous_feature=True`` from a
right-click so the #975 ``CF`` letters paint. The leftover:
drawings already paint the Y14.5 §2.7.5 **hexagonal
enclosure around CF** when ``continuous_feature=True``
(#1009; ``ROLE_CONTINUOUS_FEATURE``, pointed ends, 0.8 mm
pad along the letters / 0.4 mm pad above and below — the
same grammar as the #883 ``ST`` hexagon). #977 already
writes that same flag for the ``CF`` note. This row
authors the hexagon furniture — the flag is still
``continuous_feature=``, not a new author switch, and not
the ``CF`` letters alone. Declare dimension (#845) still
writes the size without the hexagon. The flag composes
with the furniture the kind already uses — including
``places=N``, ``equally_spaced=True``, ``typical=True``,
``between=True``, ``all_around=True``, ``all_over=True``,
``thru=True`` and ``chamfer=True`` — and is refused on a
location stack or a hole callout (``ORDINATE`` /
``BASELINE`` / ``CHAIN`` / ``ORIGIN`` / ``HOLE``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ContinuousFeatureHexagonPlacement:
    """A CF hexagon the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as CF hexagon needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """⬡ — the elongated hexagon #1009 paints around CF."""
        return '⬡'
