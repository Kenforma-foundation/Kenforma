"""
kenforma.ui.picking
===================
What a click in the 3D viewport hands the UI, and how it becomes a
named face.

No Qt import, and no OpenGL: this module is the *payload* half of the
picking interface specified in
``docs/phase-u1-direct-manipulation-outline.md`` (section "U1 item 1 —
the two interfaces the other seats build to"). Everything here is
testable on the cloud tier.

That document proposed two payloads, leaving it to the GPU seat which
one they could produce cheaply:

- :class:`FacePick` — the widget already knows the face identifier.
- :class:`SurfacePick` — the widget knows only where the ray hit and
  which way the surface faces. The UI resolves that to a named face
  with :func:`resolve_surface_pick`.

Either way the pick is checked against the part before it is used: a
face identifier the UI cannot resolve is a refusal, so ``FacePick`` is
a shortcut past the geometry, not past the checking.

What the GL widget emits is a :class:`FacePick`, or ``None`` on a
click that named no face: ``kenforma.gpu.face_pick`` imports this
module's class rather than declaring its own, and its
``PickResult.as_signal_payload`` builds one. It emitted a **dict** of
``{'instance', 'face', 'point', 'reason'}`` before that, and
:func:`from_signal_payload` still reads one — a dict costs nothing to
accept and is what a producer that cannot import this module would
reach for. It is no longer the production path, though, so nothing
about the running app rests on it.

``SurfacePick`` and :func:`resolve_surface_pick` stay for a producer
that can place a click but not name it. Both resolvers use the same
0.1 mm window: :data:`PLANE_TOLERANCE_M` here and
``DEFAULT_TOLERANCE_M`` in ``kenforma.gpu.face_pick``, which took this
number rather than re-deriving one. They need not agree, since only one
of the two runs for a given pick — but they do.

Units
-----
Everything spatial here is **SI metres**, matching ``FaceRef.point_local``
and ``AxisRef.point_local`` in ``kenforma.assembly``. The kernel's
``expected_attrs`` speaks millimetres; whatever converts is not this
module, and a candidate built in millimetres will simply fail to
resolve rather than silently mate something 1000x out of place.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

Vec = tuple[float, float, float]


#: A pick must lie within this distance of a candidate's surface, in
#: metres. 0.1 mm — tight enough that the two faces of a thin plate are
#: never both candidates, loose enough to absorb the depth-buffer
#: round trip a pick ray comes back through.
PLANE_TOLERANCE_M = 1e-4

#: A pick's normal must agree with the candidate's to within this many
#: degrees.
NORMAL_TOLERANCE_DEG = 5.0


# ── What the viewport emits ───────────────────────────────────────────────────

@dataclass(frozen=True)
class FacePick:
    """A click the widget could name by itself.

    ``face_identifier`` is a ``NamedFace`` identifier — ``'Boss1.bottom'``
    — not a canonical direction. An empty identifier is a pick on an
    unnamed face and is a refusal, not a blank to fill in later.

    ``point`` is the hit in world metres when the viewport has one.
    A ``faceSelected`` that did not come from that click leaves it
    unset, so a later emit cannot reuse an earlier world point.
    """

    instance_name:   str
    face_identifier: str
    point: Optional[tuple] = None


@dataclass(frozen=True)
class SurfacePick:
    """A click the widget could only place in space.

    ``point_world`` is where the pick ray met the surface and
    ``normal_world`` is the surface normal there, both in assembly
    (world) coordinates, metres, with the normal a unit vector.
    """

    instance_name: str
    point_world:   Vec
    normal_world:  Vec


@dataclass(frozen=True)
class Refusal:
    """Why the UI will not do what was asked, and what would fix it.

    Carried rather than raised: a refusal is a sentence for the status
    bar, and the session it came from is still usable afterwards.

    ``error_code`` is the Decision 5 pin — tests assert the code, not
    a rewordable sentence. Empty on older refuses that have no code.
    """

    message: str
    fix:     str = ''
    error_code: str = ''

    def __str__(self) -> str:
        return f'{self.message} {self.fix}'.strip() if self.fix else self.message


# ── The producer that exists ──────────────────────────────────────────────────

#: Keys of the dict :func:`from_signal_payload` reads. The signal is
#: ``KenformaGLViewport.faceSelected``, and it carries a
#: :class:`FacePick` today rather than a dict; these are the keys the
#: dict form used, kept because the reader is kept.
SIGNAL_KEYS = ('instance', 'face', 'point', 'reason')


def from_signal_payload(payload) -> 'FacePick | Refusal':
    """Read a pick sent as a dict rather than as a dataclass.

    ``{'instance', 'face', 'point', 'reason'}``, world metres — the
    shape ``faceSelected`` carried before ``kenforma.gpu.face_pick``
    began importing :class:`FacePick` from here, and a dict so a field
    can be added without breaking the connection. The widget sends the
    dataclass now; this reader stays because a producer outside the
    package can still only reasonably send a mapping.

    Their ``reason`` is the better message when the face is None — it
    says *why* the ray could not be named, which this side cannot know
    — so it is carried into the refusal rather than replaced with a
    generic one.
    """
    if not isinstance(payload, dict):
        return Refusal(f'{type(payload).__name__} is not a pick payload.',
                       f'Expected a dict with keys: {", ".join(SIGNAL_KEYS)}.')

    instance = payload.get('instance')
    face     = payload.get('face')
    reason   = (payload.get('reason') or '').strip()

    if not instance:
        return Refusal('That click missed the model.',
                       reason or 'Click on a face of a part.')

    if not face:
        from kenforma.ui.named_face_hud import (
            RENAME_FACE_FIX, UNNAMED_FACE_CODE,
        )
        return Refusal(
            f'No named face was resolved on {instance}'
            + (f' — {reason}.' if reason else '.'),
            RENAME_FACE_FIX,
            error_code=UNNAMED_FACE_CODE)

    return FacePick(instance_name=str(instance), face_identifier=str(face))


# ── One payload, whichever shape it arrived in ────────────────────────────────

def is_face_pick(payload) -> bool:
    """True when ``payload`` has :class:`FacePick`'s two fields.

    **Shape, not identity.** The mate feature lost a day to an
    ``isinstance`` here: ``kenforma.gpu.face_pick`` declared its own
    ``FacePick`` with the same fields, so the check refused every real
    click while both seats' tests passed against their own idea of the
    other. The two classes are one now (PR #163), which makes an
    ``isinstance`` look harmless again — it is not, and
    ``tests/test_mate_controller.py`` keeps a foreign look-alike to say
    so.
    """
    return (hasattr(payload, 'instance_name')
            and hasattr(payload, 'face_identifier'))


def is_surface_pick(payload) -> bool:
    """True when ``payload`` has :class:`SurfacePick`'s three fields."""
    return (hasattr(payload, 'instance_name')
            and hasattr(payload, 'point_world')
            and hasattr(payload, 'normal_world'))


def as_face_pick(payload, candidates: Sequence['FaceCandidate'] = (),
                 *, unnamed_because: str = '') -> 'FacePick | Refusal':
    """Whatever the viewport emitted, as a named face — or why not.

    Four shapes reach this: ``None`` for a click that missed, a dict
    from a producer that cannot import this module, a
    :class:`SurfacePick` from one that can place a click but not name
    it, and a :class:`FacePick` from the widget as it is today. One
    function so the two consumers — mate mode and the identifier
    inspector — cannot drift on what a pick is.

    ``unnamed_because`` is appended to the refusal for a face with no
    name, for a caller that has something to add about *why it matters
    here*. The instruction to name it is the same either way, which is
    the point of it living in one place.
    """
    if payload is None:
        return Refusal('That click missed the model.',
                       'Click on a face of a part.')

    if isinstance(payload, dict):
        payload = from_signal_payload(payload)
        if isinstance(payload, Refusal):
            return payload

    if is_surface_pick(payload):
        resolved = resolve_surface_pick(payload, candidates)
        if isinstance(resolved, Refusal):
            return resolved
        payload = resolved

    if not is_face_pick(payload):
        return Refusal(
            f'{type(payload).__name__} is not a pick.',
            'The viewport should emit a FacePick or a SurfacePick.')

    if not payload.face_identifier:
        from kenforma.ui.named_face_hud import (
            UNNAMED_FACE_CODE, unnamed_face_fix, unnamed_face_message,
        )
        return Refusal(
            unnamed_face_message(payload.instance_name),
            unnamed_face_fix(unnamed_because),
            error_code=UNNAMED_FACE_CODE)

    return payload


# ── What the UI resolves against ──────────────────────────────────────────────

@dataclass(frozen=True)
class FaceCandidate:
    """One named face of one instance, placed in world coordinates.

    The UI builds these from the kernel's per-face frame and the
    instance's transform; this module never touches a ``Part``, so it
    stays free of both Qt and OpenCASCADE.

    ``kind`` is ``'plane'`` or ``'cylinder'``. A plane uses ``point``
    and ``normal``; a cylinder uses ``point`` (anywhere on the axis),
    ``axis`` and ``radius``. Any other kind never matches a pick — we
    would be guessing at what "on this surface" means.
    """

    instance_name: str
    identifier:    str
    kind:          str
    point:         Vec
    normal:        Optional[Vec] = None
    axis:          Optional[Vec] = None
    radius:        Optional[float] = None


# ── Small vector helpers ──────────────────────────────────────────────────────

def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _length(a: Vec) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Vec) -> Optional[Vec]:
    """``a`` scaled to unit length, or None when it has no direction."""
    n = _length(a)
    if n <= 0.0 or not math.isfinite(n):
        return None
    return (a[0] / n, a[1] / n, a[2] / n)


def angle_between_deg(a: Vec, b: Vec) -> float:
    """Angle between two directions, in degrees; 180.0 if either is zero.

    A zero vector has no direction, so it agrees with nothing — the
    largest possible angle is the answer that keeps it out of every
    tolerance window.
    """
    ua, ub = _unit(a), _unit(b)
    if ua is None or ub is None:
        return 180.0
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(ua, ub)))))


# ── The resolution rule ───────────────────────────────────────────────────────

def _plane_matches(pick: SurfacePick, cand: FaceCandidate,
                   *, distance_tol: float, angle_tol: float) -> bool:
    """True when the pick lies in the candidate's plane, facing the same way.

    The normal test is **co-directed**, not merely parallel: the two
    faces of a plate share a plane and differ only in sign, and telling
    them apart is the whole job. Anti-parallel is a different face.
    """
    if cand.normal is None:
        return False
    if abs(_dot(_sub(pick.point_world, cand.point), cand.normal)) > distance_tol:
        return False
    return angle_between_deg(pick.normal_world, cand.normal) <= angle_tol


def _cylinder_matches(pick: SurfacePick, cand: FaceCandidate,
                      *, distance_tol: float, angle_tol: float) -> bool:
    """True when the pick lies on the candidate's cylinder.

    The normal test allows either sign here: the outward normal of a
    bore points at its axis and the outward normal of a boss points
    away, and both are "on this cylinder". What separates two coaxial
    cylinders is the radius, which is tested exactly.
    """
    axis = _unit(cand.axis) if cand.axis is not None else None
    if axis is None or cand.radius is None:
        return False
    to_pick = _sub(pick.point_world, cand.point)
    along = _dot(to_pick, axis)
    radial = (to_pick[0] - along * axis[0],
              to_pick[1] - along * axis[1],
              to_pick[2] - along * axis[2])
    if abs(_length(radial) - float(cand.radius)) > distance_tol:
        return False
    angle = angle_between_deg(pick.normal_world, radial)
    return min(angle, 180.0 - angle) <= angle_tol


def resolve_surface_pick(
    pick: SurfacePick,
    candidates: Sequence[FaceCandidate],
    *,
    distance_tol: float = PLANE_TOLERANCE_M,
    angle_tol: float = NORMAL_TOLERANCE_DEG,
) -> FacePick | Refusal:
    """Turn a geometric pick into a named face, or say why not.

    The rule, from the U1 interface section so it is not invented
    twice: a candidate matches when the pick lies on its surface within
    ``distance_tol`` and their normals agree within ``angle_tol``.
    Exactly one match resolves. **Two matches is a refusal, not a coin
    toss** — naming the wrong face writes a mate that solves and is
    wrong, which is worse than not writing one.

    Candidates on other instances are ignored rather than refused: the
    caller may hand over the whole assembly's faces.
    """
    mine = [c for c in candidates if c.instance_name == pick.instance_name]
    if not mine:
        return Refusal(
            f'{pick.instance_name} has no named faces to match that click '
            f'against.',
            'Name the face in the part file first, then run again (F5).')

    matched = []
    for c in mine:
        if c.kind == 'plane':
            ok = _plane_matches(pick, c, distance_tol=distance_tol,
                                angle_tol=angle_tol)
        elif c.kind == 'cylinder':
            ok = _cylinder_matches(pick, c, distance_tol=distance_tol,
                                   angle_tol=angle_tol)
        else:
            ok = False
        if ok:
            matched.append(c)

    if len(matched) == 1:
        return FacePick(instance_name=pick.instance_name,
                        face_identifier=matched[0].identifier)

    if not matched:
        return Refusal(
            f'No named face on {pick.instance_name} is at that point.',
            'Name the face that was clicked — '
            "part.rename_face('Feature.face', 'my_name') — and run again "
            '(F5).')

    names = ', '.join(sorted(c.identifier for c in matched))
    return Refusal(
        f'That point is on more than one named face of '
        f'{pick.instance_name} ({names}).',
        'Click somewhere the faces do not overlap, or mate by typing the '
        'identifier you mean.')
