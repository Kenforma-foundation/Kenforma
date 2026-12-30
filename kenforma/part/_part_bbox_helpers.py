"""Analytical feature bounding-box evaluator extracted from Part.feature_bbox_si."""

from __future__ import annotations

import contextlib
import contextvars
import math
from typing import Optional

from kenforma.part._part_models import FeatureNode
from kenforma.sketch import SketchPlane

_BOUNDED_FEATURE_KINDS = frozenset({
    'subd_hull', 'extrude', 'cut_extrude', 'sweep', 'revolve',
    'loft', 'boundary', 'pattern_circular', 'pattern_linear',
    'mirror', 'import_step', 'import_iges',
})
_MISSING = object()
_BBOX_MEMO: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    '_kenforma_feature_bbox_memo', default=None,
)


@contextlib.contextmanager
def feature_bbox_memo_scope(part):
    """Memoize per-feature bboxes, sketch lookup, and plane frames for ``part``."""
    cur = _BBOX_MEMO.get()
    if cur is not None and cur['part_id'] == id(part):
        yield cur
        return
    memo = {'part_id': id(part), 'sk_lookup': None, 'bboxes': {}, 'frames': {}}
    token = _BBOX_MEMO.set(memo)
    try:
        yield memo
    finally:
        _BBOX_MEMO.reset(token)


def _get_sketch_lookup(part, memo: Optional[dict]) -> dict:
    """Return ``sketch_name -> (sketch, plane_obj)`` with O(1) append updates."""
    if memo is not None and memo['sk_lookup'] is not None:
        return memo['sk_lookup']
    from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS
    features = getattr(part, '_features', None) or ()
    n = len(features)
    cached = getattr(part, '_cached_bbox_sketch_lookup', None)
    sk_lookup = None
    if cached is not None and cached[0] == id(features):
        prev_len, prev_first, prev_last, prev_map = (
            cached[1], cached[2], cached[3], cached[4],
        )
        if n == prev_len and (
            n == 0 or (features[0] is prev_first and features[-1] is prev_last)
        ):
            sk_lookup = prev_map
        elif n > prev_len and (
            prev_len == 0
            or (features[0] is prev_first and features[prev_len - 1] is prev_last)
        ):
            for f in features[prev_len:]:
                if f.kind in PROFILE_SKETCH_KINDS:
                    sk_obj = f.params.get('sketch')
                    pl_obj = f.params.get('plane_obj')
                    if sk_obj is not None:
                        prev_map[sk_obj.name] = (sk_obj, pl_obj)
                    prev_map[f.name] = (sk_obj, pl_obj)
            sk_lookup = prev_map
            try:
                part._cached_bbox_sketch_lookup = (
                    id(features), n, features[0], features[-1], sk_lookup,
                )
            except AttributeError:
                pass
    if sk_lookup is None:
        sk_lookup = {}
        for f in features:
            if f.kind in PROFILE_SKETCH_KINDS:
                sk_obj = f.params.get('sketch')
                pl_obj = f.params.get('plane_obj')
                if sk_obj is not None:
                    sk_lookup[sk_obj.name] = (sk_obj, pl_obj)
                sk_lookup[f.name] = (sk_obj, pl_obj)
        try:
            part._cached_bbox_sketch_lookup = (
                id(features), n,
                features[0] if n else None, features[-1] if n else None,
                sk_lookup,
            )
        except AttributeError:
            pass
    if memo is not None:
        memo['sk_lookup'] = sk_lookup
    return sk_lookup

def compute_feature_bbox_si(
    self,
    feature: 'FeatureNode',
    *,
    include_subtractive: bool = True,
) -> Optional[tuple[tuple[float, float, float],
                     tuple[float, float, float]]]:
    """
    Compute an approximate AABB in SI metres for a single feature.

    Parameters
    ----------
    feature
        The FeatureNode to bound.
    include_subtractive
        When True (default), returns the bbox of a cut feature as if
        it were additive — i.e. the volume the cut would occupy.
        This is what build-order analysis needs: "where does this cut
        sweep through, and is something later refilling that region?"
        When False (the bbox_si() use case), subtractive features
        return None — they don't grow the part bbox.

    Returns
    -------
    ((min_x, min_y, min_z), (max_x, max_y, max_z)) or None
        Returns None for sketches, patterns/mirrors (not yet expanded),
        and features whose source sketch can't be resolved.

    Notes
    -----
    Sketch resolution uses the part's full feature list — even
    suppressed sketches participate so this method works for
    rollback / suppression analysis.

    A sweep with ``params['spine']`` follows that open path
    (line, line chain, polyline, or arc) in world space and
    grows by the tube radius. Without a spine it stays the
    straight +Z frustum at the origin.
    """
    kind = getattr(feature, 'kind', None)
    if kind not in _BOUNDED_FEATURE_KINDS:
        return None
    if kind == 'subd_hull':
        return (getattr(feature, 'params', None) or {}).get('bbox_si')

    cur_memo = _BBOX_MEMO.get()
    active_memo = (
        cur_memo if (cur_memo is not None and cur_memo['part_id'] == id(self))
        else None
    )
    if active_memo is not None:
        mkey = (id(feature), bool(include_subtractive))
        hit = active_memo['bboxes'].get(mkey, _MISSING)
        if hit is not _MISSING:
            return hit

    result = _compute_feature_bbox_uncached(
        self, feature, include_subtractive=include_subtractive, memo=active_memo,
    )
    if active_memo is not None:
        active_memo['bboxes'][mkey] = result
    return result


def _compute_feature_bbox_uncached(
    self,
    feature: 'FeatureNode',
    *,
    include_subtractive: bool = True,
    memo: Optional[dict] = None,
) -> Optional[tuple[tuple[float, float, float],
                     tuple[float, float, float]]]:
    sk_lookup = None

    def _resolve_sketch(ref):
        nonlocal sk_lookup
        if ref is None: return None, None
        if isinstance(ref, str):
            if sk_lookup is None:
                sk_lookup = _get_sketch_lookup(self, memo)
            return sk_lookup.get(ref, (None, None))
        return ref, None

    frames = memo['frames'] if memo is not None else {}

    def _frame_for(plane_obj):
        if plane_obj is None:
            return None
        pid = id(plane_obj)
        frame = frames.get(pid, _MISSING)
        if frame is _MISSING:
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            frame = sketch_plane_frame(plane_obj)
            frames[pid] = frame
        return frame

    def _project(plane_obj, x, y):
        frame = _frame_for(plane_obj)
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (o[0] + x * ax[0] + y * ay[0],
                    o[1] + x * ax[1] + y * ay[1],
                    o[2] + x * ax[2] + y * ay[2])
        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ: return (x, offset, y)
        if plane == SketchPlane.YZ: return (offset, x, y)
        return (x, y, offset)

    def _normal(plane_obj):
        frame = _frame_for(plane_obj)
        if frame is not None:
            return frame.normal
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ: return (0.0, 1.0, 0.0)
        if plane == SketchPlane.YZ: return (1.0, 0.0, 0.0)
        return (0.0, 0.0, 1.0)

    def _profile_xy_extents(sk):
        xs, ys = [], []
        for pl in getattr(sk, '_polylines', {}).values():
            xmin, ymin, xmax, ymax = pl.bounding_box_si()
            xs += [xmin, xmax]; ys += [ymin, ymax]
        for c in getattr(sk, '_circles', {}).values():
            xs += [c.center.x - c.radius, c.center.x + c.radius]
            ys += [c.center.y - c.radius, c.center.y + c.radius]
        for arc in getattr(sk, '_arcs', {}).values():
            xs += [arc.center.x - arc.radius, arc.center.x + arc.radius]
            ys += [arc.center.y - arc.radius, arc.center.y + arc.radius]
        if not xs:
            for pt in getattr(sk, '_points', {}).values():
                if pt.name == 'origin':
                    continue
                xs.append(pt.x); ys.append(pt.y)
        return xs, ys

    def _spine_xy_stations(sk):
        """Open-path stations in sketch XY — line, polyline, arc.

        Same entities ``Part._require_path`` accepts and the
        STEP / viewport sweep already follow. An arc includes
        its endpoints plus any axis-aligned extrema that sit
        on the wedge, so a 180° U-bend grows in the bulge
        direction instead of collapsing to the two ends.
        """
        pts = []
        for pl in getattr(sk, '_polylines', {}).values():
            pts.extend((float(x), float(y)) for x, y in pl.points_si)
        for ln in getattr(sk, '_lines', {}).values():
            pts.append((float(ln.start.x), float(ln.start.y)))
            pts.append((float(ln.end.x), float(ln.end.y)))
        two_pi = 2.0 * math.pi
        for arc in getattr(sk, '_arcs', {}).values():
            cx = float(arc.center.x)
            cy = float(arc.center.y)
            radius = float(arc.radius)
            start = float(arc.start_angle)
            sweep = float(arc.sweep_angle)
            for t in (0.0, 1.0):
                ang = start + t * sweep
                pts.append((cx + radius * math.cos(ang),
                            cy + radius * math.sin(ang)))
            if abs(sweep) < 1e-12:
                continue
            for k in range(4):
                theta = 0.25 * two_pi * k
                rel = (theta - start) % two_pi
                on_ccw = sweep > 0.0 and rel <= sweep + 1e-9
                on_cw = sweep < 0.0 and (
                    (start - theta) % two_pi) <= abs(sweep) + 1e-9
                if on_ccw or on_cw:
                    pts.append((cx + radius * math.cos(theta),
                                cy + radius * math.sin(theta)))
        return pts

    kind = feature.kind
    params = feature.params or {}

    # ── Per-kind logic — same math as the previous bbox_si() body ────────
    BIG = 1e18
    lo = [ BIG,  BIG,  BIG]
    hi = [-BIG, -BIG, -BIG]
    def _add(pt):
        for i in range(3):
            if pt[i] < lo[i]: lo[i] = pt[i]
            if pt[i] > hi[i]: hi[i] = pt[i]

    is_hollow = bool(params.get('hollow', False))

    if kind == 'extrude' or (kind == 'cut_extrude'):
        if kind == 'cut_extrude' and not include_subtractive:
            return None
        sk, plane_obj = _resolve_sketch(params.get('sketch'))
        if sk is None: return None
        depth = float(params.get('depth_si') or 0.0)
        nx, ny, nz = _normal(plane_obj)
        # cut_extrude may have a direction kwarg flipping the normal
        direction = params.get('direction', None)
        if getattr(plane_obj, 'placement', None):
            # Same dots as the SDF / STEP prism: '-Y' on a 30°
            # datum is +n when -Y · n̂ > 0.5. The leading-minus
            # flip framed the opposite half-space, so iso Fit
            # clipped 4 of 8 tilted-pad corners.
            from kenforma.geometry._propagation import _prism_sign
            sign = _prism_sign(direction, (nx, ny, nz))
            if sign is None:
                sign = 1.0
            nx, ny, nz = nx * sign, ny * sign, nz * sign
        elif direction == '-Z' or direction == '-X' or direction == '-Y':
            nx, ny, nz = -nx, -ny, -nz
        symmetric = bool(params.get('symmetric', False))
        from kenforma.geometry._propagation import two_sided_depths_si
        two_sided = two_sided_depths_si(params)
        xs, ys = _profile_xy_extents(sk)
        if not xs: return None
        for x in (min(xs), max(xs)):
            for y in (min(ys), max(ys)):
                p0 = _project(plane_obj, x, y)
                if two_sided is not None:
                    d1, d2 = two_sided
                    # [−d2, +d1] along the signed sketch normal.
                    pm = (p0[0] - nx * d2,
                          p0[1] - ny * d2,
                          p0[2] - nz * d2)
                    pp = (p0[0] + nx * d1,
                          p0[1] + ny * d1,
                          p0[2] + nz * d1)
                    _add(pm); _add(pp)
                elif symmetric:
                    # spans ±depth/2 from plane
                    pm = (p0[0] - nx * depth / 2,
                          p0[1] - ny * depth / 2,
                          p0[2] - nz * depth / 2)
                    pp = (p0[0] + nx * depth / 2,
                          p0[1] + ny * depth / 2,
                          p0[2] + nz * depth / 2)
                    _add(pm); _add(pp)
                else:
                    p1 = (p0[0] + nx * depth,
                          p0[1] + ny * depth,
                          p0[2] + nz * depth)
                    _add(p0); _add(p1)

    elif kind == 'sweep':
        if is_hollow and not include_subtractive:
            return None
        r1 = float(params.get('r_start') or 0.0)
        r2 = float(params.get('r_end')   or 0.0)
        rmax = max(r1, r2)
        spine_ref = params.get('spine')
        if spine_ref:
            # Same geometry the STEP pipe / viewport seed follow:
            # stations on the open path, expanded by the tube
            # radius. A missing spine sketch is not the origin
            # +Z frustum — that box is a lie for a bent pipe.
            sk, plane_obj = _resolve_sketch(spine_ref)
            if sk is None:
                return None
            stations = _spine_xy_stations(sk)
            if not stations:
                return None
            for x, y in stations:
                p = _project(plane_obj, x, y)
                _add((p[0] - rmax, p[1] - rmax, p[2] - rmax))
                _add((p[0] + rmax, p[1] + rmax, p[2] + rmax))
        else:
            length = float(params.get('length_si') or 0.0)
            z0 = float(params.get('z_offset') or 0.0)
            _add((-rmax, -rmax, z0))
            _add(( rmax,  rmax, z0 + length))

    elif kind == 'revolve':
        if is_hollow and not include_subtractive:
            return None
        sk, plane_obj = _resolve_sketch(params.get('sketch'))
        if sk is None: return None
        axis_pt = params.get('axis_point') or [0.0, 0.0, 0.0]
        axis_dir = params.get('axis_dir') or [0.0, 0.0, 1.0]
        ap = (float(axis_pt[0]), float(axis_pt[1]), float(axis_pt[2]))
        ad_raw = (float(axis_dir[0]), float(axis_dir[1]), float(axis_dir[2]))
        ad_n = math.sqrt(sum(c*c for c in ad_raw)) or 1.0
        ad = (ad_raw[0]/ad_n, ad_raw[1]/ad_n, ad_raw[2]/ad_n)

        xs, ys = _profile_xy_extents(sk)
        if not xs: return None
        rmax_disk = 0.0
        axial_lo, axial_hi = float('inf'), float('-inf')
        for x in (min(xs), max(xs)):
            for y in (min(ys), max(ys)):
                p = _project(plane_obj, x, y)
                v = (p[0] - ap[0], p[1] - ap[1], p[2] - ap[2])
                s = v[0]*ad[0] + v[1]*ad[1] + v[2]*ad[2]
                perp = (v[0] - s*ad[0], v[1] - s*ad[1], v[2] - s*ad[2])
                r = math.sqrt(perp[0]**2 + perp[1]**2 + perp[2]**2)
                if r > rmax_disk: rmax_disk = r
                if s < axial_lo:  axial_lo = s
                if s > axial_hi:  axial_hi = s
        for sign_a in (axial_lo, axial_hi):
            centre = (ap[0] + sign_a*ad[0],
                      ap[1] + sign_a*ad[1],
                      ap[2] + sign_a*ad[2])
            for i in range(3):
                ext = rmax_disk * math.sqrt(max(0.0, 1.0 - ad[i]**2))
                if centre[i] - ext < lo[i]: lo[i] = centre[i] - ext
                if centre[i] + ext > hi[i]: hi[i] = centre[i] + ext

    elif kind == 'loft':
        # Union of the section profiles in world space. A ruled
        # two-section loft's AABB is exactly that union; a smooth
        # three-section loft can bulge, so this is the same
        # "good enough for framing" bound the other kinds use.
        # Offset / eccentric circles show up here: the box grows
        # in the offset direction instead of staying the
        # concentric frustum. A hollow loft (cut_loft) is a
        # subtractive seed — skip it unless the caller asked
        # for cuts, the same way hollow revolve / sweep do.
        if is_hollow and not include_subtractive:
            return None
        names = list(params.get('sketches') or [])
        if len(names) < 2:
            return None
        for sketch_name in names:
            sk, plane_obj = _resolve_sketch(sketch_name)
            if sk is None:
                return None
            xs, ys = _profile_xy_extents(sk)
            if not xs:
                return None
            for x in (min(xs), max(xs)):
                for y in (min(ys), max(ys)):
                    _add(_project(plane_obj, x, y))

    elif kind == 'boundary':
        # Same framing bound as loft: union of the direction-1
        # profiles in world space. Direction-2 guides can bulge
        # the skin, so this is "good enough for framing".
        names = list(params.get('dir1') or [])
        if len(names) < 2:
            return None
        for sketch_name in names:
            sk, plane_obj = _resolve_sketch(sketch_name)
            if sk is None:
                return None
            xs, ys = _profile_xy_extents(sk)
            if not xs:
                return None
            for x in (min(xs), max(xs)):
                for y in (min(ys), max(ys)):
                    _add(_project(plane_obj, x, y))

    elif kind in ('pattern_circular', 'pattern_linear'):
        seed = self._feature_index.get(params.get('feature'))
        if seed is not None and seed.kind == 'loft':
            from kenforma.ui.gl.loft_sdf import rotated_loft_aabb
            box = rotated_loft_aabb(self, feature, seed)
            if box is not None:
                return box
        if seed is not None and seed is not feature:
            seed_box = self.feature_bbox_si(seed, include_subtractive=include_subtractive)
            if seed_box is not None:
                return _expand_pattern_aabb(kind, params, seed_box)

    elif kind == 'mirror':
        seed = self._feature_index.get(params.get('feature'))
        if seed is not None and seed is not feature:
            seed_box = self.feature_bbox_si(seed, include_subtractive=include_subtractive)
            if seed_box is not None:
                return _expand_mirror_aabb(params, seed_box)

    elif kind == 'import_step':
        from kenforma.geometry.step_import import imported_node_bbox_si
        return imported_node_bbox_si(self, feature)

    elif kind == 'import_iges':
        from kenforma.geometry.iges_import import imported_iges_node_bbox_si
        return imported_iges_node_bbox_si(self, feature)

    else:
        # sketch, union/difference/intersection, etc.
        # These either have no spatial footprint of their own or
        # reference another feature whose bbox is already captured.
        return None

    if lo[0] > hi[0]:
        return None
    return ((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))


def _aabb_corners(box: tuple[tuple[float, float, float], tuple[float, float, float]]):
    (lx, ly, lz), (hx, hy, hz) = box
    return [
        (x, y, z)
        for x in (lx, hx)
        for y in (ly, hy)
        for z in (lz, hz)
    ]


def _parse_pattern_axis(params: dict) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    origin = tuple(float(c) for c in (params.get('axis_point') or (0.0, 0.0, 0.0)))
    raw_dir = params.get('axis_dir')
    if raw_dir is not None:
        dx, dy, dz = (float(raw_dir[0]), float(raw_dir[1]), float(raw_dir[2]))
    else:
        tok = str(params.get('axis') or 'Z').strip().upper()
        table = {
            'X': (1.0, 0.0, 0.0), '+X': (1.0, 0.0, 0.0), '-X': (-1.0, 0.0, 0.0),
            'Y': (0.0, 1.0, 0.0), '+Y': (0.0, 1.0, 0.0), '-Y': (0.0, -1.0, 0.0),
            'Z': (0.0, 0.0, 1.0), '+Z': (0.0, 0.0, 1.0), '-Z': (0.0, 0.0, -1.0),
        }
        dx, dy, dz = table.get(tok, (0.0, 0.0, 1.0))
    n = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    return origin, (dx / n, dy / n, dz / n)


def _rodrigues_point(pt, origin, axis_u, ang: float):
    vx, vy, vz = pt[0] - origin[0], pt[1] - origin[1], pt[2] - origin[2]
    kx, ky, kz = axis_u
    ca, sa = math.cos(ang), math.sin(ang)
    dot = kx * vx + ky * vy + kz * vz
    cx, cy, cz = ky * vz - kz * vy, kz * vx - kx * vz, kx * vy - ky * vx
    one_m = 1.0 - ca
    return (
        origin[0] + vx * ca + cx * sa + kx * dot * one_m,
        origin[1] + vy * ca + cy * sa + ky * dot * one_m,
        origin[2] + vz * ca + cz * sa + kz * dot * one_m,
    )


def _expand_pattern_aabb(kind: str, params: dict, seed_box):
    from kenforma.geometry._propagation import (
        circular_pattern_skips, circular_pattern_step, linear_pattern_extent,
    )
    corners = _aabb_corners(seed_box)
    lo = [seed_box[0][0], seed_box[0][1], seed_box[0][2]]
    hi = [seed_box[1][0], seed_box[1][1], seed_box[1][2]]

    def _grow(p):
        for idx in range(3):
            if p[idx] < lo[idx]: lo[idx] = p[idx]
            if p[idx] > hi[idx]: hi[idx] = p[idx]

    if kind == 'pattern_circular':
        count = max(int(params.get('count') or 1), 1)
        step = circular_pattern_step(params)
        skips = set(circular_pattern_skips(params))
        origin, axis_u = _parse_pattern_axis(params)
        for i in range(1, count):
            if i in skips:
                continue
            ang = step * i
            for pt in corners:
                _grow(_rodrigues_point(pt, origin, axis_u, ang))
    else:
        n1, n2 = linear_pattern_extent(params)
        dirs = {
            '+X': (1, 0, 0), '-X': (-1, 0, 0), '+Y': (0, 1, 0),
            '-Y': (0, -1, 0), '+Z': (0, 0, 1), '-Z': (0, 0, -1),
        }
        d1 = dirs.get(params.get('direction', '+X'), (1, 0, 0))
        d2 = dirs.get(params.get('direction_2') or '+Y', (0, 0, 0))
        s1 = float(params.get('spacing_si') or 0.0)
        s2 = float(params.get('spacing_2_si') or 0.0)
        for i in (0, max(n1 - 1, 0)):
            for j in (0, max(n2 - 1, 0)):
                ox, oy, oz = d1[0] * s1 * i + d2[0] * s2 * j, d1[1] * s1 * i + d2[1] * s2 * j, d1[2] * s1 * i + d2[2] * s2 * j
                for pt in corners:
                    _grow((pt[0] + ox, pt[1] + oy, pt[2] + oz))
    return ((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))


def _expand_mirror_aabb(params: dict, seed_box):
    origin = params.get('plane_origin_si')
    normal = params.get('plane_normal')
    if origin is not None and normal is not None:
        ox, oy, oz = float(origin[0]), float(origin[1]), float(origin[2])
        nx, ny, nz = float(normal[0]), float(normal[1]), float(normal[2])
    else:
        kind = str(params.get('plane_kind') or 'XZ').upper()
        n_map = {'XY': (0.0, 0.0, 1.0), 'XZ': (0.0, 1.0, 0.0), 'YZ': (1.0, 0.0, 0.0)}
        nx, ny, nz = n_map.get(kind, (0.0, 1.0, 0.0))
        off = float(params.get('plane_offset_si') or 0.0)
        ox, oy, oz = nx * off, ny * off, nz * off
    n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    nx, ny, nz = nx / n, ny / n, nz / n
    lo = [seed_box[0][0], seed_box[0][1], seed_box[0][2]]
    hi = [seed_box[1][0], seed_box[1][1], seed_box[1][2]]
    for pt in _aabb_corners(seed_box):
        d = 2.0 * ((pt[0] - ox) * nx + (pt[1] - oy) * ny + (pt[2] - oz) * nz)
        mp = (pt[0] - d * nx, pt[1] - d * ny, pt[2] - d * nz)
        for idx in range(3):
            if mp[idx] < lo[idx]: lo[idx] = mp[idx]
            if mp[idx] > hi[idx]: hi[idx] = mp[idx]
    return ((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))
