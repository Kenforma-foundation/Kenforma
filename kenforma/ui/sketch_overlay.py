"""
kenforma.ui.sketch_overlay
==========================
SketchOverlay — draws sketch entities and reference planes as 3D
wireframe lines projected onto the screen using QPainter, rendered
on top of the OpenGL SDF viewport.

This is Approach 2: no GLSL changes needed. The overlay is a
transparent QWidget child of KenformaGLViewport. QPainter draws
lines by projecting 3D world coordinates through the camera matrix.

What gets drawn
---------------
- Reference planes (XY, XZ, YZ) — translucent colored grid rectangles
- Sketch entities — lines, circles, arcs, ellipses and
  interpolation curves as colored wireframe in 3D space,
  positioned on their sketch plane at the correct depth offset.
  A rectangle or polygon is N lines; a slot is two lines and two
  arcs; a spline is the kernel's ``evaluate()`` polyline of
  ``sk.curve_points``. The overlay does not invent a rectangle,
  polygon, slot, or spline primitive. An ellipse is a real
  ``SketchEllipse`` (the kernel SDF already exists). Selected
  overlay entities (constraint picks, or the line a trim /
  extend / split just aimed at) are peach and thicker.
- Constraint-system chrome — under / over / well constrained from
  ``ConstraintSystemStatus`` (Jacobian rank). Each sketch's stroke
  colour and a top-left chip. No AIDL DSL emit.
- Mate-distance gaps — a dimension line between the two face
  points of each ``mate_distance``, labelled with the file gap.

Each is toggled independently via the eye button in FeatureTreePanel.

Projection
----------
World pos → clip space via MVP matrix → NDC → screen pixels.
The camera matrix is reconstructed from the OrbitCamera each frame.
The vertical frustum matches the SDF shader: ``uv.y`` runs to ±0.5,
so NDC ±1 maps to ``0.5 * tan(fov/2)``, not ``tan(fov/2)``. See
:mod:`kenforma.gpu.projection`. A classic ``gluPerspective`` matrix
is twice as wide and paints an XZ sketch at half the solid's
screen radius (#3037).
"""

from __future__ import annotations

import functools
import math
import time
from typing import Optional, TYPE_CHECKING

import numpy as np

from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.camera import screen_up
from kenforma.ui.sketch_trim_preview import (
    GROW_STROKE_RGBA, REMOVE_STROKE_RGBA, REMOVE_STROKE_WIDTH,
)

try:
    from PyQt6.QtWidgets import QWidget
    from PyQt6.QtCore import Qt, QPointF, QRect, QRectF
    from PyQt6.QtGui import QPainter, QPen, QColor, QFont, QBrush, QPolygonF
    _QT = True
except ImportError:
    _QT = False

if TYPE_CHECKING:
    from kenforma.ui.gl_viewport import OrbitCamera
    from kenforma.part import Part, ReferencePlane, FeatureNode


# ── Colors ────────────────────────────────────────────────────────────────────
#
# Held as plain (r, g, b, a) tuples rather than QColor instances. The
# table used to be built at import time by calling QColor directly,
# which defeated this module's own Qt guard: without PyQt6 the import
# raised NameError on the first entry instead of setting _QT = False and
# carrying on. Data now, QColor at the point of use.
_SKETCH_RGBA: dict = {
    'active':     (137, 220, 235, 200),   # teal   — selected sketch
    'inactive':   (137, 220, 235, 90),    # teal   — other sketches
    'plane_xy':   (100, 210, 130, 50),    # green  — XY plane
    'plane_xz':   (89,  180, 250, 50),    # blue   — XZ plane
    'plane_yz':   (243, 139, 168, 50),    # red    — YZ plane
    'plane_line': (120, 120, 150, 100),
    'datum_plane': (250, 179, 135, 70),
    'sdf_notice': (250, 179, 135, 230),
    'rollback':   (249, 226, 175, 160),   # yellow — rollback bar
    'on_plane':   (137, 220, 235, 70),    # teal   — picked sketch plane
    'axis_x':     (243, 139, 168, 220),   # red    — sketch +X
    'axis_y':     (100, 210, 130, 220),   # green  — sketch +Y
    'selected':   (249, 226, 175, 230),   # peach  — selected overlay entity
    'hover':      (255, 140, 0, 255),     # SW orange — entity preselection
    # Parked on #3211: amber #F5B842 (r>g>b). Tests require != selected
    # and != hover; no theme role is amber without colliding.
    'inference':  (245, 184, 66, 230),    # amber — live H/V snap guide
    'trim_remove': REMOVE_STROKE_RGBA,    # Power Trim span to drop
    # Parked on #3211: grow green #64D282. No green theme role.
    'trim_grow':   GROW_STROKE_RGBA,      # Extend span to add
    'construction': (203, 166, 247, 220), # mauve  — construction centerline
    # AIDL DOF chrome — ConstraintSystemStatus (Jacobian rank, #634/#649).
    'underconstrained': (137, 220, 235, 200),  # teal  — under
    'well_constrained': (205, 214, 244, 220),  # paper — well
    'overconstrained':  (243, 139, 168, 220),  # red   — over
    # Row 11 sketch-definition states. conflict yellow is the same
    # tuple as selected — chip text and a DashLine / ⚠ cue (#3417).
    # unsolvable aliases overconstrained red; "!" / "?" split them.
    # dangling peach is parked on #3211 (no peach/brown role; error
    # would collapse vs unsolvable). driven is theme sage for
    # reference dimensions.
    'conflict':         (249, 226, 175, 230),  # yellow — same as selected
    'unsolvable':       (243, 139, 168, 220),  # red    — alias of overconstrained
    'dangling':         (250, 179, 135, 230),  # peach #FAB387 — #3211
    'driven':           (143, 160, 120, 255),  # sage   — reference ink (#3421)
    # D7 presentation viewer — leaders + labels + filled Y14.2 arrows
    # from PresentationPlacement. Peach so they do not look like sketches.
    # Leader/text/arrow peach #FAB387 parked on #3211 (no peach role).
    'presentation_leader': (250, 179, 135, 230),
    'presentation_span':   (249, 226, 175, 180),
    'presentation_text':   (250, 179, 135, 255),
    'presentation_arrow':  (250, 179, 135, 255),
    # Mate-distance overlay — teal family so a gap is not a PMI leader.
    'mate_distance':          (137, 220, 235, 200),
    'mate_distance_selected': (249, 226, 175, 255),
    # Gap-scrubber corridors — mauve family so they read as mate, not PMI.
    'mate_corridor':          (203, 166, 247, 180),
    'mate_corridor_active':   (245, 194, 231, 230),
    'mate_corridor_face':     (203, 166, 247, 50),
    'mate_corridor_ghost':    (245, 194, 231, 90),
    'mate_corridor_gap':      (245, 194, 231, 230),
}


def sketch_rgba_for_theme(theme=None) -> dict:
    """Copy of the overlay table with #3366 roles from ``theme``."""
    from kenforma.ui.theme import (
        INACTIVE_SKETCH_ALPHA, SKETCH_PLANE_TINT_ALPHA,
        SKETCH_PLANE_TINT_ROLE, current_theme,
    )
    t = theme or current_theme()
    table = dict(_SKETCH_RGBA_SHIPPED)
    table.update({
        'active': t.rgba8('sketch_under_defined', 200),
        'inactive': t.rgba8('sketch_under_defined', INACTIVE_SKETCH_ALPHA),
        'on_plane': t.rgba8(SKETCH_PLANE_TINT_ROLE, SKETCH_PLANE_TINT_ALPHA),
        'selected': t.rgba8('selection', 230),
        'hover': t.rgba8('hover'),
        'construction': t.rgba8('construction', 255),
        'underconstrained': t.rgba8('sketch_under_defined', 200),
        'well_constrained': t.rgba8('sketch_fully_defined', 220),
        'overconstrained': t.rgba8('error', 220),
        'conflict': t.rgba8('selection', 230),
        'unsolvable': t.rgba8('error', 220),
        'driven': t.rgba8('dimension_driven', 255),  # sketch_dimension.REFERENCE_ALPHA
        'rollback': t.rgba8('selection', 160),
        'trim_remove': t.rgba8('error'),
        'presentation_span': t.rgba8('selection', 180),
        'mate_distance': t.rgba8('sketch_under_defined', 200),
        'mate_distance_selected': t.rgba8('selection', 255),
        'mate_corridor': t.rgba8('construction', 180),
        'mate_corridor_active': t.rgba8('construction', 230),
        'mate_corridor_face': t.rgba8('construction', 50),
        'mate_corridor_ghost': t.rgba8('construction', 90),
        'mate_corridor_gap': t.rgba8('construction', 230),
    })
    return table


_SKETCH_RGBA_SHIPPED = dict(_SKETCH_RGBA)
_SKETCH_RGBA.update(sketch_rgba_for_theme())


# Constraint chip while the shared notice is hidden. The label stays
# at (8, 8). When it is showing, the chip drops below it.
CONSTRAINT_CHIP_X = 12
CONSTRAINT_CHIP_BASELINE = 16


# ── Reference-plane visibility ────────────────────────────────────────────────
#
# The feature tree's eye button toggles a reference plane on and off in
# this overlay. It used to do that by writing ``plane._visible`` onto the
# ReferencePlane — but ReferencePlane is a frozen dataclass, so the write
# raised FrozenInstanceError out of a Qt slot and the overlay's
# ``getattr(plane, '_visible', False)`` was therefore always False. The
# toggle crashed and the feature had never worked.
#
# The state belongs to the UI, not to the kernel's value object, so the
# UI keeps it: a set of plane names, owned here because this is where it
# is read. ReferencePlane is the kernel seat's type and is not touched.

_VISIBLE_PLANES: set = set()


# Shaped-curve overlay tessellation. Chord error is measured in UV
# metres and compared to 0.25 device px at the current view scale.
# Scale is log-bucketed (4 buckets per doubling) so an orbit/zoom
# does not mint a cache key per frame; tessellate at the bucket's
# upper edge so the 0.25 px bound still holds inside the bucket.
_SHAPED_CHORD_PX = 0.25
# Face Curves ghost (UXC D3 / #4320): the direction in play is a 3.0 px
# sage DashLine at full alpha; the other direction is 1.5 px with a
# sparser dash at LINKED_DIM_ALPHA so the composited stroke stays ≥3:1.
LINKED_EMPHASIS_WIDTH = 3.0
LINKED_DIM_ALPHA = 215
LINKED_DIM_DASH = (2, 4)
# The sampler estimates a span's chord error from t = 1/4, 1/2, 3/4 only,
# which under-reads the true maximum (by up to ~5.4% in a seeded sweep of
# conics and parabolas). A span is accepted at 0.9 of the bound so the
# true error stays <= 0.25 px (#4305 UXC FU-4).
_SHAPED_ACCEPT = 0.9
_SHAPED_MAX_POINTS = 1024
_DEFAULT_SHAPED_PX_PER_M = 2000.0
_SHAPED_BUCKETS_PER_DOUBLING = 4
_SHAPED_CACHE_MAX = 256
_SHAPED_SAMPLE_CACHE: dict = {}


def _project_float(pt3: np.ndarray, mvp: np.ndarray, w: int, h: int):
    """Like ``_project`` but keeps sub-pixel screen coordinates."""
    p4 = mvp @ np.array([pt3[0], pt3[1], pt3[2], 1.0])
    if abs(p4[3]) < 1e-6 or p4[2] / p4[3] > 1.0:
        return None
    ndc = p4[:3] / p4[3]
    sx = (float(ndc[0]) * 0.5 + 0.5) * w
    sy = (1.0 - (float(ndc[1]) * 0.5 + 0.5)) * h
    return (sx, sy)


def _uv_px_per_m(mvp, w, h, frame, uv=(0.0, 0.0)) -> float:
    """Device pixels per sketch-UV metre at ``uv``."""
    from kenforma.ui.sketch_draw import world_from_uv

    if mvp is None or frame is None or int(w) < 1 or int(h) < 1:
        return _DEFAULT_SHAPED_PX_PER_M
    step = 0.001
    try:
        origin = _project_float(
            np.array(world_from_uv(frame, float(uv[0]), float(uv[1]))),
            mvp, w, h)
        along_u = _project_float(
            np.array(world_from_uv(
                frame, float(uv[0]) + step, float(uv[1]))),
            mvp, w, h)
        along_v = _project_float(
            np.array(world_from_uv(
                frame, float(uv[0]), float(uv[1]) + step)),
            mvp, w, h)
    except (AttributeError, TypeError, ValueError):
        return _DEFAULT_SHAPED_PX_PER_M
    if origin is None:
        return _DEFAULT_SHAPED_PX_PER_M
    su = 0.0 if along_u is None else math.hypot(
        along_u[0] - origin[0], along_u[1] - origin[1]) / step
    sv = 0.0 if along_v is None else math.hypot(
        along_v[0] - origin[0], along_v[1] - origin[1]) / step
    scale = max(su, sv)
    if scale <= 1e-9:
        return _DEFAULT_SHAPED_PX_PER_M
    return float(scale)


def _as_uv(pt):
    return (float(pt[0]), float(pt[1]))


def _shaped_curve_evaluator(curve):
    """Point-at-parameter on ``[0, 1]``, or None when the curve cannot eval."""
    parameter_of = getattr(curve, 'parameter_of', None)
    point_at = getattr(curve, 'point_at', None)
    if callable(parameter_of) and callable(point_at):
        u0 = float(parameter_of(curve.start))
        u1 = float(parameter_of(curve.end))

        def ev(t, u0=u0, u1=u1, point_at=point_at):
            return point_at(u0 + (u1 - u0) * float(t))

        return ev
    if callable(point_at):
        return point_at
    evaluate_at = getattr(curve, 'evaluate_at', None)
    if callable(evaluate_at):
        def ev(t, evaluate_at=evaluate_at):
            row = evaluate_at(t)
            return (float(row[0]), float(row[1]))

        return ev
    return None


def _adaptive_uv_polyline(eval_at, px_per_m):
    """UV polyline whose chord error is ``<= 0.25`` device px.

    Recursive subdivision on ``[0, 1]`` using ``eval_at``. An S-curve
    whose parametric midpoint sits on the chord is still split: each
    interval checks t = 1/4, 1/2, 3/4 against ``_SHAPED_ACCEPT`` of the
    bound, since three samples under-read the true error. Capped at 1024
    points.
    """
    scale = float(px_per_m)
    if not math.isfinite(scale) or scale <= 0.0:
        scale = _DEFAULT_SHAPED_PX_PER_M
    tol_m = _SHAPED_CHORD_PX * _SHAPED_ACCEPT / scale
    p0 = _as_uv(eval_at(0.0))
    p1 = _as_uv(eval_at(1.0))
    pts = [p0]

    def rec(ta, pa, tb, pb, depth):
        if len(pts) >= _SHAPED_MAX_POINTS - 1:
            return
        if depth >= 12 or abs(tb - ta) <= 1e-15:
            return
        if math.hypot(pb[0] - pa[0], pb[1] - pa[1]) <= 1e-15:
            return
        dt = tb - ta
        tm = ta + 0.5 * dt
        pm = _as_uv(eval_at(tm))
        pq = _as_uv(eval_at(ta + 0.25 * dt))
        pr = _as_uv(eval_at(ta + 0.75 * dt))
        err = max(
            _point_segment_dist(pm[0], pm[1], pa[0], pa[1], pb[0], pb[1]),
            _point_segment_dist(pq[0], pq[1], pa[0], pa[1], pb[0], pb[1]),
            _point_segment_dist(pr[0], pr[1], pa[0], pa[1], pb[0], pb[1]),
        )
        if err <= tol_m:
            return
        rec(ta, pa, tm, pm, depth + 1)
        if len(pts) < _SHAPED_MAX_POINTS - 1:
            pts.append(pm)
        rec(tm, pm, tb, pb, depth + 1)

    rec(0.0, p0, 1.0, p1, 0)
    if pts[-1] != p1:
        if len(pts) >= _SHAPED_MAX_POINTS:
            pts[-1] = p1
        else:
            pts.append(p1)
    return pts


def _shaped_geom_key(curve):
    name = str(getattr(curve, 'name', '') or '')
    parameter_of = getattr(curve, 'parameter_of', None)
    point_at = getattr(curve, 'point_at', None)
    if callable(parameter_of) and callable(point_at):
        return (
            name, 'parabola',
            (float(curve.focus.x), float(curve.focus.y)),
            (float(curve.vertex.x), float(curve.vertex.y)),
            (float(curve.start.x), float(curve.start.y)),
            (float(curve.end.x), float(curve.end.y)),
        )
    if callable(point_at) and getattr(curve, 'rho', None) is not None:
        return (
            name, 'conic',
            (float(curve.start.x), float(curve.start.y)),
            (float(curve.apex.x), float(curve.apex.y)),
            (float(curve.end.x), float(curve.end.y)),
            float(curve.rho),
        )
    poles = getattr(curve, 'control_points', None)
    if poles is not None:
        return (
            name, 'spline', int(getattr(curve, 'degree', 0) or 0),
            tuple((float(p.x), float(p.y)) for p in poles),
        )
    return (name, id(curve))


def _shaped_finite_scale(px_per_m) -> float:
    if px_per_m is None:
        return _DEFAULT_SHAPED_PX_PER_M
    try:
        scale = float(px_per_m)
    except (TypeError, ValueError):
        return _DEFAULT_SHAPED_PX_PER_M
    if not math.isfinite(scale) or scale <= 0.0:
        return _DEFAULT_SHAPED_PX_PER_M
    return scale


def _shaped_bucket_index(px_per_m) -> int:
    """Log2 bucket: 4 slots per doubling of ``px_per_m``."""
    scale = _shaped_finite_scale(px_per_m)
    return math.floor(math.log2(scale) * _SHAPED_BUCKETS_PER_DOUBLING)


def _shaped_bucket_scale(px_per_m) -> float:
    """Upper edge of the log-bucket containing ``px_per_m``.

    Tessellating at this scale (never the raw frame scale) keeps
    chord error ``<= 0.25`` device px for every scale in the bucket.
    """
    index = _shaped_bucket_index(px_per_m)
    return 2.0 ** ((index + 1) / _SHAPED_BUCKETS_PER_DOUBLING)


def _shaped_cache_put(key, samples) -> None:
    """Insert ``key``; drop the oldest entry when over the FIFO cap."""
    cache = _SHAPED_SAMPLE_CACHE
    cache[key] = samples
    while len(cache) > _SHAPED_CACHE_MAX:
        cache.pop(next(iter(cache)))


def _shaped_curve_samples(sketch, px_per_m=None):
    """``(entity, samples)`` for each conic, parabola and style spline.

    Samples are sketch-UV metres, adaptively tessellated so the chord
    deviation is ``<= 0.25`` device px at ``px_per_m``. The view scale
    is log-bucketed (4 per doubling) and the polyline is built at the
    bucket's upper edge; paint and idle-pick share this helper (and
    its entity+bucket FIFO). A curve that cannot be sampled is
    skipped, like an ellipse.
    """
    bucket = _shaped_bucket_index(px_per_m)
    tess_scale = _shaped_bucket_scale(px_per_m)
    groups = (
        getattr(sketch, '_conics', None),
        getattr(sketch, '_parabolas', None),
        getattr(sketch, '_style_splines', None),
    )
    for group in groups:
        if not group:
            continue
        for curve in group.values():
            try:
                key = (_shaped_geom_key(curve), bucket)
                samples = _SHAPED_SAMPLE_CACHE.get(key)
                if samples is None:
                    eval_at = _shaped_curve_evaluator(curve)
                    if eval_at is None:
                        continue
                    samples = _adaptive_uv_polyline(eval_at, tess_scale)
                    _shaped_cache_put(key, samples)
                yield curve, samples
            except (AttributeError, TypeError, ValueError,
                    ZeroDivisionError, IndexError):
                continue


_ROLE_LEG_ALPHA = 0.5
_ROLE_LEG_WIDTH = 1.0
# An idle cue is raised from half alpha until it reaches the 3:1
# non-text contrast on both viewport gradient ends, but never past
# 0.7 of the curve alpha, so it stays below the curve (#4298 UXC).
_ROLE_LEG_MIN_CONTRAST = 3.0
_ROLE_LEG_ALPHA_CAP = 0.7


@functools.lru_cache(maxsize=64)
def _role_leg_alpha(rgb: str, alpha: int, backs: tuple) -> int:
    """Leg alpha for a curve ``rgb`` at ``alpha`` over ``backs``.

    Half the curve alpha when that already reaches
    ``_ROLE_LEG_MIN_CONTRAST`` on every background (hover, selected);
    otherwise the least alpha that does, capped at
    ``_ROLE_LEG_ALPHA_CAP`` of the curve alpha.
    """
    from kenforma.ui.theme import composite_hex, contrast_ratio
    low = max(1, int(round(alpha * _ROLE_LEG_ALPHA)))
    high = max(low, int(round(alpha * _ROLE_LEG_ALPHA_CAP)))
    for value in range(low, high + 1):
        if all(contrast_ratio(composite_hex(rgb, back, value), back)
               >= _ROLE_LEG_MIN_CONTRAST for back in backs):
            return value
    return high


def _shaped_role_legs(curve):
    """UV chains that show how a shaped curve is built (#4294 UXC F2).

    A conic gets its two legs ``start -> apex -> end``; a style spline
    gets its control polygon. A parabola has none: its focus is a
    ``+`` glyph instead. Same raw point coordinates the curve's own
    polyline uses, so a leg meets the curve at its ends.
    """
    try:
        apex = getattr(curve, 'apex', None)
        if apex is not None and getattr(curve, 'rho', None) is not None:
            pts = (curve.start, apex, curve.end)
        else:
            poles = getattr(curve, 'control_points', None)
            if not poles or getattr(curve, 'focus', None) is not None:
                return []
            pts = tuple(poles)
        chain = [(float(p.x), float(p.y)) for p in pts]
    except (AttributeError, TypeError, ValueError):
        return []
    return [chain] if len(chain) >= 2 else []


def _parabola_focus_ids(sketch) -> set:
    """``id`` of every sketch point that is a parabola's focus."""
    out = set()
    for para in (getattr(sketch, '_parabolas', None) or {}).values():
        focus = getattr(para, 'focus', None)
        if focus is not None:
            out.add(id(focus))
    return out


def _plane_key(plane) -> str:
    return str(getattr(plane, 'name', plane))


def plane_is_visible(plane) -> bool:
    """True if this reference plane should be drawn. Hidden by default."""
    return _plane_key(plane) in _VISIBLE_PLANES


def set_plane_visible(plane, visible: bool) -> None:
    """Show or hide a reference plane in the overlay."""
    key = _plane_key(plane)
    if visible:
        _VISIBLE_PLANES.add(key)
    else:
        _VISIBLE_PLANES.discard(key)


def toggle_plane_visible(plane) -> bool:
    """Flip a plane's visibility and return its new state."""
    visible = not plane_is_visible(plane)
    set_plane_visible(plane, visible)
    return visible


def reset_plane_visibility() -> None:
    """Forget every plane's state — all hidden again."""
    _VISIBLE_PLANES.clear()


#: Offset of the live H/V letter from the snapped tip, logical pixels.
HV_INFERENCE_GLYPH_AHEAD_PX = 10.0
HV_INFERENCE_GLYPH_UP_PX = -6.0
HV_INFERENCE_GLYPH_W_PX = 8.0


def hv_inference_glyph_offset(tip_x, viewport_w):
    """``(dx, dy)`` for the H/V letter. Flips at the right edge.

    Default is +10 / −6, same as the pre-#3144 overlay. A tip 7 px
    from the right edge (x=620 of 627) would paint the letter off
    the widget; the offset then mirrors to −10.
    """
    dx = HV_INFERENCE_GLYPH_AHEAD_PX
    try:
        tip = float(tip_x)
        width = float(viewport_w)
    except (TypeError, ValueError):
        return dx, HV_INFERENCE_GLYPH_UP_PX
    if tip + dx + HV_INFERENCE_GLYPH_W_PX > width:
        dx = -HV_INFERENCE_GLYPH_AHEAD_PX
    return dx, HV_INFERENCE_GLYPH_UP_PX


def hv_inference_guide_uv(start_uv, kind, span: float = 1.0):
    """UV endpoints of the dashed H/V guide through the fixed end."""
    try:
        u = float(start_uv[0])
        v = float(start_uv[1])
        reach = abs(float(span))
    except (TypeError, ValueError, IndexError):
        return None
    if reach <= 0.0:
        reach = 1.0
    key = str(kind or '')
    if key in ('V', 'vertical'):
        return (u, v - reach), (u, v + reach)
    return (u - reach, v), (u + reach, v)


def sketch_color(key: str) -> 'QColor':
    """The overlay colour for ``key`` as a QColor.

    Raises KeyError for an unknown key, exactly as the old dict lookup
    did — a typo in a colour name should fail loudly, not draw black.
    """
    return QColor(*_SKETCH_RGBA[key])


def _corner_mark(value):
    """``(uv, text)`` for a D2 / angle label, or None."""
    if value is None:
        return None
    if len(value) == 2 and isinstance(value[1], str):
        uv, text = value
        return ((float(uv[0]), float(uv[1])), str(text))
    return ((float(value[0]), float(value[1])), 'D2')


def preselection_color() -> 'QColor':
    """The 3D-face ``hover_face`` preselection token, as a QColor.

    Reads ``KenformaGLViewport.DEFAULT_EMPHASIS_COLORS`` at call time so
    a house-style override of that token is the colour this overlay
    paints. Import is deferred: the GL widget constructs this overlay.
    """
    from kenforma.ui.gl.viewport import KenformaGLViewport

    r, g, b = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS['hover_face']
    return QColor(
        int(round(float(r) * 255.0)),
        int(round(float(g) * 255.0)),
        int(round(float(b) * 255.0)),
        230,
    )


def _frames_match(left, right, tol: float = 1e-9) -> bool:
    """True when two sketch frames share origin and axes within ``tol``."""
    if left is None or right is None:
        return False
    for attr in ('origin', 'ax_x', 'ax_y'):
        a = getattr(left, attr, None)
        b = getattr(right, attr, None)
        if a is None or b is None:
            return False
        try:
            if any(abs(float(x) - float(y)) > tol for x, y in zip(a, b)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def _build_projection(camera, width: int, height: int) -> np.ndarray:
    """
    Build a 4×4 combined projection × view matrix from an OrbitCamera.
    Returns a (4,4) float64 ndarray.
    """
    pos    = camera.position().astype(np.float64)
    target = camera.target.astype(np.float64)
    raw = screen_up(camera)
    up = np.asarray(
        raw if raw is not None else (0.0, 0.0, 1.0), dtype=np.float64)

    # View matrix (look-at). pole_safe_basis is the shader's guard:
    # a look parallel to ``up`` (straight down, when up is +Z) stays
    # finite instead of dividing by a zero cross.
    _forward, right, up_axis = pole_safe_basis(pos, target, up)
    f = np.asarray(_forward, dtype=np.float64)
    r = np.asarray(right, dtype=np.float64)
    u = np.asarray(up_axis, dtype=np.float64)

    V = np.eye(4)
    V[0, :3] = r;    V[0, 3] = -np.dot(r, pos)
    V[1, :3] = u;    V[1, 3] = -np.dot(u, pos)
    V[2, :3] = -f;   V[2, 3] =  np.dot(f, pos)

    # Perspective. The fragment shader uses
    #   uv = (frag - res*0.5) / res.y
    #   rd = normalize(fwd + tan(fov/2) * (uv.x * right + uv.y * up))
    # so uv.y runs to ±0.5 and the visible half-height is
    # 0.5 * tan(fov/2), not tan(fov/2). A classic matrix that maps
    # NDC ±1 onto tan(fov/2) is twice as wide: the overlay then
    # draws at half the solid's screen radius (coffee_mug
    # finger_hole, #3037). Callers do not scale the field of view.
    fov_rad = math.radians(camera.fov)
    aspect  = width / max(height, 1)
    near, far = 0.001, 50.0
    t = math.tan(fov_rad / 2.0) * 0.5 * near
    r_val = t * aspect

    P = np.zeros((4, 4))
    P[0, 0] = near / r_val
    P[1, 1] = near / t
    P[2, 2] = -(far + near) / (far - near)
    P[2, 3] = -2.0 * far * near / (far - near)
    P[3, 2] = -1.0

    return P @ V


def _origin_quads(part, size: float):
    """``(key, plane, corners)`` for XY / XZ / YZ, in metres."""
    sz = float(size)
    return (
        ('xy', getattr(part, 'XY_plane', None),
         ((-sz, -sz, 0.0), (sz, -sz, 0.0), (sz, sz, 0.0), (-sz, sz, 0.0))),
        ('xz', getattr(part, 'XZ_plane', None),
         ((-sz, 0.0, -sz), (sz, 0.0, -sz), (sz, 0.0, sz), (-sz, 0.0, sz))),
        ('yz', getattr(part, 'YZ_plane', None),
         ((0.0, -sz, -sz), (0.0, sz, -sz), (0.0, sz, sz), (0.0, -sz, sz))),
    )


def _pickable_quads(part, size: float):
    """Origin quads plus eye-on (or pick-revealed) user datum glyphs."""
    yield from _origin_quads(part, size)
    from kenforma.geometry.datum_plane import plane_glyph_corners

    for plane in getattr(part, 'datum_planes', ()) or ():
        name = str(getattr(plane, 'name', '') or '').strip()
        frame = getattr(plane, 'frame', None)
        if not name or frame is None:
            continue
        yield (name, plane, tuple(plane_glyph_corners(frame, float(size))))


def _drawn_plane_size(camera) -> float:
    """Half-width of the origin quads ``_draw_planes`` paints, in metres.

    ``0.3 * distance`` is the screen footprint ``0.6 * distance`` had
    under a classic ``tan(fov/2)→NDC±1`` matrix. The shader frustum
    is half as wide (#3037); keeping the old factor fills the
    viewport so every click hits a plane. The floor is half of 0.08
    for the same reason.
    """
    if camera is None:
        return 0.12
    try:
        distance = float(camera.distance)
    except (AttributeError, TypeError, ValueError):
        return 0.12
    return max(distance * 0.3, 0.04)


def _active_frame_size(camera) -> float:
    """Half-width of the picked-plane quad ``_draw_active_frame`` paints.

    Half of the old ``0.45 * distance`` / ``0.06`` floor, same reason
    as :func:`_drawn_plane_size`.
    """
    if camera is None:
        return 0.10
    try:
        distance = float(camera.distance)
    except (AttributeError, TypeError, ValueError):
        return 0.10
    return max(distance * 0.225, 0.03)


def _ray_through_screen(camera, width: int, height: int, x: float, y: float):
    """World ray through the centre of screen pixel ``(x, y)``.

    The same MVP ``_draw_planes`` uses, inverted. ``(origin, direction)``
    or None when the camera will not project. Direction is unit length.
    """
    try:
        mvp = _build_projection(camera, int(width), int(height))
        inv = np.linalg.inv(mvp)
    except (AttributeError, RuntimeError, TypeError, ValueError,
            np.linalg.LinAlgError):
        return None
    ndc_x = ((float(x) + 0.5) / float(width)) * 2.0 - 1.0
    ndc_y = 1.0 - ((float(y) + 0.5) / float(height)) * 2.0

    def _unproject(z_ndc: float):
        clip = np.array([ndc_x, ndc_y, z_ndc, 1.0], dtype=np.float64)
        world = inv @ clip
        if abs(float(world[3])) < 1e-8:
            return None
        return world[:3] / world[3]

    near = _unproject(-1.0)
    far = _unproject(1.0)
    if near is None or far is None:
        return None
    direction = far - near
    norm = float(np.linalg.norm(direction))
    if norm < 1e-12:
        return None
    return near, direction / norm


def _ray_hits_quad(origin, direction, corners) -> Optional[float]:
    """Ray parameter of the hit inside the quad, or None.

    ``corners`` is the parallelogram ``_origin_quads`` builds:
    ``(-u,-v), (+u,-v), (+u,+v), (-u,+v)``. A hit behind the eye is
    a miss. The nearest positive hit is the plane in front.
    """
    p0 = np.asarray(corners[0], dtype=np.float64)
    edge_u = np.asarray(corners[1], dtype=np.float64) - p0
    edge_v = np.asarray(corners[3], dtype=np.float64) - p0
    normal = np.cross(edge_u, edge_v)
    if float(np.linalg.norm(normal)) < 1e-12:
        return None
    denom = float(np.dot(normal, direction))
    if abs(denom) < 1e-12:
        return None
    t = float(np.dot(normal, p0 - origin) / denom)
    if t <= 1e-6:
        return None
    rel = origin + direction * t - p0
    uu = float(np.dot(edge_u, edge_u))
    uv = float(np.dot(edge_u, edge_v))
    vv = float(np.dot(edge_v, edge_v))
    wu = float(np.dot(rel, edge_u))
    wv = float(np.dot(rel, edge_v))
    det = uu * vv - uv * uv
    if abs(det) < 1e-18:
        return None
    along_u = (vv * wu - uv * wv) / det
    along_v = (uu * wv - uv * wu) / det
    eps = 1e-6
    if (along_u < -eps or along_v < -eps
            or along_u > 1.0 + eps or along_v > 1.0 + eps):
        return None
    return t


def ray_origin_plane(camera, part, width: int, height: int,
                     x: float, y: float) -> Optional[str]:
    """``xy`` / ``xz`` / ``yz`` where the click ray meets a drawn quad.

    The quads are the ones ``_draw_planes`` paints, including the
    half-width and the hidden-plane skip. Overlap keeps the nearest
    positive hit. A name is not consulted: a miss of every quad is
    None even when the part has ``XY_plane``.
    """
    if part is None or camera is None or width < 1 or height < 1:
        return None
    ray = _ray_through_screen(camera, width, height, x, y)
    if ray is None:
        return None
    origin, direction = ray
    best = None
    best_t = None
    for key, plane, corners in _pickable_quads(part, _drawn_plane_size(camera)):
        if plane is None or not plane_is_visible(plane):
            continue
        t = _ray_hits_quad(origin, direction, corners)
        if t is None:
            continue
        if best_t is None or t < best_t:
            best_t = t
            best = key
    return best


def _project(pt3: np.ndarray, mvp: np.ndarray, w: int, h: int):
    """Project a 3D world point to 2D screen coords. Returns (x, y) or None."""
    p4  = mvp @ np.array([pt3[0], pt3[1], pt3[2], 1.0])
    if abs(p4[3]) < 1e-6 or p4[2] / p4[3] > 1.0:
        return None   # behind camera or clipped
    ndc = p4[:3] / p4[3]
    sx  = int((ndc[0] * 0.5 + 0.5) * w)
    sy  = int((1.0 - (ndc[1] * 0.5 + 0.5)) * h)
    return (sx, sy)


def _stroke_spots(painter, spots) -> None:
    """Stroke projected points as one polyline per unbroken run.

    Qt restarts a pen's dash pattern on every ``drawLine``, so a curve
    stroked chord by chord paints solid wherever its chords are shorter
    than one dash (#4334 UXC FU-1). One ``drawPolyline`` per run keeps
    the dash running round the curve. A falsy spot (behind the camera)
    ends a run, exactly where the old ``if a and b`` loop skipped a
    chord; a run of fewer than two points draws nothing.

    A run whose points all land on one pixel (a tiny curve far zoomed
    out) is one ``_one_pixel_mark``: Qt paints nothing for a polyline of
    identical points (#4337 UI r756_ M1).
    """
    run = []
    for spot in list(spots) + [None]:
        if spot:
            run.append(QPointF(spot[0], spot[1]))
            continue
        if len(run) > 1:
            if all(point == run[0] for point in run):
                _one_pixel_mark(painter, run[0])
            else:
                painter.drawPolyline(QPolygonF(run))
        run = []


def _one_pixel_mark(painter, point) -> None:
    """A curve that collapsed to one pixel: a pixel-aligned square.

    Every role gets the same mark, so committed and construction curves
    (RoundCap pens, which paint nothing for a zero-length line) no longer
    vanish while their draft or ghost stays a dot (#4344 UXC FU MED). The
    square is the pen's width rounded to whole pixels (at least one) and
    snapped to the pixel grid, filled with the pen's own brush: each role
    keeps its colour and alpha (construction stays fainter), and the mark
    is exactly as strong as that pen's line just above the threshold, so
    nothing pops when the curve grows past half a pixel (UXC LOW: the
    antialiased square cap peaked at 100 against the line's 179).
    """
    pen = painter.pen()
    side = max(1.0, float(round(pen.widthF())))
    left = float(math.floor(point.x() - side / 2.0 + 0.5))
    top = float(math.floor(point.y() - side / 2.0 + 0.5))
    painter.fillRect(QRectF(left, top, side, side), pen.brush())


def _point_segment_dist(px, py, x1, y1, x2, y2) -> float:
    """Pixel distance from ``(px, py)`` to the segment ``(x1,y1)–(x2,y2)``."""
    dx = float(x2) - float(x1)
    dy = float(y2) - float(y1)
    length2 = dx * dx + dy * dy
    if length2 <= 1e-18:
        return math.hypot(float(px) - float(x1), float(py) - float(y1))
    t = ((float(px) - float(x1)) * dx + (float(py) - float(y1)) * dy) / length2
    t = max(0.0, min(1.0, t))
    return math.hypot(float(px) - (float(x1) + t * dx),
                      float(py) - (float(y1) + t * dy))


def _label_paint_count(overlay):
    """Viewport ``paint_count`` when this overlay paint was measured.

    None when the overlay has no viewport parent. The harness keeps
    ``label_overlay_ms`` only when this stamp still matches the frame.
    """
    parent = overlay.parent() if hasattr(overlay, 'parent') else None
    counter = getattr(parent, 'paint_count', None) if parent is not None else None
    if not callable(counter):
        return None
    try:
        return int(counter())
    except Exception:
        return None


def _is_linked(entity) -> bool:
    """A curve derived from model geometry (``mark_linked``)."""
    return bool(getattr(entity, 'link_kind', None)) and bool(
        getattr(entity, 'link_source', None))


class SketchOverlay(QWidget if _QT else object):
    """
    Transparent overlay widget drawn on top of KenformaGLViewport.

    Updated every time the camera moves or visibility toggles.
    """

    def __init__(self, parent=None):
        if not _QT:
            raise ImportError("PyQt6 required")
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")

        self._camera  = None   # set by gl_viewport after GL init
        self._part:   Optional['Part'] = None
        self._enabled = True
        # U1 item 4: a picked plane/face, drawn on its own frame rather
        # than as one of the three origin-centred reference planes.
        self._active_frame = None
        self._active_label = ''
        # Edit Sketch pins this FeatureNode. Plane names are not an
        # identity: two sketches on XY, or on an offset of XY, must
        # not share sitting isolation (#3373).
        self._sitting_feature = None
        self._draft = None
        self._dynamic_mirror_axis = None
        # Sitting-sketch entities from the file (``set_overlay_lines``).
        # An unused ``@part.sketch`` never enters ``part.features``, so
        # ``_draw_sketches`` cannot paint it. These are that draw.
        self._committed_entities = ()
        self._selected_names: set = set()
        # Feature-tree sketch names (peach 2.5 px). Distinct from
        # ``_selected_names``, which is in-sketch entity peach.
        self._selected_sketches: set = set()
        # Uncalled ``@part.sketch`` wrappers (#3390). Drawn after Exit
        # in the normal sketch colour. Sitting uses committed entities.
        self._idle_sketches: tuple = ()
        self._host_viewport = None
        self._hovered_name = ''
        self._hover_badge = ''
        self._hover_uv = None
        self._hover_kind = ''
        self._entity_hover = None
        # QPen / QBrush cache keyed by (style, width, rgba). Selected,
        # dimmed, and highlight variants live here so a paint does not
        # rebuild them. DOF-status pens share the same table.
        self._style_pens: dict = {}
        self._style_brushes: dict = {}
        # ConstraintSystemStatus chrome. The pin is a test hook. Live
        # colour and the chip read DofSession's current-generation
        # report. paintEvent does not diagnose.
        self._status_by_id: dict = {}
        self._status_override = None
        self._dof_session = None
        self._dof_chip_rect = QRect()
        self._dof_remove_rects: list = []
        self._dof_row_rects: list = []
        self._dof_plate_header = ''
        self._snap_dof_pending = False
        self._snap_off = None
        self._snap_off_chip_rect = QRect()
        self._hv_inference = ''
        self._snap_lock = None
        # First 3D presentation-viewer slice. Callouts are millimetre
        # PresentationCallout records; paint converts to metres.
        self._presentation_callouts = ()
        self._presentation_visible = True
        # Mate-distance viewport chrome. Marks are SI metres.
        # Hidden by default so unselected distance-mate dimensions do not
        # clutter the 3D assembly viewport; selected marks always draw, and
        # toggling View -> Mate distances shows all marks.
        self._mate_distance_marks = ()
        self._mate_distance_visible = False
        # Gap-scrubber corridors. Empty when mate is not snapping.
        self._mate_corridors = ()
        # Origin-plane quad under the Sketch-on-plane pointer. ``xy`` /
        # ``xz`` / ``yz``, or None. Paint only — the GL face tint is
        # separate and is not touched here.
        self._hover_datum = None
        # Smart Dimension: hover, the peach placement preview, the badge.
        self._dimension_preview = None
        self._offset_preview = ()
        self._linked_preview = ()
        self._linked_preview_dim = ()
        self._linked_emphasis = False
        self._corner_preview = ()
        self._corner_cut = ()
        self._corner_d1 = None
        self._corner_d2 = None
        # Trim / Extend hover: the span a click would drop or grow.
        self._trim_preview = None
        # #2920 sitting isolation. Dimensions / PMI / datum glyphs hide
        # while a sketch is open and restore from the entry snapshot.
        self._hide_dimensions = False
        self._hide_datum_axes = False
        self._hide_datum_points = False
        self._hide_pmi = False
        # While the value box is open, the active sketch is drawn from
        # the last good solve, not from the file's old coordinates.
        self._solved_sketch = None
        self._solved_geometry = None
        # Sketch relation glyphs (View ▸ Sketch Relations). Hits are
        # rebuilt each paint; hover/selection are viewport-owned.
        self._sketch_relations_visible = True
        self._show_sketch_dimensions = False
        self._dimension_hover_index = None
        # Committed callouts: boxes per sketch revision, projections
        # per (camera / MVP, revision). Rebuilt only when those change.
        self._dimension_box_cache = None
        self._dimension_proj_cache = None
        self._dimension_generation = 0
        self._relation_hits = ()
        self._relation_hover_id = None
        self._relation_selected_id = None
        self._relation_selected_ids: set = set()
        self._relation_hover_names: set = set()
        self._relation_selected_names: set = set()
        self._relation_expand_ids: set = set()

    # ── Public API ────────────────────────────────────────────────────────────

    def set_camera(self, camera) -> None:
        self._camera = camera

    def set_hovered_datum(self, key) -> None:
        """The origin plane under the pointer, or none.

        ``key`` is ``xy`` / ``xz`` / ``yz``. Same paint path as the
        quads; a hover only raises the alpha so the plane reads as
        the pick target.
        """
        raw = (key or '').strip()
        if not raw:
            key = None
        elif raw.lower() in ('xy', 'xz', 'yz'):
            key = raw.lower()
        else:
            key = raw
        if key == getattr(self, '_hover_datum', None):
            return
        self._hover_datum = key
        self.update()

    def datum_plane_at(self, x: int, y: int) -> Optional[str]:
        """``xy`` / ``xz`` / ``yz`` or a datum name when the ray hits a quad.

        The ray is the inverse of the projector ``_draw_planes`` paints
        with, tested against those same corners and the eye-on datum
        glyphs. Hidden planes are not targets.
        """
        part = getattr(self, '_part', None)
        camera = getattr(self, '_camera', None)
        if part is None or camera is None:
            return None
        try:
            w, h = int(self.width()), int(self.height())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        return ray_origin_plane(camera, part, w, h, x, y)

    def load_part(self, part: 'Part') -> None:
        self._part = part
        # A part run has no mates. Drop stale assembly chrome so a
        # leftover gap line cannot sit on a body that is no longer there.
        self._mate_distance_marks = ()
        self._status_by_id = {}
        self._status_override = None
        self._bump_dimension_cache()
        self.update()

    def clear_part(self) -> None:
        """Clear part datum planes & sketch callouts while keeping assembly chrome."""
        self._part = None
        self._status_by_id = {}
        self._status_override = None
        self._solved_sketch = None
        self._solved_geometry = None
        self._dimension_box_cache = None
        self._dimension_proj_cache = None
        self._selected_sketches = set()
        self._idle_sketches = ()
        self.update()

    def clear(self) -> None:
        self._part = None
        self._status_by_id = {}
        self._status_override = None
        self._presentation_callouts = ()
        self._mate_distance_marks = ()
        self._mate_corridors = ()
        self._dimension_preview = None
        self._offset_preview = ()
        self._linked_preview = ()
        self._linked_preview_dim = ()
        self._linked_emphasis = False
        self._corner_preview = ()
        self._corner_cut = ()
        self._corner_d1 = None
        self._corner_d2 = None
        self._trim_preview = None
        self._solved_sketch = None
        self._solved_geometry = None
        self._dimension_box_cache = None
        self._dimension_proj_cache = None
        self._selected_sketches = set()
        self._idle_sketches = ()
        self.clear_draft()
        self.set_dynamic_mirror_axis(None)
        self.clear_sketch_frame()

    def set_presentation_callouts(self, callouts) -> None:
        """Drawable presentation PMI for this overlay. Empty clears."""
        self._presentation_callouts = tuple(callouts or ())
        self.update()

    def set_presentation_visible(self, visible: bool) -> None:
        """Show or hide the presentation-PMI leaders and labels."""
        self._presentation_visible = bool(visible)
        self.update()

    def set_mate_distance_marks(self, marks) -> None:
        """Drawable mate-distance gaps. Empty clears."""
        self._mate_distance_marks = tuple(marks or ())
        self.update()

    def set_mate_distance_visible(self, visible: bool) -> None:
        """Show or hide the mate-distance dimension lines."""
        self._mate_distance_visible = bool(visible)
        self.update()

    def set_sketch_relations_visible(self, visible: bool) -> None:
        """Show or hide relation glyphs on the sitting sketch."""
        self._sketch_relations_visible = bool(visible)
        if not visible:
            self._relation_hits = ()
            self._relation_hover_id = None
            self._relation_selected_id = None
            self._relation_selected_ids = set()
            self._relation_hover_names = set()
            self._relation_selected_names = set()
            self._relation_expand_ids = set()
        self.update()

    def sketch_relations_visible(self) -> bool:
        return bool(getattr(self, '_sketch_relations_visible', True))

    def set_sketch_dimensions_visible(self, visible: bool) -> None:
        """Keep sitting-sketch dims after exit. Sitting always shows them."""
        self._show_sketch_dimensions = bool(visible)
        self.update()

    def sketch_dimensions_visible(self) -> bool:
        return bool(getattr(self, '_show_sketch_dimensions', False))

    def set_dimension_hover(self, index) -> None:
        """Highlight one committed dimension by constraint index."""
        key = None if index is None else int(index)
        if key == getattr(self, '_dimension_hover_index', None):
            return
        self._dimension_hover_index = key
        self.update()

    def set_relation_hover(self, hit) -> None:
        """Hover one relation: both chips and both entities light up."""
        from kenforma.ui.sketch_relations import partner_glyphs

        if hit is None:
            if (getattr(self, '_relation_hover_id', None) is None
                    and not getattr(self, '_relation_hover_names', None)):
                return
            self._relation_hover_id = None
            self._relation_hover_names = set()
            self._relation_expand_ids = set()
            self.update()
            return
        partners = partner_glyphs(self._relation_hits, hit)
        names = set()
        for item in partners:
            names.update(item.entity_names)
        self._relation_hover_id = hit.relation_id
        self._relation_hover_names = self._write_names_for_kernel_names(names)
        extra = int(getattr(hit, 'collapsed', 0) or 0)
        if extra:
            self._relation_expand_ids = {hit.relation_id}
        self.update()

    def set_relation_entity_hover(self, name) -> None:
        """Hover one bound entity. Writes nothing. Clears chip-pair hover."""
        if not name:
            if (getattr(self, '_relation_hover_id', None) is None
                    and not getattr(self, '_relation_hover_names', None)):
                return
            self._relation_hover_id = None
            self._relation_hover_names = set()
            self.update()
            return
        names = self._write_names_for_kernel_names({str(name)})
        if (getattr(self, '_relation_hover_id', None) is None
                and names == (getattr(self, '_relation_hover_names', None) or set())):
            return
        self._relation_hover_id = None
        self._relation_hover_names = names
        self.update()

    def set_relation_selected(self, hit) -> None:
        """Select one relation, or several: partner chips and entities light up.

        A sequence selects every glyph. ``_relation_selected_id`` stays
        the first for callers that still read a single id. Does not
        write entity selection (peach). Selecting a relation and
        selecting an entity stay mutually exclusive.
        """
        from kenforma.ui.sketch_relations import partner_glyphs

        if hit is None:
            self._relation_selected_id = None
            self._relation_selected_ids = set()
            self._relation_selected_names = set()
            self.update()
            return
        hits = hit if isinstance(hit, (list, tuple)) else (hit,)
        names = set()
        ids = set()
        first = None
        for item in hits:
            if item is None:
                continue
            if first is None:
                first = item
            rid = getattr(item, 'relation_id', None)
            if rid is not None:
                ids.add(rid)
            names.update(getattr(item, 'entity_names', ()) or ())
            for partner in partner_glyphs(self._relation_hits, item):
                names.update(partner.entity_names)
        self._relation_selected_id = (
            getattr(first, 'relation_id', None) if first is not None else None)
        self._relation_selected_ids = ids
        self._relation_selected_names = self._write_names_for_kernel_names(names)
        self.update()

    def relation_hit(self, local):
        """The placed chip under overlay-local ``local``, or None."""
        from kenforma.ui.sketch_relations import hit_glyph

        if local is None:
            return None
        try:
            x, y = float(local.x()), float(local.y())
        except (AttributeError, TypeError, ValueError):
            return None
        return hit_glyph(self._relation_hits, x, y)

    @property
    def relation_hits(self):
        return tuple(getattr(self, '_relation_hits', ()) or ())

    @property
    def relation_hover_id(self):
        return getattr(self, '_relation_hover_id', None)

    def set_mate_corridors(self, corridors) -> None:
        """Axis / face snap guides. Empty clears."""
        self._mate_corridors = tuple(corridors or ())
        self.update()

    def set_sketch_frame(self, frame, label: str = '', feature=None) -> None:
        """Sit the overlay on ``frame`` (a SketchPlaneFrame).

        ``feature`` is the sitting sketch FeatureNode, compared later
        by object identity. The label is status-bar chrome only.
        """
        self._active_frame = frame
        self._active_label = label or ''
        self._sitting_feature = feature
        self._bump_dimension_cache()
        self.update()

    def clear_sketch_frame(self) -> None:
        """Drop the picked-plane overlay. Existing sketches stay."""
        self._active_frame = None
        self._active_label = ''
        self._sitting_feature = None
        self._draft = None
        self._dynamic_mirror_axis = None
        self._committed_entities = ()
        self._selected_names = set()
        self._hovered_name = ''
        self._hover_badge = ''
        self._hover_uv = None
        self._hover_kind = ''
        self._entity_hover = None
        self._snap_lock = None
        self._dimension_preview = None
        self._offset_preview = ()
        self._linked_preview = ()
        self._linked_preview_dim = ()
        self._linked_emphasis = False
        self._corner_preview = ()
        self._corner_cut = ()
        self._corner_d1 = None
        self._corner_d2 = None
        self._trim_preview = None
        self._solved_sketch = None
        self._solved_geometry = None
        self._dimension_box_cache = None
        self._dimension_proj_cache = None
        self._relation_hits = ()
        self._relation_hover_id = None
        self._relation_selected_id = None
        self._relation_selected_ids = set()
        self._relation_hover_names = set()
        self._relation_selected_names = set()
        self._relation_expand_ids = set()
        self.update()

    def set_committed_entities(self, entities) -> None:
        """Paint the sitting sketch as the file just wrote it. Empty clears.

        ``overlay_entities`` already re-reads ``sk.line`` / ``sk.circle``
        from the buffer. The live ``Part`` only has a sketch after
        something calls the decorated function, so a draw that has not
        been extruded yet has to come through here or the plane stays
        blank.
        """
        self._committed_entities = tuple(entities or ())
        self.update()

    @property
    def committed_entities(self):
        return tuple(getattr(self, '_committed_entities', ()) or ())

    def set_selected_names(self, names) -> None:
        """Highlight these sketch-entity names. Empty clears."""
        self._selected_names = {str(n) for n in (names or ()) if n}
        self.update()

    def _write_names_for_kernel_names(self, names) -> set:
        """Resolve solver/DOF kernel names to overlay ``write_name``s."""
        from kenforma.ui.sketch_entity_feedback import (
            write_names_for_kernel_names,
        )

        return write_names_for_kernel_names(
            getattr(self, '_committed_entities', ()) or (), names)

    def set_hv_inference(self, kind) -> None:
        """Show a small ``H`` / ``V`` next to the draft end. None clears."""
        label = ''
        key = str(kind or '')
        if key in ('horizontal', 'H', 'h'):
            label = 'H'
        elif key in ('vertical', 'V', 'v'):
            label = 'V'
        if label == getattr(self, '_hv_inference', ''):
            self.update()
            return
        self._hv_inference = label
        self.update()

    @property
    def hv_inference(self) -> str:
        return str(getattr(self, '_hv_inference', '') or '')

    def set_snap_lock(self, target) -> None:
        """The mark the cursor has snapped to. None clears.

        Distinct from entity hover: a select-mode mark hit is not a
        snap lock. The overlay glyph reads only this.
        """
        self._snap_lock = target
        self.update()

    @property
    def snap_lock(self):
        return getattr(self, '_snap_lock', None)

    def set_snap_dof_pending(self, on: bool) -> None:
        """Show the ``DOF pending`` chip. Does not touch the 9c DOF chip."""
        self._snap_dof_pending = bool(on)
        self.update()

    @property
    def snap_dof_pending(self) -> bool:
        return bool(getattr(self, '_snap_dof_pending', False))

    def set_snap_off(self, on: bool) -> None:
        """Show the persistent ``Snap off`` chip while snap is off."""
        self._snap_off = bool(on)
        self.update()

    def _snap_is_off(self) -> bool:
        flagged = getattr(self, '_snap_off', None)
        if flagged is not None:
            return bool(flagged)
        host = getattr(self, '_host_viewport', None)
        if host is not None:
            return not bool(getattr(host, 'sketch_snap', True))
        return False

    @property
    def snap_off(self) -> bool:
        return self._snap_is_off()

    @property
    def snap_off_chip_rect(self):
        """Last painted Snap off chip, or an empty rect when silent."""
        return getattr(self, '_snap_off_chip_rect', QRect())

    def set_selected_sketches(self, names) -> None:
        """Highlight these sketch *features* from the tree. Empty clears.

        Distinct from :meth:`set_selected_names` (entity peach). A
        name that is both eyed and selected still strokes once.
        """
        self._selected_sketches = {str(n) for n in (names or ()) if n}
        self.update()

    def set_idle_sketches(self, items) -> None:
        """Stroke these uncalled sketches after Exit. Empty clears.

        Each item is ``(name, sketch, frame)``. Sitting leaves this
        empty so committed entities stay the only stroke.
        """
        found = []
        for item in items or ():
            try:
                name, sketch, frame = item[0], item[1], item[2]
            except (TypeError, ValueError, IndexError):
                continue
            if not name or sketch is None or frame is None:
                continue
            ident = item[3] if len(item) > 3 else None
            found.append((str(name), sketch, frame, ident))
        self._idle_sketches = tuple(found)
        self.update()

    def pick_idle_sketch(self, x, y, *, tol_px: float = 8.0):
        """Feature or idle-sketch name under ``(x, y)``, or None.

        Uses the same strokes ``_draw_sketches`` paints. Sitting
        returns None — in-sketch entity pick owns that click.
        """
        if self._active_frame is not None or self._camera is None:
            return None
        try:
            w, h = int(self.width()), int(self.height())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        if w < 1 or h < 1:
            return None
        try:
            px, py = float(x), float(y)
            limit = float(tol_px)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(px) or not math.isfinite(py) or limit < 0.0:
            return None
        mvp = _build_projection(self._camera, w, h)
        best_name = None
        best_d = limit
        for name, x1, y1, x2, y2 in self._drawn_sketch_segments(mvp, w, h):
            dist = _point_segment_dist(px, py, x1, y1, x2, y2)
            if dist <= best_d:
                best_d = dist
                best_name = name
        return best_name

    def set_entity_hover(self, hover) -> None:
        """Highlight the entity under the pointer. None clears.

        ``hover`` is an ``EntityHover`` (badge + optional mark) or
        None. Calls ``update()`` so a MouseMove repaint is one path.
        Does not write a constraint.
        """
        name = ''
        badge = ''
        uv = None
        kind = ''
        if hover is not None:
            from kenforma.ui.sketch_entity_feedback import entity_display_name

            entity = getattr(hover, 'entity', None)
            name = entity_display_name(entity)
            badge = str(getattr(hover, 'badge', '') or '')
            uv = getattr(hover, 'uv', None)
            kind = str(getattr(hover, 'kind', '') or '')
        if (name == getattr(self, '_hovered_name', '')
                and badge == getattr(self, '_hover_badge', '')
                and uv == getattr(self, '_hover_uv', None)
                and kind == getattr(self, '_hover_kind', '')):
            self.update()
            return
        self._hovered_name = name
        self._hover_badge = badge
        self._hover_uv = uv
        self._hover_kind = kind
        self._entity_hover = hover
        self.update()

    @property
    def hovered_name(self) -> str:
        return str(getattr(self, '_hovered_name', '') or '')

    @property
    def hover_badge(self) -> str:
        return str(getattr(self, '_hover_badge', '') or '')

    @property
    def hover_kind(self) -> str:
        return str(getattr(self, '_hover_kind', '') or '')

    def set_draft(self, draft) -> None:
        """Show an in-progress line, circle, arc, rectangle, polygon, slot, spline, or ellipse."""
        self._draft = draft
        self.update()

    def clear_draft(self) -> None:
        """Drop the in-progress stroke. The sitting frame stays."""
        self._draft = None
        self._hv_inference = ''
        self.update()

    def set_dynamic_mirror_axis(self, axis) -> None:
        """Hatch the armed Dynamic Mirror axis. ``None`` clears."""
        self._dynamic_mirror_axis = axis
        self.update()

    @property
    def dynamic_mirror_axis(self):
        return getattr(self, '_dynamic_mirror_axis', None)

    def set_offset_preview(self, chains) -> None:
        """Dashed UV polylines of a live Offset Entities preview. Empty clears."""
        self._offset_preview = tuple(
            tuple((float(pt[0]), float(pt[1])) for pt in chain)
            for chain in (chains or ())
            if chain
        )
        self.update()

    @property
    def offset_preview(self) -> tuple:
        return tuple(getattr(self, '_offset_preview', ()) or ())

    def set_linked_preview(self, chains, dim=(), *, emphasized=False) -> None:
        """Dashed sage UV polylines of a live Intersection / Silhouette /
        Face Curves preview. Its own slot, so closing that dialog never
        clears an Offset ghost (#4308 LOW FU). Empty clears.

        Face Curves passes the direction under the user's focus, hover or
        last change as ``chains`` with ``emphasized=True`` and the other
        direction as ``dim`` (UXC D3 ruling)."""
        def _chains(items):
            return tuple(
                tuple((float(pt[0]), float(pt[1])) for pt in chain)
                for chain in (items or ())
                if chain
            )

        self._linked_preview = _chains(chains)
        self._linked_preview_dim = _chains(dim)
        self._linked_emphasis = bool(emphasized) and bool(self._linked_preview)
        self.update()

    @property
    def linked_preview(self) -> tuple:
        return tuple(getattr(self, '_linked_preview', ()) or ())

    @property
    def linked_preview_dim(self) -> tuple:
        return tuple(getattr(self, '_linked_preview_dim', ()) or ())

    @property
    def linked_emphasis(self) -> bool:
        return bool(getattr(self, '_linked_emphasis', False))

    def set_corner_preview(self, chains, cut=(), d1=None, d2=None) -> None:
        """Peach kept chains, trim_remove cut spans, D1/D2 marks. Empty clears."""
        self._corner_preview = tuple(
            tuple((float(pt[0]), float(pt[1])) for pt in chain)
            for chain in (chains or ())
            if chain
        )
        self._corner_cut = tuple(
            tuple((float(pt[0]), float(pt[1])) for pt in span)
            for span in (cut or ())
            if span
        )
        if d1 is None:
            self._corner_d1 = None
        else:
            self._corner_d1 = (float(d1[0]), float(d1[1]))
        self._corner_d2 = _corner_mark(d2)
        self.update()

    def corner_preview(self) -> tuple:
        return (
            tuple(getattr(self, '_corner_preview', ()) or ()),
            tuple(getattr(self, '_corner_cut', ()) or ()),
            getattr(self, '_corner_d1', None),
            getattr(self, '_corner_d2', None),
        )

    def set_trim_preview(self, preview) -> None:
        """Paint the span Trim or Extend would edit. None clears."""
        if preview == getattr(self, '_trim_preview', None):
            self.update()
            return
        self._trim_preview = preview
        self.update()

    @property
    def trim_preview(self):
        return getattr(self, '_trim_preview', None)

    def set_dimension_preview(self, preview) -> None:
        """Peach placement preview, hover, and cursor badge. None clears."""
        self._dimension_preview = preview
        if preview is not None and getattr(preview, 'state', '') == 'value':
            self._solved_sketch = getattr(preview, 'sketch', None)
            self._solved_geometry = getattr(preview, 'geometry', None)
        else:
            self._solved_sketch = None
            self._solved_geometry = None
        self._bump_dimension_cache()
        self.update()

    def _solved_xy(self, sketch, point):
        """Point coordinates, from the live solve while the box is open."""
        geo = self._solved_geometry if sketch is self._solved_sketch else None
        if geo:
            name = getattr(point, 'name', '')
            hit = (geo.get('points') or {}).get(name)
            if hit is not None:
                try:
                    return float(hit[0]), float(hit[1])
                except (TypeError, ValueError, IndexError):
                    pass
        return float(point.x), float(point.y)

    def _solved_radius(self, sketch, entity, fallback):
        geo = self._solved_geometry if sketch is self._solved_sketch else None
        if geo:
            name = getattr(entity, 'name', '')
            hit = (geo.get('radii') or {}).get(name)
            if hit is not None:
                try:
                    return float(hit)
                except (TypeError, ValueError):
                    pass
        return float(fallback)

    @property
    def draft(self):
        return self._draft

    @property
    def sketch_frame(self):
        """The picked :class:`SketchPlaneFrame`, or None."""
        return self._active_frame

    @property
    def sketch_frame_label(self) -> str:
        return self._active_label

    def set_constraint_status(self, status, sketch=None) -> None:
        """Pin chrome to a ``ConstraintSystemStatus``.

        With ``sketch``, only that sketch's strokes change. Without,
        every visible sketch and the chip use ``status`` — the test
        hook, and the path a caller takes when it already ran
        ``diagnose_sketch``.
        """
        from kenforma.solver.config import ConstraintSystemStatus
        if not isinstance(status, ConstraintSystemStatus):
            status = ConstraintSystemStatus(status)
        if sketch is None:
            self._status_override = status
        else:
            self._status_by_id[id(sketch)] = status
        self.update()

    def refresh_constraint_status(self) -> None:
        """Drop cached rank chrome. This does not diagnose.

        ``entity_dof`` is delivered by :class:`~kenforma.ui.sketch_dof.DofSession`
        after the load, not on ``load_part``'s stack, and ``paintEvent``
        only reads a report whose generation is current.
        """
        self._status_by_id = {}

    def _iter_sketches(self):
        if self._part is None:
            return
        for f in getattr(self._part, 'features', ()) or ():
            if getattr(f, 'kind', '') != 'sketch':
                continue
            sk = (getattr(f, 'params', None) or {}).get('sketch')
            if sk is None or isinstance(sk, str):
                continue
            yield sk

    def _status_for(self, sketch):
        from kenforma.solver.config import ConstraintSystemStatus
        if self._status_override is not None:
            return self._status_override
        return self._status_by_id.get(
            id(sketch), ConstraintSystemStatus.UNKNOWN)

    @property
    def dof_chip_rect(self):
        """Last painted chip hit rectangle, in overlay coordinates."""
        return self._dof_chip_rect

    @property
    def dof_remove_rects(self):
        """``(QRect, finding_index)`` pairs from the last paint."""
        return list(self._dof_remove_rects)

    @property
    def dof_plate_header(self) -> str:
        """Last painted conflict-plate header, or empty."""
        return self._dof_plate_header

    def dof_row_rects(self):
        """``(QRect, finding_index)`` label plates from the last paint."""
        return list(self._dof_row_rects)

    def clear_dof_remove_rects(self) -> None:
        """Drop stale Remove and row plates. The list is no longer open."""
        self._dof_remove_rects = []
        self._dof_row_rects = []

    def dof_remove_hit(self, point) -> Optional[int]:
        """Finding index whose Remove plate contains ``point``, or None."""
        for rect, index in self._dof_remove_rects:
            try:
                if rect.contains(point):
                    return int(index)
            except (AttributeError, RuntimeError, TypeError):
                continue
        return None

    def dof_row_hit(self, point) -> Optional[int]:
        """Finding index whose row label contains ``point``, or None."""
        for rect, index in self._dof_row_rects:
            try:
                if rect.contains(point):
                    return int(index)
            except (AttributeError, RuntimeError, TypeError):
                continue
        return None

    def _bound_dof_session(self):
        """The viewport's session when this overlay sits in one.

        A standalone overlay (the display tests) uses the session it
        owns. Walking parents avoids editing ``ui/gl/``.
        """
        node = self.parent() if callable(getattr(self, 'parent', None)) else None
        for _ in range(8):
            if node is None:
                break
            session = getattr(node, 'dof_session', None)
            if session is not None and node is not self:
                return session
            parent = getattr(node, 'parent', None)
            node = parent() if callable(parent) else None
        if self._dof_session is None:
            from kenforma.ui.sketch_dof import DofSession
            self._dof_session = DofSession()
        return self._dof_session

    @property
    def dof_session(self):
        return self._bound_dof_session()

    @property
    def constraint_chrome(self):
        """``(status, label)`` for the chip. UNKNOWN / '' when silent."""
        from kenforma.solver.config import ConstraintSystemStatus
        from kenforma.ui.sketch_status import pinned_chip_text
        if self._status_override is not None:
            return self._status_override, pinned_chip_text(self._status_override)
        session = self._bound_dof_session()
        label = session.chip_text()
        report = session.current_report()
        if report is not None:
            return report.status, label
        return ConstraintSystemStatus.UNKNOWN, label

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, event):
        # KENFORMA_GL_DEBUG=1 records how long the label overlay took.
        # The viewport caches that flag. Reading the environment here
        # would do it on every paint. Unset, this is the same paint
        # and writes nothing.
        from kenforma.ui.gl.viewport import _gl_debug_enabled
        debug = _gl_debug_enabled()
        t0 = time.perf_counter() if debug else 0.0
        try:
            self._paint_labels(event)
        finally:
            if debug:
                self._debug_paint_ms = (time.perf_counter() - t0) * 1000.0
                self._debug_paint_count = _label_paint_count(self)

    def _paint_labels(self, _event):
        if not self._enabled or self._camera is None:
            return
        if (self._part is None and self._active_frame is None
                and not self._presentation_callouts
                and not self._mate_distance_marks
                and not self._mate_corridors
                and self._dimension_preview is None
                and not getattr(self, '_offset_preview', ())
                and not getattr(self, '_linked_preview', ())
                and not getattr(self, '_linked_preview_dim', ())
                and not getattr(self, '_corner_preview', ())
                and not getattr(self, '_corner_cut', ())
                and getattr(self, '_corner_d1', None) is None
                and getattr(self, '_corner_d2', None) is None):
            return

        w, h = self.width(), self.height()
        if w < 1 or h < 1:
            return

        # Everything below is inside the guard, projection included: an
        # exception escaping a Qt virtual override does not propagate,
        # it aborts the process (PyQt6 calls qFatal). A camera missing
        # one attribute was enough to kill the application. This overlay
        # is decoration over the 3D view — a blank frame is survivable,
        # a crash is not. Logged, never silenced.
        painter = None
        try:
            mvp = _build_projection(self._camera, w, h)
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._draw_planes(painter, mvp, w, h)
            self._draw_datum_planes(painter, mvp, w, h)
            self._draw_wrapped_edges(painter, mvp, w, h)
            # Sitting-plane tint under the strokes. Filling after
            # ``_draw_sketches`` (2961ae6c) put panels@140 over every
            # line (~55% dark) and dropped QA1 laptop contrast below 3:1.
            self._draw_active_frame(painter, mvp, w, h)
            self._draw_committed_entities(painter, mvp, w, h)
            self._draw_trim_preview(painter, mvp, w, h)
            self._draw_sketches(painter, mvp, w, h)
            self._draw_relation_glyphs(painter, mvp, w, h)
            self._draw_draft(painter, mvp, w, h)
            self._draw_dynamic_mirror_ghost(painter, mvp, w, h)
            self._draw_dynamic_mirror_axis(painter, mvp, w, h)
            self._draw_hv_inference(painter, mvp, w, h)
            self._draw_presentation(painter, mvp, w, h)
            self._draw_mate_distances(painter, mvp, w, h)
            self._draw_mate_corridors(painter, mvp, w, h)
            self._draw_constraint_status(painter, w, h)
            self._draw_snap_pending(painter)
            self._draw_snap_off(painter)
            self._draw_snap_indicator(painter, mvp, w, h)
            self._draw_rollback_bar(painter, w, h)
            self._draw_committed_dimensions(painter, mvp, w, h)
            self._draw_dimension_preview(painter, mvp, w, h)
            self._draw_offset_preview(painter, mvp, w, h)
            self._draw_linked_preview(painter, mvp, w, h)
            self._draw_corner_preview(painter, mvp, w, h)
        except Exception:
            import logging
            logging.getLogger('kenforma.sketch_overlay').exception(
                'sketch overlay draw failed; the frame is blank',
            )
        finally:
            if painter is not None:
                painter.end()

    def committed_dimensions_visible(self) -> bool:
        """True for the sitting sketch's own dims, or the keep-after-exit toggle.

        ``_hide_dimensions`` still hides part/PMI and *other* sketches'
        dims (#2920). It does not gate this sketch's callouts or the
        Smart Dimension preview.
        """
        if self._active_frame is not None:
            return True
        return bool(getattr(self, '_show_sketch_dimensions', False))

    def pmi_visible(self) -> bool:
        """True when 3D PMI would stroke (Ctrl+Shift+T visibility)."""
        return not bool(getattr(self, '_hide_pmi', False))

    def pmi_callouts(self):
        """Presentation PMI callouts the overlay strokes. Empty when hidden."""
        if not self.pmi_visible():
            return ()
        if not getattr(self, '_presentation_visible', True):
            return ()
        return tuple(getattr(self, '_presentation_callouts', ()) or ())

    def _draw_dimension_preview(self, painter, mvp, w, h) -> None:
        """Hover, the pending dimension, the lock badge, and the cursor badge.

        Isolation does not hide this pass: the sitting sketch owns it.
        """
        preview = self._dimension_preview
        frame = self._active_frame
        if preview is None or frame is None:
            return
        from kenforma.ui.sketch_dimension_paint import paint_dimension_preview

        paint_dimension_preview(
            painter, preview, self._uv_project(frame, mvp, w, h),
            getattr(preview, 'pointer_px', None))

    def _uv_project(self, frame, mvp, w, h):
        from kenforma.ui.sketch_draw import world_from_uv

        def project(u, v):
            world = world_from_uv(frame, float(u), float(v))
            return _project(np.array(world), mvp, w, h)

        return project

    def _draw_committed_dimensions(self, painter, mvp, w, h) -> None:
        """Sitting-sketch dims in driving blue / driven grey. Overlay-top."""
        if not self.committed_dimensions_visible():
            return
        from kenforma.ui.sketch_dimension_paint import paint_committed_dimensions

        hover = getattr(self, '_dimension_hover_index', None)
        for sketch, frame in self._dimension_draw_targets():
            if sketch is None or frame is None:
                continue
            items = self._cached_committed_projections(sketch, frame, mvp, w, h)
            paint_committed_dimensions(painter, items, hover_index=hover)

    def _bump_dimension_cache(self) -> None:
        """Drop box/projection caches. CPython can reuse ``id()`` after a run."""
        self._dimension_generation = int(
            getattr(self, '_dimension_generation', 0)) + 1
        self._dimension_box_cache = None
        self._dimension_proj_cache = None

    def _point_xy(self, point):
        if point is None:
            return None
        try:
            return (float(point.x), float(point.y))
        except (AttributeError, TypeError, ValueError):
            return None

    def _label_at_stamp(self, constraint):
        at = getattr(constraint, 'label_at', None)
        if at is None:
            return None
        try:
            return (float(at[0].to('mm').magnitude),
                    float(at[1].to('mm').magnitude))
        except (AttributeError, TypeError, ValueError, IndexError):
            try:
                return (float(at[0]), float(at[1]))
            except (AttributeError, TypeError, ValueError, IndexError):
                return None

    def _sketch_dim_revision(self, sketch):
        """Callout identity: generation, constraint values, and geometry.

        Endpoints and ``label_at`` are in the stamp so a drag that
        keeps the same values still misses the cache (QA2 B2).
        """
        cons = getattr(sketch, 'constraints', None) or ()
        stamp = []
        for constraint in cons:
            value = getattr(constraint, 'value', None)
            lhs = getattr(constraint, 'lhs', None)
            rhs = getattr(constraint, 'rhs', None)
            stamp.append((
                getattr(constraint, 'kind', None),
                getattr(constraint, 'is_reference', False),
                getattr(value, 'magnitude', value),
                getattr(constraint, 'reported_value', None),
                self._point_xy(getattr(lhs, 'start', None)),
                self._point_xy(getattr(lhs, 'end', None)),
                self._point_xy(getattr(lhs, 'centre', None)
                               or getattr(lhs, 'center', None)),
                self._point_xy(getattr(rhs, 'start', None) if rhs else None),
                self._point_xy(getattr(rhs, 'end', None) if rhs else None),
                self._label_at_stamp(constraint),
            ))
        return (
            int(getattr(self, '_dimension_generation', 0)),
            id(sketch),
            len(cons),
            tuple(stamp),
        )

    def _mvp_cache_key(self, mvp, w, h):
        try:
            raw = mvp.tobytes()
        except AttributeError:
            raw = id(mvp)
        return (raw, int(w), int(h))

    def _cached_dimension_boxes(self, sketch, findings):
        from kenforma.ui.sketch_dimension import dimension_boxes

        key = (
            self._sketch_dim_revision(sketch),
            id(findings) if findings is not None else None,
        )
        cache = getattr(self, '_dimension_box_cache', None)
        if cache is not None and cache[0] == key:
            return cache[1]
        boxes = dimension_boxes(sketch, findings=findings)
        self._dimension_box_cache = (key, boxes)
        return boxes

    def _cached_committed_projections(self, sketch, frame, mvp, w, h):
        from kenforma.ui.sketch_dimension_paint import (
            project_committed_dimension,
        )

        key = (self._sketch_dim_revision(sketch), self._mvp_cache_key(mvp, w, h))
        cache = getattr(self, '_dimension_proj_cache', None)
        if cache is not None and cache[0] == key:
            return cache[1]
        findings = self._dimension_findings(sketch)
        boxes = self._cached_dimension_boxes(sketch, findings)
        project = self._uv_project(frame, mvp, w, h)
        items = []
        for box in boxes:
            item = project_committed_dimension(box, project)
            if item is not None:
                items.append(item)
        self._dimension_proj_cache = (key, items)
        return items

    def _dimension_draw_targets(self):
        """Sitting sketch while editing; every visible sketch if the toggle is on."""
        if self._active_frame is not None:
            feat = self._sitting_sketch_feature()
            sketch = None
            if feat is not None:
                sketch = (getattr(self, '_solved_sketch', None)
                          or (getattr(feat, 'params', None) or {}).get('sketch'))
            if sketch is None or isinstance(sketch, str):
                sketch = getattr(self, '_solved_sketch', None)
            yield sketch, self._active_frame
            return
        if self._part is None:
            return
        from kenforma.geometry.sketch_frame import sketch_frame_for_node

        for feat in getattr(self._part, 'features', ()) or ():
            if getattr(feat, 'kind', '') != 'sketch':
                continue
            if not getattr(feat, 'visible', True):
                continue
            sketch = (getattr(feat, 'params', None) or {}).get('sketch')
            if sketch is None or isinstance(sketch, str):
                continue
            frame = sketch_frame_for_node(feat)
            if frame is not None:
                yield sketch, frame

    def _dimension_findings(self, sketch):
        _session, report = self._sketch_dof_lookup(sketch, suppressed=False)
        if report is None:
            return None
        return getattr(report, 'findings', None)

    def _draw_offset_preview(self, painter, mvp, w, h) -> None:
        """Dashed live Offset Entities curves. Not the file yet."""
        self._draw_uv_ghost(
            painter, mvp, w, h,
            getattr(self, '_offset_preview', ()) or (), 'active')

    def _draw_linked_preview(self, painter, mvp, w, h) -> None:
        """Dashed sage Intersection / Silhouette curves: the reference ink
        they commit in, dashed until OK (#4308 LOW FU)."""
        self._draw_uv_ghost(
            painter, mvp, w, h,
            getattr(self, '_linked_preview_dim', ()) or (), 'driven',
            alpha=LINKED_DIM_ALPHA, dash=LINKED_DIM_DASH)
        self._draw_uv_ghost(
            painter, mvp, w, h,
            getattr(self, '_linked_preview', ()) or (), 'driven',
            width=(LINKED_EMPHASIS_WIDTH
                   if getattr(self, '_linked_emphasis', False) else 1.5))

    def _draw_uv_ghost(self, painter, mvp, w, h, chains, key, *,
                       width=1.5, alpha=None, dash=None) -> None:
        frame = self._active_frame
        if not chains or frame is None:
            return
        from kenforma.ui.sketch_draw import world_from_uv

        color = QColor(sketch_color(key))
        if alpha is not None:
            color.setAlpha(int(alpha))
        pen = QPen(color, float(width), Qt.PenStyle.DashLine)
        if dash is not None:
            pen.setStyle(Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([float(x) for x in dash])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for chain in chains:
            pts = []
            for uv in chain:
                world = world_from_uv(frame, float(uv[0]), float(uv[1]))
                spot = _project(np.array(world), mvp, w, h)
                if spot:
                    pts.append(spot)
            _stroke_spots(painter, pts)

    def _draw_corner_preview(self, painter, mvp, w, h) -> None:
        """Peach kept fillet/chamfer chains and trim_remove cut spans."""
        kept = getattr(self, '_corner_preview', ()) or ()
        cut = getattr(self, '_corner_cut', ()) or ()
        d1 = getattr(self, '_corner_d1', None)
        d2 = getattr(self, '_corner_d2', None)
        frame = self._active_frame
        if frame is None or (not kept and not cut and d1 is None and d2 is None):
            return
        from kenforma.ui.sketch_draw import world_from_uv
        from kenforma.ui.sketch_dimension_paint import _label

        def _spots(chain):
            pts = []
            for uv in chain:
                world = world_from_uv(frame, float(uv[0]), float(uv[1]))
                spot = _project(np.array(world), mvp, w, h)
                if spot:
                    pts.append(spot)
            return pts

        if kept:
            color = sketch_color('selected')
            painter.setPen(QPen(color, 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for chain in kept:
                _stroke_spots(painter, _spots(chain))
        if cut:
            color = sketch_color('trim_remove')
            painter.setPen(QPen(color, REMOVE_STROKE_WIDTH))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for span in cut:
                pts = _spots(span)
                for index in range(len(pts) - 1):
                    painter.drawLine(
                        pts[index][0], pts[index][1],
                        pts[index + 1][0], pts[index + 1][1])
        marks = []
        if d1 is not None:
            marks.append((d1, 'D1'))
        if d2 is not None:
            marks.append((d2[0], d2[1]))
        peach = sketch_color('selected')
        for uv, text in marks:
            world = world_from_uv(frame, float(uv[0]), float(uv[1]))
            spot = _project(np.array(world), mvp, w, h)
            if spot:
                _label(painter, spot, text, peach, halo=True)

    def _draw_planes(self, painter: 'QPainter', mvp, w, h):
        """Draw reference planes as translucent colored quads."""
        if self._part is None:
            return

        # Size to draw each reference plane (metres). The pick ray
        # uses this same half-width, so a click lands on the quad
        # the user can see.
        sz = _drawn_plane_size(self._camera)

        planes = [
            (self._part.XY_plane, 'plane_xy',
             [(-sz,-sz,0),(sz,-sz,0),(sz,sz,0),(-sz,sz,0)]),
            (self._part.XZ_plane, 'plane_xz',
             [(-sz,0,-sz),(sz,0,-sz),(sz,0,sz),(-sz,0,sz)]),
            (self._part.YZ_plane, 'plane_yz',
             [(0,-sz,-sz),(0,sz,-sz),(0,sz,sz),(0,-sz,sz)]),
        ]

        hovered = getattr(self, '_hover_datum', None)
        for plane, color_key, corners in planes:
            if not plane_is_visible(plane):   # planes hidden by default
                continue

            c = sketch_color(color_key)
            key = color_key.replace('plane_', '')
            if hovered and key == hovered:
                c = QColor(c.red(), c.green(), c.blue(), 170)

            # Draw fill quad
            screen_pts = []
            for corner in corners:
                sp = _project(np.array(corner), mvp, w, h)
                if sp:
                    screen_pts.append(sp)

            if len(screen_pts) == 4:
                from PyQt6.QtGui import QPolygon
                from PyQt6.QtCore import QPoint
                poly = QPolygon([QPoint(p[0], p[1]) for p in screen_pts])
                painter.setBrush(c)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPolygon(poly)

            # Draw border. A hovered plane is the pick target, so the
            # dash becomes a solid edge.
            border_alpha = 220 if hovered and key == hovered else 140
            border_color = QColor(c.red(), c.green(), c.blue(), border_alpha)
            style = (Qt.PenStyle.SolidLine if hovered and key == hovered
                     else Qt.PenStyle.DashLine)
            width = 2.0 if hovered and key == hovered else 1.0
            pen = QPen(border_color, width, style)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            all_pts = corners + [corners[0]]
            for i in range(len(all_pts) - 1):
                a = _project(np.array(all_pts[i]),   mvp, w, h)
                b = _project(np.array(all_pts[i+1]), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])

    def _draw_datum_planes(self, painter: 'QPainter', mvp, w, h):
        """Eye-on angled datums: ``origin ± size·ax_x ± size·ax_y``."""
        if self._part is None:
            return
        from kenforma.geometry.datum_plane import plane_glyph_corners

        size = _drawn_plane_size(self._camera)
        color = sketch_color('datum_plane')
        hovered = getattr(self, '_hover_datum', None)
        for plane in getattr(self._part, 'datum_planes', ()):
            if not plane_is_visible(plane):
                continue
            frame = getattr(plane, 'frame', None)
            if frame is None:
                continue
            corners = plane_glyph_corners(frame, size)
            fill = color
            name = str(getattr(plane, 'name', '') or '')
            if hovered and name == hovered:
                fill = QColor(color.red(), color.green(), color.blue(), 170)
            self._draw_world_quad(painter, mvp, w, h, corners, fill)

    def _draw_world_quad(self, painter, mvp, w, h, corners, color):
        screen_pts = []
        for corner in corners:
            projected = _project(np.array(corner), mvp, w, h)
            if projected:
                screen_pts.append(projected)
        if len(screen_pts) == 4:
            from PyQt6.QtCore import QPoint
            from PyQt6.QtGui import QPolygon
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygon([
                QPoint(point[0], point[1]) for point in screen_pts]))
        border = QColor(color.red(), color.green(), color.blue(), 140)
        painter.setPen(QPen(border, 1.0, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        loop = list(corners) + [corners[0]]
        for start, end in zip(loop, loop[1:]):
            a = _project(np.array(start), mvp, w, h)
            b = _project(np.array(end), mvp, w, h)
            if a and b:
                painter.drawLine(a[0], a[1], b[0], b[1])

    def _draw_wrapped_edges(self, painter: 'QPainter', mvp, w, h):
        """Eye-on wrapped section: chart samples, including the midpoint."""
        if self._part is None:
            return
        from kenforma.geometry.wrap_sketch import (
            WrappedSection,
            profile_vertices,
            surface_edge_samples,
        )

        color = sketch_color('datum_plane')
        pen = QPen(color, 1.5, Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for feature in self._part.features:
            if feature.kind != 'wrapped_section' or not feature.visible:
                continue
            params = feature.params or {}
            section = WrappedSection(
                name=feature.name,
                sketch_name=params.get('sketch') or '',
                surface=params.get('surface') or 'cylinder',
                radius=float(params.get('radius') or 0.0),
                half_angle=params.get('half_angle'),
                axis=tuple(params.get('axis') or (0.0, 0.0, 1.0)),
                origin=tuple(params.get('origin') or (0.0, 0.0, 0.0)),
                carrier=params.get('carrier'),
            )
            sketch = None
            for other in self._part.features:
                if other.kind != 'sketch':
                    continue
                candidate = (other.params or {}).get('sketch')
                if (other.name == section.sketch_name
                        or getattr(candidate, 'name', None) == section.sketch_name):
                    sketch = candidate
                    break
            uv = profile_vertices(sketch)
            if not uv:
                continue
            samples = surface_edge_samples(section, uv)
            for start, end in zip(samples, samples[1:]):
                a = _project(np.array(start), mvp, w, h)
                b = _project(np.array(end), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])

    def _chip_font(self) -> 'QFont':
        font = QFont()
        font.setPointSize(8)
        from PyQt6.QtGui import QFontDatabase
        if 'JetBrains Mono' in QFontDatabase.families():
            font.setFamily('JetBrains Mono')
        return font

    def _undrawn_notice_bottom(self):
        """Bottom edge of a showing ``undrawnNotice``, in this widget.

        None when the label is hidden or this overlay has no viewport
        parent. ``QRect.bottom`` is the last pixel of the label.
        """
        parent = self.parent() if hasattr(self, 'parent') else None
        label = getattr(parent, '_undrawn_label', None) if parent is not None else None
        if label is None or label.isHidden():
            return None
        if label.parent() is parent and hasattr(self, 'mapFromParent'):
            return self.mapFromParent(label.geometry().bottomLeft()).y()
        return label.geometry().bottom()

    def constraint_chip_rect(self, painter: 'QPainter'):
        """Ink rect of the constraint chip, or None when it is silent.

        Sets the painter font to the chip font. ``_draw_constraint_status``
        draws with that same font, so the rect and the ink match.

        Hidden notice: ``x`` is ``CONSTRAINT_CHIP_X`` and the baseline is
        ``CONSTRAINT_CHIP_BASELINE``. Showing notice: the baseline is the
        label's bottom edge plus 4 plus the ascent, so the chip sits
        below the label. The label stays at (8, 8).
        """
        from PyQt6.QtCore import QRect

        _status, label = self.constraint_chrome
        if not label:
            return None
        painter.setFont(self._chip_font())
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(label)
        baseline = CONSTRAINT_CHIP_BASELINE
        notice_bottom = self._undrawn_notice_bottom()
        if notice_bottom is not None:
            baseline = notice_bottom + 4 + metrics.ascent()
        top = baseline - metrics.ascent()
        return QRect(
            CONSTRAINT_CHIP_X, top, max(width, 1),
            metrics.ascent() + metrics.descent())

    def _draw_sketches(self, painter: 'QPainter', mvp, w, h):
        """Draw eyed or tree-selected sketch entities on their plane."""
        idle = getattr(self, '_idle_sketches', ()) or ()
        if self._part is None and not idle:
            return

        rb    = getattr(self._part, 'rollback_index', None)
        feats = getattr(self._part, 'features', ()) or ()
        selected = getattr(self, '_selected_sketches', set()) or set()
        sitting_on = self._active_frame is not None
        sitting_feat = self._sitting_sketch_feature() if sitting_on else None

        for i, f in enumerate(feats):
            if f.kind != 'sketch':
                continue
            # R4: nothing below the rollback bar draws.
            if rb is not None and i > rb:
                continue
            is_selected = f.name in selected
            if not f.visible and not is_selected:
                continue

            sk = f.params.get('sketch')
            if sk is None or isinstance(sk, str):
                # Resolve string name
                for ff in feats:
                    if ff.kind == 'sketch' and ff.name == f.name:
                        sk = ff.params.get('sketch')
                        break
            if sk is None or isinstance(sk, str):
                continue

            if sitting_on and f is sitting_feat:
                frame = self._active_frame
                if frame is None:
                    continue
                tree_selected = False
                dimmed = False
            else:
                from kenforma.geometry.sketch_frame import sketch_frame_for_node
                frame = sketch_frame_for_node(f)
                if frame is None:
                    # R8: no frame, no z_offset fallback.
                    continue
                if sitting_on:
                    # R5: other selected sketches draw dimmed, not peach.
                    tree_selected = False
                    dimmed = is_selected
                else:
                    # R1: outside sketch mode, tree-selected is peach 2.5.
                    tree_selected = is_selected
                    dimmed = False

            # Suppressed sketches stay inactive. Otherwise each drawn
            # entity takes its own EntityDof.state. No current report
            # keeps the active teal. paintEvent does not diagnose.
            suppressed = f.suppressed or (rb is not None and i > rb)
            dim_others = bool(getattr(self, '_dim_other_sketches', False))
            dim_this = dim_others and not self._sketch_is_sitting(f)
            self._draw_sketch_entities(
                painter, mvp, w, h, sk, frame,
                suppressed=suppressed or dim_this,
                tree_selected=tree_selected, dimmed=dimmed)

        if sitting_on:
            return
        drawn = {
            f.name for f in feats
            if getattr(f, 'kind', '') == 'sketch'
        }
        for row in getattr(self, '_idle_sketches', ()) or ():
            name, sketch, frame = row[0], row[1], row[2]
            ident = row[3] if len(row) > 3 else None
            if name in drawn or self._idle_is_hidden(name, ident):
                continue
            is_selected = name in selected
            self._draw_sketch_entities(
                painter, mvp, w, h, sketch, frame,
                suppressed=False,
                tree_selected=is_selected, dimmed=False)

    def _idle_is_hidden(self, name: str, ident=None) -> bool:
        host = getattr(self, '_host_viewport', None)
        if host is None:
            return False
        from kenforma.ui.sketch_normal_to import override_for_sketch

        shown = override_for_sketch(host, name=name, ident=ident)
        return shown is False

    def _drawn_sketch_segments(self, mvp, w, h):
        """``(name, x1, y1, x2, y2)`` for every idle-visible stroke."""
        if self._part is None and not getattr(self, '_idle_sketches', ()):
            return
        rb = getattr(self._part, 'rollback_index', None)
        feats = getattr(self._part, 'features', ()) or ()
        for i, feat in enumerate(feats):
            if getattr(feat, 'kind', '') != 'sketch':
                continue
            if rb is not None and i > rb:
                continue
            if not feat.visible:
                continue
            sketch = (getattr(feat, 'params', None) or {}).get('sketch')
            if sketch is None or isinstance(sketch, str):
                continue
            from kenforma.geometry.sketch_frame import sketch_frame_for_node
            frame = sketch_frame_for_node(feat)
            if frame is None:
                continue
            yield from self._sketch_screen_segments(
                feat.name, sketch, frame, mvp, w, h)
        drawn = {
            feat.name for feat in feats
            if getattr(feat, 'kind', '') == 'sketch'
        }
        for row in getattr(self, '_idle_sketches', ()) or ():
            name, sketch, frame = row[0], row[1], row[2]
            ident = row[3] if len(row) > 3 else None
            if name in drawn or self._idle_is_hidden(name, ident):
                continue
            yield from self._sketch_screen_segments(
                name, sketch, frame, mvp, w, h)

    def _sketch_screen_segments(self, name, sketch, frame, mvp, w, h):
        from kenforma.ui.sketch_draw import world_from_uv

        def lift(u, v):
            world = world_from_uv(frame, float(u), float(v))
            return _project(np.array(world), mvp, w, h)

        for line in (getattr(sketch, '_lines', None) or {}).values():
            try:
                ax, ay = self._solved_xy(sketch, line.start)
                bx, by = self._solved_xy(sketch, line.end)
            except (AttributeError, TypeError, ValueError):
                continue
            sa, sb = lift(ax, ay), lift(bx, by)
            if sa and sb:
                yield (name, float(sa[0]), float(sa[1]),
                       float(sb[0]), float(sb[1]))
        for line in (getattr(sketch, '_infinite_lines', None) or {}).values():
            try:
                px, py = self._solved_xy(sketch, line.point)
                dx, dy = line.dir_si
            except (AttributeError, TypeError, ValueError):
                continue
            length = math.hypot(float(dx), float(dy))
            if length < 1e-12:
                continue
            ux, uy = float(dx) / length, float(dy) / length
            span = 100.0
            sa = lift(px - span * ux, py - span * uy)
            sb = lift(px + span * ux, py + span * uy)
            if sa and sb:
                yield (name, float(sa[0]), float(sa[1]),
                       float(sb[0]), float(sb[1]))
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            try:
                points = list(getattr(poly, 'points_si', ()) or ())
            except (AttributeError, TypeError, ValueError):
                continue
            if len(points) < 2:
                continue
            samples = list(points)
            if samples[0] != samples[-1]:
                samples.append(samples[0])
            prev = None
            for u, v in samples:
                at = lift(u, v)
                if prev and at:
                    yield (name, float(prev[0]), float(prev[1]),
                           float(at[0]), float(at[1]))
                prev = at or prev
        for circ in (getattr(sketch, '_circles', None) or {}).values():
            try:
                cx, cy = self._solved_xy(sketch, circ.center)
                radius = self._solved_radius(sketch, circ, circ.radius)
            except (AttributeError, TypeError, ValueError):
                continue
            if radius is None or float(radius) <= 0.0:
                continue
            n = 32
            prev = None
            for k in range(n + 1):
                angle = 2 * math.pi * k / n
                at = lift(cx + radius * math.cos(angle),
                          cy + radius * math.sin(angle))
                if prev and at:
                    yield (name, float(prev[0]), float(prev[1]),
                           float(at[0]), float(at[1]))
                prev = at or prev
        from kenforma.ui.sketch_draw import (
            arc_polyline, ellipse_polyline, slot_polylines,
        )

        px_per_m = _uv_px_per_m(mvp, w, h, frame)

        def stroke_uv(samples):
            prev = None
            if samples is None:
                return
            for sample in samples:
                try:
                    at = lift(float(sample[0]), float(sample[1]))
                except (TypeError, ValueError, IndexError):
                    continue
                if prev and at:
                    yield (name, float(prev[0]), float(prev[1]),
                           float(at[0]), float(at[1]))
                prev = at or prev

        for arc in (getattr(sketch, '_arcs', None) or {}).values():
            try:
                samples = arc_polyline(
                    self._solved_xy(sketch, arc.center),
                    self._solved_radius(sketch, arc, arc.radius),
                    arc.start_angle, arc.sweep_angle)
            except (AttributeError, TypeError, ValueError):
                continue
            yield from stroke_uv(samples)
        for ell in (getattr(sketch, '_ellipses', None) or {}).values():
            try:
                samples = ellipse_polyline(
                    (float(ell.center.x), float(ell.center.y)),
                    float(ell.semi_major), float(ell.semi_minor),
                    float(ell.angle_rad))
            except (AttributeError, TypeError, ValueError):
                continue
            yield from stroke_uv(samples)
        for _curve, samples in _shaped_curve_samples(sketch, px_per_m):
            yield from stroke_uv(samples)
        for text in (getattr(sketch, '_texts', None) or {}).values():
            loops = getattr(text, 'profile_loops', None) or ()
            for loop in loops:
                try:
                    samples = tuple((float(x), float(y)) for x, y in loop)
                except (TypeError, ValueError):
                    continue
                yield from stroke_uv(samples)
        for curve in (getattr(sketch, '_curves', None) or {}).values():
            getter = getattr(curve, 'evaluate', None)
            if not callable(getter):
                continue
            try:
                samples = getter()
            except (AttributeError, TypeError, ValueError):
                continue
            yield from stroke_uv(samples)
        from kenforma.ui.sketch_normal_to import _slot_centres

        for c1, c2, radius in _slot_centres(sketch):
            try:
                chains = slot_polylines(c1, c2, radius)
            except (AttributeError, TypeError, ValueError):
                continue
            for chain in chains or ():
                yield from stroke_uv(chain)
        from kenforma.ui.sketch_normal_to import _point_is_origin

        for point in (getattr(sketch, '_points', None) or {}).values():
            if _point_is_origin(sketch, point):
                continue
            try:
                px, py = self._solved_xy(sketch, point)
            except (AttributeError, TypeError, ValueError):
                continue
            at = lift(px, py)
            if not at:
                continue
            x, y = float(at[0]), float(at[1])
            mark = 4.0
            yield (name, x - mark, y, x + mark, y)
            yield (name, x, y - mark, x, y + mark)

    def _draw_relation_glyphs(self, painter, mvp, w, h) -> None:
        """SolidWorks-style chips on the sitting sketch only."""
        from kenforma.ui.sketch_draw import world_from_uv
        from kenforma.ui.sketch_relations import (
            HOVER_TOKEN, INK_TOKEN, PANEL_TOKEN, SELECTED_TOKEN,
            collect_relations, live_findings, paint_relation_chip,
            place_glyphs,
        )

        self._relation_hits = ()
        if not getattr(self, '_sketch_relations_visible', True):
            return
        if self._active_frame is None or self._part is None:
            return
        feat = self._sitting_sketch_feature()
        if feat is None:
            return
        params = getattr(feat, 'params', None) or {}
        sketch = params.get('sketch')
        if sketch is None or isinstance(sketch, str):
            return
        session, report = self._sketch_dof_lookup(sketch, suppressed=False)
        findings = live_findings(session, report, sketch)
        glyphs = collect_relations(sketch, findings)
        if not glyphs:
            return
        frame = self._active_frame

        def project(uv):
            try:
                world = world_from_uv(frame, float(uv[0]), float(uv[1]))
            except (AttributeError, TypeError, ValueError):
                return None
            return _project(np.array(world), mvp, w, h)

        occupied = list(self._relation_occupied_rects(painter, sketch, project))
        placed = place_glyphs(
            glyphs, project, occupied,
            expand_ids=getattr(self, '_relation_expand_ids', ()) or (),
        )
        self._relation_hits = tuple(placed)
        hover_id = getattr(self, '_relation_hover_id', None)
        selected_id = getattr(self, '_relation_selected_id', None)
        selected_ids = getattr(self, '_relation_selected_ids', None) or set()
        if selected_id is not None:
            selected_ids = set(selected_ids) | {selected_id}
        ink = QColor(INK_TOKEN)
        panel = QColor(PANEL_TOKEN)
        hover = sketch_color(HOVER_TOKEN)
        selected = sketch_color(SELECTED_TOKEN)
        painter.setFont(self._chip_font())
        for item in placed:
            half = item.size * 0.5
            rect = QRectF(item.x - half, item.y - half, item.size, item.size)
            fill = panel
            if item.relation_id in selected_ids:
                fill = selected
            elif item.relation_id == hover_id:
                fill = hover
            paint_relation_chip(
                painter, rect,
                kind=item.kind,
                letter=getattr(item, 'letter', ''),
                warning=bool(getattr(item, 'warning', False)),
                dangling=bool(getattr(item, 'dangling', False)),
                collapsed=int(getattr(item, 'collapsed', 0) or 0),
                fill=fill,
                ink=ink,
                suppressed=bool(getattr(item, 'suppressed', False)),
            )

    def _relation_occupied_rects(self, painter, sketch, project):
        """Screen boxes the chips must not cover: geometry and dim text."""
        from kenforma.ui.sketch_dimension import dimension_boxes

        size = 16.0
        for entity in getattr(sketch, 'entities', ()) or ():
            center = getattr(entity, 'center', None) or getattr(
                entity, 'centre', None)
            if center is not None:
                try:
                    uv = (float(center.x), float(center.y))
                except (AttributeError, TypeError, ValueError):
                    uv = None
                else:
                    pt = project(uv)
                    if pt is not None:
                        yield (pt[0] - 4.0, pt[1] - 4.0, 8.0, 8.0)
                    continue
            start = getattr(entity, 'start', None)
            end = getattr(entity, 'end', None)
            if start is not None and end is not None:
                try:
                    a = project((float(start.x), float(start.y)))
                    b = project((float(end.x), float(end.y)))
                except (AttributeError, TypeError, ValueError):
                    continue
                if a is None or b is None:
                    continue
                # Stroke, not the AABB: a line's box covers its own chip slot.
                yield ('seg', float(a[0]), float(a[1]), float(b[0]), float(b[1]))
                continue
            x = getattr(entity, 'x', None)
            y = getattr(entity, 'y', None)
            if x is None or y is None:
                continue
            try:
                uv = (float(x), float(y))
            except (TypeError, ValueError):
                continue
            pt = project(uv)
            if pt is None:
                continue
            yield (pt[0] - 4.0, pt[1] - 4.0, 8.0, 8.0)
        metrics = painter.fontMetrics()
        for box in dimension_boxes(sketch):
            label = str(getattr(box, 'label', '') or '')
            mid = getattr(box, 'text_pos', None)
            if mid is None:
                continue
            try:
                uv = (float(mid[0]) / 1000.0, float(mid[1]) / 1000.0)
            except (TypeError, ValueError, IndexError):
                continue
            pt = project(uv)
            if pt is None:
                continue
            tw = max(metrics.horizontalAdvance(label), size)
            th = max(metrics.height(), 12)
            yield (pt[0] - tw * 0.5, pt[1] - th * 0.5, tw, th)

    def _draw_relation_icon(self, painter, rect, icon: str, ink, letter: str = '') -> None:
        """Small stroke icon inside ``rect``. Shared fallback owns the letter."""
        from kenforma.ui.sketch_relations import draw_relation_icon

        draw_relation_icon(painter, rect, icon, ink, letter=letter)

    def _sketch_is_sitting(self, feat) -> bool:
        """True when ``feat`` is the pinned sitting sketch.

        Object identity of the FeatureNode, or of the sketch it
        holds. Plane names are not an identity (#3373).
        """
        from kenforma.ui.sketch_dof import feature_is_sitting

        return feature_is_sitting(feat, getattr(self, '_sitting_feature', None))

    def _host_sketch_plane(self):
        host = getattr(self, '_host_viewport', None)
        if host is not None:
            plane = getattr(host, 'sketch_plane', None)
            if plane is not None:
                return plane
        widget = self
        while widget is not None:
            plane = getattr(widget, 'sketch_plane', None)
            if plane is not None:
                return plane
            parent = getattr(widget, 'parent', None)
            widget = parent() if callable(parent) else None
        return None

    def _sitting_sketch_feature(self):
        """The feature ``_active_frame`` is sitting on, or None."""
        if self._active_frame is None or self._part is None:
            return None
        from kenforma.ui.sketch_dof import sitting_feature

        pinned = getattr(self, '_sitting_feature', None)
        if pinned is None:
            return None
        return sitting_feature(self._part, None, pinned)

    def _stroke_sketch(self):
        """Kernel sketch Edit Sketch strokes should read solver state from."""
        feat = self._sitting_sketch_feature()
        if feat is not None:
            sketch = (getattr(feat, 'params', None) or {}).get('sketch')
            if sketch is not None and not isinstance(sketch, str):
                return sketch
        session = self._bound_dof_session()
        return getattr(session, 'sketch', None)

    def _kernel_entity_for_stroke(self, sketch, entity):
        """Map an overlay row onto the kernel entity the report keys by."""
        if sketch is None or entity is None:
            return None
        if report_id := getattr(entity, 'id', None):
            if any(getattr(item, 'id', None) == report_id
                   for item in getattr(sketch, 'entities', ()) or ()):
                return entity
        from kenforma.ui.sketch_entity_feedback import entity_match_names
        names = entity_match_names(entity)
        getter = getattr(sketch, 'get_entity', None)
        if callable(getter):
            for name in names:
                try:
                    found = getter(name)
                except Exception:
                    found = None
                if found is not None:
                    return found
        for item in getattr(sketch, 'entities', ()) or ():
            item_name = str(getattr(item, 'name', '') or '')
            if item_name and item_name in names:
                return item
        return None

    def _entity_color_key(self, sketch, entity, *, suppressed: bool) -> str:
        """Palette key for one drawn entity. No diagnosis here."""
        session, report = self._sketch_dof_lookup(sketch, suppressed=suppressed)
        return self._entity_color_key_from_report(
            sketch, entity, suppressed=suppressed,
            session=session, report=report)

    def _sketch_dof_lookup(self, sketch, *, suppressed: bool):
        """Session and current report for ``sketch``, or ``(None, None)``."""
        if suppressed or self._status_override is not None:
            return None, None
        if sketch is not None and self._status_by_id.get(id(sketch)) is not None:
            return None, None
        session = self._bound_dof_session()
        report = session.current_report()
        return session, report

    def _entity_color_key_from_report(
            self, sketch, entity, *, suppressed, session, report) -> str:
        if suppressed:
            return 'inactive'
        from kenforma.ui.sketch_status import (
            SketchDefinitionState, constraint_status_color_key,
            definition_state, entity_color_key,
        )
        if self._status_override is not None:
            return constraint_status_color_key(self._status_override)
        if sketch is not None:
            pinned = self._status_by_id.get(id(sketch))
            if pinned is not None:
                return constraint_status_color_key(pinned)
        if report is None:
            return 'active'
        lookup = sketch
        session_sketch = getattr(session, 'sketch', None) if session else None
        if (session_sketch is not None and sketch is not None
                and session_sketch is not sketch
                and getattr(session_sketch, 'name', None)
                != getattr(sketch, 'name', None)):
            return 'active'
        if definition_state(report) == SketchDefinitionState.UNSOLVABLE:
            return 'unsolvable'
        if session_sketch is not None:
            lookup = session_sketch
        info = report.get(entity) if entity is not None else None
        if info is None and lookup is not None:
            kernel = self._kernel_entity_for_stroke(lookup, entity)
            info = report.get(kernel) if kernel is not None else None
        if info is not None:
            return entity_color_key(info.state)
        status = getattr(report, 'status', None)
        if status is not None:
            return constraint_status_color_key(status)
        return 'active'

    def _style_pen(self, key: str, width: float, *,
                   dashed: bool = False, pattern: str = '') -> 'QPen':
        """Cached pen for ``key`` at ``width``.

        ``highlight`` is the 3D-face preselection token. ``hover`` is
        the SolidWorks-like orange sketch-entity stroke. Other keys
        are ``_SKETCH_RGBA`` names. Dashed is the construction
        centerline (DashDot). ``pattern='dash'`` is the #3417
        conflict / over-defined cue (DashLine). The rgba and dash
        are part of the key so a house-style override still misses
        the stale pen.
        """
        color = (
            preselection_color() if key == 'highlight'
            else sketch_color(key))
        rgba = (color.red(), color.green(), color.blue(), color.alpha())
        cache_key = (key, float(width), rgba, bool(dashed), pattern)
        pens = self._style_pens
        pen = pens.get(cache_key)
        if pen is None:
            style = (Qt.PenStyle.DashDotLine if dashed
                     else Qt.PenStyle.SolidLine)
            if pattern == 'dash':
                style = Qt.PenStyle.DashLine
            pen = QPen(color, width, style)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pens[cache_key] = pen
        return pen

    @staticmethod
    def _role_leg_pen(pen) -> 'QPen':
        """Thin dashed pen in the curve pen's hue, at half its alpha.

        Built from the curve's own pen, so hover and selected light
        the legs with the curve. An idle cue too faint for 3:1 on the
        viewport gradient is raised (``_role_leg_alpha``).
        """
        from kenforma.ui.theme import current_theme
        theme = current_theme()
        color = QColor(pen.color())
        color.setAlpha(_role_leg_alpha(
            color.name(), color.alpha(),
            (theme.gradient_top, theme.gradient_bottom)))
        leg = QPen(color, _ROLE_LEG_WIDTH, Qt.PenStyle.DashLine)
        leg.setCapStyle(Qt.PenCapStyle.FlatCap)
        return leg

    def _style_brush(self, key: str) -> 'QBrush':
        """Cached brush for a selected or highlighted mark."""
        color = (
            preselection_color() if key == 'highlight'
            else sketch_color(key))
        rgba = (color.red(), color.green(), color.blue(), color.alpha())
        cache_key = (key, rgba)
        brushes = self._style_brushes
        brush = brushes.get(cache_key)
        if brush is None:
            brush = QBrush(color)
            brushes[cache_key] = brush
        return brush

    def _entity_pen_cache(self, sketch, *, suppressed: bool,
                          tree_selected: bool = False, dimmed: bool = False):
        """One session walk and one pen per colour/style key.

        Selected (peach, 2.5 px), dimmed (inactive, 1.5 px),
        hover (SolidWorks orange, 3.5 px) and construction
        (mauve DashDot, 1.5 px) variants are keyed in the same
        cache as the DOF-status pens. A later paint reuses the
        QPen rather than rebuilding it.
        """
        from kenforma.ui.sketch_entity_feedback import (
            CONSTRUCTION_STROKE_WIDTH, HOVER_STROKE_WIDTH,
            NORMAL_STROKE_WIDTH, SELECTED_STROKE_WIDTH,
            entity_is_construction, entity_match_names,
            hover_lights_curve,
        )
        from kenforma.ui.sketch_status import entity_stroke_pattern

        if sketch is None:
            session, report = None, None
        else:
            session, report = self._sketch_dof_lookup(
                sketch, suppressed=suppressed)

        def pen_for(entity):
            construction = entity_is_construction(entity, sketch)
            # Sitting path (`sketch is None`) draws the underlying
            # overlay row and skips the construction alias. Attach
            # through the #3378 pin stamps ``construction_name``.
            # When that stamp is blank the alias is still in
            # ``_committed_entities``. Dash from that list, not colour.
            if not construction and sketch is None:
                construction = self._sitting_construction(entity)
            names = entity_match_names(entity)
            if dimmed:
                return self._style_pen(
                    'inactive', NORMAL_STROKE_WIDTH, dashed=construction)
            if tree_selected:
                return self._style_pen(
                    'selected', SELECTED_STROKE_WIDTH, dashed=construction)
            selected = getattr(self, '_selected_names', set()) or set()
            if names and names & selected:
                return self._style_pen(
                    'selected', SELECTED_STROKE_WIDTH, dashed=construction)
            hover = getattr(self, '_entity_hover', None)
            relation_names = (
                (getattr(self, '_relation_hover_names', set()) or set())
                | (getattr(self, '_relation_selected_names', set()) or set())
            )
            if names and names & relation_names:
                return self._style_pen(
                    'hover', HOVER_STROKE_WIDTH, dashed=construction)
            if any(hover_lights_curve(hover, name=name) for name in names):
                return self._style_pen(
                    'hover', HOVER_STROKE_WIDTH, dashed=construction)
            if construction:
                return self._style_pen(
                    'construction', CONSTRUCTION_STROKE_WIDTH, dashed=True)
            if not suppressed and _is_linked(entity):
                # Intersection / silhouette curves follow the model:
                # reference ink, solid, never a DOF colour (#4306 FU-4).
                return self._style_pen(
                    'driven', NORMAL_STROKE_WIDTH, dashed=False)
            if sketch is None:
                return self._style_pen(
                    'active', NORMAL_STROKE_WIDTH, dashed=False)
            key = self._entity_color_key_from_report(
                sketch, entity, suppressed=suppressed,
                session=session, report=report)
            return self._style_pen(
                key, NORMAL_STROKE_WIDTH, dashed=False,
                pattern=entity_stroke_pattern(key))

        return pen_for

    def _sitting_construction(self, entity) -> bool:
        """True when the sitting overlay list wraps ``entity`` as construction.

        ``construction_alias`` compares UV. Attach through the
        #3378 pin stamps ``construction_name``; this is the fallback
        when that stamp is blank. Match the alias by lineno (sketch
        identity, #3378 / #3235). Never by name strings: a plain
        duplicate that shares endpoints must stay solid.
        """
        from kenforma.ui.sketch_entity_feedback import is_construction_alias

        entities = getattr(self, '_committed_entities', ()) or ()
        if not entities or entity is None:
            return False
        if is_construction_alias(entity):
            return True
        kind = type(entity)
        lineno = int(getattr(entity, 'lineno', 0) or 0)
        if not lineno:
            return False
        for item in entities:
            if item is entity or type(item) is not kind:
                continue
            if not is_construction_alias(item):
                continue
            if int(getattr(item, 'lineno', 0) or 0) == lineno:
                return True
        return False

    def _entity_pen(self, sketch, entity, *, suppressed: bool) -> 'QPen':
        return self._entity_pen_cache(sketch, suppressed=suppressed)(entity)

    def _draw_sketch_entities(self, painter: 'QPainter', mvp, w, h,
                               sketch, frame, *, suppressed: bool = False,
                               tree_selected: bool = False,
                               dimmed: bool = False):
        """Draw lines, polylines, circles, arcs, ellipses and curves."""
        from kenforma.geometry.sketch_frame import SketchPlaneFrame
        from kenforma.ui.sketch_draw import world_from_uv

        # #2953's pen-cache spy still passes a legacy XY z-offset.
        if not isinstance(frame, SketchPlaneFrame):
            z = 0.0 if frame is None else float(frame)
            frame = SketchPlaneFrame(
                origin=(0.0, 0.0, z),
                ax_x=(1.0, 0.0, 0.0),
                ax_y=(0.0, 1.0, 0.0),
                normal=(0.0, 0.0, 1.0),
            )

        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Pictures are a single GL depth-tested pass, not QPainter.
        entity_pen = self._entity_pen_cache(
            sketch, suppressed=suppressed,
            tree_selected=tree_selected, dimmed=dimmed)

        def _lift(u, v):
            return world_from_uv(frame, float(u), float(v))

        # Draw lines
        for line in getattr(sketch, '_lines', {}).values():
            try:
                ax, ay = self._solved_xy(sketch, line.start)
                bx, by = self._solved_xy(sketch, line.end)
                sa = _project(np.array(_lift(ax, ay)), mvp, w, h)
                sb = _project(np.array(_lift(bx, by)), mvp, w, h)
                if sa and sb:
                    painter.setPen(entity_pen(line))
                    painter.drawLine(sa[0], sa[1], sb[0], sb[1])
            except (AttributeError, ValueError, TypeError):
                # AttributeError: line entity missing .x/.y (data corruption).
                # ValueError/TypeError: projection math hit NaN. Skip this
                # line rather than break the overlay paint pass.
                pass

        for poly in getattr(sketch, '_polylines', {}).values():
            try:
                points = list(getattr(poly, 'points_si', ()) or ())
                if len(points) < 2:
                    continue
                painter.setPen(entity_pen(poly))
                samples = list(points)
                if samples[0] != samples[-1]:
                    samples.append(samples[0])
                self._stroke_uv_polyline(painter, mvp, w, h, samples, frame)
            except (AttributeError, ValueError, TypeError):
                pass

        # Draw circles (approximate as 32-gon)
        for circ in getattr(sketch, '_circles', {}).values():
            try:
                cx, cy = self._solved_xy(sketch, circ.center)
                r = self._solved_radius(sketch, circ, circ.radius)
                painter.setPen(entity_pen(circ))
                N = 32
                pts = []
                for k in range(N + 1):
                    angle = 2 * math.pi * k / N
                    px = cx + r * math.cos(angle)
                    py = cy + r * math.sin(angle)
                    sp = _project(np.array(_lift(px, py)), mvp, w, h)
                    if sp:
                        pts.append(sp)
                _stroke_spots(painter, pts)
            except (AttributeError, ValueError, TypeError):
                # Same failure modes as the line draw above.
                pass

        # Draw arcs (the same polyline the draft uses, so a just-written
        # sk.arc and the stroke that authored it agree on screen).
        for arc in getattr(sketch, '_arcs', {}).values():
            try:
                from kenforma.ui.sketch_draw import arc_polyline

                painter.setPen(entity_pen(arc))
                samples = arc_polyline(
                    self._solved_xy(sketch, arc.center),
                    self._solved_radius(sketch, arc, arc.radius),
                    arc.start_angle, arc.sweep_angle)
                self._stroke_uv_polyline(painter, mvp, w, h, samples, frame)
            except (AttributeError, ValueError, TypeError):
                pass

        def _project_uv(uv, frame=frame, mvp=mvp, w=w, h=h):
            if uv is None or len(uv) < 2:
                return None
            return _project(
                np.array(_lift(uv[0], uv[1])), mvp, w, h)

        marked = []
        marked.extend(getattr(sketch, '_lines', {}).values())
        marked.extend(getattr(sketch, '_circles', {}).values())
        marked.extend(getattr(sketch, '_arcs', {}).values())
        self._draw_feedback_dots(painter, marked, _project_uv, sketch=sketch)

        foci = _parabola_focus_ids(sketch)
        for point in getattr(sketch, '_points', {}).values():
            try:
                px, py = self._solved_xy(sketch, point)
                name = str(getattr(point, 'name', '') or '')
                key = self._entity_color_key(
                    sketch, point, suppressed=suppressed)
                # A parabola focus reads as a + glyph, not a dot.
                self._draw_one_mark(
                    painter, _project_uv((px, py)),
                    kind='centre' if id(point) in foci else 'point',
                    name=name,
                    curve_color=sketch_color('axis_x') if name == 'origin'
                    else sketch_color(key),
                    role='origin' if name == 'origin' else 'point',
                )
            except (AttributeError, ValueError, TypeError):
                pass
        painter.setBrush(Qt.BrushStyle.NoBrush)

        for curve in getattr(sketch, '_curves', {}).values():
            try:
                painter.setPen(entity_pen(curve))
                samples = curve.evaluate()
                self._stroke_uv_polyline(painter, mvp, w, h, samples, frame)
            except (AttributeError, ValueError, TypeError):
                pass

        for ell in getattr(sketch, '_ellipses', {}).values():
            try:
                from kenforma.ui.sketch_draw import ellipse_polyline

                painter.setPen(entity_pen(ell))
                samples = ellipse_polyline(
                    (ell.center.x, ell.center.y),
                    ell.semi_major, ell.semi_minor, ell.angle_rad)
                self._stroke_uv_polyline(painter, mvp, w, h, samples, frame)
            except (AttributeError, ValueError, TypeError):
                pass

        px_per_m = _uv_px_per_m(mvp, w, h, frame)
        for curve, samples in _shaped_curve_samples(sketch, px_per_m):
            try:
                pen = entity_pen(curve)
                legs = _shaped_role_legs(curve)
                if legs:
                    painter.setPen(self._role_leg_pen(pen))
                    for leg in legs:
                        self._stroke_uv_polyline(
                            painter, mvp, w, h, leg, frame)
                painter.setPen(pen)
                self._stroke_uv_polyline(painter, mvp, w, h, samples, frame)
            except (AttributeError, ValueError, TypeError):
                pass

        for text in getattr(sketch, '_texts', {}).values():
            try:
                painter.setPen(entity_pen(text))
                for loop in getattr(text, 'profile_loops', ()) or ():
                    self._stroke_uv_polyline(painter, mvp, w, h, loop, frame)
            except (AttributeError, ValueError, TypeError):
                pass

        cued = []
        cued.extend(getattr(sketch, '_lines', {}).values())
        cued.extend(getattr(sketch, '_circles', {}).values())
        cued.extend(getattr(sketch, '_arcs', {}).values())
        cued.extend(getattr(sketch, '_points', {}).values())
        cued.extend(getattr(sketch, '_polylines', {}).values())
        cued.extend(getattr(sketch, '_curves', {}).values())
        cued.extend(getattr(sketch, '_ellipses', {}).values())
        cued.extend(getattr(sketch, '_texts', {}).values())
        self._paint_entity_state_cues(
            painter, cued, _project_uv, sketch=sketch,
            suppressed=suppressed)

    def _paint_entity_state_cues(self, painter, entities, project_uv,
                                 sketch=None, *, suppressed: bool = False
                                 ) -> None:
        """Midpoint ! / ? / warning glyph. Overlay, no GPU."""
        from kenforma.ui.sketch_entity_feedback import (
            entity_cue_uv, is_construction_alias,
        )
        from kenforma.ui.sketch_status import (
            definition_state, entity_state_glyph,
        )

        session, report = self._sketch_dof_lookup(
            sketch, suppressed=suppressed)
        sketch_state = definition_state(report) if report is not None else ''
        for item in entities or ():
            if is_construction_alias(item):
                continue
            key = self._entity_color_key_from_report(
                sketch, item, suppressed=suppressed,
                session=session, report=report)
            glyph = entity_state_glyph(key, sketch_state=sketch_state)
            if not glyph:
                continue
            uv = entity_cue_uv(item)
            if uv is None:
                continue
            sp = project_uv(uv)
            if sp is None:
                continue
            painter.setPen(self._style_pen(key, 1.0))
            painter.drawText(int(sp[0]) + 6, int(sp[1]) - 4, glyph)

    def _draw_active_frame(self, painter: 'QPainter', mvp, w, h):
        """The picked plane — a quad on its own frame, plus X/Y axes.

        This is U1 item 4's overlay: not one of the three origin-centred
        reference planes, and not an existing sketch's entities. The
        corners and axes come from ``sketch_on_plane`` so the drawing
        code does not invent a second idea of where the frame is.
        """
        frame = self._active_frame
        if frame is None:
            return

        from kenforma.ui.sketch_on_plane import axis_end, quad_corners

        sz = _active_frame_size(self._camera)

        corners = quad_corners(frame, sz)
        screen_pts = []
        for corner in corners:
            sp = _project(np.array(corner), mvp, w, h)
            if sp:
                screen_pts.append(sp)

        fill = sketch_color('on_plane')
        if len(screen_pts) == 4:
            from PyQt6.QtGui import QPolygon
            from PyQt6.QtCore import QPoint
            poly = QPolygon([QPoint(p[0], p[1]) for p in screen_pts])
            painter.setBrush(fill)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(poly)

        border = QColor(fill.red(), fill.green(), fill.blue(), 180)
        painter.setPen(QPen(border, 1.5, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        loop = list(corners) + [corners[0]]
        for i in range(len(loop) - 1):
            a = _project(np.array(loop[i]), mvp, w, h)
            b = _project(np.array(loop[i + 1]), mvp, w, h)
            if a and b:
                painter.drawLine(a[0], a[1], b[0], b[1])

        origin = np.array(frame.origin)
        so = _project(origin, mvp, w, h)
        for which, color_key in (('x', 'axis_x'), ('y', 'axis_y')):
            end = _project(np.array(axis_end(frame, which, sz * 0.7)),
                           mvp, w, h)
            if so and end:
                painter.setPen(QPen(sketch_color(color_key), 2.0))
                painter.drawLine(so[0], so[1], end[0], end[1])

        if so and self._active_label:
            painter.setPen(QPen(sketch_color('active')))
            font = QFont()
            font.setPointSize(8)
            from PyQt6.QtGui import QFontDatabase
            if 'JetBrains Mono' in QFontDatabase.families():
                font.setFamily('JetBrains Mono')
            painter.setFont(font)
            painter.drawText(so[0] + 8, so[1] - 6, self._active_label)

    def _draw_committed_entities(self, painter: 'QPainter', mvp, w, h):
        """The sitting file sketch — lines a feature has not consumed."""
        frame = self._active_frame
        entities = getattr(self, '_committed_entities', ()) or ()
        if frame is None or not entities:
            return
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint,
        )
        from kenforma.ui.sketch_draw import arc_polyline, world_from_uv

        sitting = self._stroke_sketch()
        entity_pen = self._entity_pen_cache(sitting, suppressed=False)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def _project_uv(uv):
            if uv is None or len(uv) < 2:
                return None
            world = world_from_uv(frame, float(uv[0]), float(uv[1]))
            return _project(np.array(world), mvp, w, h)

        from kenforma.ui.sketch_entity_feedback import is_construction_alias

        for item in entities:
            if is_construction_alias(item):
                continue
            painter.setPen(entity_pen(item))
            if isinstance(item, OverlayLine):
                sa = _project_uv(item.start_uv)
                sb = _project_uv(item.end_uv)
                if sa and sb:
                    painter.drawLine(sa[0], sa[1], sb[0], sb[1])
                continue
            if not isinstance(item, OverlayCircle):
                continue
            center = _project_uv(item.center_uv)
            radius = item.radius
            if center is None or radius is None or float(radius) <= 0.0:
                continue
            if getattr(item, 'kind', 'circle') == 'arc':
                start = getattr(item, 'start_angle', None)
                sweep = getattr(item, 'sweep_angle', None)
                if start is None or sweep is None:
                    continue
                samples = arc_polyline(
                    item.center_uv, float(radius), float(start), float(sweep))
                pts = [_project_uv(sample) for sample in samples]
                pts = [pt for pt in pts if pt]
                _stroke_spots(painter, pts)
                continue
            n = 32
            cx, cy = float(item.center_uv[0]), float(item.center_uv[1])
            r = float(radius)
            pts = []
            for k in range(n + 1):
                angle = 2 * math.pi * k / n
                sp = _project_uv((cx + r * math.cos(angle),
                                  cy + r * math.sin(angle)))
                if sp:
                    pts.append(sp)
            _stroke_spots(painter, pts)

        self._draw_feedback_dots(
            painter, entities, _project_uv, sketch=sitting)
        for item in entities:
            if is_construction_alias(item):
                continue
            if not isinstance(item, OverlayPoint):
                continue
            uv = getattr(item, 'uv', None)
            name = str(getattr(item, 'write_name', '')
                       or getattr(item, 'name', '') or '')
            key = self._entity_color_key(
                sitting, item, suppressed=False)
            color = (sketch_color('axis_x') if name == 'origin'
                     else sketch_color(key))
            self._draw_one_mark(
                painter, _project_uv(uv), kind='point', name=name,
                curve_color=color,
                role='origin' if name == 'origin' else 'point')
        self._draw_one_mark(
            painter, _project_uv((0.0, 0.0)), kind='point',
            name='origin', curve_color=sketch_color('axis_x'),
            role='origin')
        self._paint_entity_state_cues(
            painter, entities, _project_uv, sketch=sitting,
            suppressed=False)

    def _draw_feedback_dots(self, painter, entities, project_uv,
                            sketch=None) -> None:
        """Always-on endpoint, midpoint, and centre marks."""
        from kenforma.ui.sketch_entity_feedback import (
            DOT_CENTRE, DOT_ENDPOINT, DOT_MIDPOINT, feedback_dots,
            is_construction_alias,
        )
        from kenforma.ui.sketch_constraint import OverlayPoint

        for item in entities or ():
            if isinstance(item, OverlayPoint) or is_construction_alias(item):
                continue
            construction = bool(getattr(item, 'construction_name', ''))
            if construction:
                curve = sketch_color('construction')
            elif sketch is not None:
                curve = sketch_color(self._entity_color_key(
                    sketch, item, suppressed=False))
            else:
                curve = sketch_color('active')
            name = str(getattr(item, 'write_name', '')
                       or getattr(item, 'name', '') or '')
            for dot in feedback_dots(item):
                if dot.kind == DOT_ENDPOINT:
                    kind = 'endpoint'
                elif dot.kind == DOT_MIDPOINT:
                    kind = 'midpoint'
                elif dot.kind == DOT_CENTRE:
                    kind = 'centre'
                else:
                    continue
                self._draw_one_mark(
                    painter, project_uv(dot.uv), kind=kind, name=name,
                    curve_color=curve, role=dot.role)

    def _draw_one_mark(self, painter, sp, *, kind: str, name: str,
                       curve_color, role: str = '') -> None:
        """One logical-pixel mark. Hover uses the orange stroke token."""
        from kenforma.ui.sketch_entity_feedback import (
            CENTRE_DRAW_PX, MARK_DRAW_PX, MARK_HOVER_PX, MIDPOINT_COLOUR_SCALE,
            hover_lights_mark,
        )

        if sp is None:
            return
        hover = getattr(self, '_entity_hover', None)
        hovered = hover_lights_mark(hover, name=name, role=role)
        selected = name and name in (getattr(self, '_selected_names', set()) or set())
        relation_names = (
            (getattr(self, '_relation_hover_names', set()) or set())
            | (getattr(self, '_relation_selected_names', set()) or set())
        )
        # Point / origin marks only. A bound line already lights via
        # the stroke pen; its endpoint dots stay dim so a Horizontal
        # chip does not flash every snap mark on that stroke.
        relation_lit = (
            bool(name)
            and name in relation_names
            and (kind == 'point' or role in ('point', 'origin'))
        )
        style_key = None
        if hovered:
            style_key = 'hover'
            color = sketch_color('hover')
            size = MARK_HOVER_PX
        elif selected:
            style_key = 'selected'
            color = sketch_color('selected')
            size = MARK_DRAW_PX
        elif relation_lit:
            # Same hover token the stroke path uses for a bound line.
            style_key = 'hover'
            color = sketch_color('hover')
            size = MARK_HOVER_PX
        else:
            color = curve_color
            size = MARK_DRAW_PX
        if kind == 'centre':
            size = MARK_HOVER_PX if hovered else CENTRE_DRAW_PX
        r = max(1, int(round(size * 0.5)))
        x, y = int(sp[0]), int(sp[1])
        mark_pen = (
            self._style_pen(style_key, 1.0) if style_key is not None
            else QPen(color, 1.0))
        mark_brush = (
            self._style_brush(style_key) if style_key is not None
            else color)
        if kind == 'midpoint':
            faded = QColor(color)
            faded.setAlpha(max(1, int(faded.alpha() * MIDPOINT_COLOUR_SCALE)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(faded, 1.0))
            diamond = (
                (x, y - r),
                (x + r, y),
                (x, y + r),
                (x - r, y),
            )
            from PyQt6.QtCore import QPoint
            from PyQt6.QtGui import QPolygon
            painter.drawPolygon(QPolygon([QPoint(px, py) for px, py in diamond]))
            return
        if kind == 'centre':
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(mark_pen)
            painter.drawLine(x - r, y, x + r, y)
            painter.drawLine(x, y - r, x, y + r)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(mark_brush)
        painter.drawEllipse(x - r, y - r, r * 2, r * 2)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_trim_preview(self, painter: 'QPainter', mvp, w, h):
        """The span Trim would drop, or Extend would grow."""
        preview = getattr(self, '_trim_preview', None)
        frame = self._active_frame
        if preview is None or frame is None:
            return
        spans = tuple(getattr(preview, 'spans', ()) or ())
        if not spans:
            return
        from kenforma.ui.sketch_draw import arc_polyline, world_from_uv
        from kenforma.ui.sketch_trim_preview import preview_pen_style

        _rgba, width, dashed = preview_pen_style(preview)
        key = 'trim_grow' if dashed else 'trim_remove'
        if dashed:
            color = sketch_color(key)
            pen = QPen(color, width, Qt.PenStyle.DashLine)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        else:
            pen = self._style_pen(key, width)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def _project_uv(uv):
            if uv is None or len(uv) < 2:
                return None
            world = world_from_uv(frame, float(uv[0]), float(uv[1]))
            return _project(np.array(world), mvp, w, h)

        for span in spans:
            kind = getattr(span, 'kind', '')
            if kind == 'line':
                sa = _project_uv(span.start)
                sb = _project_uv(span.end)
                if sa and sb:
                    painter.drawLine(sa[0], sa[1], sb[0], sb[1])
                continue
            if kind != 'arc':
                continue
            centre = span.center
            radius = span.radius
            start = span.start_angle
            sweep = span.sweep_angle
            if centre is None or radius is None or start is None or sweep is None:
                continue
            samples = arc_polyline(
                centre, float(radius), float(start), float(sweep))
            pts = [_project_uv(sample) for sample in samples]
            pts = [pt for pt in pts if pt]
            _stroke_spots(painter, pts)

    def _draw_dynamic_mirror_ghost(self, painter, mvp, w, h) -> None:
        """Dashed image of the in-progress stroke across the armed axis."""
        axis = getattr(self, '_dynamic_mirror_axis', None)
        draft = self._draft
        if axis is None or draft is None:
            return
        from kenforma.ui.sketch_dynamic_mirror import mirror_draft

        ghost = mirror_draft(draft, axis)
        if ghost is None:
            return
        self._draw_draft(painter, mvp, w, h, draft=ghost)

    def _draw_dynamic_mirror_axis(self, painter, mvp, w, h) -> None:
        """Hatch marks on the armed Dynamic Mirror axis."""
        axis = getattr(self, '_dynamic_mirror_axis', None)
        frame = self._active_frame
        if axis is None or frame is None:
            return
        from kenforma.ui.sketch_draw import world_from_uv
        from kenforma.ui.sketch_dynamic_mirror import axis_hatch_marks

        start = getattr(axis, 'start', None)
        end = getattr(axis, 'end', None)
        if start is None or end is None:
            return
        color = sketch_color('construction')
        pen = QPen(color, 1.8, Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        a = _project(np.array(world_from_uv(
            frame, float(start[0]), float(start[1]))), mvp, w, h)
        b = _project(np.array(world_from_uv(
            frame, float(end[0]), float(end[1]))), mvp, w, h)
        if a and b:
            painter.drawLine(a[0], a[1], b[0], b[1])
        tick_pen = QPen(color, 1.4, Qt.PenStyle.SolidLine)
        painter.setPen(tick_pen)
        for p0, p1 in axis_hatch_marks(start, end):
            ta = _project(np.array(world_from_uv(
                frame, p0[0], p0[1])), mvp, w, h)
            tb = _project(np.array(world_from_uv(
                frame, p1[0], p1[1])), mvp, w, h)
            if ta and tb:
                painter.drawLine(ta[0], ta[1], tb[0], tb[1])

    def _draw_draft(self, painter: 'QPainter', mvp, w, h, draft=None):
        """The in-progress stroke — dashed, so it is not the file yet."""
        draft = self._draft if draft is None else draft
        frame = self._active_frame
        if draft is None or frame is None:
            return
        from kenforma.ui.sketch_draw import world_from_uv

        color = sketch_color('active')
        pen = QPen(color, 1.5, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        kind = getattr(draft, 'kind', '')
        if kind == 'circle':
            radius = getattr(draft, 'radius', 0.0)
            if radius <= 0.0:
                return
            cx, cy = draft.start
            n = 32
            pts = []
            for k in range(n + 1):
                angle = 2 * math.pi * k / n
                pt = world_from_uv(frame,
                                   cx + radius * math.cos(angle),
                                   cy + radius * math.sin(angle))
                sp = _project(np.array(pt), mvp, w, h)
                if sp:
                    pts.append(sp)
            _stroke_spots(painter, pts)
            return
        if kind in ('rectangle', 'center_rectangle'):
            from kenforma.ui.sketch_draw import (
                center_rectangle_corners, rectangle_corners,
            )

            if kind == 'center_rectangle':
                corners = list(center_rectangle_corners(draft.start, draft.end))
            else:
                corners = list(rectangle_corners(draft.start, draft.end))
            corners.append(corners[0])
            for i in range(len(corners) - 1):
                a = _project(np.array(world_from_uv(
                    frame, corners[i][0], corners[i][1])), mvp, w, h)
                b = _project(np.array(world_from_uv(
                    frame, corners[i + 1][0], corners[i + 1][1])), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])
            return
        if kind in ('three_point_corner_rectangle',
                    'three_point_center_rectangle', 'parallelogram'):
            corners = list(getattr(draft, 'points', ()) or ())
            chain = corners + ([corners[0]] if len(corners) >= 4 else [])
            for i in range(max(0, len(chain) - 1)):
                a = _project(np.array(world_from_uv(
                    frame, chain[i][0], chain[i][1])), mvp, w, h)
                b = _project(np.array(world_from_uv(
                    frame, chain[i + 1][0], chain[i + 1][1])), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])
            return
        if kind == 'regular_polygon':
            pts = list(getattr(draft, 'points', ()) or ())
            if len(pts) >= 2:
                chain = pts + [pts[0]]
                for i in range(len(chain) - 1):
                    a = _project(np.array(world_from_uv(
                        frame, chain[i][0], chain[i][1])), mvp, w, h)
                    b = _project(np.array(world_from_uv(
                        frame, chain[i + 1][0], chain[i + 1][1])), mvp, w, h)
                    if a and b:
                        painter.drawLine(a[0], a[1], b[0], b[1])
            radius = getattr(draft, 'radius', 0.0)
            if radius > 0.0:
                cx, cy = draft.start
                n = 32
                circ = []
                for k in range(n + 1):
                    angle = 2 * math.pi * k / n
                    pt = world_from_uv(
                        frame,
                        cx + radius * math.cos(angle),
                        cy + radius * math.sin(angle))
                    sp = _project(np.array(pt), mvp, w, h)
                    if sp:
                        circ.append(sp)
                _stroke_spots(painter, circ)
            return
        if kind == 'polygon':
            locked = list(getattr(draft, 'points', ()) or ())
            chain = locked + [draft.end]
            for i in range(len(chain) - 1):
                a = _project(np.array(world_from_uv(
                    frame, chain[i][0], chain[i][1])), mvp, w, h)
                b = _project(np.array(world_from_uv(
                    frame, chain[i + 1][0], chain[i + 1][1])), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])
            return
        if kind == 'slot':
            from kenforma.ui.sketch_draw import slot_polylines

            mid = getattr(draft, 'mid', None)
            chains = []
            if mid is None:
                chains = [[draft.start, draft.end]]
            else:
                radius = getattr(draft, 'radius', 0.0)
                if radius > 0.0:
                    chains = slot_polylines(draft.start, mid, radius)
                if not chains:
                    chains = [[draft.start, mid]]
            for samples in chains:
                _stroke_spots(painter, [
                    _project(np.array(world_from_uv(frame, u, v)), mvp, w, h)
                    for u, v in samples])
            return
        if kind == 'spline':
            from kenforma.ui.sketch_draw import spline_polyline

            locked = list(getattr(draft, 'points', ()) or ())
            pointer = getattr(draft, 'end', None)
            chain = list(locked)
            if pointer is not None:
                if not chain or pointer != chain[-1]:
                    chain.append(pointer)
            if len(chain) < 2:
                return
            samples = spline_polyline(chain, closed=False)
            _stroke_spots(painter, [
                _project(np.array(world_from_uv(frame, u, v)), mvp, w, h)
                for u, v in samples])
            return
        if kind == 'ellipse':
            from kenforma.ui.sketch_draw import ellipse_axes, ellipse_polyline

            mid = getattr(draft, 'mid', None)
            if mid is None:
                start = world_from_uv(frame, draft.start[0], draft.start[1])
                end = world_from_uv(frame, draft.end[0], draft.end[1])
                a = _project(np.array(start), mvp, w, h)
                b = _project(np.array(end), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])
                return
            major, minor, angle = ellipse_axes(draft.start, mid, draft.end)
            samples = ellipse_polyline(draft.start, major, minor, angle)
            if not samples:
                start = world_from_uv(frame, draft.start[0], draft.start[1])
                end = world_from_uv(frame, mid[0], mid[1])
                a = _project(np.array(start), mvp, w, h)
                b = _project(np.array(end), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])
                return
            _stroke_spots(painter, [
                _project(np.array(world_from_uv(frame, u, v)), mvp, w, h)
                for u, v in samples])
            return
        if kind == 'arc':
            from kenforma.ui.sketch_draw import arc_polyline

            mid = getattr(draft, 'mid', None)
            if mid is None:
                start = world_from_uv(frame, draft.start[0], draft.start[1])
                end = world_from_uv(frame, draft.end[0], draft.end[1])
                a = _project(np.array(start), mvp, w, h)
                b = _project(np.array(end), mvp, w, h)
                if a and b:
                    painter.drawLine(a[0], a[1], b[0], b[1])
                return
            radius = getattr(draft, 'radius', 0.0)
            samples = arc_polyline(
                draft.start, radius,
                getattr(draft, 'start_angle', 0.0),
                getattr(draft, 'sweep_angle', 0.0))
            _stroke_spots(painter, [
                _project(np.array(world_from_uv(frame, u, v)), mvp, w, h)
                for u, v in samples])
            return
        start = world_from_uv(frame, draft.start[0], draft.start[1])
        end = world_from_uv(frame, draft.end[0], draft.end[1])
        a = _project(np.array(start), mvp, w, h)
        b = _project(np.array(end), mvp, w, h)
        if a and b:
            painter.drawLine(a[0], a[1], b[0], b[1])

    def _draw_hv_inference(self, painter: 'QPainter', mvp, w, h) -> None:
        """Amber H/V letter, flipped at the edge, plus a dashed guide."""
        glyph = str(getattr(self, '_hv_inference', '') or '')
        draft = self._draft
        frame = self._active_frame
        if not glyph or draft is None or frame is None:
            return
        from kenforma.ui.sketch_draw import world_from_uv

        end = getattr(draft, 'end', None)
        if end is None:
            return
        tip = _project(np.array(world_from_uv(
            frame, end[0], end[1])), mvp, w, h)
        if tip is None:
            return
        color = sketch_color('inference')
        start = getattr(draft, 'start', None)
        guide = hv_inference_guide_uv(start, glyph) if start is not None else None
        if guide is not None:
            a = _project(np.array(world_from_uv(
                frame, guide[0][0], guide[0][1])), mvp, w, h)
            b = _project(np.array(world_from_uv(
                frame, guide[1][0], guide[1][1])), mvp, w, h)
            if a is not None and b is not None:
                pen = QPen(color, 1.0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawLine(a[0], a[1], b[0], b[1])
        font = QFont(painter.font())
        font.setBold(True)
        font.setPixelSize(12)
        painter.setFont(font)
        dx, dy = hv_inference_glyph_offset(tip[0], w)
        painter.setPen(QPen(color))
        painter.drawText(int(tip[0] + dx), int(tip[1] + dy), glyph)

    def _stroke_uv_polyline(self, painter, mvp, w, h, samples, frame):
        """Lift a UV polyline through ``frame`` and stroke it."""
        from kenforma.ui.sketch_draw import world_from_uv

        pts = []
        for u, v in samples:
            world = world_from_uv(frame, float(u), float(v))
            sp = _project(np.array(world), mvp, w, h)
            if sp:
                pts.append(sp)
        _stroke_spots(painter, pts)

    def _draw_presentation(self, painter: 'QPainter', mvp, w, h):
        """Leaders + arrows + datums + datum-target divided circle + movable datum-target triangle + FCF + extensions + offset / narrow / circular / angular / hole / through-line / ordinate / baseline / chain / basic box / origin circle / reference parens / limit stack / not-to-scale underline / single-limit MAX/MIN / nX / statistical ST / arc-length mark / spherical S⌀/SR / controlled-radius CR / square □ / depth ↧ / counterbore ⌴ / countersink ⌵ / spotface SF / taper ⌲ / slope ⌓ / chamfer × 45° / thru THRU / typical TYP / equally-spaced EQ SP / continuous-feature CF hexagon / between ↔ / between ↔ A/B / all-around ↻ / all-over ◎ / leader-elbow circle / all-over double circle."""
        callouts = self.pmi_callouts()
        if not callouts:
            return
        from kenforma.geometry.presentation_view import (
            world_arrows, world_basic_box, world_datum_box, world_datum_target,
            world_datums, world_movable_datum_target,
            world_extensions, world_fcf, world_label, world_limit_stack,
            world_arc_length_mark,
            world_not_to_scale_underline, world_origin_circle,
            world_leader_elbow_circle,
            world_leader_elbow_double,
            world_plus_minus, world_reference_parens,
            world_continuous_feature_hexagon,
            world_statistical_hexagon,
            world_strokes,
        )

        leader_pen = QPen(sketch_color('presentation_leader'), 1.6)
        span_pen = QPen(sketch_color('presentation_span'), 1.2)
        span_pen.setStyle(Qt.PenStyle.DashLine)
        text_pen = QPen(sketch_color('presentation_text'))
        arrow_brush = QBrush(sketch_color('presentation_arrow'))
        font = QFont()
        font.setPixelSize(11)
        painter.setFont(font)
        for callout in callouts:
            for stroke in world_strokes(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.setPen(
                    leader_pen if stroke.role == 'leader' else span_pen)
                painter.drawLine(a[0], a[1], b[0], b[1])
            painter.setPen(text_pen)
            for stroke in world_plus_minus(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_datum_box(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_datum_target(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_fcf(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_basic_box(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_origin_circle(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_leader_elbow_circle(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_leader_elbow_double(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_reference_parens(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_limit_stack(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_not_to_scale_underline(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_statistical_hexagon(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_continuous_feature_hexagon(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_arc_length_mark(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            for stroke in world_extensions(callout):
                a = _project(np.array(stroke.start), mvp, w, h)
                b = _project(np.array(stroke.end), mvp, w, h)
                if a is None or b is None:
                    continue
                painter.drawLine(a[0], a[1], b[0], b[1])
            painter.setBrush(arrow_brush)
            painter.setPen(Qt.PenStyle.NoPen)
            for arrow in world_arrows(callout):
                pts = [
                    _project(np.array(vertex), mvp, w, h)
                    for vertex in arrow.vertices()
                ]
                if any(pt is None for pt in pts):
                    continue
                painter.drawPolygon(QPolygonF([
                    QPointF(pt[0], pt[1]) for pt in pts
                ]))
            for triangle in world_datums(callout):
                pts = [
                    _project(np.array(vertex), mvp, w, h)
                    for vertex in triangle.vertices()
                ]
                if any(pt is None for pt in pts):
                    continue
                painter.drawPolygon(QPolygonF([
                    QPointF(pt[0], pt[1]) for pt in pts
                ]))
            for triangle in world_movable_datum_target(callout):
                pts = [
                    _project(np.array(vertex), mvp, w, h)
                    for vertex in triangle.vertices()
                ]
                if any(pt is None for pt in pts):
                    continue
                painter.drawPolygon(QPolygonF([
                    QPointF(pt[0], pt[1]) for pt in pts
                ]))
            label = world_label(callout)
            sp = _project(np.array(label.point), mvp, w, h)
            if sp is None:
                continue
            painter.setPen(text_pen)
            painter.drawText(sp[0] + 6, sp[1] - 4, label.text)

    def _draw_mate_distances(self, painter: 'QPainter', mvp, w, h):
        """Dimension lines + labels for ``mate_distance`` gaps.

        Unselected marks are hidden by default (``_mate_distance_visible``
        defaults to ``False``) so the 3D assembly stays uncluttered.
        Selected/active marks always draw; toggling ``_mate_distance_visible``
        to ``True`` draws every mark.
        """
        marks = getattr(self, '_mate_distance_marks', ()) or ()
        if not marks:
            return
        show_all = bool(getattr(self, '_mate_distance_visible', False))
        visible_marks = (
            marks if show_all
            else tuple(
                m for m in marks
                if bool(getattr(m, 'selected', False))
                or bool(getattr(m, 'active', False))
            )
        )
        if not visible_marks:
            return
        from kenforma.ui.mate_overlay import is_degenerate, midpoint

        font = QFont()
        font.setPixelSize(11)
        painter.setFont(font)
        for mark in visible_marks:
            selected = bool(getattr(mark, 'selected', False))
            color_key = (
                'mate_distance_selected' if selected else 'mate_distance')
            color = sketch_color(color_key)
            pen = QPen(color, 2.0 if selected else 1.4)
            painter.setPen(pen)
            a = _project(np.array(mark.point_a), mvp, w, h)
            b = _project(np.array(mark.point_b), mvp, w, h)
            if a is not None and b is not None and not is_degenerate(mark):
                painter.drawLine(a[0], a[1], b[0], b[1])
                self._draw_mate_tick(painter, a, b)
                self._draw_mate_tick(painter, b, a)
            mid = _project(np.array(midpoint(mark)), mvp, w, h)
            if mid is None:
                continue
            painter.drawText(mid[0] + 6, mid[1] - 4, mark.label)

    def _draw_mate_corridors(self, painter: 'QPainter', mvp, w, h):
        """Axis line, face quad, moving-face ghost, and live gap."""
        corridors = getattr(self, '_mate_corridors', ()) or ()
        if not corridors:
            return
        from kenforma.ui.mate_snap import (
            CORRIDOR_AXIS, CORRIDOR_FACE, CORRIDOR_GAP, CORRIDOR_GHOST,
            axis_ends, face_quad, gap_ends, gap_is_flush,
        )

        font = QFont()
        font.setPixelSize(11)
        painter.setFont(font)
        for mark in corridors:
            active = bool(getattr(mark, 'active', False))
            color = sketch_color(
                'mate_corridor_active' if active else 'mate_corridor')
            pen = QPen(color, 2.4 if active else 1.4)
            kind = getattr(mark, 'kind', '')
            if kind == CORRIDOR_AXIS:
                painter.setPen(pen)
                a, b = axis_ends(mark)
                sa = _project(np.array(a), mvp, w, h)
                sb = _project(np.array(b), mvp, w, h)
                if sa is not None and sb is not None:
                    painter.drawLine(sa[0], sa[1], sb[0], sb[1])
                    mid = ((sa[0] + sb[0]) / 2, (sa[1] + sb[1]) / 2)
                    painter.drawText(int(mid[0] + 6), int(mid[1] - 4),
                                     getattr(mark, 'label', '') or '')
            elif kind == CORRIDOR_FACE:
                fill = sketch_color('mate_corridor_face')
                painter.setPen(pen)
                painter.setBrush(QBrush(fill))
                corners = face_quad(mark)
                pts = []
                for corner in corners:
                    sp = _project(np.array(corner), mvp, w, h)
                    if sp is not None:
                        pts.append(QPointF(sp[0], sp[1]))
                if len(pts) == 4:
                    painter.drawPolygon(QPolygonF(pts))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                origin = _project(np.array(mark.origin), mvp, w, h)
                if origin is not None:
                    painter.drawText(int(origin[0] + 6), int(origin[1] + 14),
                                     getattr(mark, 'label', '') or '')
            elif kind == CORRIDOR_GHOST:
                fill = sketch_color('mate_corridor_ghost')
                ghost_pen = QPen(sketch_color('mate_corridor_active'), 1.6,
                                 Qt.PenStyle.DashLine)
                painter.setPen(ghost_pen)
                painter.setBrush(QBrush(fill))
                corners = face_quad(mark)
                pts = []
                for corner in corners:
                    sp = _project(np.array(corner), mvp, w, h)
                    if sp is not None:
                        pts.append(QPointF(sp[0], sp[1]))
                if len(pts) == 4:
                    painter.drawPolygon(QPolygonF(pts))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif kind == CORRIDOR_GAP:
                if gap_is_flush(mark):
                    continue
                ends = gap_ends(mark)
                if ends is None:
                    continue
                gap_pen = QPen(sketch_color('mate_corridor_gap'), 2.8)
                painter.setPen(gap_pen)
                a, b = ends
                sa = _project(np.array(a), mvp, w, h)
                sb = _project(np.array(b), mvp, w, h)
                if sa is not None and sb is not None:
                    painter.drawLine(sa[0], sa[1], sb[0], sb[1])
                    mid = ((sa[0] + sb[0]) / 2, (sa[1] + sb[1]) / 2)
                    painter.drawText(int(mid[0] + 6), int(mid[1] - 4),
                                     getattr(mark, 'label', '') or '')

    def _draw_mate_tick(self, painter: 'QPainter', tip, other):
        """A short screen-space tick across the dimension line at ``tip``."""
        dx = float(tip[0] - other[0])
        dy = float(tip[1] - other[1])
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        nx, ny = -dy / length, dx / length
        half = 5.0
        painter.drawLine(
            int(round(tip[0] - nx * half)),
            int(round(tip[1] - ny * half)),
            int(round(tip[0] + nx * half)),
            int(round(tip[1] + ny * half)),
        )

    def _chip_color_key(self, label: str, status) -> str:
        from kenforma.ui.sketch_status import chip_label_color_key
        return chip_label_color_key(label, status)

    def _draw_snap_indicator(self, painter: 'QPainter', mvp, w, h) -> None:
        """Snap cue next to the locked mark. Does not replace the cursor."""
        from kenforma.ui.sketch_draw import world_from_uv
        from kenforma.ui.sketch_entity_feedback import (
            SNAP_INDICATOR_PX, snap_indicator_anchor, snap_indicator_kind,
        )

        lock = getattr(self, '_snap_lock', None)
        kind = snap_indicator_kind(lock)
        if not kind:
            return
        frame = self._active_frame
        if frame is None:
            return
        uv = getattr(lock, 'uv', None)
        if uv is None or len(uv) < 2:
            return
        try:
            world = world_from_uv(frame, float(uv[0]), float(uv[1]))
        except (TypeError, ValueError):
            return
        anchor = snap_indicator_anchor(_project(np.array(world), mvp, w, h))
        if anchor is None:
            return
        x, y = anchor
        size = SNAP_INDICATOR_PX
        color = sketch_color('hover')
        if kind == 'midpoint':
            r = max(1, size // 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 1.4))
            from PyQt6.QtCore import QPoint
            from PyQt6.QtGui import QPolygon
            painter.drawPolygon(QPolygon([
                QPoint(x, y - r),
                QPoint(x + r, y),
                QPoint(x, y + r),
                QPoint(x - r, y),
            ]))
            return
        if kind == 'centre':
            r = max(1, size // 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 1.4))
            painter.drawEllipse(x - r, y - r, r * 2, r * 2)
            painter.drawLine(x - r, y, x + r, y)
            painter.drawLine(x, y - r, x, y + r)
            return
        if kind == 'intersection':
            r = max(2, size // 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 1.4))
            painter.drawLine(x - r, y - r, x + r, y + r)
            painter.drawLine(x - r, y + r, x + r, y - r)
            return
        if kind == 'on_curve':
            r = max(2, size // 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 1.4))
            painter.drawArc(x - r, y - r, r * 2, r * 2, 20 * 16, 140 * 16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(x - 2, y - r - 1, 4, 4)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            return
        r = max(1, int(round(size * 0.35)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(x - r, y - r, r * 2, r * 2)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_snap_pending(self, painter: 'QPainter') -> None:
        """A chip next to the DOF plate. Not the 9c DOF chip."""
        if not getattr(self, '_snap_dof_pending', False):
            return
        from kenforma.ui.sketch_snap import SNAP_PENDING_CHIP

        metrics = painter.fontMetrics()
        label = SNAP_PENDING_CHIP
        x = 12
        dof = getattr(self, '_dof_chip_rect', None)
        if dof is not None and dof.isValid():
            x = dof.right() + 8
        y = 4
        painter.setPen(QPen(sketch_color('active')))
        painter.drawText(x, y + metrics.ascent(), label)

    def _draw_snap_off(self, painter: 'QPainter') -> None:
        """Persistent chip while snap is off and a sketch is sitting."""
        if self._active_frame is None or not self._snap_is_off():
            self._snap_off_chip_rect = QRect()
            return
        from kenforma.ui.sketch_snap import SNAP_OFF_CHIP

        metrics = painter.fontMetrics()
        label = SNAP_OFF_CHIP
        x = 12
        dof = getattr(self, '_dof_chip_rect', None)
        if dof is not None and dof.isValid():
            x = dof.right() + 8
        if getattr(self, '_snap_dof_pending', False):
            x += metrics.horizontalAdvance('DOF pending') + 8
        y = 4
        painter.setPen(QPen(sketch_color('inference')))
        baseline = y + metrics.ascent()
        painter.drawText(x, baseline, label)
        self._snap_off_chip_rect = QRect(
            x, y, metrics.horizontalAdvance(label), metrics.height())

    def _draw_constraint_status(self, painter: 'QPainter', w: int, h: int):
        """Chip from the current report. Silent when there is nothing to say.

        Does not diagnose. The hit rectangle is the text that was drawn.
        """
        status, label = self.constraint_chrome
        rect = self.constraint_chip_rect(painter)
        if rect is None or not label:
            self._dof_chip_rect = QRect()
            self._dof_remove_rects = []
            self._dof_row_rects = []
            return
        self._dof_chip_rect = QRect(rect)
        from kenforma.ui.sketch_status import chip_paint_from_report, chip_paint_text
        session = self._bound_dof_session()
        report = (
            session.current_report()
            if session is not None and self._status_override is None
            else None)
        painted = (
            chip_paint_from_report(report)
            if report is not None
            else chip_paint_text(label))
        color = sketch_color(self._chip_color_key(label, status))
        painter.setPen(QPen(color))
        baseline = rect.top() + painter.fontMetrics().ascent()
        painter.drawText(rect.left(), baseline, painted)
        self._draw_conflict_list(painter, rect)

    def _draw_conflict_list(self, painter: 'QPainter', chip_rect: 'QRect') -> None:
        """Rows on a filled plate under the chip. No menu and no ``exec()``."""
        self._dof_remove_rects = []
        self._dof_row_rects = []
        self._dof_plate_header = ''
        session = self._bound_dof_session()
        if session is None or not getattr(session, 'list_open', False):
            return
        rows = session.conflict_rows()
        notice = ''
        notice_fn = getattr(session, 'unsolvable_notice', None)
        if callable(notice_fn):
            notice = notice_fn() or ''
        if not rows and not notice:
            return
        from kenforma.ui.icon_ink import ENABLED_ICON_INK, SURFACE
        from kenforma.ui.sketch_dimension_paint import DOF_CHIP_HIT_HEIGHT_PX
        from kenforma.ui.sketch_dof import (
            conflict_list_row_label,
            conflict_list_title_for_rows,
            finding_overlay_name,
        )
        from kenforma.ui.sketch_status import chip_label_color_key

        metrics = painter.fontMetrics()
        header = notice if (notice and not rows) else conflict_list_title_for_rows(rows)
        remove = 'Remove'
        row_h = int(DOF_CHIP_HIT_HEIGHT_PX)
        pad = 8
        gap = 12
        show_remove = bool(rows)
        remove_w = max(metrics.horizontalAdvance(remove) + 16, 56) if show_remove else 0
        label_w = metrics.horizontalAdvance(header)
        for finding in rows:
            label_w = max(
                label_w, metrics.horizontalAdvance(
                    conflict_list_row_label(finding)))
        inner_w = label_w + (gap + remove_w if show_remove else 0)
        plate_w = max(chip_rect.width(), inner_w) + 2 * pad
        n_body = len(rows) if rows else 0
        plate_h = pad + row_h + n_body * row_h + pad
        plate = QRect(chip_rect.left(), chip_rect.bottom() + 4, plate_w, plate_h)
        surface = QColor(SURFACE)
        ink = QColor(ENABLED_ICON_INK)
        hover_fill = QColor(49, 50, 68, 255)
        painter.fillRect(plate, surface)
        painter.setPen(QPen(ink, 1))
        painter.drawRect(plate.adjusted(0, 0, -1, -1))
        header_rect = QRect(
            plate.left() + pad, plate.top() + pad, inner_w, row_h)
        header_key = chip_label_color_key(session.chip_text())
        if header_key not in _SKETCH_RGBA:
            header_key = 'overconstrained'
        self._dof_plate_header = header
        painter.setPen(QPen(sketch_color(header_key)))
        painter.drawText(
            header_rect.left(),
            header_rect.top() + (row_h + metrics.ascent()) // 2,
            header)
        if not rows:
            return
        try:
            from PyQt6.QtGui import QCursor
            cursor = self.mapFromGlobal(QCursor.pos())
        except (AttributeError, RuntimeError, TypeError):
            cursor = None
        for index, finding in enumerate(rows):
            label = conflict_list_row_label(finding)
            top = header_rect.bottom() + 1 + index * row_h
            row = QRect(plate.left() + pad, top, inner_w, row_h)
            button = QRect(
                row.right() - remove_w + 1, row.top(), remove_w, row_h)
            label_rect = QRect(
                row.left(), row.top(), max(1, inner_w - remove_w), row_h)
            hovered = False
            if cursor is not None:
                try:
                    hovered = button.contains(cursor) or label_rect.contains(
                        cursor)
                except (AttributeError, RuntimeError, TypeError):
                    hovered = False
            if hovered:
                painter.fillRect(row, hover_fill)
            painter.setPen(QPen(ink, 1))
            painter.drawRect(button.adjusted(0, 0, -1, -1))
            painter.setPen(QPen(ink))
            painter.drawText(
                row.left(),
                row.top() + (row_h + metrics.ascent()) // 2,
                label)
            painter.drawText(
                button.left() + 8,
                button.top() + (row_h + metrics.ascent()) // 2,
                remove)
            self._dof_remove_rects.append((QRect(button), index))
            self._dof_row_rects.append((QRect(label_rect), index))
            name = finding_overlay_name(finding)
            if hovered and name:
                try:
                    write = next(
                        iter(self._write_names_for_kernel_names({name})),
                        name)
                    self.set_selected_names({write})
                except (AttributeError, RuntimeError, TypeError):
                    pass

    def _draw_rollback_bar(self, painter: 'QPainter', w: int, h: int):
        """Draw a horizontal rollback indicator bar at the bottom of the viewport."""
        if self._part is None or self._part.rollback_index is None:
            return

        rb_name = self._part.features[self._part.rollback_index].name
        pen = QPen(sketch_color('rollback'), 2, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawLine(10, h - 22, w - 10, h - 22)

        painter.setPen(QPen(sketch_color('rollback')))
        font = QFont()
        font.setPointSize(8)   # set size before family to avoid -1 default
        from PyQt6.QtGui import QFontDatabase
        if 'JetBrains Mono' in QFontDatabase.families():
            font.setFamily('JetBrains Mono')
        painter.setFont(font)
        painter.drawText(12, h - 8, f'⏸ rollback: {rb_name}')
