"""
kenforma.geometry.face_frame
============================
A named face's frame, in the shape a mate can consume.

The UI seat asked for this in PR #113 (interface B), for U1 item 1 —
mating by picking. A user clicks a face in the viewport and the editor
writes ``assembly.mate_coincident(a.face('Boss1.bottom'), …)`` into the
file. Between the click and that line, something has to turn a
``NamedFace`` into the normal and point a ``FaceRef`` carries.

Why this reuses the drawings binder
-----------------------------------
``drawing/binding/expected.py``'s ``expected_attrs`` already derives
exactly that, from the feature tree, without OpenCASCADE — it is how a
drawing predicts where a face will be before the B-rep exists. Deriving
it a second time here would mean two answers to one question, and they
would drift: the binder is tuned every round against real OCC geometry,
and a copy would not be.

So this module converts rather than computes. The one thing it owns is
units.

**Units are the trap, and it is a quiet one.** ``expected_attrs``
returns millimetres — ``radius_si * 1000.0``, ``_profile_center_mm`` —
while ``FaceRef.point_local`` and ``AxisRef.point_local`` are SI metres.
Forwarding the dict unchanged makes every mate wrong by 1000x, and the
UI seat's note in #113 puts its finger on why that is worse than it
sounds: *a mate wrong by 1000x still solves.* The solver converges
happily and puts the part somewhere absurd, so nothing fails and the
error surfaces as a picture. ``FaceFrame`` is metres, and the conversion
happens here, once.

What this does not do
---------------------
It does not touch OCC and it does not need a built B-rep, so it answers
on the kernel's own tier. It is a prediction, like everything else
``expected_attrs`` produces: the binder's business is that the
prediction lands on the right face, and this module inherits whatever
accuracy that has.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from kenforma.geometry.face import FaceStatus


#: Millimetres to metres. ``expected_attrs`` speaks mm; mates speak SI.
_MM_TO_M = 1e-3

_Vec3 = Tuple[float, float, float]


@dataclass(frozen=True)
class FaceFrame:
    """Where a named face is, in its part's local coordinates.

    Attributes
    ----------
    kind
        ``'plane'`` or ``'cylinder'``.
    point
        A point on the face, **SI metres**. For a cylinder, a point on
        its axis.
    normal
        Unit outward normal. Planes only; ``None`` for a cylinder.
    axis
        Unit axis direction. Cylinders only; ``None`` for a plane.
    radius
        **SI metres**. Cylinders only; ``None`` for a plane.
    """
    kind:   str
    point:  _Vec3
    normal: Optional[_Vec3]  = None
    axis:   Optional[_Vec3]  = None
    radius: Optional[float]  = None

    @property
    def is_plane(self) -> bool:
        return self.kind == 'plane'

    @property
    def is_cylinder(self) -> bool:
        return self.kind == 'cylinder'


def _to_metres(triple) -> Optional[_Vec3]:
    if triple is None:
        return None
    return tuple(float(v) * _MM_TO_M for v in triple)


def _unit(triple) -> Optional[_Vec3]:
    """A direction as a plain float triple. Already unit from the binder;
    normalised here so a caller can rely on it without checking."""
    if triple is None:
        return None
    values = [float(v) for v in triple]
    length = sum(v * v for v in values) ** 0.5
    if length == 0.0:
        return None
    return tuple(v / length for v in values)


def named_face_frame(part, identifier: str, *,
                     registry=None) -> Optional[FaceFrame]:
    """The frame of ``identifier`` on ``part``, or ``None``.

    ``identifier`` may be a face identifier (``'Boss1.bottom'``) or a
    user alias (``'mounting_face'``) — whatever ``Part.named_face``
    accepts.

    Returns ``None`` when the face does not exist, or exists but cannot
    be predicted: a feature kind the binder has no derivation for, or a
    surface that is neither a plane nor a cylinder. The UI seat asked
    for ``None`` rather than an exception here so a hover can say *why*
    it will not mate, without a try/except on every mouse move.

    Raises
    ------
    FaceNotActiveError
        When the face exists but a later feature consumed it — split,
        removed, absorbed or merged. This one raises rather than
        returning ``None`` because it is a different fact from "no such
        face" and the user can act on it, and because
        ``Part.named_face`` already raises exactly this for exactly this
        case. Two conventions for one condition would be worse than one
        exception the caller can catch by name.
    """
    from kenforma.drawing.binding import expected_attrs

    if registry is None:
        registry = getattr(part, '_face_registry', None)
    if registry is None:
        return None

    face = registry.find(identifier)
    if face is None:
        return None
    if face.status is not FaceStatus.ACTIVE:
        # Reuse the registry's own diagnostic, which names the feature
        # that consumed the face. ``get_active`` raises for every
        # non-ACTIVE status, so this call does not return; if a later
        # status ever did resolve to an active face, falling through and
        # deriving its frame would still be the right answer.
        registry.get_active(face.identifier)

    attrs = expected_attrs(face, part)
    kind = attrs.get('kind')

    if kind == 'plane':
        point = _to_metres(attrs.get('point'))
        normal = _unit(attrs.get('normal'))
        if point is None or normal is None:
            return None
        return FaceFrame(kind='plane', point=point, normal=normal)

    if kind == 'cylinder':
        point = _to_metres(attrs.get('point'))
        axis = _unit(attrs.get('axis'))
        radius = attrs.get('radius')
        if point is None or axis is None or radius is None:
            return None
        return FaceFrame(kind='cylinder', point=point, axis=axis,
                         radius=float(radius) * _MM_TO_M)

    # 'unknown', or a surface kind no mate can consume yet (a cone, a
    # torus). The binder's own reason is in attrs['reason'] when it has
    # one; the caller gets None and can look it up if it wants to say
    # more than "cannot mate to that".
    return None


def pose_frame(part, frame: Optional[FaceFrame]) -> Optional[FaceFrame]:
    """Map a named-face prediction by the part's rigid pose.

    Point ← T_pose · p in SI; normal and axis ← R_pose · n.
    Identity (or a missing ``_pose``) returns ``frame`` unchanged.
    """
    if frame is None:
        return None
    import numpy as np
    pose = getattr(part, '_pose', None)
    if pose is None or np.array_equal(np.asarray(pose, dtype=float), np.eye(4)):
        return frame
    T = np.asarray(pose, dtype=float)
    R = T[:3, :3]
    point = tuple(float(v) for v in (T @ np.array(
        (*frame.point, 1.0), dtype=float))[:3])
    normal = None
    if frame.normal is not None:
        normal = _unit(R @ np.asarray(frame.normal, dtype=float))
    axis = None
    if frame.axis is not None:
        axis = _unit(R @ np.asarray(frame.axis, dtype=float))
    return FaceFrame(
        kind=frame.kind,
        point=point,
        normal=normal,
        axis=axis,
        radius=frame.radius,
    )


_POSITION_KEYS = ('point', 'apex', 'center', 'location')
_DIRECTION_KEYS = ('normal', 'axis', 'direction')


def _pose_expected_attrs(part, attrs: dict) -> dict:
    """Map ``expected_attrs`` (mm) by the part pose, for every kind.

    Position keys go through the full 4×4 (mm → m → pose → mm).
    Direction keys go through ``R`` only. Scalars are unchanged.

    Named-face binding does not use this. It binds on the unposed
    solid and carries faces through the pose transform.
    """
    if not attrs:
        return attrs
    import numpy as np
    pose = getattr(part, '_pose', None)
    if pose is None or np.array_equal(np.asarray(pose, dtype=float), np.eye(4)):
        return attrs
    T = np.asarray(pose, dtype=float)
    R = T[:3, :3]
    out = dict(attrs)
    for key in _POSITION_KEYS:
        raw = out.get(key)
        if raw is None:
            continue
        p_m = np.asarray(raw, dtype=float) * _MM_TO_M
        posed = (T @ np.array((*p_m, 1.0), dtype=float))[:3]
        out[key] = tuple(float(v) / _MM_TO_M for v in posed)
    for key in _DIRECTION_KEYS:
        raw = out.get(key)
        if raw is None:
            continue
        out[key] = _unit(R @ np.asarray(raw, dtype=float))
    return out


#: Private mapper. Binding does not use it (names bind unposed, then
#: map through ``Modified``). Tests and pose-frame helpers call it.
pose_expected_attrs = _pose_expected_attrs
