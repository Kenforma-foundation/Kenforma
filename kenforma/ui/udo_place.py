"""
kenforma.ui.udo_place
=====================
What a Mark-as-unequally-disposed-offset gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.udo_emit` turns it into an
``unequally_disposed_offset=`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1074 wrote named-face ``unequally_disposed=True``
(glyph-only ``Ⓤ``). D7 #1082 already letters the
Y14.5 **amount after Ⓤ** when
``NamedFace.dimension(..., unequally_disposed_offset=)``
is set. Declare dimension still writes the size
without the amount. This chrome writes the leftover
offset. It is a note on ``LINEAR`` / ``RADIAL`` /
``DIAMETER`` / ``DIAMETRAL`` / ``ANGULAR``, not a
competing tolerance form. A location stack or a hole
callout is refused. The amount composes with a
glyph-only ``unequally_disposed=True`` — that is
the leftover after #1074 — and with the furniture
the kind already uses. It is refused when the last
dimension already carries ``unequally_disposed_offset=``.
Magnitude ≥ 0 (unilateral inside is ``Ⓤ 0``). A
bool is refused. Not a redo of #1074 bool-only.
Not a redo of #1148 Mark as limit. DualBrep / CADFS
parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


#: #1082 example amount after ``Ⓤ``, millimetres.
DEFAULT_OFFSET = 0.1


def as_offset(offset) -> float:
    """Y14.5 amount after ``Ⓤ`` — millimetres, magnitude ≥ 0.

    A Quantity converts to millimetres. A bool is refused:
    ``True`` would silently become ``1.0``. A negative
    amount is refused; unilateral inside is ``0``.
    """
    if isinstance(offset, bool):
        raise ValueError(
            'Mark as unequally disposed offset needs a '
            'magnitude ≥ 0 after Ⓤ — not a flag.')
    if hasattr(offset, 'to') and hasattr(offset, 'magnitude'):
        number = float(offset.to('millimeter').magnitude)
    else:
        try:
            number = float(offset)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Mark as unequally disposed offset needs a '
                'magnitude ≥ 0 after Ⓤ — millimetres.') from exc
    if number < 0:
        raise ValueError(
            'An unequally-disposed offset is the Y14.5 '
            'amount after Ⓤ — a magnitude ≥ 0.')
    return number


@dataclass(frozen=True)
class UnequallyDisposedOffsetPlacement:
    """A Y14.5 amount after Ⓤ the user asked to write."""

    face: str
    offset: float = DEFAULT_OFFSET

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as unequally disposed offset needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'offset', as_offset(self.offset))

    @property
    def label(self) -> str:
        """``Ⓤ 0.1`` — the leftover amount #1082 letters."""
        return f'\u24CA {self.offset:g}'
