"""Mechanical and limit mates: gear, screw, limit distance, limit angle.

Four mate kinds that couple or bound motion instead of placing a part:

- ``GEAR``: two parts turn about their own axes in a tooth ratio.
  The rows are ``(sin e, 1 − cos e)`` with
  ``e = Δθb + s·(Na/Nb)·Δθa``: the second gear's turn minus the turn
  the first one asks for. ``s`` is ``+1`` for an external mesh
  (opposite senses) and ``−1`` with ``reverse=True``. Each ``Δθ`` is
  the right-handed turn about that part's picked axis since the mate
  was authored, measured in the assembly frame. ``Δθa`` is a
  principal value (±180°): past half a turn of the first gear the
  second lands a whole number of its own teeth away, which is still
  in mesh because tooth counts are integers.
- ``SCREW``: concentric (the six CONCENTRIC rows) plus a pitch
  coupling of the nut's turn relative to the screw and its travel
  along the screw axis: ``e = Δθrel − s·2π·Δs/pitch``, written as
  ``(sin e, 1 − cos e)·pitch/2π`` (metres near the root). ``s = +1``
  is a right-hand thread, ``−1`` with ``reverse=True``. Periodic in a
  full turn, so the travel is exact over any number of turns. Rows
  scaled to metres (``pitch/2π``) keep the coupling as stiff as the
  concentric rows; a radian scaling traps the solve in a pitch-wide
  well. Near convergence 1e-8 m of travel is ``2π·1e-8/pitch`` rad of
  turn (0.002° at 2 mm pitch).
- ``LIMIT_DISTANCE``: OFFSET's signed separation held inside
  ``[minimum, maximum]``; the row is ``sep − clip(sep, lo, hi)``.
- ``LIMIT_ANGLE``: the unsigned angle between two face normals or axis
  directions held inside ``[minimum, maximum]`` (0°–180°); the row is
  ``θ − clip(θ, lo, hi)``.

Gear and screw keep a body-fixed reference direction on each part as
``entity_a2`` / ``entity_b2`` (an ``AxisRef`` perpendicular to the
picked axis) so a rigid-subassembly rewrite and ``to_dict`` carry it
like any other entity. The authored pose is the zero of every
coupling: the mate holds the parts where they are when it is added.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

#: MateType names this module owns. The batched / numpy / sparse packs
#: have no rows for them; ``solve_assembly`` adds their energy with a
#: central-difference gradient on top of the packed objective.
MECHANICAL_KIND_NAMES = frozenset({
    'GEAR', 'SCREW', 'LIMIT_DISTANCE', 'LIMIT_ANGLE',
})

GEAR_NEEDS_AXES = (
    'Assembly.mate_gear: pick an axis on each gear (two AxisRef '
    'entities), got {a} and {b}.'
)
GEAR_SAME_INSTANCE = (
    'Assembly.mate_gear: the two axes are on the same part; a gear '
    'mate couples two different parts.'
)
GEAR_TEETH = (
    'Assembly.mate_gear: tooth counts must be whole numbers of 1 or '
    'more, got {a!r} and {b!r}.'
)
SCREW_NEEDS_AXES = (
    'Assembly.mate_screw: pick the screw axis and the nut axis (two '
    'AxisRef entities), got {a} and {b}.'
)
SCREW_SAME_INSTANCE = (
    'Assembly.mate_screw: the screw and the nut are the same part.'
)
SCREW_PITCH = (
    'Assembly.mate_screw: pitch must be more than 0 (distance per '
    'turn), got {pitch} m.'
)
LIMIT_DISTANCE_NEEDS_FACES = (
    'Assembly.mate_limit_distance: pick two faces (FaceRef entities), '
    'got {a} and {b}.'
)
LIMIT_ORDER = (
    'Assembly.{method}: minimum must not be more than maximum, got '
    '{lo} and {hi}.'
)
LIMIT_ANGLE_NEEDS_DIRECTIONS = (
    'Assembly.mate_limit_angle: pick two faces or axes, got {a} and {b}.'
)
LIMIT_ANGLE_RANGE = (
    'Assembly.mate_limit_angle: limits must be between -180° and 180°, '
    'got {lo}° and {hi}°.'
)
SAME_INSTANCE = (
    'Assembly.{method}: both entities are on the same part.'
)

_TWO_PI = 2.0 * math.pi
#: Below this length a projected reference has no direction.
_PERP_MIN = 1e-12


@dataclass(frozen=True)
class MechanicalParams:
    """Kind-specific values of a mechanical or limit mate (SI)."""
    lo: float = 0.0          # LIMIT_*: metres or radians
    hi: float = 0.0
    teeth_a: int = 0         # GEAR
    teeth_b: int = 0
    pitch_si: float = 0.0    # SCREW: metres per turn
    sign: float = 1.0        # GEAR −1 = same sense; SCREW −1 = left hand
    world_a: tuple = ()      # GEAR: authored reference directions (world)
    world_b: tuple = ()
    s0: float = 0.0          # SCREW: authored axial offset (m)

    def to_dict(self) -> dict:
        return {
            'lo': self.lo, 'hi': self.hi,
            'teeth_a': self.teeth_a, 'teeth_b': self.teeth_b,
            'pitch_si': self.pitch_si, 'sign': self.sign,
            'world_a': list(self.world_a), 'world_b': list(self.world_b),
            's0': self.s0,
        }

    @classmethod
    def from_dict(cls, rec: dict) -> 'MechanicalParams':
        rec = rec or {}
        return cls(
            lo=float(rec.get('lo', 0.0)), hi=float(rec.get('hi', 0.0)),
            teeth_a=int(rec.get('teeth_a', 0)),
            teeth_b=int(rec.get('teeth_b', 0)),
            pitch_si=float(rec.get('pitch_si', 0.0)),
            sign=float(rec.get('sign', 1.0)),
            world_a=tuple(float(v) for v in rec.get('world_a') or ()),
            world_b=tuple(float(v) for v in rec.get('world_b') or ()),
            s0=float(rec.get('s0', 0.0)),
        )

    def key(self) -> tuple:
        """Rounded tuple for the warm-start fingerprint."""
        r = lambda v: round(float(v), 9)  # noqa: E731
        return (r(self.lo), r(self.hi), self.teeth_a, self.teeth_b,
                r(self.pitch_si), r(self.sign),
                tuple(r(v) for v in self.world_a),
                tuple(r(v) for v in self.world_b), r(self.s0))


def is_mechanical(mc) -> bool:
    kind = getattr(mc, 'kind', None)
    return getattr(kind, 'name', None) in MECHANICAL_KIND_NAMES


def perp_unit(d) -> np.ndarray:
    """A unit vector perpendicular to ``d``, chosen deterministically."""
    d = np.asarray(d, dtype=float)
    d = d / np.linalg.norm(d)
    seed = np.eye(3)[int(np.argmin(np.abs(d)))]
    u = seed - np.dot(seed, d) * d
    return u / np.linalg.norm(u)


def signed_turn(u0, u, d) -> float:
    """Right-handed angle about ``d`` from ``u0`` to ``u`` (radians).

    Both vectors are projected onto the plane normal to ``d`` first,
    so a small tilt of the axis does not read as a turn.
    """
    d = np.asarray(d, dtype=float)
    dn = float(np.linalg.norm(d))
    if dn < _PERP_MIN:
        return 0.0
    d = d / dn
    a = np.asarray(u0, dtype=float) - np.dot(u0, d) * d
    b = np.asarray(u, dtype=float) - np.dot(u, d) * d
    if np.linalg.norm(a) < _PERP_MIN or np.linalg.norm(b) < _PERP_MIN:
        return 0.0
    return math.atan2(float(np.dot(d, np.cross(a, b))), float(np.dot(a, b)))


def _phase_rows(e: float, scale: float) -> list:
    return [math.sin(e) * scale, (1.0 - math.cos(e)) * scale]


def _rot(T_of, entity) -> np.ndarray:
    return T_of(entity.instance)[:3, :3]


def _pt(T_of, entity) -> np.ndarray:
    return (T_of(entity.instance) @ np.append(entity.point_local, 1.0))[:3]


def _unsigned_angle(na, nb) -> float:
    return math.atan2(float(np.linalg.norm(np.cross(na, nb))),
                      float(np.dot(na, nb)))


def limit_distance_sep(mc, T_of) -> float:
    ea, eb = mc.entity_a, mc.entity_b
    na = _rot(T_of, ea) @ ea.normal_local
    return float(np.dot(_pt(T_of, eb) - _pt(T_of, ea), na))


def mechanical_rows(mc, T_of: Callable) -> list:
    """Residual rows of one mechanical / limit mate.

    ``T_of(instance)`` returns the 4×4 world transform to evaluate at
    (the live transform, or the solver's trial pose).
    """
    from kenforma.assembly import _angle_direction_local

    p: MechanicalParams = mc.mech
    name = mc.kind.name
    ea, eb = mc.entity_a, mc.entity_b
    if name == 'LIMIT_DISTANCE':
        sep = limit_distance_sep(mc, T_of)
        return [sep - min(max(sep, p.lo), p.hi)]
    if name == 'LIMIT_ANGLE':
        na = _rot(T_of, ea) @ _angle_direction_local(ea)
        nb = _rot(T_of, eb) @ _angle_direction_local(eb)
        th = _unsigned_angle(na, nb)
        return [th - min(max(th, p.lo), p.hi)]
    Ra, Rb = _rot(T_of, ea), _rot(T_of, eb)
    da = Ra @ ea.direction_local
    if name == 'GEAR':
        db = Rb @ eb.direction_local
        dth_a = signed_turn(p.world_a, Ra @ mc.entity_a2.direction_local, da)
        dth_b = signed_turn(p.world_b, Rb @ mc.entity_b2.direction_local, db)
        # Wheel turn minus the turn the pinion asks for. Periodic in
        # the wheel's own turn; the pinion's turn is its principal
        # value, so past ±180° the wheel lands a whole number of its
        # teeth away (still in mesh).
        e = dth_b + p.sign * (p.teeth_a / p.teeth_b) * dth_a
        return _phase_rows(e, 1.0)
    if name == 'SCREW':
        db = Rb @ eb.direction_local
        pa, pb = _pt(T_of, ea), _pt(T_of, eb)
        rows = list(np.cross(da, db)) + list(np.cross(pb - pa, da))
        th = signed_turn(Ra @ mc.entity_a2.direction_local,
                         Rb @ mc.entity_b2.direction_local, da)
        s = float(np.dot(pb - pa, da)) - p.s0
        e = th - p.sign * _TWO_PI * s / p.pitch_si
        return [float(v) for v in rows] + _phase_rows(
            e, p.pitch_si / _TWO_PI)
    return []


def residual(mc) -> float:
    """``MateConstraint.residual`` for these kinds: the rows' norm."""
    rows = mechanical_rows(mc, lambda inst: inst.transform)
    if len(rows) == 1:
        return float(rows[0])
    return float(np.linalg.norm(rows))


# ── Authoring ────────────────────────────────────────────────────────────────

def _ref_axis(axis, direction_local, suffix: str):
    from kenforma.assembly import AxisRef
    return AxisRef(
        instance=axis.instance, name=f'{axis.name}{suffix}',
        direction_local=np.asarray(direction_local, dtype=float),
        point_local=np.asarray(axis.point_local, dtype=float).copy(),
    )


def _kind_name(entity) -> str:
    return type(entity).__name__


def build_gear(axis_a, axis_b, teeth_a, teeth_b, reverse, name):
    from kenforma.assembly import AxisRef, MateConstraint, MateType
    if not (isinstance(axis_a, AxisRef) and isinstance(axis_b, AxisRef)):
        raise TypeError(GEAR_NEEDS_AXES.format(
            a=_kind_name(axis_a), b=_kind_name(axis_b)))
    if axis_a.instance is axis_b.instance:
        raise ValueError(GEAR_SAME_INSTANCE)
    for t in (teeth_a, teeth_b):
        if isinstance(t, bool) or not isinstance(t, (int, np.integer)) \
                or int(t) < 1:
            raise ValueError(GEAR_TEETH.format(a=teeth_a, b=teeth_b))
    ua = perp_unit(axis_a.direction_local)
    ub = perp_unit(axis_b.direction_local)
    Ra = axis_a.instance.transform[:3, :3]
    Rb = axis_b.instance.transform[:3, :3]
    params = MechanicalParams(
        teeth_a=int(teeth_a), teeth_b=int(teeth_b),
        sign=-1.0 if reverse else 1.0,
        world_a=tuple(float(v) for v in Ra @ ua),
        world_b=tuple(float(v) for v in Rb @ ub),
    )
    return MateConstraint(
        kind=MateType.GEAR, entity_a=axis_a, entity_b=axis_b,
        entity_a2=_ref_axis(axis_a, ua, '#gear_ref'),
        entity_b2=_ref_axis(axis_b, ub, '#gear_ref'),
        name=name, mech=params,
    )


def build_screw(axis_a, axis_b, pitch_si, reverse, name):
    from kenforma.assembly import AxisRef, MateConstraint, MateType
    if not (isinstance(axis_a, AxisRef) and isinstance(axis_b, AxisRef)):
        raise TypeError(SCREW_NEEDS_AXES.format(
            a=_kind_name(axis_a), b=_kind_name(axis_b)))
    if axis_a.instance is axis_b.instance:
        raise ValueError(SCREW_SAME_INSTANCE)
    if not (pitch_si > 0.0) or not math.isfinite(pitch_si):
        raise ValueError(SCREW_PITCH.format(pitch=pitch_si))
    Ra = axis_a.instance.transform[:3, :3]
    Rb = axis_b.instance.transform[:3, :3]
    ua = perp_unit(axis_a.direction_local)
    # The nut's reference is the screw's, carried into the nut frame,
    # so the authored relative turn is exactly 0.
    ub = Rb.T @ (Ra @ ua)
    pa = axis_a.point_world
    pb = axis_b.point_world
    s0 = float(np.dot(pb - pa, Ra @ axis_a.direction_local))
    params = MechanicalParams(
        pitch_si=float(pitch_si), sign=-1.0 if reverse else 1.0, s0=s0)
    return MateConstraint(
        kind=MateType.SCREW, entity_a=axis_a, entity_b=axis_b,
        entity_a2=_ref_axis(axis_a, ua, '#screw_ref'),
        entity_b2=_ref_axis(axis_b, ub, '#screw_ref'),
        name=name, mech=params,
    )


def build_limit_distance(face_a, face_b, lo_si, hi_si, name):
    from kenforma.assembly import FaceRef, MateConstraint, MateType
    if not (isinstance(face_a, FaceRef) and isinstance(face_b, FaceRef)):
        raise TypeError(LIMIT_DISTANCE_NEEDS_FACES.format(
            a=_kind_name(face_a), b=_kind_name(face_b)))
    if face_a.instance is face_b.instance:
        raise ValueError(SAME_INSTANCE.format(method='mate_limit_distance'))
    if lo_si > hi_si:
        raise ValueError(LIMIT_ORDER.format(
            method='mate_limit_distance', lo=f'{lo_si} m', hi=f'{hi_si} m'))
    return MateConstraint(
        kind=MateType.LIMIT_DISTANCE, entity_a=face_a, entity_b=face_b,
        name=name, mech=MechanicalParams(lo=float(lo_si), hi=float(hi_si)))


def build_limit_angle(a, b, lo_rad, hi_rad, name):
    from kenforma.assembly import (
        MateConstraint, MateType, _angle_direction_local,
    )
    if _angle_direction_local(a) is None or _angle_direction_local(b) is None:
        raise TypeError(LIMIT_ANGLE_NEEDS_DIRECTIONS.format(
            a=_kind_name(a), b=_kind_name(b)))
    if a.instance is b.instance:
        raise ValueError(SAME_INSTANCE.format(method='mate_limit_angle'))
    eps = 1e-12
    if lo_rad < -math.pi - eps or hi_rad > math.pi + eps:
        raise ValueError(LIMIT_ANGLE_RANGE.format(
            lo=round(math.degrees(lo_rad), 6),
            hi=round(math.degrees(hi_rad), 6)))
    if lo_rad > hi_rad:
        raise ValueError(LIMIT_ORDER.format(
            method='mate_limit_angle',
            lo=f'{round(math.degrees(lo_rad), 6)}°',
            hi=f'{round(math.degrees(hi_rad), 6)}°'))
    return MateConstraint(
        kind=MateType.LIMIT_ANGLE, entity_a=a, entity_b=b, name=name,
        mech=MechanicalParams(lo=max(-math.pi, float(lo_rad)),
                              hi=min(math.pi, float(hi_rad))))


def params_of(mc) -> Optional[MechanicalParams]:
    return getattr(mc, 'mech', None)
