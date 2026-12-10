"""
kenforma.ui.cf_place
====================
What a Mark-as-CF gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.cf_emit` turns it into a
``continuous_feature=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#971 wrote named-face ``equally_spaced=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., continuous_feature=True)`` (#975 paints
the Y14.5 §2.7.5 ``CF`` note on the 3D overlay), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size without the note. The flag composes with the
furniture the kind already uses — including
``places=N``, ``equally_spaced=True``, ``typical=True``,
``thru=True`` and ``chamfer=True`` — and is refused on a
location stack or a hole callout (``ORDINATE`` /
``BASELINE`` / ``CHAIN`` / ``ORIGIN`` / ``HOLE``). The
flag is ``continuous_feature=``, not a second
``places=`` count.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ContinuousFeaturePlacement:
    """A continuous-feature CF flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as CF needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """CF — the letters ``as_text`` prints."""
        return 'CF'
