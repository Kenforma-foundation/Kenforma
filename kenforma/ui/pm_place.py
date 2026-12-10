"""
kenforma.ui.pm_place
====================
What a Mark-as-plus-minus gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.pm_emit` turns it into a
``plus_minus=`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#745 wrote ``PlusMinus`` on ``DeclaredDimension``
and the sheet inherit; #751 consumes that band
from OCC. The leftover Planner lock: Mark-as
chrome so a user can stamp the last size or
location with that band. Declare dimension still
writes the size without ``plus_minus=``. This
row authors the bilateral stamp the drawings
stack already letters. A plate stays live: any
named face that already carries a
``.dimension`` can take the band. ``basic=`` /
``reference=`` / ``maximum=`` / ``minimum=``
are refused — the kernel will not stack those
forms with a plus-minus band. The stamp is
refused when the last dimension already
carries ``plus_minus=`` / ``plus=`` /
``minus=``. Magnitude ≥ 0. A bool is refused.
Not a redo of #1217 hand toggle or #1203 FCF
basic. DualBrep / CADFS parked; Decision 9
held.
"""

from __future__ import annotations

from dataclasses import dataclass


#: #745 example bilateral band, millimetres.
DEFAULT_BAND = 0.1


def as_plus_minus(plus_minus) -> float:
    """Bilateral ``PlusMinus`` magnitude — millimetres, ≥ 0.

    A Quantity converts to millimetres. A bool is refused:
    ``True`` would silently become ``1.0``. A negative
    amount is refused; the ± sign is added at render time.
    """
    if isinstance(plus_minus, bool):
        raise ValueError(
            'Mark as plus-minus needs a magnitude ≥ 0 — not a flag.')
    if hasattr(plus_minus, 'to') and hasattr(plus_minus, 'magnitude'):
        number = float(plus_minus.to('millimeter').magnitude)
    else:
        try:
            number = float(plus_minus)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Mark as plus-minus needs a magnitude ≥ 0 — '
                'millimetres.') from exc
    if number < 0:
        raise ValueError(
            'A plus-minus band is a magnitude ≥ 0 — the ± '
            'sign is added at render time.')
    return number


@dataclass(frozen=True)
class PlusMinusPlacement:
    """A PlusMinus band the user asked to write on a dimension."""

    face: str
    plus_minus: float = DEFAULT_BAND

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as plus-minus needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'plus_minus', as_plus_minus(self.plus_minus))

    @property
    def label(self) -> str:
        """``±0.1`` — the bilateral stamp #745 letters."""
        return f'\u00b1{self.plus_minus:g}'
