"""General-loft distance field for the viewport.

One cubic in the station coordinate, shared by every vertex. The
tangent is the three-point parabola (Bessel) derivative. One Lipschitz
scale covers the whole loft: the maximum, over spans, of
``1 + max|p'(s)|``. A per-span scale can step past a fast span and the
field jumps at the stations.

A circular pattern evaluates copies ``k-1``, ``k`` and ``k+1`` and
takes ``min`` with the distance to the wedge that holds the omitted
copies, so the fold stays a lower bound. That distance is the minimum
of the distances to the wedge's two boundary rays, divided by
``sqrt(1+L²)`` so it stays under the loft field ``max(d2/L, cap)``.
A full sweep of three or fewer copies has no omit term.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

MARCH_BAND_M = 5e-5
_SAGITTA = 4.0 / 27.0


def _g(value: float) -> str:
    return f'{float(value):.6f}'


def _g_omit(value: float, *, high: bool) -> str:
    """Six-digit literal that cannot raise the omit term.

    A relative pad of about 1e-9 is applied first (down for the inner
    radius, up for the outer radius and the divisor). ``:.6f`` can
    still land on the wrong side of that pad by half an ulp, which is
    ~5e-7 and above the 1e-7 field tolerance, so the literal then
    steps one formatted ulp.
    """
    v = float(value)
    pad = 1e-9 * max(abs(v), 1.0)
    lit = float(f'{v + (pad if high else -pad):.6f}')
    if high and lit < v:
        lit = float(f'{lit + 1e-6:.6f}')
    elif not high and lit > v:
        lit = float(f'{lit - 1e-6:.6f}')
    return f'{lit:.6f}'


def glsl_name(name: str, prefix: str) -> str:
    safe = re.sub(r'[^A-Za-z0-9_]', '_', str(name))
    if not safe or safe[0].isdigit():
        safe = 'f_' + safe
    return f'{prefix}_{safe}'


def _hermite(u: float, p0, m0, p1, m1, h: float):
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = u3 - 2.0 * u2 + u
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = u3 - u2
    return h00 * p0 + (h10 * h) * m0 + h01 * p1 + (h11 * h) * m1


def _deriv_coeffs(p0, m0, p1, m1, h: float):
    """Quadratic ``dp/du = A u² + B u + C``. ``dp/ds = (dp/du) / h``."""
    a = 6.0 * p0 + (3.0 * h) * m0 - 6.0 * p1 + (3.0 * h) * m1
    b = -6.0 * p0 - (4.0 * h) * m0 + 6.0 * p1 - (2.0 * h) * m1
    c = h * m0
    return a, b, c


def _unit_roots(coeffs) -> list[float]:
    roots = np.roots(np.asarray(coeffs, dtype=np.float64))
    found = []
    for root in roots:
        if abs(float(root.imag)) < 1e-7 and 0.0 < float(root.real) < 1.0:
            found.append(float(root.real))
    return found


def max_vector_speed(p0, m0, p1, m1, h: float) -> float:
    """Exact max of ``|p'(s)|`` on the closed span."""
    p0 = np.asarray(p0, dtype=np.float64)
    m0 = np.asarray(m0, dtype=np.float64)
    p1 = np.asarray(p1, dtype=np.float64)
    m1 = np.asarray(m1, dtype=np.float64)
    a, b, c = _deriv_coeffs(p0, m0, p1, m1, h)
    aa = float(np.dot(a, a))
    ab = float(np.dot(a, b))
    bb = float(np.dot(b, b))
    ca = float(np.dot(c, a))
    cb = float(np.dot(c, b))
    samples = [0.0, 1.0, *_unit_roots([2.0 * aa, 3.0 * ab, bb + 2.0 * ca, cb])]

    def speed(u: float) -> float:
        q = a * (u * u) + b * u + c
        return float(np.linalg.norm(q) / h)

    return max(speed(u) for u in samples)


def max_scalar_speed(p0, m0, p1, m1, h: float) -> float:
    """Exact max of ``|f'(s)|`` for a scalar cubic (endpoints and vertex)."""
    a, b, c = _deriv_coeffs(
        float(p0), float(m0), float(p1), float(m1), h)
    samples = [0.0, 1.0]
    if abs(a) > 1e-14:
        vertex = -b / (2.0 * a)
        if 0.0 < vertex < 1.0:
            samples.append(vertex)
    return max(abs(a * u * u + b * u + c) / h for u in samples)


def _scalar_extrema(p0, m0, p1, m1, h: float) -> list[float]:
    a, b, c = _deriv_coeffs(float(p0), float(m0), float(p1), float(m1), h)
    samples = [0.0, 1.0]
    if abs(a) > 1e-14:
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            root = math.sqrt(disc)
            for u in ((-b + root) / (2.0 * a), (-b - root) / (2.0 * a)):
                if 0.0 < u < 1.0:
                    samples.append(u)
    elif abs(b) > 1e-14:
        u = -c / b
        if 0.0 < u < 1.0:
            samples.append(u)
    return [
        float(_hermite(u, float(p0), float(m0), float(p1), float(m1), h))
        for u in samples
    ]


def min_scalar(p0, m0, p1, m1, h: float) -> float:
    return min(_scalar_extrema(p0, m0, p1, m1, h))


def max_scalar(p0, m0, p1, m1, h: float) -> float:
    return max(_scalar_extrema(p0, m0, p1, m1, h))


def _segments_cross(a, b, c, d) -> bool:
    """Proper intersection or a positive-length collinear overlap."""
    eps = 1e-9

    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

    d1, d2 = cross(c, d, a), cross(c, d, b)
    d3, d4 = cross(a, b, c), cross(a, b, d)
    if ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
            (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)):
        return True
    if max(abs(d1), abs(d2), abs(d3), abs(d4)) > eps:
        return False

    def overlap(p0, p1, q0, q1):
        return min(p1, q1) - max(p0, q0) > eps

    return (
        overlap(a[0], b[0], c[0], d[0])
        and overlap(a[1], b[1], c[1], d[1])
    )


def polygon_is_simple(points) -> bool:
    n = len(points)
    if n < 3:
        return False
    for i in range(n):
        a = np.asarray(points[i], dtype=np.float64)
        b = np.asarray(points[(i + 1) % n], dtype=np.float64)
        if float(np.linalg.norm(b - a)) < 1e-9:
            return False
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue
            c, d = points[j], points[(j + 1) % n]
            if _segments_cross(a, b, c, d):
                return False
    return True


@dataclass
class LoftPlan:
    name: str
    plane: str
    stations: list[float]
    kind: str
    vertices: list[list[tuple[float, float]]] = field(default_factory=list)
    ellipses: list[dict] = field(default_factory=list)
    tangents: list = field(default_factory=list)
    lipschitz: float = 1.0
    span_speeds: list[float] = field(default_factory=list)
    kappa: float = 0.0
    world_points: list[tuple[float, float, float]] = field(default_factory=list)
    orbit_sagitta: float = 0.0


def sketch_plane(part, sk) -> str:
    feature = next(
        (sf for sf in part.features
         if sf.kind == 'sketch' and sf.params.get('sketch') is sk),
        None)
    if feature is None:
        return 'XY'
    plane_obj = feature.params.get('plane_obj')
    plane_enum = getattr(plane_obj, 'plane', None) if plane_obj else None
    if plane_enum is not None and hasattr(plane_enum, 'value'):
        return plane_enum.value
    name = feature.params.get('plane', 'XY') or 'XY'
    return name.replace('_plane', '').upper()


def section_offset(part, sk, sketch_name) -> float:
    for sf in part.features:
        if sf.kind != 'sketch':
            continue
        if (sf.params or {}).get('sketch') is sk or sf.name == sketch_name:
            return float((sf.params or {}).get('plane_offset', 0.0))
    return 0.0


def _resolve(part, name):
    for sf in part.features:
        if sf.kind == 'sketch' and (
                sf.name == name or getattr(
                    (sf.params or {}).get('sketch'), 'name', None) == name):
            return (sf.params or {}).get('sketch')
    return None


def _drop_repeat(pts):
    if len(pts) >= 2 and abs(pts[0][0] - pts[-1][0]) < 1e-12 and abs(
            pts[0][1] - pts[-1][1]) < 1e-12:
        return pts[:-1]
    return pts


def _section_kind(sk):
    """``(kind, payload)`` or ``(None, reason)``."""
    def _vals(attr):
        raw = getattr(sk, attr, None)
        if not raw:
            return []
        if isinstance(raw, dict):
            return list(raw.values())
        return list(raw)

    arcs = _vals('_arcs')
    curves = []
    for attr in ('_curves', '_nurbs', '_beziers', '_splines'):
        curves.extend(_vals(attr))
    circles = list(getattr(sk, '_circles', {}).values())
    ellipses = list(getattr(sk, '_ellipses', {}).values())
    polylines = list(getattr(sk, '_polylines', {}).values())
    from kenforma.ui.gl.compiler import _profile_lines
    lines = _profile_lines(sk)   # construction lines are not a section (#3174)
    if arcs or curves:
        return None, 'arcs or curves'
    if len(circles) > 1 or (circles and (ellipses or polylines or lines)):
        return None, 'a ring'
    if len(ellipses) > 1 or (ellipses and (circles or polylines or lines)):
        return None, 'sections are not one profile'
    if len(circles) == 1 and not ellipses and not polylines and not lines:
        circ = circles[0]
        return 'circle', (
            float(circ.center.x), float(circ.center.y), float(circ.radius))
    if len(ellipses) == 1 and not circles and not polylines and not lines:
        ell = ellipses[0]
        return 'ellipse', {
            'cx': float(ell.center.x),
            'cy': float(ell.center.y),
            'a': float(ell.semi_major),
            'b': float(ell.semi_minor),
            'angle': float(ell.angle_rad),
        }
    if polylines and not lines and not circles and not ellipses:
        if len(polylines) != 1:
            return None, 'sections are not one profile'
        pts = _drop_repeat([
            (float(p[0]), float(p[1])) for p in polylines[0].points_si])
        if len(pts) < 3:
            return None, 'a profile with fewer than three vertices'
        return 'polygon', pts
    if lines and not polylines and not circles and not ellipses:
        from kenforma.ui.gl.compiler import closed_line_chain
        pts, why = closed_line_chain(sk)
        if pts is None:
            return None, why or 'arcs or curves'
        pts = _drop_repeat([(float(p[0]), float(p[1])) for p in pts])
        if len(pts) < 3:
            return None, 'a profile with fewer than three vertices'
        return 'line', pts
    if not (circles or ellipses or polylines or lines) and getattr(
            sk, '_lines', None):
        # construction-only is not 'arcs or curves' (#3174)
        return None, 'the sketch has no lines'
    return None, 'arcs or curves'


def _to_world(plane: str, offset: float, x: float, y: float):
    if plane == 'YZ':
        return (offset, x, y)
    if plane == 'XZ':
        return (x, offset, y)
    return (x, y, offset)


def _bessel(stations, samples):
    """Tangents of samples shaped ``(n_station, n_component)``."""
    s = np.asarray(stations, dtype=np.float64)
    p = np.asarray(samples, dtype=np.float64)
    n = len(s)
    delta = (p[1:] - p[:-1]) / (s[1:] - s[:-1])[:, None]
    m = np.zeros_like(p)
    m[0] = delta[0]
    m[-1] = delta[-1]
    for k in range(1, n - 1):
        left = s[k] - s[k - 1]
        right = s[k + 1] - s[k]
        m[k] = (left * delta[k] + right * delta[k - 1]) / (left + right)
    return delta, m


def _decimate(sections, keep: int):
    n = len(sections[0])
    if keep is None or n <= keep:
        return sections, 0.0
    idxs = []
    for i in range(keep):
        idx = int(round(i * n / keep)) % n
        if idx not in idxs:
            idxs.append(idx)
    if not idxs or idxs[0] != 0:
        idxs = [0] + [i for i in idxs if i != 0]
    kept = [[sec[i] for i in idxs] for sec in sections]
    sagitta = 0.0
    kept_set = set(idxs)
    for sec in sections:
        for i, pt in enumerate(sec):
            if i in kept_set:
                continue
            prev = max(j for j in idxs if j < i) if any(j < i for j in idxs) else idxs[-1]
            nxt_cands = [j for j in idxs if j > i]
            nxt = min(nxt_cands) if nxt_cands else idxs[0]
            a = np.asarray(sec[prev], dtype=np.float64)
            b = np.asarray(sec[nxt], dtype=np.float64)
            v = np.asarray(pt, dtype=np.float64)
            ab = b - a
            denom = float(np.dot(ab, ab))
            if denom < 1e-18:
                dist = float(np.linalg.norm(v - a))
            else:
                t = min(1.0, max(0.0, float(np.dot(v - a, ab) / denom)))
                dist = float(np.linalg.norm(v - (a + t * ab)))
            sagitta = max(sagitta, dist)
    return kept, sagitta


def analyze(part, node, orbit_vertices=None):
    """A :class:`LoftPlan`, or a reason string when the loft is not drawn."""
    params = node.params or {}
    if params.get('guides'):
        return 'guides are present'
    names = list(params.get('sketches') or [])
    if len(names) < 2:
        return 'fewer than two sections'
    resolved = []
    for name in names:
        sk = _resolve(part, name)
        if sk is None:
            return 'a section sketch is missing'
        resolved.append((name, sk))
    planes = [sketch_plane(part, sk) for _name, sk in resolved]
    if any(p not in ('XY', 'XZ', 'YZ') for p in planes) or len(set(planes)) != 1:
        return 'sections are not on one principal family'
    plane = planes[0]
    kinds = []
    for name, sk in resolved:
        kind, payload = _section_kind(sk)
        if kind is None:
            return payload
        kinds.append((name, sk, kind, payload))
    family = kinds[0][2]
    if family == 'circle':
        family_name = 'circle'
    elif family == 'ellipse':
        family_name = 'ellipse'
    else:
        family_name = 'polygon'
    if any(k[2] not in (
            ('circle',) if family_name == 'circle'
            else ('ellipse',) if family_name == 'ellipse'
            else ('polygon', 'line')) for k in kinds):
        return 'vertex counts differ' if family_name == 'polygon' else (
            'sections are not one profile')
    stations = [section_offset(part, sk, name) for name, sk, _k, _p in kinds]
    for i in range(len(stations) - 1):
        if stations[i + 1] - stations[i] <= 0.0:
            return 'stations are not strictly monotone in s'
    if family_name == 'polygon':
        counts = {len(k[3]) for k in kinds}
        if len(counts) != 1:
            return 'vertex counts differ'
        sections = [list(k[3]) for k in kinds]
        sections, sagitta = _decimate(sections, orbit_vertices)
        return _plan_polygon(
            node.name, plane, stations, sections, kinds, sagitta)
    if family_name == 'circle':
        ellipses = []
        for _n, _sk, _k, (cx, cy, r) in kinds:
            ellipses.append({
                'cx': cx, 'cy': cy, 'a': r, 'b': r, 'angle': 0.0})
        return _plan_ellipse(
            node.name, plane, stations, ellipses, kinds, circle=True)
    ellipses = [k[3] for k in kinds]
    return _plan_ellipse(
        node.name, plane, stations, ellipses, kinds, circle=False)


def _positions_tangents(stations, rows):
    arr = np.asarray(rows, dtype=np.float64)
    delta, tangents = _bessel(stations, arr)
    return arr, delta, tangents


def _plan_polygon(name, plane, stations, sections, kinds, sagitta):
    n_v = len(sections[0])
    rows = []
    for sec in sections:
        flat = []
        for x, y in sec:
            flat.extend((x, y))
        rows.append(flat)
    pos, delta, tangents = _positions_tangents(stations, rows)
    speeds = []
    kappa = 0.0
    for span in range(len(stations) - 1):
        h = stations[span + 1] - stations[span]
        speed = 0.0
        for i in range(n_v):
            p0 = pos[span, 2 * i: 2 * i + 2]
            p1 = pos[span + 1, 2 * i: 2 * i + 2]
            m0 = tangents[span, 2 * i: 2 * i + 2]
            m1 = tangents[span + 1, 2 * i: 2 * i + 2]
            speed = max(speed, max_vector_speed(p0, m0, p1, m1, h))
            kappa = max(kappa, _component_sagitta(
                h, delta[:, 2 * i: 2 * i + 2], stations, span))
        speeds.append(speed)
        for u in (1.0 / 3.0, 0.5, 2.0 / 3.0):
            ring = []
            for i in range(n_v):
                p0 = pos[span, 2 * i: 2 * i + 2]
                p1 = pos[span + 1, 2 * i: 2 * i + 2]
                m0 = tangents[span, 2 * i: 2 * i + 2]
                m1 = tangents[span + 1, 2 * i: 2 * i + 2]
                ring.append(tuple(_hermite(u, p0, m0, p1, m1, h)))
            if not polygon_is_simple(ring):
                return 'a span polygon is not simple'
    world = []
    for (nm, sk, _k, _p), sec, s in zip(kinds, sections, stations):
        for x, y in sec:
            world.append(_to_world(plane, s, x, y))
    return LoftPlan(
        name=name, plane=plane, stations=list(stations), kind='polygon',
        vertices=sections, tangents=tangents, lipschitz=1.0 + max(speeds),
        span_speeds=speeds, kappa=kappa, world_points=world,
        orbit_sagitta=sagitta)


def _component_sagitta(h, delta_cols, stations, span) -> float:
    """Chord sagitta of one in-plane vector (or a scalar column)."""
    n_span = delta_cols.shape[0]

    def at(station):
        if station <= 0 or station >= n_span:
            return 0.0
        width = stations[station + 1] - stations[station - 1]
        if abs(width) < 1e-15:
            return 0.0
        diff = delta_cols[station] - delta_cols[station - 1]
        return float(np.linalg.norm(np.atleast_1d(diff)) / width)

    return _SAGITTA * h * h * (at(span) + at(span + 1))


def _plan_ellipse(name, plane, stations, ellipses, kinds, circle: bool):
    keys = ('cx', 'cy', 'a', 'b', 'angle')
    rows = [[e[k] for k in keys] for e in ellipses]
    pos, delta, tangents = _positions_tangents(stations, rows)
    for span in range(len(stations) - 1):
        h = stations[span + 1] - stations[span]
        for key_i, key in enumerate(('a', 'b')):
            lo = min_scalar(
                pos[span, 2 + key_i], tangents[span, 2 + key_i],
                pos[span + 1, 2 + key_i], tangents[span + 1, 2 + key_i], h)
            if lo <= 0.0:
                return 'an ellipse semi-axis is not positive along the span'
    speeds = []
    kappa = 0.0
    for span in range(len(stations) - 1):
        h = stations[span + 1] - stations[span]
        c_speed = max_vector_speed(
            pos[span, 0:2], tangents[span, 0:2],
            pos[span + 1, 0:2], tangents[span + 1, 0:2], h)
        a_speed = max_scalar_speed(
            pos[span, 2], tangents[span, 2],
            pos[span + 1, 2], tangents[span + 1, 2], h)
        b_speed = max_scalar_speed(
            pos[span, 3], tangents[span, 3],
            pos[span + 1, 3], tangents[span + 1, 3], h)
        th_speed = max_scalar_speed(
            pos[span, 4], tangents[span, 4],
            pos[span + 1, 4], tangents[span + 1, 4], h)
        a_max = max_scalar(
            pos[span, 2], tangents[span, 2],
            pos[span + 1, 2], tangents[span + 1, 2], h)
        b_max = max_scalar(
            pos[span, 3], tangents[span, 3],
            pos[span + 1, 3], tangents[span + 1, 3], h)
        # Both semi-axes: a station can name the longer one ``b``.
        speeds.append(
            c_speed + max(a_speed, b_speed) + max(a_max, b_max) * th_speed)
        kappa = max(kappa, _component_sagitta(
            h, delta[:, 0:2], stations, span))
        kappa = max(kappa, _component_sagitta(
            h, delta[:, 2:3], stations, span))
        kappa = max(kappa, _component_sagitta(
            h, delta[:, 3:4], stations, span))
        ang = _component_sagitta(h, delta[:, 4:5], stations, span)
        kappa = max(kappa, a_max * ang)
    world = []
    for ell, s in zip(ellipses, stations):
        ca, sa = math.cos(ell['angle']), math.sin(ell['angle'])
        for t in range(8):
            th = t * math.pi / 4.0
            lx = ell['a'] * math.cos(th)
            ly = ell['b'] * math.sin(th)
            world.append(_to_world(
                plane, s,
                ell['cx'] + ca * lx - sa * ly,
                ell['cy'] + sa * lx + ca * ly))
    return LoftPlan(
        name=name, plane=plane, stations=list(stations),
        kind='circle' if circle else 'ellipse',
        ellipses=ellipses, tangents=tangents,
        lipschitz=1.0 + max(speeds), span_speeds=speeds, kappa=kappa,
        world_points=world)


def ray_helper() -> str:
    """Distance from a plane point to one radial edge of an omitted wedge.

    The edge is the segment from the seed's inner radius to its outer
    radius at angle ``phi``. ``glsl_eval`` runs this same function, so
    the numpy field and the shader share one omit term.
    """
    return """
float loft_ray(vec2 q, float phi, float r0, float r1) {
    float c = cos(phi);
    float s = sin(phi);
    float along = q.x * c + q.y * s;
    float perp = q.x * s - q.y * c;
    float t = clamp(along, r0, r1);
    return length(vec2(along - t, perp));
}
""".strip()


def hermite_helpers() -> str:
    return """
vec2 loft_hermite2(vec2 p0, vec2 m0, vec2 p1, vec2 m1, float h, float u) {
    float u2 = u * u;
    float u3 = u2 * u;
    return (2.0 * u3 - 3.0 * u2 + 1.0) * p0
        + (u3 - 2.0 * u2 + u) * h * m0
        + (-2.0 * u3 + 3.0 * u2) * p1
        + (u3 - u2) * h * m1;
}
float loft_hermite1(float p0, float m0, float p1, float m1, float h, float u) {
    float u2 = u * u;
    float u3 = u2 * u;
    return (2.0 * u3 - 3.0 * u2 + 1.0) * p0
        + (u3 - 2.0 * u2 + u) * h * m0
        + (-2.0 * u3 + 3.0 * u2) * p1
        + (u3 - u2) * h * m1;
}
""".strip()


def _station_swizzle(plane: str) -> tuple[str, str]:
    if plane == 'YZ':
        return 'p.x', 'p.yz'
    if plane == 'XZ':
        return 'p.y', 'p.xz'
    return 'p.z', 'p.xy'


def _vec2(x, y) -> str:
    return f'vec2({_g(x)}, {_g(y)})'


def emit_function(plan: LoftPlan) -> tuple[str, str]:
    """``(function_name, glsl)``. The single ``L`` divides every span."""
    fn = glsl_name(plan.name, 'sdf_loft')
    s_expr, q_expr = _station_swizzle(plan.plane)
    lit = f'{plan.lipschitz:.8f}'
    lines = [
        f'// loft_L {lit}',
        f'// loft_kappa {_g(plan.kappa)}',
        f'float {fn}(vec3 p) {{',
        f'    float s = {s_expr};',
        f'    vec2 q = {q_expr};',
    ]
    if plan.kind == 'polygon':
        lines.extend(_polygon_body(plan))
    elif plan.kind == 'circle':
        lines.extend(_circle_body(plan))
    else:
        lines.extend(_ellipse_body(plan))
    s0 = _g(plan.stations[0])
    s1 = _g(plan.stations[-1])
    lines.append(f'    float _cap = max({s0} - s, s - {s1});')
    lines.append(f'    return max(d2 / {lit}, _cap);')
    lines.append('}')
    return fn, '\n'.join(lines)


def _span_arms(plan, assign_lines) -> list[str]:
    """``assign_lines(span) -> list[str]`` inside each station arm."""
    stations = plan.stations
    if len(stations) == 2:
        return assign_lines(0)
    lines = []
    for span in range(len(stations) - 1):
        head = 'if' if span == 0 else 'else if'
        if span < len(stations) - 2:
            lines.append(f'    {head} (s < {_g(stations[span + 1])}) {{')
        else:
            lines.append('    else {')
        for row in assign_lines(span):
            lines.append('    ' + row)
        lines.append('    }')
    return lines


def _u_line(plan, span) -> str:
    s0 = plan.stations[span]
    h = plan.stations[span + 1] - s0
    return f'u = clamp((s - {_g(s0)}) / {_g(h)}, 0.0, 1.0);'


def _polygon_body(plan: LoftPlan) -> list[str]:
    n = len(plan.vertices[0])
    tangents = plan.tangents
    pos = []
    for sec in plan.vertices:
        flat = []
        for x, y in sec:
            flat.extend((x, y))
        pos.append(flat)
    pos = np.asarray(pos, dtype=np.float64)

    def arm(span):
        h = plan.stations[span + 1] - plan.stations[span]
        rows = [_u_line(plan, span).strip()]
        for i in range(n):
            p0 = pos[span, 2 * i: 2 * i + 2]
            p1 = pos[span + 1, 2 * i: 2 * i + 2]
            m0 = tangents[span, 2 * i: 2 * i + 2]
            m1 = tangents[span + 1, 2 * i: 2 * i + 2]
            rows.append(
                f'v{i} = loft_hermite2({_vec2(*p0)}, {_vec2(*m0)}, '
                f'{_vec2(*p1)}, {_vec2(*m1)}, {_g(h)}, u);')
        return ['    ' + r for r in rows]

    # Declare before the chain so both arms of an if agree.
    lines = ['    float u = 0.0;']
    for i in range(n):
        lines.append(f'    vec2 v{i} = vec2(0.0, 0.0);')
    if len(plan.stations) == 2:
        lines.extend(arm(0))
    else:
        lines.extend(_span_arms(plan, lambda span: arm(span)))
    lines.append(
        '    float d = dot(q - v0, q - v0);')
    lines.append('    float sg = 1.0;')
    for i in range(n):
        j = (i + 1) % n
        lines.append(f'    vec2 e{i} = v{j} - v{i};')
        lines.append(f'    vec2 w{i} = q - v{i};')
        lines.append(
            f'    float h{i} = clamp(dot(w{i}, e{i}) / '
            f'(dot(e{i}, e{i}) + 1e-20), 0.0, 1.0);')
        lines.append(f'    vec2 qq{i} = w{i} - e{i} * h{i};')
        lines.append(f'    d = min(d, dot(qq{i}, qq{i}));')
        lines.append(
            f'    if ((q.y >= v{i}.y && q.y < v{j}.y && '
            f'e{i}.x * w{i}.y > e{i}.y * w{i}.x) || '
            f'(q.y < v{i}.y && q.y >= v{j}.y && '
            f'e{i}.x * w{i}.y <= e{i}.y * w{i}.x)) {{')
        lines.append('        sg = -sg;')
        lines.append('    }')
    lines.append('    float d2 = sg * sqrt(d);')
    return lines


def _circle_body(plan: LoftPlan) -> list[str]:
    tangents = plan.tangents
    pos = np.asarray(
        [[e['cx'], e['cy'], e['a']] for e in plan.ellipses], dtype=np.float64)

    def arm(span):
        h = plan.stations[span + 1] - plan.stations[span]
        rows = ['    ' + _u_line(plan, span)]
        rows.append(
            '    c = loft_hermite2('
            f'{_vec2(*pos[span, 0:2])}, {_vec2(*tangents[span, 0:2])}, '
            f'{_vec2(*pos[span + 1, 0:2])}, {_vec2(*tangents[span + 1, 0:2])}, '
            f'{_g(h)}, u);')
        rows.append(
            '    r = loft_hermite1('
            f'{_g(pos[span, 2])}, {_g(tangents[span, 2])}, '
            f'{_g(pos[span + 1, 2])}, {_g(tangents[span + 1, 2])}, '
            f'{_g(h)}, u);')
        return rows

    lines = [
        '    float u = 0.0;',
        '    vec2 c = vec2(0.0, 0.0);',
        '    float r = 0.0;',
    ]
    if len(plan.stations) == 2:
        lines.extend(arm(0))
    else:
        lines.extend(_span_arms(plan, lambda span: arm(span)))
    lines.append('    float d2 = length(q - c) - r;')
    return lines


def _ellipse_body(plan: LoftPlan) -> list[str]:
    tangents = plan.tangents
    keys = ('cx', 'cy', 'a', 'b', 'angle')
    pos = np.asarray(
        [[e[k] for k in keys] for e in plan.ellipses], dtype=np.float64)

    def arm(span):
        h = plan.stations[span + 1] - plan.stations[span]
        rows = ['    ' + _u_line(plan, span)]
        rows.append(
            '    c = loft_hermite2('
            f'{_vec2(*pos[span, 0:2])}, {_vec2(*tangents[span, 0:2])}, '
            f'{_vec2(*pos[span + 1, 0:2])}, {_vec2(*tangents[span + 1, 0:2])}, '
            f'{_g(h)}, u);')
        for idx, var in ((2, 'ea'), (3, 'eb'), (4, 'eth')):
            rows.append(
                f'    {var} = loft_hermite1('
                f'{_g(pos[span, idx])}, {_g(tangents[span, idx])}, '
                f'{_g(pos[span + 1, idx])}, {_g(tangents[span + 1, idx])}, '
                f'{_g(h)}, u);')
        return rows

    lines = [
        '    float u = 0.0;',
        '    vec2 c = vec2(0.0, 0.0);',
        '    float ea = 0.0;',
        '    float eb = 0.0;',
        '    float eth = 0.0;',
    ]
    if len(plan.stations) == 2:
        lines.extend(arm(0))
    else:
        lines.extend(_span_arms(plan, lambda span: arm(span)))
    lines += [
        '    float eca = cos(-eth);',
        '    float esa = sin(-eth);',
        '    vec2 eq = q - c;',
        '    vec2 er = vec2(eca * eq.x - esa * eq.y, esa * eq.x + eca * eq.y);',
        '    float d2 = sdf_ellipse2d(er, ea, eb);',
    ]
    return lines


def _circular_pattern_covers(part, node) -> bool:
    """True when a later circular pattern already folds this seed."""
    name = getattr(node, 'name', None)
    if not name:
        return False
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', None) != 'pattern_circular':
            continue
        ref = (feat.params or {}).get('feature')
        if ref == name or getattr(ref, 'name', None) == name:
            return True
    return False


def emit_loft(compiler, node, part, ops, preamble, nv, current_var):
    """Draw one general loft, or record why it was left undrawn."""
    orbit = getattr(compiler, '_orbit_vertices', None)
    plan = analyze(part, node, orbit_vertices=orbit)
    if isinstance(plan, str):
        compiler.last_undrawn.append((node.name, 'loft', plan))
        return current_var
    if not getattr(compiler, '_loft_helpers', False):
        preamble.append(hermite_helpers())
        compiler._loft_helpers = True
    fn, src = emit_function(plan)
    preamble.append(src)
    compiler._seed_fn[node.name] = fn
    compiler._seed_points[node.name] = list(plan.world_points)
    compiler._seed_kappa[node.name] = float(plan.kappa)
    compiler._seed_L[node.name] = float(plan.lipschitz)
    compiler._seed_wide[node.name] = False
    compiler.last_orbit_sagitta = max(
        float(getattr(compiler, 'last_orbit_sagitta', 0.0)),
        float(plan.orbit_sagitta))
    half = _box_from_points(plan.world_points, plan.kappa + MARCH_BAND_M)
    compiler._seed_box[node.name] = half
    # The sector fold already evaluates the identity copy when it
    # is one of k−1, k, k+1, and the omit term covers it otherwise.
    # A second ``fn(p)`` on every sample is the same field and the
    # dominant idle-frame cost of a blade row.
    if _circular_pattern_covers(part, node):
        return current_var
    v = nv()
    ops.append(f'    float {v} = {fn}(p);')
    compiler._seed_var[node.name] = v
    hollow = bool((node.params or {}).get('hollow'))
    if hollow:
        cuts = getattr(compiler, '_seed_cut', None)
        if cuts is not None:
            cuts.add(node.name)
        if current_var == 'NONE':
            # A refused cut (no body) must not draw the tool as a solid.
            append = getattr(compiler, '_append_undrawn', None)
            if callable(append):
                append(node.name, 'loft', 'cut_loft needs a solid to cut')
            else:
                compiler.last_undrawn.append((
                    node.name, 'loft', 'cut_loft needs a solid to cut'))
            return current_var
        uv = nv()
        ops.append(f'    float {uv} = sdf_subtract({current_var}, {v});')
        return uv
    if current_var == 'NONE':
        return v
    uv = nv()
    ops.append(f'    float {uv} = sdf_union({current_var}, {v});')
    return uv


def _box_from_points(points, margin: float):
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    return (
        (min(xs) - margin, min(ys) - margin, min(zs) - margin),
        (max(xs) + margin, max(ys) + margin, max(zs) + margin),
    )


def angular_half_radians(points, axis: str, kappa: float) -> tuple[float, bool]:
    """``(half-width radians, reaches the axis)``."""
    if not points:
        return math.pi, True
    angs = []
    radii = []
    for x, y, z in points:
        if axis == 'Y':
            u, v = z, x
        elif axis == 'X':
            u, v = y, z
        else:
            u, v = x, y
        radii.append(math.hypot(u, v))
        angs.append(math.atan2(v, u))
    r_min = min(radii)
    if r_min < 1e-5:
        return math.pi, True
    angs.sort()
    gaps = [angs[i + 1] - angs[i] for i in range(len(angs) - 1)]
    gaps.append(angs[0] + 2.0 * math.pi - angs[-1])
    extent = 2.0 * math.pi - max(gaps)
    half = 0.5 * extent + float(kappa) / r_min
    return half, False


def _inverse_var(axis: str, qname: str, ca: str, sa: str,
                 origin=(0.0, 0.0, 0.0), direction=None) -> str:
    ox, oy, oz = origin
    if axis == 'CUSTOM':
        from kenforma.ui.gl.compiler import _rodrigues_inverse_glsl
        try:
            ca_f, sa_f = float(ca), float(sa)
        except (TypeError, ValueError):
            ca_f, sa_f = 1.0, 0.0
        return _rodrigues_inverse_glsl(
            qname, ca_f, sa_f, (ox, oy, oz),
            direction or (0.0, 0.0, 1.0))
    if ox == 0.0 and oy == 0.0 and oz == 0.0:
        if axis == 'Y':
            return (
                f'    vec3 {qname} = vec3({ca} * p.x - {sa} * p.z, p.y, '
                f'{sa} * p.x + {ca} * p.z);'
            )
        if axis == 'X':
            return (
                f'    vec3 {qname} = vec3(p.x, {ca} * p.y + {sa} * p.z, '
                f'-{sa} * p.y + {ca} * p.z);'
            )
        return (
            f'    vec3 {qname} = vec3({ca} * p.x + {sa} * p.y, '
            f'-{sa} * p.x + {ca} * p.y, p.z);'
        )
    oxl, oyl, ozl = f'{ox:.6f}', f'{oy:.6f}', f'{oz:.6f}'
    if axis == 'Y':
        return (
            f'    vec3 {qname} = vec3('
            f'{oxl} + {ca}*(p.x - {oxl}) - {sa}*(p.z - {ozl}), p.y, '
            f'{ozl} + {sa}*(p.x - {oxl}) + {ca}*(p.z - {ozl}));'
        )
    if axis == 'X':
        return (
            f'    vec3 {qname} = vec3(p.x, '
            f'{oyl} + {ca}*(p.y - {oyl}) + {sa}*(p.z - {ozl}), '
            f'{ozl} + -{sa}*(p.y - {oyl}) + {ca}*(p.z - {ozl}));'
        )
    return (
        f'    vec3 {qname} = vec3('
        f'{oxl} + {ca}*(p.x - {oxl}) + {sa}*(p.y - {oyl}), '
        f'{oyl} + -{sa}*(p.x - {oxl}) + {ca}*(p.y - {oyl}), p.z);'
    )


def _plane_vec(axis: str) -> str:
    """Plane of ``atan`` for this axis, as ``vec2(cos component, sin component)``."""
    if axis == 'Y':
        return 'vec2(p.z, p.x)'
    if axis == 'X':
        return 'vec2(p.y, p.z)'
    return 'vec2(p.x, p.y)'


def _radial_span(points, axis: str, kappa: float) -> tuple[float, float]:
    """Inner and outer plane radii of the seed, expanded by ``kappa``."""
    radii = []
    for x, y, z in points:
        if axis == 'Y':
            u, v = z, x
        elif axis == 'X':
            u, v = y, z
        else:
            u, v = x, y
        radii.append(math.hypot(u, v))
    if not radii:
        return 0.0, 0.0
    pad = max(float(kappa), 0.0)
    return max(0.0, min(radii) - pad), max(radii) + pad


def _angle_expr(axis: str) -> str:
    if axis == 'Y':
        return 'atan(p.x, p.z)'
    if axis == 'X':
        return 'atan(p.z, p.y)'
    return 'atan(p.y, p.x)'


def emit_circular(compiler, pattern, seed, ops, nv, current_var, preamble):
    """Sector fold, or the per-copy box fallback when the seed is wide."""
    from kenforma.geometry._propagation import (
        circular_pattern_axis, circular_pattern_skips, circular_pattern_step,
    )
    fn = compiler._seed_fn.get(seed.name)
    if not fn:
        compiler.last_undrawn.append((
            pattern.name, pattern.kind,
            f'{seed.name} ({seed.kind}) has no emitted field'))
        ops.append(f'    // undrawn {pattern.name}')
        return current_var
    count = int((pattern.params or {}).get('count') or 1)
    step = circular_pattern_step(pattern.params or {})
    if count < 2 or step == 0.0:
        return current_var
    axis = compiler._pattern_axis_name(
        (pattern.params or {}).get('axis'), pattern.params)
    skips = sorted(circular_pattern_skips(pattern.params or {}))
    points = list(compiler._seed_points.get(seed.name) or [])
    kappa = float(compiler._seed_kappa.get(seed.name) or 0.0)
    if axis == 'CUSTOM':
        half, on_axis = 0.0, True
    else:
        half, on_axis = angular_half_radians(points, axis, kappa)
    partial = step * count < 2.0 * math.pi - 1e-5
    span = (count - 1) * step
    # The branch cut of a partial sweep sits in the omitted arc. A seed
    # that reaches across that cut is not a sector fold.
    crosses_cut = partial and half >= (2.0 * math.pi - abs(span)) / 2.0
    resolved = circular_pattern_axis(pattern.params or {})
    axis_origin = resolved[0] if resolved is not None else (0.0, 0.0, 0.0)
    axis_dir = resolved[1] if resolved is not None else None
    offset_axis = axis_origin != (0.0, 0.0, 0.0)
    wide = bool(compiler._seed_wide.get(seed.name)) or on_axis or (
        2.0 * half > 3.0 * step) or crosses_cut or offset_axis or (
        axis == 'CUSTOM')
    is_cut = seed.name in compiler._seed_cut or bool(
        (seed.params or {}).get('hollow'))
    if wide:
        return _emit_aabb_copies(
            compiler, fn, count, step, axis, skips, ops, nv, current_var,
            is_cut, seed.name, origin=axis_origin, direction=axis_dir)
    r0, r1 = _radial_span(points, axis, kappa)
    lip = float(compiler._seed_L.get(seed.name) or 1.0)
    # ``max(d2/L, cap)`` under-reads a Euclidean distance by at most
    # ``sqrt(1+L²)``: the section term moves at rate ``L`` and the
    # station cap at rate 1. The ray distance is Euclidean, so the
    # omit term is divided by that factor to stay under the loft field.
    scale = math.sqrt(1.0 + lip * lip)
    return _emit_sector_fold(
        fn, count, step, axis, skips, half / step, r0, r1, scale, ops, nv,
        current_var, is_cut, compiler, preamble,
        compiler._seed_box.get(seed.name))


#: Metres. Fit-distance ``shaders.normalEpsilon`` (0.5 mm when
#: ``pixelFootprint >= EPS``). The unclipped primary-march hit
#: band is ``shaders.EPS * (1 + 0.05 t)`` with ``EPS = 5e-5``.
#: That band equals this constant at ``t = HIT_BAND_CROSS_M``:
#: ``5e-5 * (1 + 0.05 * 180) = 5e-4``. The AABB gate is
#: ``bd > HIT_EPS * scale``, so the returned ``bd / scale`` is
#: always greater than ``HIT_EPS`` and therefore above the hit
#: band for every fitted view (t ≪ 180 m). OCC S1 / KR-A N4.
#: A fixed 20 mm gate was ~6× too wide at L ≈ 6 and failed
#: again past L ≈ 40.
HIT_EPS = 0.0005
#: Metres. ``t`` where ``EPS * (1 + 0.05 t)`` meets ``HIT_EPS``.
HIT_BAND_CROSS_M = 180.0


def _aabb_or_loft(fn, qn, box, scale_lit, tag, ops):
    """Box distance / scale far from the seed AABB, else ``fn(qn)``.

    The box is a lower bound of the loft field once divided by
    ``sqrt(1+L²)``, the same factor as the omit term. Returning
    ``bd / scale`` down to zero made the ray-marcher shade the box
    wall, so the switch to the loft happens while ``bd`` is still
    outside ``HIT_EPS * scale``.
    """
    if not box:
        return f'{fn}({qn})'
    (x0, y0, z0), (x1, y1, z1) = box
    cx, cy, cz = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0
    hx, hy, hz = (x1 - x0) / 2.0, (y1 - y0) / 2.0, (z1 - z0) / 2.0
    b = f'_ab{tag}'
    bd = f'_ad{tag}'
    ops.append(
        f'    vec3 {b} = abs({qn} - vec3({_g(cx)}, {_g(cy)}, {_g(cz)}))'
        f' - vec3({_g(hx)}, {_g(hy)}, {_g(hz)});')
    ops.append(
        f'    float {bd} = min(max({b}.x, max({b}.y, {b}.z)), 0.0)'
        f' + length(max({b}, 0.0));')
    return (
        f'(({bd} > ({_g(HIT_EPS)} * {scale_lit})) ? ({bd} / {scale_lit}) '
        f': {fn}({qn}))')


def _emit_sector_fold(fn, count, step, axis, skips, w_sectors, r0, r1,
                      scale, ops, nv, current_var, is_cut, compiler,
                      preamble, box=None):
    partial = step * count < 2.0 * math.pi - 1e-5
    # Six digits moves a copy by ~0.1 µm at blade radius and the
    # folded field then sits above the exact placement. Twelve keeps
    # the ray test under the brute-force minimum.
    st = f'{float(step):.12f}'
    tag = nv()[1:]
    ang = f'_ang{tag}'
    kraw = f'_kraw{tag}'
    ops.append('    // loft_pattern sector')
    if box:
        ops.append('    // loft_aabb')
    scale_lit = _g_omit(scale, high=True)
    if partial:
        # ``atan`` lives in (-pi, pi]. A partial sweep that passes pi
        # would map the far copies onto the negative branch and drop
        # them. Shift the cut to the middle of the omitted arc.
        c = (count - 1) * step / 2.0 - math.pi
        raw = _angle_expr(axis)
        ops.append(
            f'    float {ang} = {_g(c)} + mod({raw} - ({_g(c)}), '
            f'{_g(2.0 * math.pi)});')
    else:
        ops.append(f'    float {ang} = {_angle_expr(axis)};')
    ops.append(
        f'    float {kraw} = floor({ang} / {st} + 0.5);')
    terms = []
    for delta, label in ((-1, 'm'), (0, 'z'), (1, 'p')):
        idx = f'_k{label}{tag}'
        if partial:
            ops.append(f'    float {idx} = {kraw} + {float(delta):.1f};')
            valid = (
                f'({idx} >= 0.0 && {idx} <= {float(count - 1):.1f})')
        else:
            ops.append(
                f'    float {idx} = mod({kraw} + {float(delta):.1f}, '
                f'{float(count):.1f});')
            valid = 'true'
        th = f'_th{label}{tag}'
        ca = f'_ca{label}{tag}'
        sa = f'_sa{label}{tag}'
        qn = f'_q{label}{tag}'
        inst = f'_f{label}{tag}'
        ops.append(f'    float {th} = {idx} * {st};')
        ops.append(f'    float {ca} = cos({th});')
        ops.append(f'    float {sa} = sin({th});')
        ops.append(_inverse_var(axis, qn, ca, sa))
        call = _aabb_or_loft(fn, qn, box, scale_lit, f'{label}{tag}', ops)
        if skips:
            cond = ' || '.join(
                f'abs({idx} - {float(s):.1f}) < 0.25' for s in skips)
            if partial:
                call = f'(({valid} && !({cond})) ? {call} : 1e9)'
            else:
                call = f'(({cond}) ? 1e9 : {call})'
        elif partial:
            call = f'({valid} ? {call} : 1e9)'
        ops.append(f'    float {inst} = {call};')
        terms.append(inst)
    f3 = f'_f3{tag}'
    ops.append(
        f'    float {f3} = min({terms[0]}, min({terms[1]}, {terms[2]}));')
    # k−1, k, k+1 already cover every index of a full sweep of three
    # or fewer copies. An omit term there only punches zeros into
    # empty space.
    if not partial and count <= 3:
        return _merge(ops, nv, current_var, f3, is_cut)
    if not getattr(compiler, '_loft_ray', False):
        preamble.append(ray_helper())
        compiler._loft_ray = True
    q = f'_oq{tag}'
    ops.append(f'    vec2 {q} = {_plane_vec(axis)};')
    # Inner radius down, outer radius up: a shorter segment reads a
    # larger distance and the omit term stops being a lower bound.
    r0s, r1s = _g_omit(r0, high=False), _g_omit(r1, high=True)
    phi_pos = f'_php{tag}'
    phi_neg = f'_phn{tag}'
    ops.append('    // loft_omit')
    ops.append(
        f'    float {phi_pos} = ({kraw} + 2.0 - {_g(w_sectors)}) * {st};')
    ops.append(
        f'    float {phi_neg} = ({kraw} - 2.0 + {_g(w_sectors)}) * {st};')
    if partial:
        far_pos = f'_fpp{tag}'
        far_neg = f'_fpn{tag}'
        last = f'{float(count - 1):.1f}'
        ops.append(
            f'    float {far_pos} = ({last} + {_g(w_sectors)}) * {st};')
        ops.append(
            f'    float {far_neg} = (0.0 - {_g(w_sectors)}) * {st};')
        dpos = (
            f'min(loft_ray({q}, {phi_pos}, {r0s}, {r1s}), '
            f'loft_ray({q}, {far_pos}, {r0s}, {r1s}))')
        dneg = (
            f'min(loft_ray({q}, {far_neg}, {r0s}, {r1s}), '
            f'loft_ray({q}, {phi_neg}, {r0s}, {r1s}))')
        dpos = (
            f'(({kraw} + 2.0 <= {last}) ? {dpos} : 1e9)')
        dneg = (
            f'(({kraw} - 2.0 >= 0.0) ? {dneg} : 1e9)')
        omit_expr = f'min({dpos}, {dneg})'
    else:
        omit_expr = (
            f'min(loft_ray({q}, {phi_pos}, {r0s}, {r1s}), '
            f'loft_ray({q}, {phi_neg}, {r0s}, {r1s}))')
    omit = f'_omit{tag}'
    # ``scale`` is the divisor. A smaller literal raises the term, so
    # the pad keeps it from rounding down.
    ops.append(
        f'    float {omit} = ({omit_expr}) / {scale_lit};')
    folded = f'_fold{tag}'
    ops.append(f'    float {folded} = min({f3}, {omit});')
    return _merge(ops, nv, current_var, folded, is_cut)


def _emit_aabb_copies(compiler, fn, count, step, axis, skips, ops, nv,
                      current_var, is_cut, seed_name, origin=(0.0, 0.0, 0.0),
                      direction=None):
    box = compiler._seed_box.get(seed_name)
    ops.append('    // loft_pattern aabb')
    acc = None
    for i in range(count):
        if i in skips:
            continue
        ang = step * i
        ca, sa = math.cos(ang), math.sin(ang)
        qn = f'_qb{nv()[1:]}'
        ops.append(_inverse_var(
            axis, qn, _g(ca), _g(sa), origin=origin, direction=direction))
        inst = nv()
        if box is None:
            ops.append(f'    float {inst} = {fn}({qn});')
        else:
            (x0, y0, z0), (x1, y1, z1) = box
            cx, cy, cz = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0
            hx, hy, hz = (x1 - x0) / 2.0, (y1 - y0) / 2.0, (z1 - z0) / 2.0
            b = f'_bb{inst[1:]}'
            ops.append(
                f'    vec3 {b} = abs({qn} - vec3({_g(cx)}, {_g(cy)}, {_g(cz)}))'
                f' - vec3({_g(hx)}, {_g(hy)}, {_g(hz)});')
            ops.append(
                f'    float {inst} = (max({b}.x, max({b}.y, {b}.z)) > 0.0)'
                f' ? (min(max({b}.x, max({b}.y, {b}.z)), 0.0)'
                f' + length(max({b}, 0.0))) : {fn}({qn});')
        if acc is None:
            acc = inst
        else:
            nxt = nv()
            ops.append(f'    float {nxt} = min({acc}, {inst});')
            acc = nxt
    if acc is None:
        return current_var
    return _merge(ops, nv, current_var, acc, is_cut)


def emit_linear(compiler, pattern, seed, ops, nv, current_var):
    from kenforma.geometry._propagation import linear_pattern_extent
    fn = compiler._seed_fn.get(seed.name)
    if not fn:
        compiler.last_undrawn.append((
            pattern.name, pattern.kind,
            f'{seed.name} ({seed.kind}) has no emitted field'))
        ops.append(f'    // undrawn {pattern.name}')
        return current_var
    params = pattern.params or {}
    n1, n2 = linear_pattern_extent(params)
    dir_map = {
        '+X': (1, 0, 0), '-X': (-1, 0, 0),
        '+Y': (0, 1, 0), '-Y': (0, -1, 0),
        '+Z': (0, 0, 1), '-Z': (0, 0, -1),
    }
    d1 = dir_map.get(params.get('direction', '+X'), (1, 0, 0))
    d2 = dir_map.get(params.get('direction_2') or '+X', (0, 0, 0))
    s1 = float(params.get('spacing_si') or 0.0)
    s2 = float(params.get('spacing_2_si') or 0.0)
    is_cut = seed.name in compiler._seed_cut or bool(params and (
        seed.params or {}).get('hollow'))
    acc = None
    for i in range(n1):
        for j in range(n2):
            if i == 0 and j == 0:
                continue
            ox = d1[0] * s1 * i + d2[0] * s2 * j
            oy = d1[1] * s1 * i + d2[1] * s2 * j
            oz = d1[2] * s1 * i + d2[2] * s2 * j
            inst = nv()
            ops.append(
                f'    float {inst} = {fn}(p - vec3({_g(ox)}, {_g(oy)}, {_g(oz)}));')
            if acc is None:
                acc = inst
            else:
                nxt = nv()
                ops.append(f'    float {nxt} = min({acc}, {inst});')
                acc = nxt
    if acc is None:
        return current_var
    return _merge(ops, nv, current_var, acc, is_cut)


def _merge(ops, nv, current_var, inst, is_cut):
    if current_var == 'NONE':
        if is_cut:
            v = nv()
            ops.append(f'    float {v} = -{inst};')
            return v
        return inst
    merged = nv()
    op = 'sdf_subtract' if is_cut else 'sdf_union'
    ops.append(f'    float {merged} = {op}({current_var}, {inst});')
    return merged


def rotated_loft_aabb(part, pattern, seed):
    """World AABB of a patterned loft, expanded by κ and the march band."""
    plan = analyze(part, seed)
    if isinstance(plan, str):
        return None
    from kenforma.geometry._propagation import (
        circular_pattern_step, linear_pattern_extent,
    )
    margin = plan.kappa + MARCH_BAND_M
    pts = []
    kind = pattern.kind
    if kind == 'pattern_circular':
        count = int((pattern.params or {}).get('count') or 1)
        step = circular_pattern_step(pattern.params or {})
        axis = _axis_name((pattern.params or {}).get('axis'))
        for i in range(max(count, 1)):
            ang = step * i
            ca, sa = math.cos(ang), math.sin(ang)
            for x, y, z in plan.world_points:
                pts.append(_rotate_point(x, y, z, axis, ca, sa))
    else:
        n1, n2 = linear_pattern_extent(pattern.params or {})
        dir_map = {
            '+X': (1, 0, 0), '-X': (-1, 0, 0),
            '+Y': (0, 1, 0), '-Y': (0, -1, 0),
            '+Z': (0, 0, 1), '-Z': (0, 0, -1),
        }
        params = pattern.params or {}
        d1 = dir_map.get(params.get('direction', '+X'), (1, 0, 0))
        d2 = dir_map.get(params.get('direction_2') or '+Y', (0, 0, 0))
        s1 = float(params.get('spacing_si') or 0.0)
        s2 = float(params.get('spacing_2_si') or 0.0)
        for i in range(n1):
            for j in range(n2):
                ox = d1[0] * s1 * i + d2[0] * s2 * j
                oy = d1[1] * s1 * i + d2[1] * s2 * j
                oz = d1[2] * s1 * i + d2[2] * s2 * j
                for x, y, z in plan.world_points:
                    pts.append((x + ox, y + oy, z + oz))
    if not pts:
        return None
    box = _box_from_points(pts, margin)
    return box


def _axis_name(axis_param) -> str:
    from kenforma.export.step import _parse_axis_string
    try:
        x, y, z = _parse_axis_string(axis_param if axis_param is not None else 'Z')
    except (TypeError, ValueError):
        return 'Z'
    ax = max(abs(x), abs(y), abs(z))
    if abs(z) >= ax:
        return 'Z'
    if abs(y) >= ax:
        return 'Y'
    return 'X'


def _rotate_point(x, y, z, axis, ca, sa):
    if axis == 'Y':
        return (ca * x + sa * z, y, -sa * x + ca * z)
    if axis == 'X':
        return (x, ca * y - sa * z, sa * y + ca * z)
    return (ca * x - sa * y, sa * x + ca * y, z)


def loft_world_corners(part, node):
    """Section corners in world, for the compiler AABB."""
    plan = analyze(part, node)
    if isinstance(plan, str):
        return [], 0.0
    return list(plan.world_points), float(plan.kappa)
