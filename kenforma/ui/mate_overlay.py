"""
kenforma.ui.mate_overlay
========================
Viewport chrome for a ``mate_distance`` gap.

#658 already rewrites a named distance mate by dragging. This is the
missing picture: a dimension line between the two faces, labelled with
the gap the file states. The viewport is still an editor for the file
— the overlay invents no second model and writes nothing.

No Qt. The sketch overlay projects the marks; this module only
decides *what* to draw. Face-face OFFSET / DISTANCE mates only.
Coincident, concentric, angle, and the rest have no single length a
line could mean. Axis entities are skipped the same way.

A selected (or the only) distance mate is emphasised. Two or more
without a selection stay drawn, none emphasised — guessing which gap
the author is looking at is the overlay's job no more than the
drag's.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.mate_drag import (
    default_draggable_mate, distance_mates, mate_distance_mm,
)

_MM_PER_INCH = 25.4
_MM_PER_CM = 10.0
_MM_PER_M = 1000.0
_ZERO = 1e-12


@dataclass(frozen=True)
class MateDistanceMark:
    """One drawable distance-mate gap, in SI metres.

    ``point_a`` / ``point_b`` are the two faces' world points — the
    same numbers the residual reads. ``label`` is the file gap, in
    the assembly's length unit, so a drag and the overlay agree.
    """

    name: str
    label: str
    face_a: str
    face_b: str
    point_a: tuple[float, float, float]
    point_b: tuple[float, float, float]
    selected: bool = False


def format_gap(distance_mm: float, unit: str = 'mm') -> str:
    """Format a gap in the active length unit (``in``, ``mm``, ``cm``, or ``m``)."""
    u = (unit or 'mm').strip().lower()
    val = float(distance_mm)
    if u in ('inch', 'in', 'inches'):
        return f'{format_magnitude(val / _MM_PER_INCH)} in'
    if u in ('cm', 'centimeter', 'centimeters', 'centimetre', 'centimetres'):
        return f'{format_magnitude(val / _MM_PER_CM)} cm'
    if u in ('m', 'meter', 'meters', 'metre', 'metres'):
        return f'{format_magnitude(val / _MM_PER_M)} m'
    return f'{format_magnitude(val)} mm'


def _unit_name_from_length(length) -> str:
    """Normalise a Pint unit, UnitSystem.length, or string to ``inch``/``mm``/``cm``/``m``."""
    if length is None:
        return 'mm'
    text = str(getattr(length, 'name', '') or length).strip().lower()
    if text in ('in', 'inch', 'inches') or 'inch' in text:
        return 'inch'
    if text in ('mm', 'millimeter', 'millimeters', 'millimetre', 'millimetres') or 'millimet' in text:
        return 'mm'
    if text in ('cm', 'centimeter', 'centimeters', 'centimetre', 'centimetres') or 'centimet' in text:
        return 'cm'
    if text in ('m', 'meter', 'meters', 'metre', 'metres'):
        return 'm'
    return 'mm'


def length_unit_name(assembly) -> str:
    """Return ``inch``, ``mm``, ``cm``, or ``m`` from ``assembly``'s UnitSystem, else ``mm``."""
    if assembly is None:
        return 'mm'
    units = getattr(assembly, 'units', None)
    if units is None:
        units = getattr(assembly, '_units', None)
    if units is None and hasattr(assembly, 'length'):
        units = assembly
    length = getattr(units, 'length', None)
    return _unit_name_from_length(length)


def _as_xyz(value) -> Optional[tuple[float, float, float]]:
    """A 3-tuple of floats, or None when the entity has no point."""
    if value is None:
        return None
    try:
        coords = tuple(float(c) for c in value)
    except (TypeError, ValueError):
        return None
    if len(coords) != 3:
        return None
    return coords


def _face_label(entity) -> str:
    """``plate.+Z`` — instance and face, or whichever side exists."""
    inst = getattr(entity, 'instance', None)
    inst_name = str(getattr(inst, 'name', '') or '')
    face_name = str(getattr(entity, 'name', '') or '')
    if inst_name and face_name:
        return f'{inst_name}.{face_name}'
    return face_name or inst_name


def _face_points(mate) -> Optional[tuple[tuple, tuple, str, str]]:
    """World points and labels for a face-face mate, or None."""
    entity_a = getattr(mate, 'entity_a', None)
    entity_b = getattr(mate, 'entity_b', None)
    point_a = _as_xyz(getattr(entity_a, 'point_world', None))
    point_b = _as_xyz(getattr(entity_b, 'point_world', None))
    if point_a is None or point_b is None:
        return None
    return (point_a, point_b, _face_label(entity_a), _face_label(entity_b))


def mark_from_mate(mate, *, unit: str = 'mm',
                   selected: bool = False) -> Optional[MateDistanceMark]:
    """One mark, or None when the mate has no drawable face-face gap."""
    gap_mm = mate_distance_mm(mate)
    points = _face_points(mate)
    if gap_mm is None or points is None:
        return None
    point_a, point_b, face_a, face_b = points
    name = str(getattr(mate, 'name', '') or '')
    return MateDistanceMark(
        name=name,
        label=format_gap(gap_mm, unit=unit),
        face_a=face_a,
        face_b=face_b,
        point_a=point_a,
        point_b=point_b,
        selected=bool(selected) and bool(name),
    )


def emphasized_name(assembly, selected_name: str = '') -> str:
    """The mate the overlay should light up, or ''."""
    return default_draggable_mate(assembly, selected_name)


def distance_marks(assembly, selected_name: str = '') -> tuple[MateDistanceMark, ...]:
    """Drawable marks for every face-face distance mate, tree order.

    ``selected_name`` wins. Otherwise the only named distance mate is
    emphasised — the same default the drag uses. Two or more without
    a selection stay drawn and unemphasised.
    """
    if assembly is None:
        return ()
    unit = length_unit_name(assembly)
    lit = emphasized_name(assembly, selected_name)
    marks = []
    for mate in distance_mates(assembly):
        mark = mark_from_mate(mate, unit=unit, selected=False)
        if mark is None:
            continue
        if lit and mark.name == lit:
            mark = replace(mark, selected=True)
        marks.append(mark)
    return tuple(marks)


def span_length_m(mark: MateDistanceMark) -> float:
    """World-space length of the drawn line, metres."""
    dx = mark.point_b[0] - mark.point_a[0]
    dy = mark.point_b[1] - mark.point_a[1]
    dz = mark.point_b[2] - mark.point_a[2]
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def midpoint(mark: MateDistanceMark) -> tuple[float, float, float]:
    """Label sits here — halfway between the two face points."""
    return (
        0.5 * (mark.point_a[0] + mark.point_b[0]),
        0.5 * (mark.point_a[1] + mark.point_b[1]),
        0.5 * (mark.point_a[2] + mark.point_b[2]),
    )


def is_degenerate(mark: MateDistanceMark) -> bool:
    """True when the two face points coincide — label only, no line."""
    return span_length_m(mark) <= _ZERO


__all__ = [
    'MateDistanceMark',
    'distance_marks',
    'emphasized_name',
    'format_gap',
    'is_degenerate',
    'length_unit_name',
    'mark_from_mate',
    'midpoint',
    'span_length_m',
]
