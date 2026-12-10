"""
kenforma.ui.nx_place
====================
What a Mark-as-nX gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.nx_emit` turns it into a
``places=N`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#875 wrote named-face ``maximum=True`` / ``minimum=True``
from a right-click. The leftover: the kernel already
records ``NamedFace.dimension(..., places=N)`` (#876
letters ``NX`` on the 3D overlay; Y14.5 §1.8.13), the
examples write it by hand, and the menu had no row that
wrote that count. Declare dimension (#845) still writes
the size / location without the prefix. The count
composes with the other furniture rather than refusing
it — ``4X 5.000 MAX`` and ``4X 5.000 ±0.100`` are legal.
"""

from __future__ import annotations

from dataclasses import dataclass


#: Smallest count Y14.5 §1.8.13 will letter. ``1X`` is not repetitive.
MIN_PLACES = 2


def as_places(places) -> int:
    """Y14.5 §1.8.13 count — an integer of two or more.

    A bool is refused: ``True`` would silently become ``1``
    because ``bool`` is an ``int``. A Quantity / float is
    refused; the count is not a size.
    """
    if isinstance(places, bool) or not isinstance(places, int):
        raise ValueError(
            'Mark as nX needs an integer count of two or more — '
            'Y14.5 §1.8.13 letters nX, not a size.')
    if places < MIN_PLACES:
        raise ValueError(
            'A repetitive dimension needs two or more places — '
            'Y14.5 §1.8.13 letters nX; 1X is not repetitive.')
    return places


@dataclass(frozen=True)
class NxPlacement:
    """A repetitive-feature count the user asked to write on a named face."""

    face: str
    places: int = MIN_PLACES

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as nX needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'places', as_places(self.places))

    @property
    def label(self) -> str:
        """``4X`` — the prefix the overlay paints."""
        return f'{self.places}X'
