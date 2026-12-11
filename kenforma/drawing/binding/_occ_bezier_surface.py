"""Extracted OCC surface attribute helpers (_occ_bezier_surface)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _parse_bezier_surface_poles(poles):
    """Tuple of rows of XYZ poles, or ``None``.

    A leftover BezierSurface is a genuine 2-D patch:
    at least 2×2 poles. Do not flatten to a curve.
    """
    if poles is None:
        return None
    try:
        rows = []
        width = None
        for row in poles:
            parsed = []
            for pole in row:
                pt = tuple(float(c) for c in pole)
                if len(pt) != 3:
                    return None
                parsed.append(pt)
            if len(parsed) < 2:
                return None
            if width is None:
                width = len(parsed)
            elif len(parsed) != width:
                return None
            rows.append(tuple(parsed))
    except (TypeError, ValueError):
        return None
    if len(rows) < 2:
        return None
    return tuple(rows)


def _parse_bezier_surface_weights(weights, n_u, n_v):
    """Tuple of ``n_v`` rows of ``n_u`` weights (default 1), or ``None``."""
    if n_u < 2 or n_v < 2:
        return None
    if weights is None:
        return tuple(tuple(1.0 for _ in range(n_u)) for _ in range(n_v))
    try:
        rows = []
        for row in weights:
            parsed = tuple(float(w) for w in row)
            if len(parsed) != n_u or any(w <= 0.0 for w in parsed):
                return None
            rows.append(parsed)
    except (TypeError, ValueError):
        return None
    if len(rows) != n_v:
        return None
    return tuple(rows)


def _bezier_surface_poles_are_planar(poles, eps=1e-9):
    """True when every pole lies on one plane (Wave 149 leftover)."""
    flat = [pt for row in poles for pt in row]
    if len(flat) < 3:
        return True
    origin = flat[0]
    basis_u = None
    normal = None
    for pt in flat[1:]:
        vec = tuple(pt[i] - origin[i] for i in range(3))
        length = math.sqrt(sum(c * c for c in vec))
        if length <= eps:
            continue
        if basis_u is None:
            basis_u = tuple(c / length for c in vec)
            continue
        cross = (
            basis_u[1] * vec[2] - basis_u[2] * vec[1],
            basis_u[2] * vec[0] - basis_u[0] * vec[2],
            basis_u[0] * vec[1] - basis_u[1] * vec[0],
        )
        clen = math.sqrt(sum(c * c for c in cross))
        if clen <= eps:
            continue
        if normal is None:
            normal = tuple(c / clen for c in cross)
            continue
        if abs(sum(normal[i] * vec[i] for i in range(3))) > eps * max(1.0, length):
            return False
    if normal is None:
        return True
    for pt in flat:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        if abs(sum(normal[i] * delta[i] for i in range(3))) > eps:
            return False
    return True


def _bezier_surface_poles_are_extrusion(poles, eps=1e-9):
    """True when the patch is a ruled extrusion (#999 leftover)."""
    n_v = len(poles)
    n_u = len(poles[0])
    first = poles[0]
    direction = None
    ruled_v = True
    for j in range(1, n_v):
        step = tuple(poles[j][0][i] - first[0][i] for i in range(3))
        if direction is None:
            direction = step
        for i in range(n_u):
            expected = tuple(first[i][k] + step[k] for k in range(3))
            delta = tuple(poles[j][i][k] - expected[k] for k in range(3))
            if sum(c * c for c in delta) > eps * eps:
                ruled_v = False
                break
        if not ruled_v:
            break
    if ruled_v and direction is not None:
        if math.sqrt(sum(c * c for c in direction)) > eps:
            return True
    first_col = tuple(row[0] for row in poles)
    direction = None
    for i in range(1, n_u):
        step = tuple(poles[0][i][k] - first_col[0][k] for k in range(3))
        if direction is None:
            direction = step
        for j in range(n_v):
            expected = tuple(first_col[j][k] + step[k] for k in range(3))
            delta = tuple(poles[j][i][k] - expected[k] for k in range(3))
            if sum(c * c for c in delta) > eps * eps:
                return False
    return direction is not None and math.sqrt(
        sum(c * c for c in direction)) > eps


def _bezier_surface_attrs(poles, weights, u_degree, v_degree, bbox=None):
    """Identity dict for a BezierSurface leftover, or ``None``.

    Pure once poles / weights / degrees are in hand so the
    sandbox can pin the gate without OCC. Do **not** invent
    grown poles. A planar patch returns ``None`` so #947 /
    #896 stay first-class. A ruled extrusion returns
    ``None`` so #999 stays first-class. ``center`` is the
    first pole. ``major_dir`` is first-row first→last.
    ``span`` is the max pole distance from the first pole
    — the collapse size for an inward offset.
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    try:
        du = int(u_degree)
        dv = int(v_degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or du < 1 or dv < 1:
        return None
    n_v = len(parsed)
    n_u = len(parsed[0])
    if n_u != du + 1 or n_v != dv + 1:
        # Multi-span BSplineSurface leftover is not this
        # slice — Wave 157 / #999 honesty: n == degree + 1.
        return None
    wts = _oa._parse_bezier_surface_weights(weights, n_u, n_v)
    if wts is None:
        return None
    if _oa._bezier_surface_poles_are_planar(parsed):
        return None
    if _oa._bezier_surface_poles_are_extrusion(parsed):
        return None
    # Wave 170: a bilinear saddle is the hyperbolic-
    # paraboloid leftover, not a generic dish.
    if du == 1 and dv == 1 and n_u == 2 and n_v == 2:
        return None
    # Wave 171: a degree-2 elliptic paraboloid is that
    # leftover, not a generic dish.
    if (du == 2 and dv == 2 and n_u == 3 and n_v == 3
            and _oa._poles_are_elliptic_paraboloid(parsed)):
        return None
    # Wave 172: a degree 2×1 elliptic cone is that
    # leftover, not a generic dish.
    if (((du == 2 and dv == 1 and n_u == 3 and n_v == 2)
            or (du == 1 and dv == 2 and n_u == 2 and n_v == 3))
            and _oa._poles_are_elliptic_cone(parsed)):
        return None
    # Wave 173: a degree 2×1 / 1×2 elliptic cylinder
    # is that leftover, not a generic dish. Extrusion
    # already returned above; keep the named gate so
    # a future relaxation cannot steal it. A circular
    # cylinder stays on #956. A concurrent-ruling
    # elliptic cone stays on #1089.
    if (((du == 2 and dv == 1) or (du == 1 and dv == 2))
            and _oa._poles_are_elliptic_cylinder(parsed)):
        return None
    # Wave 174: a degree 2×1 / 1×2 hyperbolic cylinder
    # is that leftover, not a generic dish. Extrusion
    # already returned above; keep the named gate so
    # a future relaxation cannot steal it. A circular
    # cylinder stays on #956. A flattened elliptic
    # cylinder stays on #1094. A concurrent-ruling
    # elliptic cone stays on #1089.
    if (((du == 2 and dv == 1) or (du == 1 and dv == 2))
            and _oa._poles_are_hyperbolic_cylinder(parsed)):
        return None
    # Wave 175: a degree 2×1 / 1×2 parabolic cylinder
    # is that leftover, not a generic dish. Extrusion
    # already returned above; keep the named gate so
    # a future relaxation cannot steal it. A circular
    # cylinder stays on #956. A flattened elliptic
    # cylinder stays on #1094. An opened hyperbolic
    # cylinder stays on #1100.
    if (((du == 2 and dv == 1) or (du == 1 and dv == 2))
            and _oa._poles_are_parabolic_cylinder(parsed)):
        return None
    # Wave 176: a degree 2×1 / 1×2 hyperbolic cone
    # is that leftover, not a generic dish. A
    # circular cone stays on #944 / #913. A
    # flattened elliptic cone stays on #1089.
    if (((du == 2 and dv == 1 and n_u == 3 and n_v == 2)
            or (du == 1 and dv == 2 and n_u == 2 and n_v == 3))
            and _oa._poles_are_hyperbolic_cone(parsed)):
        return None
    # Wave 177: a degree 2×1 / 1×2 parabolic cone
    # is that leftover, not a generic dish. A
    # circular cone stays on #944 / #913. A
    # flattened elliptic cone stays on #1089.
    # An opened hyperbolic cone stays on #1113.
    if (((du == 2 and dv == 1 and n_u == 3 and n_v == 2)
            or (du == 1 and dv == 2 and n_u == 2 and n_v == 3))
            and _oa._poles_are_parabolic_cone(parsed)):
        return None
    center = parsed[0][0]
    chord = tuple(parsed[0][-1][i] - center[i] for i in range(3))
    major_dir = _oa._dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[0][1][i] - center[i] for i in range(3))
        major_dir = _oa._dir3(nxt)
    if major_dir is None:
        return None
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind': 'bezier_surface',
        'center': center,
        'major_dir': major_dir,
        'poles': parsed,
        'weights': wts,
        'u_degree': du,
        'v_degree': dv,
        'span': span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _bezier_surface_identity(geom):
    """``(poles, weights, u_degree, v_degree)`` from a leftover patch.

    Wave 161: a genuine ``Geom_BezierSurface``, or a leftover
    bezier that STEP stored as a single-span
    ``Geom_BSplineSurface`` of the **same** poles
    (``n_u == u_degree + 1`` and ``n_v == v_degree + 1``).
    Extra knots grow the pole count — that is not this
    leftover and stays ``other``. Peel RectangularTrimmed
    first. Do not invent grown poles.
    """
    peeled = _oa._peel_trimmed_surface(geom)
    if peeled is None:
        return None
    handle = _oa._downcast_named(peeled, 'Geom_BezierSurface', 'BezierSurface')
    if handle is None:
        handle = _oa._downcast_named(peeled, 'Geom_BSplineSurface', 'BSplineSurface')
        if handle is None:
            return None
        try:
            n_u = int(handle.NbUPoles())
            n_v = int(handle.NbVPoles())
            du = int(handle.UDegree())
            dv = int(handle.VDegree())
        except Exception:
            return None
        # A leftover bezier that STEP stored as BSpline is
        # single-span: n_u == u_degree + 1 and n_v == v_degree + 1.
        if n_u != du + 1 or n_v != dv + 1:
            return None
    else:
        try:
            n_u = int(handle.NbUPoles())
            n_v = int(handle.NbVPoles())
            du = int(handle.UDegree())
            dv = int(handle.VDegree())
        except Exception:
            return None
    if n_u < 2 or n_v < 2 or du < 1 or dv < 1:
        return None
    poles = []
    weights = []
    for j in range(1, n_v + 1):
        row = []
        wrow = []
        for i in range(1, n_u + 1):
            try:
                pnt = handle.Pole(i, j)
                row.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            except Exception:
                return None
            try:
                wrow.append(float(handle.Weight(i, j)))
            except Exception:
                wrow.append(1.0)
        poles.append(tuple(row))
        weights.append(tuple(wrow))
    return tuple(poles), tuple(weights), du, dv
