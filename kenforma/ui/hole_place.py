"""
kenforma.ui.hole_place
======================
What a Place-hole gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these; :mod:`kenforma.ui.hole_emit`
turns it into a ``part.hole(...)`` insertion. ``hand`` is the Kernel
Wave 192 thread-hand param (``'right'`` / ``'left'``, default right).
The viewport is an editor for the file, so this is the payload, not a
second model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text


HOLE_KINDS = ('simple', 'tapped', 'counterbore', 'countersink')
#: Shipped ``Part.hole`` slot kinds. Place offers these; circular
#: EDIT does not convert to them.
SLOT_HOLE_KINDS = ('slot', 'counterbore_slot', 'countersink_slot')
PLACE_HOLE_KINDS = HOLE_KINDS + SLOT_HOLE_KINDS

#: Kernel Wave 192 thread hand. Default is right; ``lh`` is the
#: drawings alias. ``left_handed=True`` is the boolean form.
THREAD_HANDS = ('right', 'left')
_LEFT_HAND_TOKENS = frozenset({'left', 'lh'})
_RIGHT_HAND_TOKENS = frozenset({'right', 'rh'})


def normalize_thread_hand(value=None, *, left_handed=None) -> str:
    """``'right'`` or ``'left'``. Kernel default is right.

    Accepts the feature param ``hand='right'|'left'`` (and ``lh`` /
    ``rh``), the ``thread_hand`` stamp drawings already read, and
    the boolean ``left_handed=True`` alias. Unknown tokens raise
    ``ValueError`` so Place / Edit refuse rather than guess.
    """
    if value is True:
        return 'left'
    if value is False:
        return 'right'
    if value is not None and str(value).strip() != '':
        token = str(value).strip().lower()
        if token in _LEFT_HAND_TOKENS:
            return 'left'
        if token in _RIGHT_HAND_TOKENS:
            return 'right'
        raise ValueError(
            f"Unknown thread hand {value!r}. Use {', '.join(THREAD_HANDS)}."
        )
    if left_handed is True:
        return 'left'
    return 'right'


def is_slot_kind(kind) -> bool:
    """True for the three shipped Hole Wizard slot kinds."""
    return str(kind or '').strip().lower() in SLOT_HOLE_KINDS


def slot_axis_uv(angle_deg: float = 0.0) -> tuple[float, float]:
    """Unit vector of the slot axis in the face UV frame (plane +X)."""
    rad = math.radians(float(angle_deg or 0.0))
    return (math.cos(rad), math.sin(rad))


def overall_slot_length(centre_spacing: float, bore_diameter: float) -> float:
    """Stadium overall length: centre-to-centre plus bore diameter."""
    return float(centre_spacing) + float(bore_diameter)


def parse_finite_number(text) -> Optional[float]:
    """A finite float from a typed field, or None when the text is not one."""
    raw = normalize_numeric_text(text)
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def parse_finite_error(text) -> Optional[str]:
    """Exact decimal-comma hint, else None (empty, a number, or generic)."""
    return decimal_comma_hint(text)


#: International inch, metres. Chart rows store linear fields in inches.
_INCH_TO_METRE = 0.0254
#: Hole Wizard display spellings → magnitudes per SI metre.
#: Unknown tokens are refused rather than silently treated as millimetres.
_DISPLAY_PER_METRE = {
    'mm': 1000.0,
    'cm': 100.0,
    'm': 1.0,
    'inch': 1.0 / _INCH_TO_METRE,
    'in': 1.0 / _INCH_TO_METRE,
    'ft': 1.0 / 0.3048,
}


def _chart_inches_to_display(inches: float, unit: str) -> Optional[float]:
    """Chart inch length as a magnitude in ``unit``.

    The chart is a physical length in inches. Convert through SI so
    ``cm`` / ``m`` / ``ft`` are real document units, not millimetres
    relabelled as centimetres or inches relabelled as feet. Unknown
    spellings return ``None`` — this UI does not invent a scale.
    """
    per_metre = _DISPLAY_PER_METRE.get(str(unit or '').strip())
    if per_metre is None:
        return None
    metres = float(inches) * _INCH_TO_METRE
    value = metres * per_metre
    if not math.isfinite(value):
        return None
    return value


def slot_bore_diameter(kind: str, size: str, *, unit: str = 'mm',
                       fit: Optional[str] = None) -> Optional[float]:
    """Bore diameter in ``unit``, from the chart or a custom number."""
    custom = parse_finite_number(size)
    if custom is not None and custom > 0.0:
        # A typed magnitude is already in the display unit. Headed
        # slots still need a chart size — do not draw a fake stadium.
        if str(kind or '').strip().lower() in (
                'counterbore_slot', 'countersink_slot'):
            return None
        return custom
    try:
        from kenforma.hole import hole_spec
        row = hole_spec(str(size), kind=str(kind or 'slot'), fit=fit)
    except (TypeError, ValueError):
        return None
    return _chart_inches_to_display(float(row.bore_dia), unit)


@dataclass(frozen=True)
class HolePlacement:
    """A hole the user asked to write on a named planar face."""

    face:    str
    kind:    str = 'simple'
    size:    str = 'M8'
    through: bool = True
    depth:   Optional[float] = None   # input-unit magnitude; None if through
    thread:  Optional[str] = None
    hand:    str = 'right'
    center:  tuple[float, float] = (0.0, 0.0)
    name:    str = ''          # blank → kernel auto-name
    fit:     Optional[str] = None
    standard: str = ''
    points:  tuple = ()        # extra centres; empty means ``center`` only
    length:  Optional[float] = None  # slot centre-to-centre; input units
    angle:   Optional[float] = None  # slot axis, degrees from plane +X
    unit:    str = ''          # unit the length magnitudes are in; blank = document

    def __post_init__(self) -> None:
        kind = (self.kind or 'simple').strip().lower()
        offered = PLACE_HOLE_KINDS
        if kind not in offered:
            raise ValueError(
                f"Unknown hole kind {kind!r}. Use {', '.join(offered)}."
            )
        object.__setattr__(self, 'kind', kind)
        object.__setattr__(self, 'hand', normalize_thread_hand(self.hand))
        if not (self.face or '').strip():
            raise ValueError('Place hole needs a named planar face.')
        points = tuple(self.points or ())
        object.__setattr__(self, 'points', points)
        object.__setattr__(self, 'center', _finite_uv(self.center, 'center'))
        cleaned = tuple(_finite_uv(pt, 'point') for pt in points)
        object.__setattr__(self, 'points', cleaned)
        length = self.length
        angle = self.angle
        if length is not None:
            if not is_slot_kind(kind):
                raise ValueError(
                    'length is only valid for slot kinds '
                    f"({', '.join(SLOT_HOLE_KINDS)})."
                )
            if not math.isfinite(float(length)) or float(length) <= 0.0:
                raise ValueError(
                    'Slot length must be a positive centre-to-centre spacing.'
                )
            object.__setattr__(self, 'length', float(length))
        if angle is not None:
            if not is_slot_kind(kind):
                raise ValueError(
                    'angle is only valid for slot kinds '
                    f"({', '.join(SLOT_HOLE_KINDS)})."
                )
            if not math.isfinite(float(angle)):
                raise ValueError('Slot angle must be a finite number of degrees.')
            object.__setattr__(self, 'angle', float(angle))
        if self.depth is not None:
            depth = float(self.depth)
            if not math.isfinite(depth) or depth <= 0.0:
                raise ValueError('Blind hole depth must be a positive length.')
            object.__setattr__(self, 'depth', depth)


def _finite_uv(pair, what: str) -> tuple[float, float]:
    try:
        u, v = float(pair[0]), float(pair[1])
    except (TypeError, ValueError, IndexError):
        raise ValueError(f'{what} must be two finite face coordinates.') from None
    if not (math.isfinite(u) and math.isfinite(v)):
        raise ValueError(f'{what} must be two finite face coordinates.')
    return (u, v)


def wizard_hit(payload, *, last_pick=None, frame=None):
    """A viewport face click as the wizard's pick-session hit.

    The world point travels on the payload (``point``). A later
    ``faceSelected`` for the same face, with no point, is not that
    click: the stashed pick is not reused. An edge is taken from the
    stash only when the point is this same click. No plane frame
    leaves ``uv`` unset so the filter refuses the hit.
    """
    from types import SimpleNamespace

    face = getattr(payload, 'face_identifier', None)
    if not face:
        face = getattr(payload, 'face', '') or ''
    world = getattr(payload, 'point', None)
    if world is None:
        world = getattr(payload, 'world', None)
    edge = getattr(payload, 'edge', None)
    if (last_pick is not None
            and getattr(last_pick, 'face', None) == face
            and world is not None
            and getattr(last_pick, 'point', None) == world):
        edge = edge or getattr(last_pick, 'edge', None)
    uv = getattr(payload, 'uv', None)
    if world is not None and frame is not None:
        uv = (0.0, 0.0)
    return SimpleNamespace(
        kind='edge' if edge else getattr(payload, 'kind', 'face'),
        face=face,
        uv=uv,
        world=world,
        frame=frame if frame is not None else getattr(payload, 'frame', None),
    )


def world_on_face(frame, u_si: float, v_si: float) -> tuple:
    """World metres of face coordinates ``(u, v)``."""
    origin = frame.origin
    ax_x = frame.ax_x
    ax_y = frame.ax_y
    return tuple(
        origin[i] + u_si * ax_x[i] + v_si * ax_y[i] for i in range(3)
    )


def face_uv_of_world(frame, world) -> tuple:
    """Face coordinates, in metres, of a world point on that plane."""
    origin = frame.origin
    delta = tuple(float(world[i]) - float(origin[i]) for i in range(3))
    u = sum(delta[i] * frame.ax_x[i] for i in range(3))
    v = sum(delta[i] * frame.ax_y[i] for i in range(3))
    return (u, v)
