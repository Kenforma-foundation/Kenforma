"""Extracted OCC surface attribute helpers (_occ_pipe_loft_a)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _offset_pipe_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a pipe leftover, or ``None``.

    Wave 164: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``pipe``, then keep the leftover offset as an
    identity field. Do **not** invent grown minor radii —
    the offset of a pipe is not a grown pipe
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). A circular spine is the canal / torus
    leftover. A linear spine is the cylinder / cone
    leftover. A dish BSplineSurface stays on the Wave
    162 path. Curve-based Offset leftovers stay
    first-class. A collapsed branch stays ``other``.
    Opposite slab planes never take this path. Not a
    redo of OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedBsplineLeftover (#1016),
    OffsetExtrudedBsplineLeftover (#1011),
    OffsetRevolvedBezierLeftover (#1005),
    OffsetExtrudedBezierLeftover (#999),
    OffsetRevolvedParabolaLeftover (#993),
    OffsetExtrudedParabolaLeftover (#987),
    OffsetRevolvedHyperbolaLeftover (#978),
    OffsetExtrudedHyperbolaLeftover (#974),
    OffsetRevolvedEllipseLeftover (#967),
    OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    # Wave 178 / 179: Offset of an other leftover (or
    # Offset∘Offset of one) is not a pipe.
    # leftover_kind refuses the Offset wrap, the
    # nested Offset wrap, and the unclassified
    # extrusion / revolution basis (laptop
    # ``3dd75479``). Do not invent an analytic.
    if _oa._other_leftover_kind(geom) is not None:
        return None
    if _oa._boolean_leftover_kind(geom) is not None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            tube = _oa._pipe_handle_as_analytic(basis, bbox)
            if tube is not None and tube.get('kind') == 'pipe':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(tube.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_pipe_attrs(tube, combined, bbox)
            if tube is not None:
                return None
        return None
    # After a fillet-safe leftover write: the pipe itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    tube = _oa._pipe_handle_as_analytic(peeled, bbox)
    if tube is None or tube.get('kind') != 'pipe':
        return None
    try:
        delta = float(tube.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(tube)
        out['bbox'] = bbox
        return out
    return tube


def _normalize_loft_section(section):
    """Pure ellipse-section dict, or ``None``."""
    if not isinstance(section, dict):
        return None
    try:
        center = tuple(float(c) for c in section['center'])
        major = float(section['major'])
        minor = float(section['minor'])
    except (KeyError, TypeError, ValueError):
        return None
    axis = _oa._dir3(section.get('axis'))
    major_dir = _oa._dir3(section.get('major_dir'))
    if axis is None or major_dir is None or len(center) != 3:
        return None
    if major <= _oa._OFFSET_RADIUS_EPS_MM or minor <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if abs(major - minor) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if abs(sum(major_dir[i] * axis[i] for i in range(3))) > _oa._CANAL_AXIS_DOT:
        return None
    return {
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     major,
        'minor':     minor,
    }


def _fit_ellipse_3d(points, eps=1e-6):
    """Planar ellipse through points, or ``None``.

    A circle is the pipe / canal / cylinder leftover —
    refuse it here. Pure so the sandbox can pin the
    gate. Quarter-ellipse pole rows recover the
    section from the endpoint radii (perpendicular
    tips from a corner centre).
    """
    if points is None or len(points) < 3:
        return None
    # Do not gate on ``_fit_circle_3d``: that fitter keeps
    # canal slack (5 % of radius) and will claim a
    # quarter-ellipse as a circle. Circles stay refused
    # below when the endpoint radii are equal — pipe /
    # canal / cylinder leftovers.
    try:
        pts = [tuple(float(c) for c in p) for p in points]
    except (TypeError, ValueError):
        return None
    if any(len(p) != 3 for p in pts):
        return None
    p0, pn = pts[0], pts[-1]
    candidates = (
        (pn[0], pn[1], p0[2]),
        (p0[0], pn[1], p0[2]),
        (pn[0], p0[1], p0[2]),
        (p0[0], p0[1], pn[2]),
        (pn[0], pn[1], pn[2]),
        (p0[0], pn[1], pn[2]),
        (pn[0], p0[1], pn[2]),
    )
    seen = set()
    for center in candidates:
        if center in seen:
            continue
        seen.add(center)
        found = _oa._ellipse_from_center_and_tips(center, p0, pn, pts, eps)
        if found is not None:
            return found
    return None


def _ellipse_from_center_and_tips(center, p0, pn, pts, eps):
    """Ellipse with perpendicular endpoint radii, or ``None``."""
    major_vec = tuple(p0[i] - center[i] for i in range(3))
    minor_vec = tuple(pn[i] - center[i] for i in range(3))
    a = math.sqrt(sum(c * c for c in major_vec))
    b = math.sqrt(sum(c * c for c in minor_vec))
    if a <= eps or b <= eps:
        return None
    if abs(a - b) <= eps:
        return None
    if abs(sum(major_vec[i] * minor_vec[i] for i in range(3))) > eps * a * b:
        return None
    u = _oa._dir3(major_vec)
    v = _oa._dir3(minor_vec)
    axis = _oa._dir3(_oa._cross3(u, v)) if u is not None and v is not None else None
    if u is None or v is None or axis is None:
        return None
    rel = max(1e-3, 20.0 * eps)
    for pt in pts:
        delta = tuple(pt[i] - center[i] for i in range(3))
        x = sum(delta[i] * u[i] for i in range(3))
        y = sum(delta[i] * v[i] for i in range(3))
        if abs((x / a) ** 2 + (y / b) ** 2 - 1.0) > rel:
            return None
    return {
        'center':    center,
        'axis':      axis,
        'major_dir': u,
        'major':     a,
        'minor':     b,
    }


def _ellipses_as_loft(ellipses, bbox=None):
    """Loft identity from elliptical sections, or ``None``.

    Wave 165: planar elliptical sections (ThruSections).
    Circular sections stay on the pipe / canal / torus /
    cylinder / cone leftover. Identical translated
    sections are the extrusion leftover. Coplanar
    sections are the plane leftover. Do **not** invent
    grown loft sections. Pure so the sandbox can pin
    the gate without OCC.
    """
    if ellipses is None or len(ellipses) < 3:
        return None
    parsed = []
    for item in ellipses:
        one = _oa._normalize_loft_section(item)
        if one is None:
            return None
        parsed.append(one)
    centers = [s['center'] for s in parsed]
    axes = [s['axis'] for s in parsed]
    if _oa._sections_are_coplanar_loft(parsed):
        return None
    if _oa._sections_are_extruded_loft(parsed):
        return None
    for i, axis in enumerate(axes):
        if i == 0:
            tan = _oa._dir3(tuple(
                centers[1][k] - centers[0][k] for k in range(3)))
        elif i == len(centers) - 1:
            tan = _oa._dir3(tuple(
                centers[-1][k] - centers[-2][k] for k in range(3)))
        else:
            tan = _oa._dir3(tuple(
                centers[i + 1][k] - centers[i - 1][k] for k in range(3)))
        if tan is None:
            return None
        if abs(abs(sum(tan[k] * axis[k] for k in range(3))) - 1.0) > (
                _oa._CANAL_AXIS_DOT):
            return None
    return _oa._loft_attrs(parsed, bbox)


def _sections_are_coplanar_loft(sections):
    """True when every section sits on one plane."""
    if not sections:
        return False
    axis = sections[0]['axis']
    origin = sections[0]['center']
    for sec in sections[1:]:
        if abs(abs(sum(axis[i] * sec['axis'][i] for i in range(3))) - 1.0) > (
                _oa._CANAL_AXIS_DOT):
            return False
        delta = tuple(sec['center'][i] - origin[i] for i in range(3))
        if abs(sum(delta[i] * axis[i] for i in range(3))) > 1e-6:
            return False
    return True


def _sections_are_extruded_loft(sections):
    """True when sections are one ellipse translated along its axis."""
    if not sections:
        return False
    a0 = sections[0]['major']
    b0 = sections[0]['minor']
    d0 = sections[0]['major_dir']
    for sec in sections[1:]:
        if abs(sec['major'] - a0) > _oa._OFFSET_RADIUS_EPS_MM:
            return False
        if abs(sec['minor'] - b0) > _oa._OFFSET_RADIUS_EPS_MM:
            return False
        if abs(abs(sum(d0[i] * sec['major_dir'][i] for i in range(3))) - 1.0) > (
                _oa._CANAL_AXIS_DOT):
            return False
    centers = [s['center'] for s in sections]
    return _oa._points_are_collinear(centers)


def _loft_attrs(sections, bbox=None):
    """Identity dict for a loft leftover, or ``None``.

    Wave 165: ThruSections of elliptical sections. Do
    **not** invent grown loft sections. Circular
    sections are the pipe / canal leftover. A
    collapsed branch (``min(major, minor) ≤ 0``)
    stays ``other``. ``sections`` are the authored
    stations. Pure so the sandbox can pin the gate.
    """
    if sections is None or len(sections) < 3:
        return None
    parsed = []
    for item in sections:
        one = _oa._normalize_loft_section(item)
        if one is None:
            return None
        parsed.append(one)
    if _oa._sections_are_coplanar_loft(parsed):
        return None
    if _oa._sections_are_extruded_loft(parsed):
        return None
    centers = [s['center'] for s in parsed]
    span = 0.0
    for i in range(1, len(centers)):
        span += math.dist(centers[i - 1], centers[i])
    if span <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':       'loft',
        'start':      parsed[0]['center'],
        'end':        parsed[-1]['center'],
        'start_axis': parsed[0]['axis'],
        'end_axis':   parsed[-1]['axis'],
        'sections':   tuple(
            (s['center'], s['axis'], s['major_dir'], s['major'], s['minor'])
            for s in parsed),
        'span':       span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out
