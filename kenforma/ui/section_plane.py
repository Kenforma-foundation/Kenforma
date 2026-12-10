"""
kenforma.ui.section_plane
=========================
The section view's half-space — choosing it, moving it, describing it.

No Qt, no OpenGL. The GPU seat's ``set_clip_plane(normal, offset_m)``
(#332) keeps the half-space ``dot(p, n) <= offset``; everything above
that line is this seat's, and this module is the part of it with no
widget in it: which plane a gesture asks for, how far a drag moves it,
and what the status bar says about it.

**View-only, by Andrew's decision of 2026-09-09.** A section emits
nothing into the ``.kenforma``. That is a deliberate exception to the U1
principle that every gesture ends as a diff in the text, and the reason
is that a section is a way of *looking* at a part rather than a fact
about it — the same argument that keeps the camera out of the file. So
nothing here writes, and nothing here reads the editor: a plane lives in
the viewport and dies with it.

Units
-----
Normals are unit and dimensionless; **offsets are metres**, because that
is what crosses the boundary into ``ui/gl/`` and what ``bbox_si``
returns. Millimetres appear at exactly two edges: the drag delta, which
arrives from ``mm_per_pixel`` in mm like every other U1 gesture, and the
status line, which is for a human. Both conversions are named below and
happen nowhere else — a section wrong by 1000x would look like a part
with nothing cut off it, which is the same picture as a section that
missed, and the two would be hard to tell apart.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

Vec3 = Tuple[float, float, float]

#: Millimetres in a metre. The drag speaks mm, the clip plane speaks m.
MM_PER_METRE = 1000.0

#: How far past the part's own extent the offset may be dragged, as a
#: fraction of the span along the normal. Some overshoot is wanted — a
#: plane parked exactly on the outermost surface is how you check that
#: the cut is off — but an unbounded drag walks the plane out of the
#: scene and leaves the user with an unchanged picture and no way back
#: except the menu.
OFFSET_MARGIN = 0.05

#: Below this, an offset span is treated as no span at all: a bbox
#: flattened along the normal (a plate sectioned in its own plane)
#: cannot say where a drag should stop. Metres.
MIN_SPAN_M = 1e-9


@dataclass(frozen=True)
class SectionPlane:
    """One half-space: keep ``dot(p, normal) <= offset_m``.

    ``normal`` is unit and in world metres' frame; ``offset_m`` is the
    signed distance from the origin along it. ``label`` is what the
    plane was chosen as — ``'Top (XY)'``, ``'Boss1.top'`` — and is
    carried so the status line can name it without the caller
    remembering; it has no effect on the geometry.
    """

    normal:   Vec3
    offset_m: float
    label:    str = ''

    @property
    def offset_mm(self) -> float:
        return self.offset_m * MM_PER_METRE

    def flipped(self) -> 'SectionPlane':
        """The other half kept, the same cut surface.

        Both the normal and the offset negate: the plane
        ``dot(p, n) == w`` is the plane ``dot(p, -n) == -w``, so the
        surface stays exactly where it is and only the side that
        survives changes. Negating the normal alone would move the cut,
        which is not what "flip" means to anybody looking at one.
        """
        return SectionPlane(
            normal=(-self.normal[0], -self.normal[1], -self.normal[2]),
            offset_m=-self.offset_m,
            label=self.label,
        )

    def moved_to(self, offset_m: float) -> 'SectionPlane':
        return SectionPlane(self.normal, float(offset_m), self.label)


@dataclass(frozen=True)
class StandardPlane:
    """One of the three orthogonal defaults, before it has an offset.

    ``key`` is what a menu dispatches on, never the label — the label is
    for eyes and may be translated or reworded; the key is the contract.
    """

    key:    str
    label:  str
    normal: Vec3


#: The three orthogonal planes, in the order a menu lists them. Named
#: for the plane they lie in and the direction they look along, because
#: "XY" alone does not say which half survives.
ORTHOGONAL_PLANES: Tuple[StandardPlane, ...] = (
    StandardPlane('xy', 'XY plane (look down Z)', (0.0, 0.0, 1.0)),
    StandardPlane('xz', 'XZ plane (look down Y)', (0.0, 1.0, 0.0)),
    StandardPlane('yz', 'YZ plane (look down X)', (1.0, 0.0, 0.0)),
)


# ── Vector helpers ────────────────────────────────────────────────────────────

def unit(vector) -> Optional[Vec3]:
    """``vector`` at unit length, or None when it has no direction.

    None rather than a raise: a normal of zero length reaches here from
    a face whose frame could not be predicted, and the caller's answer
    to that is a status line, not a traceback.
    """
    if vector is None:
        return None
    try:
        values = [float(v) for v in vector]
    except (TypeError, ValueError):
        return None
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        return None
    length = math.sqrt(sum(v * v for v in values))
    if length <= 0.0:
        return None
    return (values[0] / length, values[1] / length, values[2] / length)


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


#: When the camera sits on the plane, keep the default normal.
#: An absolute 1e-9 m band sits below float32 precision once the
#: scene is larger than a few millimetres (the GPU clip is float32).
#: The tie band is therefore relative to the plane/eye scale.
_FLOAT32_EPS = math.ldexp(1.0, -23)
_EDGE_ON_M = 1e-9


def _as_eye(eye) -> Optional[Vec3]:
    """Three finite metres, or None when ``eye`` is not a point."""
    if eye is None:
        return None
    try:
        values = [float(v) for v in eye]
    except (TypeError, ValueError):
        return None
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        return None
    return (values[0], values[1], values[2])


def eye_of(camera) -> Optional[Vec3]:
    """The camera's eye as a 3-tuple of metres, or None.

    Calls ``camera.position()``. None when there is no camera, no
    ``position``, it raises, or the result is not three finite
    numbers. No Qt — a stub camera is enough, and this module never
    imports one.
    """
    if camera is None:
        return None
    try:
        raw = camera.position()
    except Exception:
        return None
    return _as_eye(raw)


def _tie_band_m(plane: SectionPlane, eye: Vec3) -> float:
    """How close to the plane counts as edge-on, in metres.

    Scale is the larger of the offset and the eye coordinates, floored
    at 1 m so a part at the origin still uses a float32 ulp rather
    than 1e-9 m. Multiplied by :data:`_FLOAT32_EPS` so a near-tie at
    large coordinates picks the same half the GPU would see.
    """
    scale = max(
        abs(plane.offset_m),
        abs(eye[0]), abs(eye[1]), abs(eye[2]),
        1.0,
    )
    return max(_EDGE_ON_M, _FLOAT32_EPS * scale)


def facing_camera(plane: SectionPlane, eye) -> SectionPlane:
    """Keep the half that faces ``eye``. The camera itself does not move.

    The clip keeps ``dot(p, n) <= offset``. When the eye is on the
    removed side — ``dot(eye, n) > offset`` — the cut already looks
    at the camera and ``plane`` is left alone. Otherwise the kept
    half would show its outside, so the plane flips. A camera sitting
    on the plane (``|dot − offset|`` inside a float32-relative tie
    band of the scene scale) keeps the default normal. ``eye`` None
    or not finite leaves ``plane`` unchanged. The label is kept
    either way, so the status line still names the plane the menu
    chose.
    """
    parsed = _as_eye(eye)
    if parsed is None:
        return plane
    side = _dot(parsed, plane.normal) - plane.offset_m
    if side >= -_tie_band_m(plane, parsed):
        return plane
    return plane.flipped()


# ── Choosing a plane ──────────────────────────────────────────────────────────

def _bbox_corners(bbox) -> Optional[list]:
    """The eight corners of ``((xmin, ymin, zmin), (xmax, ymax, zmax))``.

    None for anything that is not that shape or carries a non-finite
    number — a part whose bbox could not be computed is a part whose
    span cannot be clamped, and the caller falls back to the origin.
    """
    try:
        (lo, hi) = bbox
        lo = [float(v) for v in lo]
        hi = [float(v) for v in hi]
    except (TypeError, ValueError):
        return None
    if len(lo) != 3 or len(hi) != 3:
        return None
    if not all(math.isfinite(v) for v in lo + hi):
        return None
    return [(x, y, z) for x in (lo[0], hi[0])
            for y in (lo[1], hi[1])
            for z in (lo[2], hi[2])]


def bbox_centre(bbox) -> Optional[Vec3]:
    """The middle of a ``bbox_si()`` pair, in metres, or None."""
    corners = _bbox_corners(bbox)
    if corners is None:
        return None
    (lo, hi) = bbox
    return tuple((float(a) + float(b)) / 2.0 for a, b in zip(lo, hi))


def plane_for_key(key: str, bbox=None) -> Optional[SectionPlane]:
    """One of :data:`ORTHOGONAL_PLANES` by key, placed to cut the part.

    **Through the bounding box's centre when there is one, through the
    origin when there is not.** The backlog wrote these down as "XY at
    z=0", and that is right for a part modelled around the origin and
    useless for one extruded upward from it — a z=0 cut through a plate
    sitting on the build plate removes nothing at all, and the user
    reads that as a broken feature rather than as a plane that missed.
    The origin stays the answer when the part's extent is unknown,
    because a guess about where the part is would be worse than a plane
    the user can then drag.
    """
    for plane in ORTHOGONAL_PLANES:
        if plane.key == key:
            centre = bbox_centre(bbox) if bbox is not None else None
            offset = _dot(centre, plane.normal) if centre is not None else 0.0
            return SectionPlane(plane.normal, float(offset), plane.label)
    return None


def plane_from_frame(frame, label: str = '') -> Optional[SectionPlane]:
    """A section through a named face, or None when the face has no plane.

    Takes a :class:`kenforma.geometry.face_frame.FaceFrame` — anything
    with ``kind``, ``point`` and ``normal`` — and keeps the half-space
    *behind* the face, so a cut through ``Boss1.top`` opens the boss
    rather than hiding it: the frame's normal points out of the
    material, and ``dot(p, n) <= offset`` is everything under it.

    None for a cylinder or any other kind. A cylinder gives an axis and
    no plane, and the two planes you could build from an axis (through
    it, across it) are different sections; picking one silently would be
    guessing at what the user meant.
    """
    if frame is None or getattr(frame, 'kind', None) != 'plane':
        return None
    normal = unit(getattr(frame, 'normal', None))
    point = getattr(frame, 'point', None)
    if normal is None or point is None:
        return None
    try:
        point = [float(v) for v in point]
    except (TypeError, ValueError):
        return None
    if len(point) != 3 or not all(math.isfinite(v) for v in point):
        return None
    return SectionPlane(normal, _dot(point, normal), label)


def plane_through_point(normal, point, label: str = '') -> Optional[SectionPlane]:
    """The plane with ``normal`` passing through ``point`` (metres)."""
    n = unit(normal)
    if n is None:
        return None
    try:
        p = [float(v) for v in point]
    except (TypeError, ValueError):
        return None
    if len(p) != 3 or not all(math.isfinite(v) for v in p):
        return None
    return SectionPlane(n, _dot(p, n), label)


# ── Moving it ─────────────────────────────────────────────────────────────────

def offset_span(bbox, normal) -> Optional[Tuple[float, float]]:
    """How far the offset may travel along ``normal``, in metres.

    The part's own extent projected onto the normal, widened by
    :data:`OFFSET_MARGIN` at each end so the plane can be parked just
    clear of the material. None when the bbox is unusable or the part
    has no thickness along this direction — both mean there is no span
    to clamp to, and a clamp invented from nothing would pin the plane
    where the user could not move it.
    """
    corners = _bbox_corners(bbox)
    n = unit(normal)
    if corners is None or n is None:
        return None
    projected = [_dot(c, n) for c in corners]
    lo, hi = min(projected), max(projected)
    if hi - lo <= MIN_SPAN_M:
        return None
    margin = (hi - lo) * OFFSET_MARGIN
    return (lo - margin, hi + margin)


def nudged(plane: SectionPlane, delta_mm: float,
           span: Optional[Tuple[float, float]] = None) -> SectionPlane:
    """``plane`` moved ``delta_mm`` **along its own normal**.

    Millimetres in, because that is what a viewport drag produces and
    what every other U1 gesture speaks; metres out, because that is what
    the clip plane takes. Positive is along the normal, which is the
    direction the kept half already faces — so a drag that grows the
    number reveals more, and the sign is the same one the feature gizmo
    uses (up is more).

    ``span`` clamps the result. Omitted, nothing clamps: a viewport that
    cannot say how big the part is should still move the plane rather
    than refuse, because the user can see the result and the menu can
    put it back.
    """
    try:
        delta = float(delta_mm)
    except (TypeError, ValueError):
        return plane
    if not math.isfinite(delta):
        return plane
    offset = plane.offset_m + delta / MM_PER_METRE
    if span is not None:
        lo, hi = span
        offset = max(float(lo), min(float(hi), offset))
    return plane.moved_to(offset)


# ── Saying what it is ─────────────────────────────────────────────────────────

def _fmt_no_negzero(value: float, spec: str) -> str:
    """Format ``value`` so a printed negative zero becomes unsigned.

    An exact IEEE −0 is not the only case: ``-0.004`` mm formats as
    ``-0.00``, and a femtometre leftover formats the same. Format
    first, then if that text is zero, re-format ``0.0``.
    """
    formatted = format(value, spec)
    try:
        if float(formatted) == 0.0:
            return format(0.0, spec)
    except ValueError:
        pass
    return formatted


def describe(plane: Optional[SectionPlane]) -> str:
    """One status-bar line for the section in effect.

    Names the plane and gives the offset in millimetres, because that is
    the number a user would type into the file if this ever wrote to it
    — and it does not, so the line is also where the fact that the cut
    is view-only gets said.
    """
    if plane is None:
        return 'No section. The whole part is shown.'
    name = plane.label or 'Section'
    nx, ny, nz = plane.normal
    return (
        f'{name} at {_fmt_no_negzero(plane.offset_mm, ".2f")} mm along '
        f'({_fmt_no_negzero(nx, ".3g")}, {_fmt_no_negzero(ny, ".3g")}, '
        f'{_fmt_no_negzero(nz, ".3g")}). View only — nothing is written to '
        f'the file.'
    )
