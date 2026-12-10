"""
kenforma.ui.cfc_place
=====================
What a Mark-as-composite-FCF gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.cfc_emit` turns it into ``composite=`` /
``composite_datums=`` keywords on the last
``part.named_face(...).tolerance`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#839 wrote named-face ``.tolerance`` from a right-click so
the #765 single-row feature-control frame paints. The
leftover: drawings already paint the Y14.5 **composite /
stacked feature-control frame** when ``composite=`` is
set (#1029; two segments under one characteristic, the
lower the tighter zone, optional ``composite_datums=``).
Declare tolerance still writes the upper segment alone.
This row authors the lower segment — a tighter
``ToleranceZone`` and an optional shorter datum frame.
The face must already carry a tolerance. A looser lower
zone is refused (the same rule #1029's
``CompositeFrame`` already enforces).
``composite_datums=`` without ``composite=`` is refused
on the kernel; this chrome always writes the zone.
The keywords compose with the furniture the call
already uses — ``datums=``, ``present_at``, a datum
target on the same face, and the rest — and are
refused when the face has no tolerance yet, or when
the last tolerance already carries ``composite=``.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.ui.tolerance_place import _validate_datums


def as_composite_zone(zone) -> float:
    """Lower-segment zone value in millimetres — the tighter control.

    A bool is refused: ``True`` would silently become ``1.0``.
    Zero and negatives are refused — a zone is a size.
    """
    if isinstance(zone, bool) or not isinstance(zone, (int, float)):
        raise ValueError(
            'Composite zone must be a number of millimetres, '
            f'got {zone!r}.')
    if zone <= 0:
        raise ValueError(
            f'Composite zone must be positive, got {zone}. '
            'The lower segment is the tighter Y14.5 control.')
    return float(zone)


@dataclass(frozen=True)
class CompositeFcfPlacement:
    """A Y14.5 composite lower segment the user asked to write."""

    face: str
    zone: float
    diametral: bool = False
    datums: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as composite FCF needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'zone', as_composite_zone(self.zone))
        object.__setattr__(self, 'diametral', bool(self.diametral))
        object.__setattr__(self, 'datums', _validate_datums(self.datums))

    @property
    def label(self) -> str:
        """``// 0.100`` or ``// ⌀0.100 A`` — the lower-segment summary."""
        body = f'{self.zone:.3f}'
        if self.diametral:
            body = f'\u2300{body}'
        if not self.datums:
            return f'// {body}'
        letters = ' '.join(self.datums)
        return f'// {body} {letters}'
