"""
kenforma.ui.fudo_place
======================
What a Mark-as-FCF-unequally-disposed-offset gesture
asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.fudo_emit` turns it into an
``unequally_disposed_offset=`` keyword on the last
``part.named_face(...).tolerance`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1154 wrote named-face ``unequally_disposed_offset=``
on a size or angle so D7 #1082 can letter the amount
after Ⓤ. #1160 wrote the FCF/tolerance bool
(``unequally_disposed=True`` on ``NamedFace.tolerance``).
D7 FCF-cell amount already ships (#1161). This chrome
writes the leftover amount on the last tolerance.
Declare tolerance still writes the frame without the
amount. The amount composes with a glyph-only
``unequally_disposed=True`` — that is the leftover
after #1160 — and with the furniture the call already
uses. It is refused when the face has no tolerance
yet, or when the last tolerance already carries
``unequally_disposed_offset=``. Magnitude ≥ 0
(unilateral inside is ``Ⓤ 0``). A bool is refused.
Not a redo of #1154 dimension offset, #1160 FCF bool,
or #1161 FCF-cell amount. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


#: #1161 example amount after FCF ``Ⓤ``, millimetres.
DEFAULT_OFFSET = 0.1


def as_offset(offset) -> float:
    """Y14.5 amount after FCF ``Ⓤ`` — millimetres, magnitude ≥ 0.

    A Quantity converts to millimetres. A bool is refused:
    ``True`` would silently become ``1.0``. A negative
    amount is refused; unilateral inside is ``0``.
    """
    if isinstance(offset, bool):
        raise ValueError(
            'Mark as FCF unequally disposed offset needs a '
            'magnitude ≥ 0 after Ⓤ — not a flag.')
    if hasattr(offset, 'to') and hasattr(offset, 'magnitude'):
        number = float(offset.to('millimeter').magnitude)
    else:
        try:
            number = float(offset)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Mark as FCF unequally disposed offset needs a '
                'magnitude ≥ 0 after Ⓤ — millimetres.') from exc
    if number < 0:
        raise ValueError(
            'An FCF unequally-disposed offset is the Y14.5 '
            'amount after Ⓤ — a magnitude ≥ 0.')
    return number


@dataclass(frozen=True)
class FcfUnequallyDisposedOffsetPlacement:
    """A Y14.5 FCF/tolerance amount after Ⓤ the user asked to write."""

    face: str
    offset: float = DEFAULT_OFFSET

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as FCF unequally disposed offset needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'offset', as_offset(self.offset))

    @property
    def label(self) -> str:
        """``Ⓤ 0.1`` — the leftover amount #1161 letters in the FCF cell."""
        return f'\u24CA {self.offset:g}'
