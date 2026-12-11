"""Extracted OCC surface attribute helpers (_occ_canal_analytic)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _canal_handle_as_analytic(geom, bbox=None):
    """Attrs from a canal leftover, or ``None``.

    Wave 163: unwrap ``RectangularTrimmedSurface`` and
    classify a tapered-arc pipe. A torus leftover stays
    on the #931 / #922 path. A dish BSplineSurface stays
    on the Wave 162 path. A ruled extrusion stays on
    the #999 / #1011 path. Not a redo of
    OffsetBSplineSurfaceLeftover (#1028) or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    # Wave 167: a line-revolution leftover is not a canal.
    # Offset of a skew-line SurfaceOfRevolution stays on
    # the hyperboloid path (laptop ``3dd75479``).
    if _oa._line_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 168: a parabola-revolution leftover is not a
    # canal. Offset of an on-axis parabola stays on the
    # paraboloid path (same laptop class).
    if _oa._parabola_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 169: an ellipse-revolution leftover is not a
    # canal. Offset of an on-axis ellipse stays on the
    # ellipsoid path (same laptop class).
    if _oa._ellipse_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 170: a hyperbolic-paraboloid leftover is not a
    # canal. Offset of a bilinear saddle stays on the
    # hypar path (same laptop class).
    if _oa._hyperbolic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 171: an elliptic-paraboloid leftover is not a
    # canal. Offset of a degree-2 elliptic paraboloid
    # stays on that path (same laptop class).
    if _oa._elliptic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 172: an elliptic-cone leftover is not a
    # canal. Offset of a degree 2×1 elliptic cone
    # stays on that path (same laptop class).
    if _oa._elliptic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 173: an elliptic-cylinder leftover is not a
    # canal. Offset of a 3×2 parallel-ruling leftover
    # stays on that path (same laptop class).
    if _oa._elliptic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 174: a hyperbolic-cylinder leftover is not a
    # canal. Offset of a degree 2×1 hyperbolic cylinder
    # stays on that path (same laptop class).
    if _oa._hyperbolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 175: a parabolic-cylinder leftover is not a
    # canal. Offset of a degree 2×1 parabolic cylinder
    # stays on that path (same laptop class).
    if _oa._parabolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 176: a hyperbolic-cone leftover is not a
    # canal. Offset of a degree 2×1 hyperbolic cone
    # stays on that path (same laptop class).
    if _oa._hyperbolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 177: a parabolic-cone leftover is not a
    # canal. Offset of a degree 2×1 parabolic cone
    # stays on that path (same laptop class).
    if _oa._parabolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 178: an other leftover Offset is not a
    # canal. Offset of an unclassified extrusion /
    # revolution stays on that path (same laptop
    # class). Do not invent an analytic kind.
    if _oa._other_leftover_kind(geom) is not None:
        return None
    if _oa._boolean_leftover_kind(geom) is not None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    # Wave 186: a five-analytic leftover (MakeRevol cone /
    # cylinder whose stored wrap is not Geom_SurfaceOfRevolution)
    # stays first-class. Offset-iso sampling of that leftover
    # looks like a canal and must refuse (laptop ``3dd75479``).
    try:
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        from OCC.Core.GeomAdaptor import GeomAdaptor_Surface
        adapt_kind = GeomAdaptor_Surface(peeled).GetType()
    except Exception:
        adapt_kind = None
    if adapt_kind in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                      GeomAbs_Sphere, GeomAbs_Torus):
        return None
    # Poles first (sandbox-pure when the leftover is a
    # BSpline / Bezier we can read). Sampling is the
    # MakePipeShell path.
    identity = _oa._bspline_surface_identity(peeled)
    if identity is not None:
        poles = identity[0]
        found = _oa._poles_as_canal(poles)
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    bezier = _oa._bezier_surface_identity(peeled)
    if bezier is not None:
        found = _oa._poles_as_canal(bezier[0])
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    try:
        found = _oa._canal_from_geom_surface(peeled)
    except Exception:
        found = None
    if found is None:
        return None
    if bbox is not None:
        found = dict(found)
        found['bbox'] = bbox
    return found


def _offset_canal_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a canal leftover, or ``None``.

    Wave 163: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``canal``, then keep the leftover offset as an
    identity field. Do **not** invent grown minor radii —
    the offset of a canal is not a grown canal
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). An equal-radius arc is the torus
    leftover. A dish BSplineSurface stays on the Wave
    162 path. Curve-based Offset leftovers stay
    first-class. A collapsed branch stays ``other``.
    Opposite slab planes never take this path. Not a
    redo of OffsetBSplineSurfaceLeftover (#1028),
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
    # Offset∘Offset of one) is not a canal.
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
            pipe = _oa._canal_handle_as_analytic(basis, bbox)
            if pipe is not None and pipe.get('kind') == 'canal':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(pipe.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_canal_attrs(pipe, combined, bbox)
            # Plane / extrusion / patch / curve leftovers stay first-class.
            if pipe is not None:
                return None
        return None
    # After a fillet-safe leftover write: the pipe itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    pipe = _oa._canal_handle_as_analytic(peeled, bbox)
    if pipe is None or pipe.get('kind') != 'canal':
        return None
    try:
        delta = float(pipe.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(pipe)
        out['bbox'] = bbox
        return out
    return pipe


def _points_are_collinear(points, eps=1e-6):
    """True when the points lie on one line, else ``False``.

    Pure so the sandbox can pin the cylinder / cone refuse
    without OCC. Fewer than two distinct stations is not
    a usable spine.
    """
    if points is None or len(points) < 2:
        return False
    try:
        pts = [tuple(float(c) for c in p) for p in points]
    except (TypeError, ValueError):
        return False
    if any(len(p) != 3 for p in pts):
        return False
    origin = pts[0]
    direction = None
    for pt in pts[1:]:
        vec = tuple(pt[i] - origin[i] for i in range(3))
        length = math.sqrt(sum(c * c for c in vec))
        if length <= eps:
            continue
        if direction is None:
            direction = tuple(c / length for c in vec)
            continue
        cr = _oa._cross3(direction, vec)
        if math.sqrt(sum(c * c for c in cr)) > eps * max(1.0, length):
            return False
    return direction is not None


def _circles_as_pipe(circles, bbox=None):
    """Pipe identity from circular sections, or ``None``.

    Wave 164: circular sections whose centres do **not**
    lie on one major circle (canal / torus leftover) and
    are **not** collinear (cylinder / cone leftover),
    whose axes follow the spine tangent, and whose radii
    vary linearly with path length (a constant radius is
    that linear law with slope 0). Equal radii on an arc
    stay on the torus leftover. Pure so the sandbox can
    pin the gate without OCC.
    """
    if circles is None or len(circles) < 3:
        return None
    try:
        radii = [float(c['radius']) for c in circles]
        centers = [tuple(float(v) for v in c['center']) for c in circles]
        axes = [_oa._dir3(c['axis']) for c in circles]
    except (KeyError, TypeError, ValueError):
        return None
    if any(ax is None or len(ctr) != 3 for ax, ctr in zip(axes, centers)):
        return None
    if min(radii) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    # Circular spine → canal / torus leftover (#1035 / #931).
    if _oa._fit_circle_3d(centers) is not None:
        return None
    # Linear spine → cylinder / cone leftover (#956 / #944).
    if _oa._points_are_collinear(centers):
        return None
    cum = [0.0]
    for i in range(1, len(centers)):
        cum.append(cum[-1] + math.dist(centers[i - 1], centers[i]))
    span = cum[-1]
    if span <= _oa._OFFSET_RADIUS_EPS_MM:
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
    r_start, r_end = radii[0], radii[-1]
    for s, rad in zip(cum, radii):
        t = s / span
        expected = r_start + (r_end - r_start) * t
        if abs(rad - expected) > max(
                1e-6, _oa._CANAL_RADIUS_REL * max(r_start, r_end)):
            return None
    return _oa._pipe_attrs(
        centers[0], centers[-1], axes[0], axes[-1],
        r_start, r_end, span, centers, bbox)
