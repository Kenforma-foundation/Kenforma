"""Authoring helpers for ``Part.wrap``.

Pure Python — no OCC. The evaluator maps the closed sketch into
the cylinder's parametric space and offsets it by depth.
"""

from __future__ import annotations

import math

WRAP_MODES = ('emboss', 'deboss')

NONPOSITIVE_DEPTH = (
    'Part.wrap(depth=...) must be a positive length.'
)

UNKNOWN_MODE = (
    "Part.wrap(mode=...) must be 'emboss' or 'deboss', "
    "got {value!r}."
)

OPEN_SKETCH = (
    'Part.wrap(sk=...) needs a closed sketch.'
)

NO_SKETCH = (
    "Part.wrap(sk=...) needs a Sketch or a sketch function, "
    "got {type_name}."
)

NO_FACE = (
    'Part.wrap(face=...) needs one named face.'
)

MANY_FACES = (
    'Part.wrap(face=...) takes one cylindrical face.'
)

NO_OCC = (
    'pythonocc-core is required for Part.wrap.'
)

NOT_CYLINDRICAL = (
    "'{name}': wrap face {face!r} is not cylindrical."
)

SKETCH_LARGER = (
    "'{name}': wrap sketch is larger than the unwrapped face."
)

NO_BODY = (
    "'{name}': wrap needs an existing solid. Add a pad or "
    "imported body first."
)

NO_SOLID = (
    "'{name}': wrap must produce a single valid closed solid."
)

CAP_AREA_MISMATCH = (
    "'{name}': wrap cylinder-chart face area does not match the sketch."
)

WRAP_VIEWPORT_UNAVAILABLE = (
    'Wrap built; viewport preview unavailable for this body'
)


#: Chord sag allowed when a sketch edge is mapped onto the cylinder.
WRAP_CHORD_SAG_MM = 1e-3


def normalize_wrap_mode(value) -> str:
    """``'emboss'`` or ``'deboss'``."""
    key = str(value or '').strip().lower()
    if key not in WRAP_MODES:
        raise ValueError(UNKNOWN_MODE.format(value=value))
    return key


def wrap_sketch_is_open(sketch) -> bool:
    """True when ``sketch`` has no closed loop, or an open polyline."""
    if sketch is None:
        return True
    skip = set()
    try:
        from kenforma.sketch._spline_loop import construction_entity_ids
        skip = construction_entity_ids(sketch)
    except Exception:
        pass
    closed = False
    for polyline in (getattr(sketch, '_polylines', None) or {}).values():
        if id(polyline) in skip:
            continue
        if not getattr(polyline, 'closed', True):
            return True
        points = getattr(polyline, 'points_si', None) or ()
        if len(points) >= 3:
            closed = True
    for collection in ('_circles', '_ellipses'):
        for entity in (getattr(sketch, collection, None) or {}).values():
            if id(entity) not in skip:
                closed = True
    for curve in (getattr(sketch, '_curves', None) or {}).values():
        if id(curve) in skip:
            continue
        if getattr(curve, '_closed', False):
            closed = True
    try:
        from kenforma.sketch._spline_loop import (
            lines_and_arcs_form_closed_cycle,
            lines_form_closed_cycle,
        )
        if (lines_form_closed_cycle(sketch)
                or lines_and_arcs_form_closed_cycle(sketch)):
            closed = True
    except Exception:
        pass
    return not closed


def sketch_box_fits_chart(
    box_si,
    radius_mm: float,
    u_min: float,
    u_max: float,
    v_min: float,
    v_max: float,
    *,
    tol_mm: float = 1e-6,
) -> bool:
    """True when the sketch AABB maps inside the cylinder-chart face.

    Sketch ``(x, y)`` metres map to
    ``(u, v) = (u_min + x_mm / radius_mm, v_min + y_mm)``.
    A full-turn face still has a seam at ``u_min`` / ``u_max``:
    wrapping past the seam is refused rather than split across it.
    """
    if box_si is None or radius_mm <= 0.0:
        return False
    xmin, ymin, xmax, ymax = (float(v) for v in box_si)
    tol_u = float(tol_mm) / float(radius_mm)
    tol_v = float(tol_mm)

    def _u(x_m):
        return float(u_min) + (float(x_m) * 1000.0) / float(radius_mm)

    def _v(y_m):
        return float(v_min) + (float(y_m) * 1000.0)

    us = (_u(xmin), _u(xmax))
    vs = (_v(ymin), _v(ymax))
    u_lo, u_hi = min(float(u_min), float(u_max)), max(float(u_min), float(u_max))
    v_lo, v_hi = min(float(v_min), float(v_max)), max(float(v_min), float(v_max))
    if min(us) < u_lo - tol_u or max(us) > u_hi + tol_u:
        return False
    if min(vs) < v_lo - tol_v or max(vs) > v_hi + tol_v:
        return False
    return True


def sketch_bbox_si(sketch):
    """Axis-aligned ``(xmin, ymin, xmax, ymax)`` in metres, or ``None``."""
    xs: list[float] = []
    ys: list[float] = []
    skip = set()
    try:
        from kenforma.sketch._spline_loop import construction_entity_ids
        skip = construction_entity_ids(sketch)
    except Exception:
        pass
    for polyline in (getattr(sketch, '_polylines', None) or {}).values():
        if id(polyline) in skip:
            continue
        for x, y in getattr(polyline, 'points_si', None) or ():
            xs.append(float(x))
            ys.append(float(y))
    for line in (getattr(sketch, '_lines', None) or {}).values():
        if id(line) in skip:
            continue
        for end in (getattr(line, 'start', None), getattr(line, 'end', None)):
            if end is None:
                continue
            xs.append(float(end.x))
            ys.append(float(end.y))
    for circle in (getattr(sketch, '_circles', None) or {}).values():
        if id(circle) in skip:
            continue
        cx = float(circle.center.x)
        cy = float(circle.center.y)
        radius = float(circle.radius)
        xs.extend((cx - radius, cx + radius))
        ys.extend((cy - radius, cy + radius))
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        if id(arc) in skip:
            continue
        cx = float(arc.center.x)
        cy = float(arc.center.y)
        radius = float(arc.radius)
        start = float(arc.start_angle)
        sweep = float(arc.sweep_angle)
        span = abs(sweep)
        for end in (getattr(arc, 'start_point', None),
                    getattr(arc, 'end_point', None)):
            if end is None:
                continue
            xs.append(float(end.x))
            ys.append(float(end.y))
        two_pi = 2.0 * math.pi
        for ang in (0.0, 0.5 * math.pi, math.pi, 1.5 * math.pi):
            delta = (ang - start) % two_pi
            if sweep < 0.0:
                delta = (two_pi - delta) % two_pi
            if delta <= span + 1e-12:
                xs.append(cx + radius * math.cos(ang))
                ys.append(cy + radius * math.sin(ang))
    for ellipse in (getattr(sketch, '_ellipses', None) or {}).values():
        if id(ellipse) in skip:
            continue
        cx = float(ellipse.center.x)
        cy = float(ellipse.center.y)
        major = float(ellipse.semi_major)
        minor = float(ellipse.semi_minor)
        ang = float(getattr(ellipse, 'angle_rad', 0.0))
        ca, sa = math.cos(ang), math.sin(ang)
        hx = math.hypot(major * ca, minor * sa)
        hy = math.hypot(major * sa, minor * ca)
        xs.extend((cx - hx, cx + hx))
        ys.extend((cy - hy, cy + hy))
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))
