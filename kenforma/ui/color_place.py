"""
kenforma.ui.color_place
=======================
What a Paint-this-face gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.color_emit` turns it into a
``part.named_face(...).set_color`` insertion. The viewport is an
editor for the file, so this is the payload, not a second model.

#845 wrote named-face ``.dimension`` from a right-click. The leftover:
the kernel already records ``NamedFace.set_color`` on a handle, STEP
CAF writes ``COLOUR_RGB``, and the menu had no row that wrote that
call. View tints (#796) stay QSettings chrome; this writes the file.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.geometry.face import coerce_face_rgb


#: A visible mid blue — not a View-tint default, not black.
DEFAULT_HEX = '#3366cc'


def normalize_hex(color) -> str:
    """A ``#rrggbb`` spelling, or raise.

    Accepts a 6-digit hex string (with or without ``#``), a
    ``kenforma.color.Color``, or an ``(r, g, b)`` triple in
    ``[0, 1]``. The kernel's ``coerce_face_rgb`` is the one
    coercion; this only chooses the hex the file will show.
    """
    text = str(color or '').strip()
    if text.startswith('#') and len(text) == 7:
        try:
            rgb = coerce_face_rgb(text)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Paint this face needs a 6-digit hex colour.') from exc
        return rgb_to_hex(rgb)
    if len(text) == 6 and all(ch in '0123456789abcdefABCDEF' for ch in text):
        return normalize_hex(f'#{text}')
    try:
        return rgb_to_hex(coerce_face_rgb(color))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            'Paint this face needs a 6-digit hex colour.') from exc


def rgb_to_hex(rgb) -> str:
    """``(r, g, b)`` in ``[0, 1]`` → ``#rrggbb``."""
    channels = tuple(float(channel) for channel in rgb)
    if len(channels) != 3:
        raise ValueError('Paint this face needs three colour channels.')
    return '#{:02x}{:02x}{:02x}'.format(
        *(max(0, min(255, int(round(value * 255.0)))) for value in channels))


@dataclass(frozen=True)
class ColorPlacement:
    """A STEP-CAF colour the user asked to write on a named face."""

    face: str
    hex: str = DEFAULT_HEX

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Paint this face needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'hex', normalize_hex(self.hex))

    @property
    def rgb(self) -> tuple[float, float, float]:
        return coerce_face_rgb(self.hex)
