"""
kenforma.ui.apm_place
=====================
What a Mark-as-asymmetric-plus/minus gesture asked for,
as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.apm_emit` turns it into ``plus=``
/ ``minus=`` keywords on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#745 wrote ``PlusMinus`` on ``DeclaredDimension``
and the sheet inherit; #751 consumes that band
from OCC. #1225 authors the bilateral
``plus_minus=`` stamp. The leftover Planner
lock: Mark-as chrome so a user can stamp the
last size or location with the asymmetric
``plus=`` / ``minus=`` form the kernel already
accepts. Declare dimension still writes the
size without a band. This row authors the
asymmetric stamp the drawings stack already
letters. A plate stays live: any named face
that already carries a ``.dimension`` can take
the band. ``basic=`` / ``reference=`` /
``maximum=`` / ``minimum=`` are refused — the
kernel will not stack those forms with a
plus-minus band. The stamp is refused when
the last dimension already carries
``plus_minus=`` / ``plus=`` / ``minus=``.
Magnitudes ≥ 0. A bool is refused. Not a
redo of #1225 plus-minus, #1217 hand toggle,
or #1203 FCF basic. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


#: #745 example asymmetric band, millimetres.
DEFAULT_PLUS = 0.1
DEFAULT_MINUS = 0.05


def as_band(value, *, role: str) -> float:
    """Asymmetric ``PlusMinus`` magnitude — millimetres, ≥ 0.

    A Quantity converts to millimetres. A bool is refused:
    ``True`` would silently become ``1.0``. A negative
    amount is refused; the sign is added at render time.
    """
    if isinstance(value, bool):
        raise ValueError(
            f'Mark as asymmetric plus/minus needs a {role} '
            'magnitude ≥ 0 — not a flag.')
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        number = float(value.to('millimeter').magnitude)
    else:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f'Mark as asymmetric plus/minus needs a {role} '
                'magnitude ≥ 0 — millimetres.') from exc
    if number < 0:
        raise ValueError(
            'plus= / minus= are magnitudes ≥ 0 — the sign '
            'is added at render time.')
    return number


@dataclass(frozen=True)
class AsymPlusMinusPlacement:
    """An asymmetric PlusMinus band the user asked to write."""

    face: str
    plus: float = DEFAULT_PLUS
    minus: float = DEFAULT_MINUS

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as asymmetric plus/minus needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'plus', as_band(self.plus, role='plus'))
        object.__setattr__(self, 'minus', as_band(self.minus, role='minus'))

    @property
    def label(self) -> str:
        """``+0.1 / -0.05`` — the asymmetric stamp #745 letters."""
        return f'+{self.plus:g} / -{self.minus:g}'
