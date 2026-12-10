"""
kenforma.ui.mate_snap
=====================
Gap scrubber after the second mate face — axis / face corridors
in world, a live gap along the axis, and a ghost of the moving
face, before anything is written.

No Qt. No new solver. The pick-two loop in :class:`MateSession`
still owns which faces are selected; this module maps the pointer
onto the corridor axis or plane, letters the live gap, and names
the guides the overlay paints. Commit still goes through the
existing preview / accept path.

Why this exists
---------------
Seat 5 bet #2 shipped loud MATE chrome (hold-M, latch, chip).
The missing piece is the scrub: after the second face — or after
choosing Distance / Coincident — the pointer rides the corridor
in world, the gap updates on the axis, a ghost of the moving
face follows, and only then does Commit / Enter (or a drag past
the threshold) write.

What this slice is not
----------------------
* A triad manipulator, a mate timeline, or a second model.
* A live assembly solve — chrome does not claim remaining DOF.
* DualBrep / CADFS / Sync clone / sheet-metal / chat-exec AI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.mate_controller import KIND_COINCIDENT, KIND_DISTANCE

# ── Corridor kinds the overlay letters ───────────────────────────────────────

CORRIDOR_AXIS = 'axis'
CORRIDOR_FACE = 'face'
CORRIDOR_GHOST = 'ghost'
CORRIDOR_GAP = 'gap'

# ── Decision 5 — strings that promise a behaviour ────────────────────────────

SNAP_STARTED = (
    'Gap scrubber: drag along the axis or face corridor to set the gap. '
    'Enter or Commit writes; Esc clears the pair.'
)
SNAP_KIND_STARTED = (
    'Gap scrubber along the corridors. '
    'Enter or Commit writes; Esc clears the pair.'
)
SNAP_NEEDS_WORLD = (
    'Gap scrubber needs the two faces in world — nothing written.'
)
GAP_FREE = 'scrub the gap along the axis'
GAP_FACE = 'flush — faces meet'
GAP_AXIS = 'gap along the axis'
CORRIDOR_AXIS_LABEL = 'axis corridor'
CORRIDOR_FACE_LABEL = 'face corridor'
CORRIDOR_GHOST_LABEL = 'ghost'
PAIR_CLEARED = 'Pair cleared — still mating. Esc or Done to leave.'

#: Gap (model mm) at or below which a free snap is coincident.
FLUSH_MM = 0.05

#: Screen pixels a drag must cover before release writes. A click
#: that only wobbles must not write — Commit / Enter is the other path.
SNAP_COMMIT_DRAG_PX = 8.0

#: Floor on corridor half-length when the face bbox is a sliver, metres.
_MIN_EXTENT_M = 0.008

_MM_PER_UNIT = {
    'mm': 1.0,
    'cm': 10.0,
    'm': 1000.0,
    'inch': 25.4,
    'in': 25.4,
}


def _as_xyz(value) -> Optional[tuple[float, float, float]]:
    if value is None:
        return None
    try:
        coords = tuple(float(c) for c in value)
    except (TypeError, ValueError):
        return None
    if len(coords) != 3:
        return None
    return coords


def _unit(vec) -> Optional[tuple[float, float, float]]:
    coords = _as_xyz(vec)
    if coords is None:
        return None
    length = math.sqrt(coords[0] ** 2 + coords[1] ** 2 + coords[2] ** 2)
    if length <= 1e-12:
        return None
    return (coords[0] / length, coords[1] / length, coords[2] / length)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _add(a, b, scale: float = 1.0) -> tuple[float, float, float]:
    return (a[0] + scale * b[0], a[1] + scale * b[1], a[2] + scale * b[2])


def _plane_axes(normal) -> tuple[tuple[float, float, float],
                                 tuple[float, float, float]]:
    """An orthonormal pair in the plane of ``normal``."""
    n = _unit(normal) or (0.0, 0.0, 1.0)
    hint = (1.0, 0.0, 0.0) if abs(n[2]) > 0.9 else (0.0, 0.0, 1.0)
    x = _unit(_cross(hint, n)) or (1.0, 0.0, 0.0)
    y = _unit(_cross(n, x)) or (0.0, 1.0, 0.0)
    return x, y


def _anchor_from(value) -> tuple[Optional[tuple[float, float, float]],
                                 Optional[tuple[float, float, float]]]:
    """``(origin, normal)`` from a FaceRef-shaped object, or Nones."""
    point = _as_xyz(getattr(value, 'point_world', None))
    if point is None and isinstance(value, (tuple, list)) and value:
        point = _as_xyz(value[0])
    normal = _unit(getattr(value, 'normal_world', None))
    if normal is None and isinstance(value, (tuple, list)) and len(value) > 1:
        normal = _unit(value[1])
    return point, normal


def _bbox_pair(bbox) -> Optional[tuple[tuple[float, float, float],
                                       tuple[float, float, float]]]:
    if bbox is None:
        return None
    try:
        lo, hi = bbox
        lo_xyz, hi_xyz = _as_xyz(lo), _as_xyz(hi)
    except (TypeError, ValueError):
        return None
    if lo_xyz is None or hi_xyz is None:
        return None
    return lo_xyz, hi_xyz


def extent_from_bbox(bbox, origin, normal) -> Optional[float]:
    """Half-span of ``bbox`` in the face plane and along the axis, metres.

    Eight corners, projected onto the plane axes and the normal. None
    when the box is missing — the caller then uses the two-face span
    rather than a fake length at the origin.
    """
    pair = _bbox_pair(bbox)
    o, n = _as_xyz(origin), _unit(normal)
    if pair is None or o is None or n is None:
        return None
    lo, hi = pair
    x, y = _plane_axes(n)
    span = 0.0
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                delta = (ix - o[0], iy - o[1], iz - o[2])
                span = max(span, abs(_dot(delta, x)), abs(_dot(delta, y)),
                           abs(_dot(delta, n)))
    if span <= 1e-12:
        return None
    return max(span, _MIN_EXTENT_M)


def closest_axis_t(ray_origin, ray_direction, origin, direction
                   ) -> Optional[float]:
    """Metres along ``direction`` from ``origin`` nearest the pointer ray.

    Two-line closest point. Parallel rays fall back to projecting the
    ray origin onto the axis. None when a vector is missing.
    """
    ro, rd = _as_xyz(ray_origin), _unit(ray_direction)
    o, d = _as_xyz(origin), _unit(direction)
    if None in (ro, rd, o, d):
        return None
    w0 = (ro[0] - o[0], ro[1] - o[1], ro[2] - o[2])
    b = _dot(rd, d)
    denom = 1.0 - b * b
    if abs(denom) <= 1e-10:
        return _dot(w0, d)
    return (_dot(w0, d) - b * _dot(w0, rd)) / denom


def ray_plane_hit(ray_origin, ray_direction, origin, normal
                  ) -> Optional[tuple[float, float, float]]:
    """World hit of the pointer ray on the face plane, or None."""
    ro, rd = _as_xyz(ray_origin), _unit(ray_direction)
    o, n = _as_xyz(origin), _unit(normal)
    if None in (ro, rd, o, n):
        return None
    denom = _dot(rd, n)
    if abs(denom) <= 1e-10:
        return None
    t = _dot((o[0] - ro[0], o[1] - ro[1], o[2] - ro[2]), n) / denom
    if t < 0.0 or not math.isfinite(t):
        return None
    return _add(ro, rd, t)


def point_in_face_extent(point, origin, normal, extent_m: float) -> bool:
    """True when ``point`` sits inside the face-corridor square."""
    p, o, n = _as_xyz(point), _as_xyz(origin), _unit(normal)
    if None in (p, o, n):
        return False
    x, y = _plane_axes(n)
    rel = (p[0] - o[0], p[1] - o[1], p[2] - o[2])
    return abs(_dot(rel, x)) <= extent_m + 1e-9 and abs(_dot(rel, y)) <= extent_m + 1e-9


def drag_past_commit_threshold(dx: float, dy: float,
                               threshold: float = SNAP_COMMIT_DRAG_PX) -> bool:
    """True when a press-to-release spans a clear drag, not a click."""
    return math.hypot(float(dx), float(dy)) >= float(threshold)


def initial_gap_mm(anchors: Sequence) -> float:
    """Signed gap along face-A's normal, model mm, or 0."""
    if len(anchors) < 2:
        return 0.0
    origin_a, normal_a = _anchor_from(anchors[0])
    origin_b, _ = _anchor_from(anchors[1])
    if origin_a is None or origin_b is None or normal_a is None:
        return 0.0
    delta = (
        origin_b[0] - origin_a[0],
        origin_b[1] - origin_a[1],
        origin_b[2] - origin_a[2],
    )
    return _dot(delta, normal_a) * 1000.0


def gap_literal(gap_mm: float, unit: str = 'inch') -> str:
    """``0.25 * inch`` — the constant the existing emit path writes."""
    unit = (unit or 'inch').strip() or 'inch'
    per = _MM_PER_UNIT.get(unit, 1.0)
    return f'{format_magnitude(float(gap_mm) / per)} * {unit}'


def axis_ends(corridor: Corridor
              ) -> tuple[tuple[float, float, float],
                         tuple[float, float, float]]:
    """Segment along an axis corridor, metres. Signed extent is unused."""
    e = abs(float(corridor.extent_m))
    o, d = corridor.origin, corridor.direction
    return (
        (o[0] - e * d[0], o[1] - e * d[1], o[2] - e * d[2]),
        (o[0] + e * d[0], o[1] + e * d[1], o[2] + e * d[2]),
    )


def face_quad(corridor: Corridor
              ) -> tuple[tuple[float, float, float], ...]:
    """Four corners of a face-corridor (or ghost) quad, metres."""
    x, y = _plane_axes(corridor.direction)
    e = abs(float(corridor.extent_m))
    o = corridor.origin
    corners = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        corners.append((
            o[0] + sx * e * x[0] + sy * e * y[0],
            o[1] + sx * e * x[1] + sy * e * y[1],
            o[2] + sx * e * x[2] + sy * e * y[2],
        ))
    return tuple(corners)


def gap_ends(corridor
             ) -> Optional[tuple[tuple[float, float, float],
                                 tuple[float, float, float]]]:
    """Live gap on the axis: face A → ghost of face B.

    Prefers ``corridor.tip`` (baked by the live session). Otherwise
    a *signed* ``extent_m`` along ``direction`` — negative gap goes
    the other way. Never invents an 8 mm unsigned stand-in.
    """
    origin = _as_xyz(getattr(corridor, 'origin', None))
    if origin is None:
        return None
    tip = _as_xyz(getattr(corridor, 'tip', None))
    if tip is not None:
        return (origin, tip)
    direction = _unit(getattr(corridor, 'direction', None))
    if direction is None:
        return None
    try:
        signed_m = float(corridor.extent_m)
    except (TypeError, ValueError):
        return None
    return (origin, _add(origin, direction, signed_m))


def gap_span_m(corridor) -> float:
    """World length of A→ghost, metres."""
    ends = gap_ends(corridor)
    if ends is None:
        return 0.0
    a, b = ends
    return math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
                     + (b[2] - a[2]) ** 2)


def gap_is_flush(corridor) -> bool:
    """True when A→ghost is at or below the flush floor — no gap ink."""
    return gap_span_m(corridor) <= FLUSH_MM / 1000.0


# Instance methods below keep these names; the wrappers call the aliases
# so they do not recurse into themselves.
_mark_axis_ends = axis_ends
_mark_face_quad = face_quad
_mark_gap_ends = gap_ends


def infer_kind(gap_mm: float, pinned: str = '') -> str:
    """Distance when the gap is real; coincident when flush — unless pinned."""
    if pinned in (KIND_COINCIDENT, KIND_DISTANCE):
        return pinned
    if abs(float(gap_mm)) <= FLUSH_MM:
        return KIND_COINCIDENT
    return KIND_DISTANCE


@dataclass(frozen=True)
class Corridor:
    """One drawable snap guide, in SI metres.

    ``kind`` is ``axis`` (line along the face normal), ``face``
    (the plane of the first face), ``ghost`` (the moving face),
    or ``gap`` (the live segment on the axis). ``active`` is the
    corridor the current aim is riding. Missing world anchors
    produce no marks — the origin is not a stand-in.
    """

    kind: str
    origin: tuple[float, float, float]
    direction: tuple[float, float, float]
    label: str
    active: bool = False
    extent_m: float = _MIN_EXTENT_M
    #: Far end of a live gap (ghost of face B). Overlay reads this
    #: rather than reconstructing from a blank session.
    tip: Optional[tuple[float, float, float]] = None


@dataclass(frozen=True)
class GapPreview:
    """Live gap lettering for the current scrub. No remaining-DOF claim."""

    kind: str
    corridor: str
    gap_mm: float
    snapped: bool
    banner: str
    value: str = ''
    ghost_origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    @property
    def coincident(self) -> bool:
        return self.kind == KIND_COINCIDENT

    @property
    def dof(self) -> str:
        """Status lettering. Kept so older callers still read a sentence."""
        return self.banner


# Older name — the preview never claimed remaining DOF.
DofPreview = GapPreview


def corridor_marks(corridors: Sequence[Corridor]) -> tuple[Corridor, ...]:
    """Stable tuple the overlay can paint. Empty when snap is off."""
    return tuple(corridors or ())


class MateSnapSession:
    """Axis / face corridors + live gap, from two picks to a commit.

    ``kind`` may be pinned to Distance or Coincident (the palette
    path). Empty means the scrub infers: flush is coincident, a
    leftover gap is distance.

    Corridors are world marks. No face anchor means no guides —
    inventing a line through the origin is the fake the overlay
    must refuse.
    """

    def __init__(self):
        self._active = False
        self._kind = ''
        self._gap_mm = 0.0
        self._initial_gap_mm = 0.0
        self._dragged = False
        self._world = False
        self._origin = (0.0, 0.0, 0.0)
        self._origin_b = None
        self._normal = (0.0, 0.0, 1.0)
        self._extent_m = None
        self._unit = 'inch'

    @property
    def active(self) -> bool:
        return self._active

    @property
    def has_world(self) -> bool:
        """True when both faces sit in world — not a lone origin."""
        return self._active and self._world and self._origin_b is not None

    @property
    def kind(self) -> str:
        return infer_kind(self._gap_mm, self._kind)

    @property
    def pinned_kind(self) -> str:
        return self._kind

    @property
    def gap_mm(self) -> float:
        return self._gap_mm

    @property
    def dragged(self) -> bool:
        return self._dragged

    def begin(self, picks: Sequence = (), *, kind: str = '',
              anchors: Sequence = (), length_unit: str = 'inch',
              bbox=None) -> str:
        """Enter the gap scrubber. ``kind`` pins Distance / Coincident."""
        self._active = True
        self._kind = kind if kind in (KIND_COINCIDENT, KIND_DISTANCE) else ''
        self._dragged = False
        self._world = False
        self._origin_b = None
        self._extent_m = None
        self._unit = (length_unit or 'inch').strip() or 'inch'
        origin, normal = (None, None)
        if anchors:
            origin, normal = _anchor_from(anchors[0])
        if origin is not None and normal is not None:
            self._origin = origin
            self._normal = normal
            self._gap_mm = initial_gap_mm(anchors)
            self._initial_gap_mm = self._gap_mm
            if len(anchors) > 1:
                other, _ = _anchor_from(anchors[1])
                if other is not None:
                    self._origin_b = other
                    self._world = True
        else:
            self._origin = (0.0, 0.0, 0.0)
            self._normal = (0.0, 0.0, 1.0)
            self._gap_mm = 0.0
            self._initial_gap_mm = 0.0
        if self._kind == KIND_COINCIDENT:
            self._gap_mm = 0.0
        extent = extent_from_bbox(bbox, self._origin, self._normal)
        if extent is not None:
            self._extent_m = extent
        # picks are accepted only so a caller can pass the session's
        # own list without a second lookup — geometry lives on anchors.
        _ = picks
        return SNAP_KIND_STARTED if self._kind else SNAP_STARTED

    def pin_kind(self, kind: str) -> str:
        """Palette chose Distance or Coincident — keep riding corridors."""
        if not self._active:
            return self.begin(kind=kind)
        if kind in (KIND_COINCIDENT, KIND_DISTANCE):
            self._kind = kind
            if kind == KIND_COINCIDENT:
                self._gap_mm = 0.0
        return SNAP_KIND_STARTED

    def drag(self, delta_mm: float) -> GapPreview:
        """Nudge the live gap (tests / a numeric step). Prefer ``map_ray``."""
        if not self._active:
            return self.preview()
        if self._kind == KIND_COINCIDENT:
            self._gap_mm = 0.0
            self._dragged = True
            return self.preview()
        self._gap_mm = float(self._gap_mm) + float(delta_mm)
        self._dragged = True
        if self._kind != KIND_DISTANCE and abs(self._gap_mm) <= FLUSH_MM:
            self._gap_mm = 0.0
        return self.preview()

    def set_gap_mm(self, gap_mm: float) -> GapPreview:
        """Replace the live gap (tests / a click that names a number)."""
        if not self._active:
            return self.preview()
        if self._kind == KIND_COINCIDENT:
            self._gap_mm = 0.0
        else:
            self._gap_mm = float(gap_mm)
            if self._kind != KIND_DISTANCE and abs(self._gap_mm) <= FLUSH_MM:
                self._gap_mm = 0.0
        self._dragged = True
        return self.preview()

    def map_ray(self, ray_origin, ray_direction) -> GapPreview:
        """Aim the pointer at the corridor axis or face plane in world.

        A hit on the face square rides the face corridor (flush) unless
        Distance is pinned. Otherwise the closest point on the axis
        sets the live gap. No world anchors: the gap is left alone —
        inventing a screen-Y scale is the mapping this refuses.
        """
        if not self._active:
            return self.preview()
        if not self._world:
            return self.preview()
        if self._kind == KIND_COINCIDENT:
            self._gap_mm = 0.0
            self._dragged = True
            return self.preview()
        extent = self._extent()
        hit = ray_plane_hit(ray_origin, ray_direction, self._origin,
                            self._normal)
        if (hit is not None
                and self._kind != KIND_DISTANCE
                and point_in_face_extent(hit, self._origin, self._normal,
                                         extent)):
            self._gap_mm = 0.0
            self._dragged = True
            return self.preview()
        t_m = closest_axis_t(ray_origin, ray_direction,
                             self._origin, self._normal)
        if t_m is None:
            return self.preview()
        self._gap_mm = float(t_m) * 1000.0
        self._dragged = True
        if self._kind != KIND_DISTANCE and abs(self._gap_mm) <= FLUSH_MM:
            self._gap_mm = 0.0
        return self.preview()

    def ghost_origin(self) -> tuple[float, float, float]:
        """World point of the moving face, metres."""
        if not self._world:
            return self._origin
        if self._origin_b is not None:
            delta_m = (self._gap_mm - self._initial_gap_mm) / 1000.0
            return _add(self._origin_b, self._normal, delta_m)
        return _add(self._origin, self._normal, self._gap_mm / 1000.0)

    def preview(self) -> GapPreview:
        kind = self.kind
        if kind == KIND_COINCIDENT:
            corridor = CORRIDOR_FACE
            lettering = GAP_FACE
        elif kind == KIND_DISTANCE:
            corridor = CORRIDOR_AXIS
            lettering = GAP_AXIS
        else:
            corridor = ''
            lettering = GAP_FREE
        value = ''
        if kind == KIND_DISTANCE:
            value = gap_literal(self._gap_mm, self._unit)
            lettering = f'{GAP_AXIS} — {value}'
        banner = lettering if self._active else ''
        return GapPreview(
            kind=kind,
            corridor=corridor,
            gap_mm=self._gap_mm,
            snapped=self._active and bool(kind),
            banner=banner,
            value=value,
            ghost_origin=self.ghost_origin(),
        )

    def _extent(self) -> float:
        if self._extent_m is not None:
            return float(self._extent_m)
        if self._world and self._origin_b is not None:
            delta = (
                self._origin_b[0] - self._origin[0],
                self._origin_b[1] - self._origin[1],
                self._origin_b[2] - self._origin[2],
            )
            span = math.sqrt(delta[0] ** 2 + delta[1] ** 2 + delta[2] ** 2)
            return max(span * 1.25, abs(self._gap_mm) / 1000.0, _MIN_EXTENT_M)
        return max(abs(self._gap_mm) / 1000.0, _MIN_EXTENT_M)

    def corridors(self) -> tuple[Corridor, ...]:
        """Axis + face + ghost + live gap. Empty without world anchors."""
        if not self._active or not self._world:
            return ()
        preview = self.preview()
        extent = self._extent()
        ghost = self.ghost_origin()
        signed_m = self._gap_mm / 1000.0
        marks = [
            Corridor(
                kind=CORRIDOR_AXIS,
                origin=self._origin,
                direction=self._normal,
                label=CORRIDOR_AXIS_LABEL,
                active=preview.corridor == CORRIDOR_AXIS,
                extent_m=extent,
            ),
            Corridor(
                kind=CORRIDOR_FACE,
                origin=self._origin,
                direction=self._normal,
                label=CORRIDOR_FACE_LABEL,
                active=preview.corridor == CORRIDOR_FACE,
                extent_m=extent,
            ),
            Corridor(
                kind=CORRIDOR_GHOST,
                origin=ghost,
                direction=self._normal,
                label=CORRIDOR_GHOST_LABEL,
                active=True,
                extent_m=extent,
            ),
        ]
        if abs(self._gap_mm) > FLUSH_MM:
            gap_label = preview.value or GAP_AXIS
            marks.append(Corridor(
                kind=CORRIDOR_GAP,
                origin=self._origin,
                direction=self._normal,
                label=gap_label,
                active=True,
                extent_m=signed_m,
                tip=ghost,
            ))
        return tuple(marks)

    def face_quad(self, corridor: Corridor
                  ) -> tuple[tuple[float, float, float], ...]:
        return _mark_face_quad(corridor)

    def axis_ends(self, corridor: Corridor
                  ) -> tuple[tuple[float, float, float],
                             tuple[float, float, float]]:
        return _mark_axis_ends(corridor)

    def gap_ends(self, corridor: Corridor
                 ) -> Optional[tuple[tuple[float, float, float],
                                     tuple[float, float, float]]]:
        """A→ghost from the live mark. Flush is ~0 / omitted from corridors."""
        return _mark_gap_ends(corridor)

    def reset(self) -> None:
        self._active = False
        self._kind = ''
        self._gap_mm = 0.0
        self._initial_gap_mm = 0.0
        self._dragged = False
        self._world = False
        self._origin = (0.0, 0.0, 0.0)
        self._origin_b = None
        self._normal = (0.0, 0.0, 1.0)
        self._extent_m = None


__all__ = [
    'CORRIDOR_AXIS', 'CORRIDOR_FACE', 'CORRIDOR_GAP', 'CORRIDOR_GHOST',
    'CORRIDOR_AXIS_LABEL', 'CORRIDOR_FACE_LABEL', 'CORRIDOR_GHOST_LABEL',
    'GAP_AXIS', 'GAP_FACE', 'GAP_FREE',
    'FLUSH_MM', 'PAIR_CLEARED', 'SNAP_COMMIT_DRAG_PX',
    'SNAP_KIND_STARTED', 'SNAP_NEEDS_WORLD', 'SNAP_STARTED',
    'Corridor', 'DofPreview', 'GapPreview', 'MateSnapSession',
    'axis_ends', 'closest_axis_t', 'corridor_marks',
    'drag_past_commit_threshold', 'extent_from_bbox', 'face_quad',
    'gap_ends', 'gap_is_flush', 'gap_literal', 'gap_span_m',
    'infer_kind', 'initial_gap_mm', 'point_in_face_extent',
    'ray_plane_hit',
]
