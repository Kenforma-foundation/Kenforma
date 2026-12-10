"""Two-guide loft station parameters: vertex union and curve densify.

Issue #3332: stations sit at the union of both rails' vertex parameters
on the shared arc-length t, filled to the existing k/10 minimum and
densified on curved rails until the chord sagitta is under
``_LOFT_GUIDE_SAGITTA_MM`` (5e-4 mm, half the 1e-3 mm postcheck).
Straight on-station rails keep the historical 11 stations. Tests that
want the old uniform-only mesh turn ``_LOFT_UNION_RAIL_VERTICES`` and
``_LOFT_DENSIFY_CURVED_GUIDES`` off (adjacent-band pierce).

``_LOFT_MAX_STATIONS`` (384) keeps required t (k/10 ∪ vertices) and
fills densify into the largest gaps. Leftover extras set
``_loft_stations_truncated`` so a rail-on-skin miss names the cap
instead of a generic off-solid (KR-A 5541821710). ``sample_wire_at_t_mm``
caches the CompCurve and its length per ``id(wire)`` so densify and
the postcheck do not rebuild the adaptor on every t.
"""

from __future__ import annotations

DEFAULT_MAX_STATIONS = 384


def unique_station_ts(ts):
    """Sorted unique t in [0, 1], always including the ends."""
    out = []
    for t in sorted(float(value) for value in ts):
        if t < -1e-15 or t > 1.0 + 1e-15:
            continue
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        if not out or abs(t - out[-1]) > 1e-12:
            out.append(t)
    if not out or out[0] > 1e-12:
        out.insert(0, 0.0)
    if out[-1] < 1.0 - 1e-12:
        out.append(1.0)
    else:
        out[-1] = 1.0
    out[0] = 0.0
    return out


def polyline_arc_length_ts(self, pts):
    """Arc-length fractions of polyline vertices (mm or any unit)."""
    if len(pts) < 2:
        return {0.0, 1.0}
    total = 0.0
    segs = []
    for a, b in zip(pts, pts[1:]):
        dist = self._vec_len(self._vec_sub(b, a))
        segs.append(dist)
        total += dist
    ts = {0.0, 1.0}
    if total < 1e-15:
        return ts
    acc = 0.0
    for dist in segs[:-1]:
        acc += dist
        ts.add(acc / total)
    return ts


def wire_vertex_ts(self, wire):
    """Arc-length fractions of the wire's vertices."""
    pts, _curved = self._wire_polyline_mm(wire)
    return self._polyline_arc_length_ts(pts)


def densify_span_ts(self, wire, t0, t1, depth=0):
    """Split ``[t0, t1]`` while the chord sagitta exceeds the limit."""
    if depth > 16 or (t1 - t0) < 1e-6:
        return set()
    p0 = self._sample_wire_at_t_mm(wire, t0)
    p1 = self._sample_wire_at_t_mm(wire, t1)
    tm = 0.5 * (t0 + t1)
    pm = self._sample_wire_at_t_mm(wire, tm)
    mid = self._vec_scale(self._vec_add(p0, p1), 0.5)
    sag = self._vec_len(self._vec_sub(pm, mid))
    if sag <= self._LOFT_GUIDE_SAGITTA_MM:
        return set()
    return (
        {tm}
        | densify_span_ts(self, wire, t0, tm, depth + 1)
        | densify_span_ts(self, wire, tm, t1, depth + 1)
    )


def densify_curved_wire_ts(self, wire):
    """Extra t values so each chord's sagitta is under the sagitta limit."""
    _pts, curved = self._wire_polyline_mm(wire)
    if not curved:
        return set()
    return densify_span_ts(self, wire, 0.0, 1.0)


def required_station_ts(self, guides):
    """k/10 fill plus rail vertices (no curve densify).

    Main unions vertices onto the 9-station (k/10) set. The
    product 3-station path stays uniform so a knee or arc misses
    the skin and the rail-gap fallback rebuilds at 9 (main).
    """
    count = getattr(self, '_multi_guide_station_count', None)
    n_int = count() if callable(count) else self._LOFT_MULTI_GUIDE_STATIONS
    ts = {i / (n_int + 1) for i in range(n_int + 2)}
    if self._LOFT_UNION_RAIL_VERTICES and int(n_int) >= 9:
        for guide in guides:
            ts.update(self._wire_vertex_ts(guide))
    return unique_station_ts(ts)


def apply_station_cap(required, extra, cap):
    """Keep required t; fill extras into the largest gaps up to ``cap``.

    Returns ``(ts, leftover)``. Raises ``ValueError`` when the
    required set already exceeds ``cap``.
    """
    req = unique_station_ts(required)
    if len(req) > cap:
        raise ValueError(
            f"a two-guide loft needs at most {cap} stations; "
            f"the rails request {len(req)} (issue #3332)."
        )
    extras = []
    for t in extra:
        t = float(t)
        if t <= 1e-12 or t >= 1.0 - 1e-12:
            continue
        if any(abs(t - r) <= 1e-12 for r in req):
            continue
        extras.append(t)
    ts = list(req)
    while extras and len(ts) < cap:
        best_t = None
        best_gap = -1.0
        for a, b in zip(ts, ts[1:]):
            candidates = [t for t in extras if a + 1e-12 < t < b - 1e-12]
            if not candidates:
                continue
            gap = b - a
            if gap < best_gap:
                continue
            mid = 0.5 * (a + b)
            pick = min(candidates, key=lambda value: abs(value - mid))
            best_gap = gap
            best_t = pick
        if best_t is None:
            break
        ts.append(best_t)
        ts.sort()
        extras = [t for t in extras if abs(t - best_t) > 1e-12]
    return unique_station_ts(ts), len(extras)


def capped_station_ts(required, extra, cap):
    """Keep required t; fill extras into the largest gaps up to ``cap``.

    Raises ``ValueError`` when the required set already exceeds ``cap``.
    """
    ts, _leftover = apply_station_cap(required, extra, cap)
    return ts


def two_guide_station_ts(self, guides):
    """Shared t: k/10 fill, plus rail vertices, plus curve densify.

    Straight on-station rails keep the historical 11 stations
    (k/10). An off-station knee or an arc adds those parameters
    so the ruled skin sits on the rail within 1e-3 mm. Densify
    extras fill the largest gaps until ``_LOFT_MAX_STATIONS``.
    Leftover extras set ``_loft_stations_truncated``.
    """
    required = required_station_ts(self, guides)
    extra = set()
    count = getattr(self, '_multi_guide_station_count', None)
    n_int = count() if callable(count) else self._LOFT_MULTI_GUIDE_STATIONS
    if self._LOFT_DENSIFY_CURVED_GUIDES and int(n_int) >= 9:
        for guide in guides:
            extra.update(self._densify_curved_wire_ts(guide))
    cap = getattr(self, '_LOFT_MAX_STATIONS', DEFAULT_MAX_STATIONS)
    ts, leftover = apply_station_cap(required, extra, cap)
    self._loft_stations_truncated = leftover > 0
    return ts


def rail_off_solid_message(name, guide_name, farthest_text, cap=None):
    """Rail-on-skin postcheck sentence. ``cap`` names a truncated densify."""
    base = (
        f"'{name}': guide '{guide_name}' is off the solid "
        f"(max distance {farthest_text} mm, limit 1e-3 mm)"
    )
    if cap is None:
        return f"{base}."
    return (
        f"{base}; station cap {cap} truncated the densify "
        f"(issue #3332)."
    )


def wire_sample_cache_hit(cache, wire):
    """``(curve, length, first)`` or ``None`` if missing or a recycled id.

    The cache is keyed on ``id(wire)`` and stores the wire itself.
    CPython can reuse an id after the wrapper is freed (QA2 A1
    6204928369), so a hit must still be the same object.
    """
    hit = cache.get(id(wire))
    if hit is None or hit[0] is not wire:
        return None
    return hit[1], hit[2], hit[3]


def wire_sample_cache_put(cache, wire, curve, length, first):
    """Store the adaptor and keep ``wire`` alive for the identity check."""
    cache[id(wire)] = (wire, curve, length, first)


def resolve_wire_sample(self, wire, build):
    """Return ``(curve, length, first)`` for ``wire``, building on a miss.

    Two different rails on one evaluator each get their own adaptor.
    A recycled ``id(wire)`` whose stored object is not ``wire`` rebuilds.
    """
    cache = getattr(self, '_loft_wire_sample_cache', None)
    if cache is None:
        cache = {}
        self._loft_wire_sample_cache = cache
    hit = wire_sample_cache_hit(cache, wire)
    if hit is None:
        curve, length, first = build(wire)
        wire_sample_cache_put(cache, wire, curve, length, first)
        return curve, length, first
    return hit


def sample_wire_at_t_mm(self, wire, t):
    """Point at arc-length fraction ``t`` along an open wire.

    Caches ``BRepAdaptor_CompCurve`` and its length per wire so
    densify and the rail-on-skin postcheck do not rebuild the
    adaptor on every call (KR-A 5540457948). The entry holds the
    wire; a recycled ``id(wire)`` misses (QA2 A1 6204928369).
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint

    def _build(_wire):
        curve = BRepAdaptor_CompCurve(_wire)
        length = float(GCPnts_AbscissaPoint.Length(curve))
        first = float(curve.FirstParameter())
        return curve, length, first

    curve, length, first = resolve_wire_sample(self, wire, _build)
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else float(t))
    if length < 1e-15:
        pnt = curve.Value(first)
        return (float(pnt.X()), float(pnt.Y()), float(pnt.Z()))
    finder = GCPnts_AbscissaPoint(curve, t * length, first)
    pnt = curve.Value(float(finder.Parameter()))
    return (float(pnt.X()), float(pnt.Y()), float(pnt.Z()))


def skin_edge_compound(shape):
    """Compound of the shape's edges (rail-on-skin, not face interiors).

    An inward rail that lies on a planar side face is distance 0 to
    the shell and nonzero to the edge chain (KR-A 5540457948).
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    edges = TopExp_Explorer(shape, TopAbs_EDGE)
    n = 0
    while edges.More():
        builder.Add(compound, edges.Current())
        n += 1
        edges.Next()
    return compound if n else shape
