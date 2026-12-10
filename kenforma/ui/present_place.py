"""
kenforma.ui.present_place
=========================
What a Place-PMI-here gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.present_emit` turns it into a
``part.named_face(...).present_at`` chain. The viewport is an
editor for the file, so this is the payload, not a second model.

#851 wrote named-face ``.set_color`` from a right-click. The leftover:
the kernel already records ``NamedFace.present_at`` on the latest
dimension or tolerance, the examples write it by hand, and the
menu had no row that wrote that call. View ▸ Presentation PMI
(#727) still only *shows* the derived layout.
"""

from __future__ import annotations

from dataclasses import dataclass


#: A readable first-slice offset when the run cannot derive one.
#: Matches ``TEXT_OFFSET_MM`` on each axis so the form is not zeros.
DEFAULT_TEXT = (10.0, 10.0, 10.0)


def default_text_point(part=None, face: str = '') -> tuple[float, float, float]:
    """The derived callout point, or :data:`DEFAULT_TEXT`.

    ``placement_for_faces`` is the same 10 mm in-plane (or radial)
    offset the 3D overlay already uses. A missing part, an unknown
    face, or a surface the predictor cannot frame keeps the
    constant rather than inventing a second layout.
    """
    ident = (face or '').strip()
    if part is None or not ident:
        return DEFAULT_TEXT
    try:
        from kenforma.geometry.presentation import placement_for_faces
        placement = placement_for_faces(part, (ident,))
    except Exception:
        return DEFAULT_TEXT
    point = getattr(placement, 'text_point', None) if placement else None
    if point is None:
        return DEFAULT_TEXT
    try:
        x, y, z = point
        return (float(x), float(y), float(z))
    except (TypeError, ValueError):
        return DEFAULT_TEXT


@dataclass(frozen=True)
class PresentPlacement:
    """An author text-point the user asked to write on a named face."""

    face: str
    x: float = DEFAULT_TEXT[0]
    y: float = DEFAULT_TEXT[1]
    z: float = DEFAULT_TEXT[2]

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Place PMI here needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'x', _coord(self.x, 'X'))
        object.__setattr__(self, 'y', _coord(self.y, 'Y'))
        object.__setattr__(self, 'z', _coord(self.z, 'Z'))

    @property
    def text_point(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


def _coord(value, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f'Place PMI here {name} must be a finite number (mm).'
        ) from exc
    if number != number or number in (float('inf'), float('-inf')):
        raise ValueError(
            f'Place PMI here {name} must be a finite number (mm).')
    return number
