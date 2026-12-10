"""
kenforma.ui.nts_place
=====================
What a Mark-as-not-to-scale gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.nts_emit` turns it into a
``not_to_scale=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#863 wrote named-face ``part.rename_face`` from a right-click.
The leftover: the kernel already records
``NamedFace.dimension(..., not_to_scale=True)`` (#864
underlines it on the 3D overlay; Y14.5 §1.7.12), the
examples write it by hand, and the menu had no row that
wrote that flag. Declare dimension (#845) still writes
the size / location without the underline.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NtsPlacement:
    """A not-to-scale flag the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as not to scale needs a named face.')
        object.__setattr__(self, 'face', face)
