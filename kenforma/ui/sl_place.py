"""
kenforma.ui.sl_place
====================
What a Mark-as-MAX/MIN gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.sl_emit` turns it into a
``maximum=True`` or ``minimum=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#870 wrote named-face ``not_to_scale=True`` from a
right-click. The leftover: the kernel already records
``NamedFace.dimension(..., maximum=True)`` /
``minimum=True`` (#869 letters MAX / MIN on the 3D
overlay; Y14.5 §5.5), the examples write it by hand, and
the menu had no row that wrote that flag. Declare
dimension (#845) still writes the size / location
without the single-limit suffix.
"""

from __future__ import annotations

from dataclasses import dataclass


#: Kernel keywords. The overlay letters MAX / MIN from these.
KINDS = ('maximum', 'minimum')

#: What the dialog and the status bar show.
KIND_LABELS = {
    'maximum': 'MAX',
    'minimum': 'MIN',
}

#: Dialog letters and kernel names both land on a keyword.
KIND_ALIASES = {
    'maximum': 'maximum',
    'minimum': 'minimum',
    'max': 'maximum',
    'min': 'minimum',
}


@dataclass(frozen=True)
class SingleLimitPlacement:
    """A single-limit flag the user asked to write on a named face."""

    face: str
    kind: str = 'maximum'

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as MAX / MIN needs a named face.')
        object.__setattr__(self, 'face', face)
        kind = KIND_ALIASES.get((self.kind or '').strip().lower(), '')
        if kind not in KINDS:
            raise ValueError(
                'Mark as MAX / MIN needs maximum or minimum — '
                'Y14.5 §5.5 letters one suffix.')
        object.__setattr__(self, 'kind', kind)

    @property
    def label(self) -> str:
        """MAX or MIN — the letters the overlay paints."""
        return KIND_LABELS[self.kind]
