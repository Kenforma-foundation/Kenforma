"""
kenforma.routing.router
=======================
Pure-Python 3D centerline router for rigid pipe runs (pipe-routing M4,
first slice).

``route_line(start_si, start_dir, end_si, end_dir, radius_si=...)``
finds an orthogonal centerline from one port to another around
axis-aligned obstacle boxes. It is a direction-aware A* over straight
legs: every leg runs along a world axis, each direction change costs
``bend_cost_si`` on top of the length, and every leg is long enough for
:func:`kenforma.routing.weldment.fillet_route` to fit its bends (a
90-degree bend uses ``radius_si`` of each leg it joins). The result's
``points_si`` goes straight into ``Part.pipe_run`` (as lengths) or
``fillet_route``.

Ports and directions:

- ``start_dir`` is the start port's outward normal; the run leaves
  ``start_si`` along it for at least ``stub_si + radius_si`` before its
  first bend.
- ``end_dir`` is the end port's outward normal; the run arrives at
  ``end_si`` travelling along ``-end_dir``, with the same straight
  length before the port.
- Both must be world axes (+-X, +-Y, +-Z). Nothing here imports OCC.

Obstacles are ``((xmin, ymin, zmin), (xmax, ymax, zmax))`` boxes in
metres. Each is grown by ``clearance_si`` on every side (pass the pipe
OD / 2 plus any gap). A leg may run along a grown box's face but not
through its inside. A zero-thickness box (span on any axis at most
2 nm) is refused. A box that contains a port (its own equipment) is
ignored only along the stub from the port to the nearest face in the
leave or arrive direction — the clearance halo of an on-face port.
A first or last leg that would exit through a farther face is blocked;
the rest of the box stays an obstacle for every leg. Each bend's arc
stays in the square between its two tangent points, and that square
must also clear every grown box, so the filleted centerline clears
them too. The pipe wall is not modelled beyond ``clearance_si``; the
exact B-rep check of the built pipe (``Assembly.clashes`` /
``Assembly.clearances``) stays the judge.

Several lines: ``route_lines(lines, ...)`` routes :class:`LineSpec`
lines one after another, largest ``od_si`` first (then highest
``priority``, then input order). Each line sees the obstacles grown by
its own ``od_si / 2 + gap_si``, plus every line routed before it as
boxes that follow its filleted centerline: one per leg between its
tangent points and two per bend covering the quarter-circle arc, each
grown by that pipe's ``od_si / 2`` (a later pipe may pass inside an
earlier bend's corner square, outside its arc). Until a line is routed,
its two port stubs (from each port out to ``stub_si + radius_si`` along
its direction, grown by its ``od_si / 2``) are obstacles for the others,
so no earlier pipe runs over a later line's port; ports already inside
another line's grown stub are refused up front with code ``'point'``. If
a line finds no route, it is moved to the front and the whole set is
routed once more; if that fails too, the line's input index is named in
the ``RouteError``. Results come back in input order.
"""

from __future__ import annotations

import bisect
import heapq
import itertools
import math
from typing import NamedTuple

from kenforma.routing.weldment import RouteError

__all__ = ['LineSpec', 'RouteSpec', 'route_line', 'route_lines']

_AXES = (
    (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
    (0.0, 1.0, 0.0), (0.0, -1.0, 0.0),
    (0.0, 0.0, 1.0), (0.0, 0.0, -1.0),
)
# After travelling along axis a, the next leg is one of these four dirs.
_PERP = tuple(tuple(d for d in range(6) if d // 2 != a) for a in range(3))
_DIR_TOL = 1e-9
_TOL_SI = 1e-9          # 1 nm: lattice merge and inside/outside tolerance
_LATTICE_MAX = 400      # per axis
_ZERO_SPAN = 2.0 * _TOL_SI


class LineSpec(NamedTuple):
    """One line for :func:`route_lines`, SI metres.

    Ports and ``radius_si`` are as for :func:`route_line`. ``od_si`` is
    the pipe outside diameter. Lines with a larger ``od_si`` route
    first; ``priority`` (higher first) breaks ties.
    """

    start_si: tuple
    start_dir: tuple
    end_si: tuple
    end_dir: tuple
    radius_si: float
    od_si: float
    priority: float = 0.0


class RouteSpec(NamedTuple):
    """A routed centerline, SI metres.

    ``points_si`` are the waypoints (ports first and last, one per
    bend between). ``radius_si`` is the bend radius the legs were
    sized for. ``length_si`` is the waypoint polyline length (before
    filleting) and ``bends`` the number of direction changes.
    """

    points_si: tuple
    radius_si: float
    length_si: float
    bends: int


def _axis_index(direction, what):
    vec = tuple(float(c) for c in direction)
    if len(vec) != 3 or not all(math.isfinite(c) for c in vec):
        raise RouteError(
            f'route_line: {what} must be an (x, y, z) world axis, '
            f'got {direction!r}.', code='port_dir')
    for index, axis in enumerate(_AXES):
        if all(abs(a - b) <= _DIR_TOL for a, b in zip(vec, axis)):
            return index
    raise RouteError(
        f'route_line: {what} must be a world axis (+-X, +-Y or +-Z); '
        f'got {direction!r}. Only orthogonal runs are routed.',
        code='port_dir')


def _point(value, what):
    pt = tuple(float(c) for c in value)
    if len(pt) != 3 or not all(math.isfinite(c) for c in pt):
        raise RouteError(
            f'route_line: {what} must be a finite (x, y, z) in metres, '
            f'got {value!r}.', code='point')
    return pt


def _length(value, what, *, positive):
    num = float(value)
    if not math.isfinite(num) or num < 0.0 or (positive and num == 0.0):
        bound = '> 0' if positive else '>= 0'
        raise RouteError(
            f'route_line: {what} must be {bound} metres, got {value!r}.',
            code='radius' if what == 'radius_si' else 'length')
    return num


def _boxes(obstacles_si, grow):
    out = []
    for index, box in enumerate(obstacles_si):
        try:
            lo, hi = box
            lo = tuple(float(c) for c in lo)
            hi = tuple(float(c) for c in hi)
        except (TypeError, ValueError):
            raise RouteError(
                f'route_line: obstacle {index} must be ((xmin, ymin, zmin), '
                f'(xmax, ymax, zmax)), got {box!r}.', code='obstacle')
        if len(lo) != 3 or len(hi) != 3 or any(
                not (a <= b) for a, b in zip(lo, hi)):
            raise RouteError(
                f'route_line: obstacle {index} needs min <= max on every '
                f'axis, got {box!r}.', code='obstacle')
        # A span written as 2 nm can subtract to a hair over 2e-9 away from
        # 0 (0.5 + 2e-9 - 0.5); allow two ulps of the coordinates (#4587 N2).
        if any(hi[k] - lo[k] <= _ZERO_SPAN + 2.0 * math.ulp(
                max(abs(lo[k]), abs(hi[k]))) for k in range(3)):
            raise RouteError(
                f'route_line: obstacle {index} is zero-thickness on an '
                f'axis, got {box!r}.', code='obstacle')
        out.append((tuple(a - grow for a in lo), tuple(b + grow for b in hi)))
    return out


def _inside(point, box):
    lo, hi = box
    return (lo[0] + _TOL_SI < point[0] < hi[0] - _TOL_SI
            and lo[1] + _TOL_SI < point[1] < hi[1] - _TOL_SI
            and lo[2] + _TOL_SI < point[2] < hi[2] - _TOL_SI)


def _inside_mask(axes, boxes):
    """Flat (i, j, k) mask of lattice nodes strictly inside any box.

    Same cells as testing every node with :func:`_inside`: per box, the
    indices strictly inside it on each axis (bisect on the sorted planes),
    filled one z-run at a time instead of an n0*n1*n2*boxes Python loop.
    """
    xs, ys, zs = axes
    n1, n2 = len(ys), len(zs)
    mask = bytearray(len(xs) * n1 * n2)
    for blo, bhi in boxes:
        spans = []
        for k, coords in enumerate(axes):
            a = bisect.bisect_right(coords, blo[k] + _TOL_SI)
            b = bisect.bisect_left(coords, bhi[k] - _TOL_SI)
            if a >= b:
                break
            spans.append((a, b))
        else:
            (i_a, i_b), (j_a, j_b), (k_a, k_b) = spans
            run = b'\x01' * (k_b - k_a)
            for i in range(i_a, i_b):
                for j in range(j_a, j_b):
                    base = (i * n1 + j) * n2
                    mask[base + k_a:base + k_b] = run
    return mask


def _merge(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > _TOL_SI:
            out.append(v)
    return out


def _sign_match(pos, goal, d):
    axis = d // 2
    delta = goal[axis] - pos[axis]
    if abs(delta) <= _TOL_SI:
        return False
    return (delta > 0.0) == (d % 2 == 0)


def _colinear(pos, goal, d):
    axis = d // 2
    if abs(pos[(axis + 1) % 3] - goal[(axis + 1) % 3]) > _TOL_SI:
        return False
    if abs(pos[(axis + 2) % 3] - goal[(axis + 2) % 3]) > _TOL_SI:
        return False
    return _sign_match(pos, goal, d)


def _two_axis(pos, goal, d_first, d_last):
    a0, a1 = d_first // 2, d_last // 2
    if a0 == a1:
        return False
    third = 3 - a0 - a1
    if abs(pos[third] - goal[third]) > _TOL_SI:
        return False
    return _sign_match(pos, goal, d_first) and _sign_match(pos, goal, d_last)


def _paid_bends(pos, d_in, goal, d_arr, d_start):
    """Admissible lower bound on remaining paid (non-first) bends."""
    at = (abs(pos[0] - goal[0]) <= _TOL_SI
          and abs(pos[1] - goal[1]) <= _TOL_SI
          and abs(pos[2] - goal[2]) <= _TOL_SI)
    if d_in is None:
        if d_start == d_arr and _colinear(pos, goal, d_start):
            return 0
        if at:
            return 3
        if (d_arr // 2 != d_start // 2
                and _two_axis(pos, goal, d_start, d_arr)):
            return 1
        return 2
    if at and d_in == d_arr:
        return 0
    if d_arr // 2 != d_in // 2 and _colinear(pos, goal, d_arr):
        return 1
    a_in = d_in // 2
    for d in _PERP[a_in]:
        if _two_axis(pos, goal, d, d_arr):
            return 2
    return 3


def _socket(port, box, axis, sign):
    """Ignore interval on ``axis`` from an on-face port to the exit face.

    None if the port is not inside ``box``, or if leaving along
    ``sign`` would punch through a farther face than the nearest one.
    """
    if not _inside(port, box):
        return None
    lo, hi = box
    if sign > 0:
        exit_c = hi[axis]
        exit_d = hi[axis] - port[axis]
    else:
        exit_c = lo[axis]
        exit_d = port[axis] - lo[axis]
    near = min(min(port[k] - lo[k], hi[k] - port[k]) for k in range(3))
    if exit_d > near + _TOL_SI:
        return None
    a, b = port[axis], exit_c
    return (a, b) if a <= b else (b, a)


def _overlap_blocked(lo_u, hi_u, blo, bhi, exempts):
    ov_lo = lo_u if lo_u > blo else blo
    ov_hi = hi_u if hi_u < bhi else bhi
    if ov_hi - ov_lo <= _TOL_SI:
        return False
    leftover = [(ov_lo, ov_hi)]
    for elo, ehi in exempts:
        nxt = []
        for a, b in leftover:
            if b <= elo + _TOL_SI or a >= ehi - _TOL_SI:
                nxt.append((a, b))
                continue
            if a < elo - _TOL_SI:
                nxt.append((a, elo))
            if b > ehi + _TOL_SI:
                nxt.append((ehi, b))
        leftover = nxt
        if not leftover:
            return False
    return any(b - a > _TOL_SI for a, b in leftover)


def route_line(start_si, start_dir, end_si, end_dir, *, radius_si,
               obstacles_si=(), clearance_si=0.0, stub_si=0.0,
               bend_cost_si=None, step_si=None, max_states=60_000):
    """Orthogonal centerline from ``start_si`` to ``end_si``; see module doc.

    ``radius_si`` is the centerline bend radius (for a B16.9 elbow,
    ``elbow_radius(nps) * 0.0254``). ``bend_cost_si`` (default
    ``2 * radius_si``) is the length one bend is worth; raise it for
    fewer bends. ``step_si`` (default none) adds lattice
    planes every ``step_si`` between the port and obstacle planes. Returns a
    :class:`RouteSpec`. Raises :class:`RouteError` with ``code``
    ``'port_dir'``, ``'point'``, ``'radius'``, ``'length'``,
    ``'obstacle'``, ``'no_route'`` or ``'search_limit'``.
    """
    p0 = _point(start_si, 'start_si')
    q0 = _point(end_si, 'end_si')
    d_start = _axis_index(start_dir, 'start_dir')
    d_end_out = _axis_index(end_dir, 'end_dir')
    d_arrive = d_end_out ^ 1          # travel along -end_dir
    radius = _length(radius_si, 'radius_si', positive=True)
    grow = _length(clearance_si, 'clearance_si', positive=False)
    stub = _length(stub_si, 'stub_si', positive=False)
    bend_cost = (2.0 * radius if bend_cost_si is None
                 else _length(bend_cost_si, 'bend_cost_si', positive=False))
    step = (None if step_si is None
            else _length(step_si, 'step_si', positive=True))
    boxes = _boxes(obstacles_si, grow)

    first_min = stub + radius
    mid_min = 2.0 * radius
    last_min = stub + radius

    # Lattice (a Hanan grid): the port planes and exits, the grown-box
    # faces, each of those offset by the shortest legs so a bend can sit
    # one leg away from them, each grown-box face offset by ``radius`` (a
    # bend's tangent square may end on a face), the working bounds, and an
    # optional fill every ``step_si``.
    margin = 2.0 * (stub + 2.0 * radius)
    axes = []
    for k in range(3):
        base = {p0[k], q0[k]}
        for pt, d in ((p0, _AXES[d_start]), (q0, _AXES[d_end_out])):
            base.add(pt[k] + d[k] * first_min)
        for lo, hi in boxes:
            base.update((lo[k], hi[k]))
        vals = set(base)
        for v in base:
            vals.update((v - mid_min, v + mid_min,
                         v - first_min, v + first_min))
        low = min(base) - margin
        high = max(base) + margin
        vals_no_radius = set(vals)
        for lo, hi in boxes:
            vals.update((lo[k] - radius, hi[k] + radius))
        vals_no_radius = {v for v in vals_no_radius if low <= v <= high}
        vals_no_radius.update((low, high))
        vals = {v for v in vals if low <= v <= high}
        vals.update((low, high))
        if step is not None:
            count = int(math.floor((high - low) / step))
            if count > _LATTICE_MAX:
                raise RouteError(
                    f'route_line: step_si {step!r} gives more than '
                    f'{_LATTICE_MAX} lattice planes on one axis; raise it.',
                    code='search_limit')
            vals.update(low + i * step for i in range(count + 1))
            vals_no_radius.update(low + i * step for i in range(count + 1))
        axes.append(_merge(vals))
        if len(axes[-1]) > _LATTICE_MAX:
            # Face±R planes can push a stub>0 axis over the cap; drop them
            # so a scene that routed without those planes still routes.
            axes[-1] = _merge(vals_no_radius)
        if len(axes[-1]) > _LATTICE_MAX:
            # Name step_si when it was given: its fill can push the merged
            # axis past the cap with no obstacle at all.
            cause = ('too many obstacles for one search' if step is None
                     else f'raise step_si {step!r} or use fewer obstacles')
            raise RouteError(
                f'route_line: more than {_LATTICE_MAX} lattice planes on '
                f'one axis; {cause}.',
                code='search_limit')

    xs, ys, zs = axes
    n0, n1, n2 = len(xs), len(ys), len(zs)

    def index_of(k, value):
        coords = axes[k]
        best = min(range(len(coords)), key=lambda i, c=coords, v=value:
                   abs(c[i] - v))
        return best

    start = (index_of(0, p0[0]), index_of(1, p0[1]), index_of(2, p0[2]))
    goal = (index_of(0, q0[0]), index_of(1, q0[1]), index_of(2, q0[2]))

    def coord(node):
        return (xs[node[0]], ys[node[1]], zs[node[2]])

    p_pt, q_pt = coord(start), coord(goal)
    a_start, s_start = d_start // 2, (1 if d_start % 2 == 0 else -1)
    a_arr, s_arr = d_arrive // 2, (1 if d_arrive % 2 == 0 else -1)
    start_sock = {}
    end_sock = {}
    for box in boxes:
        interval = _socket(p_pt, box, a_start, s_start)
        if interval is not None:
            start_sock[box] = interval
        # Arrive along d_arrive: the socket is back along -arrive, from
        # the port to the face we enter (the nearest face, not the far
        # one past the port).
        interval = _socket(q_pt, box, a_arr, -s_arr)
        if interval is not None:
            end_sock[box] = interval

    def _flat(i, j, k):
        return (i * n1 + j) * n2 + k

    inside = _inside_mask(axes, boxes)

    def leg_blocked(a, b, axis, socks, extra=None):
        ao1, ao2 = (1, 2) if axis == 0 else ((0, 2) if axis == 1 else (0, 1))
        lo_u, hi_u = (a[axis], b[axis]) if a[axis] <= b[axis] else (
            b[axis], a[axis])
        for box in boxes:
            blo, bhi = box
            if not (blo[ao1] + _TOL_SI < a[ao1] < bhi[ao1] - _TOL_SI):
                continue
            if not (blo[ao2] + _TOL_SI < a[ao2] < bhi[ao2] - _TOL_SI):
                continue
            exempts = []
            sock = socks.get(box)
            if sock is not None:
                exempts.append(sock)
            if extra is not None:
                sock = extra.get(box)
                if sock is not None:
                    exempts.append(sock)
            if _overlap_blocked(lo_u, hi_u, blo[axis], bhi[axis], exempts):
                return True
        return False

    def corner_blocked(corner, d_in, d_out):
        a_in, a_out = d_in // 2, d_out // 2
        s_in = -radius if d_in % 2 == 0 else radius
        s_out = radius if d_out % 2 == 0 else -radius
        c_in, c_out = corner[a_in], corner[a_out]
        span_in = (c_in, c_in + s_in) if s_in >= 0 else (c_in + s_in, c_in)
        span_out = (c_out, c_out + s_out) if s_out >= 0 else (
            c_out + s_out, c_out)
        flat = 3 - a_in - a_out
        for blo, bhi in boxes:
            if not (blo[flat] + _TOL_SI < corner[flat] < bhi[flat] - _TOL_SI):
                continue
            if (min(span_in[1], bhi[a_in]) - max(span_in[0], blo[a_in])
                    > _TOL_SI and
                    min(span_out[1], bhi[a_out]) - max(span_out[0], blo[a_out])
                    > _TOL_SI):
                return True
        return False

    def heuristic(node, d_in):
        c0, c1, c2 = xs[node[0]], ys[node[1]], zs[node[2]]
        manh = (abs(c0 - q_pt[0]) + abs(c1 - q_pt[1]) + abs(c2 - q_pt[2]))
        return manh + _paid_bends(
            (c0, c1, c2), d_in, q_pt, d_arrive, d_start) * bend_cost

    # Insertion counter is the heap's second key so equal-f paths stay
    # deterministic (N3). Reversing or dropping it changes the pinned
    # tie scene.
    tie = itertools.count()
    frontier = [(heuristic(start, None), next(tie), 0.0, start, None)]
    best = {(start, None): 0.0}
    parent = {(start, None): None}
    expanded = 0
    found = None
    while frontier:
        _f, _t, cost, node, d_in = heapq.heappop(frontier)
        state = (node, d_in)
        if cost > best.get(state, math.inf) + _TOL_SI:
            continue
        if d_in is not None and node == goal and d_in == d_arrive:
            found = state
            break
        expanded += 1
        if expanded > max_states:
            raise RouteError(
                f'route_line: no route within {max_states} search states; '
                f'raise max_states or step_si.', code='search_limit')
        if d_in is None:
            choices = (d_start,)
            use_socks = start_sock
            leg_min = first_min
            turn = 0.0
        else:
            choices = _PERP[d_in // 2]
            use_socks = {}
            leg_min = mid_min
            turn = bend_cost
        here = coord(node)
        i0, j0, k0 = node
        for d in choices:
            if d_in is not None and corner_blocked(here, d_in, d):
                continue
            axis, sign = d // 2, (1 if d % 2 == 0 else -1)
            i = node[axis]
            n_axis = n0 if axis == 0 else (n1 if axis == 1 else n2)
            while True:
                i += sign
                if i < 0 or i >= n_axis:
                    break
                if axis == 0:
                    nxt = (i, j0, k0)
                    there_u = xs[i]
                elif axis == 1:
                    nxt = (i0, i, k0)
                    there_u = ys[i]
                else:
                    nxt = (i0, j0, i)
                    there_u = zs[i]
                length = there_u - here[axis]
                if length < 0.0:
                    length = -length
                arriving = nxt == goal and d == d_arrive
                extra = end_sock if arriving else None
                there = (xs[nxt[0]], ys[nxt[1]], zs[nxt[2]])
                if leg_blocked(here, there, axis, use_socks, extra):
                    break
                if arriving:
                    need = 2.0 * stub if d_in is None else last_min
                else:
                    need = leg_min
                if length + _TOL_SI < need:
                    continue
                if not arriving and inside[_flat(*nxt)]:
                    continue
                new_cost = cost + length + turn
                key = (nxt, d)
                if new_cost + _TOL_SI < best.get(key, math.inf):
                    best[key] = new_cost
                    parent[key] = state
                    heapq.heappush(frontier, (
                        new_cost + heuristic(nxt, d), next(tie), new_cost,
                        nxt, d))
    if found is None:
        raise RouteError(
            'route_line: no orthogonal route clears the obstacles with '
            'these bend and stub lengths.', code='no_route')

    chain = []
    state = found
    while state is not None:
        chain.append(coord(state[0]))
        state = parent[state]
    chain.reverse()
    chain[0], chain[-1] = p0, q0
    length = sum(math.dist(a, b) for a, b in zip(chain, chain[1:]))
    return RouteSpec(points_si=tuple(chain), radius_si=radius,
                     length_si=length, bends=len(chain) - 2)


_ARC_PIECES = 2


def _arc_boxes(corner, ui, uo, radius, half):
    """Boxes holding the quarter-circle fillet at ``corner``, grown by ``half``.

    ``ui`` is the unit axis into the corner and ``uo`` the one out of it.
    The arc runs from ``corner - radius*ui`` to ``corner + radius*uo``
    round the centre ``corner - radius*ui + radius*uo``. Along each axis
    a piece of a quarter circle is monotone, so the box of a piece's two
    end points holds the piece exactly.
    """
    centre = [corner[k] + radius * (uo[k] - ui[k]) for k in range(3)]
    pts = []
    for j in range(_ARC_PIECES + 1):
        t = j / _ARC_PIECES * math.pi / 2
        c, s = math.cos(t), math.sin(t)
        pts.append(tuple(centre[k] + radius * (s * ui[k] - c * uo[k])
                         for k in range(3)))
    return [(tuple(min(p[k], q[k]) - half for k in range(3)),
             tuple(max(p[k], q[k]) + half for k in range(3)))
            for p, q in zip(pts, pts[1:])]


def _envelope(route, half):
    """Boxes holding a routed pipe of outer radius ``half``.

    The pipe follows the filleted centerline: straight legs between
    tangent points and a quarter-circle arc of ``route.radius_si`` at
    each bend. Legs are boxed between their tangent points; each arc is
    covered by :data:`_ARC_PIECES` boxes that follow it (see
    :func:`_arc_boxes`), so a pipe may pass inside the bend's corner
    square. :func:`route_line` only turns between coordinate axes at
    right angles, which is what the arc boxes assume.
    """
    pts = route.points_si
    radius = route.radius_si
    ends = [pts[0]]
    starts = []
    out = []
    for prev, corner, nxt in zip(pts, pts[1:], pts[2:]):
        ui = [(corner[k] - prev[k]) / math.dist(prev, corner)
              for k in range(3)]
        uo = [(nxt[k] - corner[k]) / math.dist(corner, nxt)
              for k in range(3)]
        t_in = tuple(corner[k] - radius * ui[k] for k in range(3))
        t_out = tuple(corner[k] + radius * uo[k] for k in range(3))
        out.extend(_arc_boxes(corner, ui, uo, radius, half))
        starts.append(t_in)
        ends.append(t_out)
    starts.append(pts[-1])
    for a, b in zip(ends, starts):
        out.append((tuple(min(a[k], b[k]) - half for k in range(3)),
                    tuple(max(a[k], b[k]) + half for k in range(3))))
    return out


def route_lines(lines, *, obstacles_si=(), gap_si=0.0, stub_si=0.0,
                bend_cost_si=None, step_si=None, max_states=60_000):
    """Route several :class:`LineSpec` lines so they clear each other.

    Each line is routed by :func:`route_line` with the obstacles grown
    by ``od_si / 2 + gap_si``; lines routed earlier are obstacles too
    (see module doc). ``gap_si`` is the wall-to-wall gap between pipes
    and between a pipe and an obstacle. Returns a tuple of
    :class:`RouteSpec` in input order. Raises :class:`RouteError`; its
    message names the failing line's input index and ``code`` is the
    one :func:`route_line` raised (``'length'`` for a bad ``od_si``,
    ``gap_si`` or ``priority``; ``'point'`` when a port sits within
    another line's grown port stub).
    """
    specs = [LineSpec(*line) for line in lines]
    gap = _length(gap_si, 'gap_si', positive=False)
    halves = []
    for index, spec in enumerate(specs):
        try:
            halves.append(0.5 * _length(spec.od_si, 'od_si', positive=True))
            float(spec.priority)
        except RouteError as err:
            raise RouteError(f'route_lines: line {index}: {err}',
                             code=err.code) from None
        except (TypeError, ValueError):
            raise RouteError(
                f'route_lines: line {index}: priority must be a number, '
                f'got {spec.priority!r}.', code='length') from None
    obstacles = list(obstacles_si)
    stub = _length(stub_si, 'stub_si', positive=False)
    keep = []
    for index, spec in enumerate(specs):
        boxes = []
        for port, direction in ((spec.start_si, spec.start_dir),
                                (spec.end_si, spec.end_dir)):
            try:
                pt = _point(port, 'start_si' if not boxes else 'end_si')
                d = _AXES[_axis_index(direction, 'start_dir' if not boxes
                                      else 'end_dir')]
                reach = stub + _length(spec.radius_si, 'radius_si',
                                       positive=True)
            except RouteError as err:
                raise RouteError(f'route_lines: line {index}: {err}',
                                 code=err.code) from None
            tip = tuple(pt[k] + d[k] * reach for k in range(3))
            boxes.append(((tuple(min(pt[k], tip[k]) - halves[index]
                                 for k in range(3)),
                           tuple(max(pt[k], tip[k]) + halves[index]
                                 for k in range(3))), pt))
        keep.append(boxes)
    for i, j in itertools.permutations(range(len(specs)), 2):
        grow = halves[i] + gap
        for box, _pt in keep[j]:
            grown = (tuple(c - grow for c in box[0]),
                     tuple(c + grow for c in box[1]))
            for _b, pt in keep[i]:
                if _inside(pt, grown):
                    raise RouteError(
                        f'route_lines: line {i}: a port sits within line '
                        f'{j}\'s port stub and pipe; move the ports apart.',
                        code='point')
    order = sorted(range(len(specs)),
                   key=lambda i: (-halves[i], -float(specs[i].priority), i))

    def attempt(seq):
        done = {}
        placed = []
        for index in seq:
            spec = specs[index]
            try:
                route = route_line(
                    spec.start_si, spec.start_dir, spec.end_si, spec.end_dir,
                    radius_si=spec.radius_si,
                    obstacles_si=obstacles + placed + [
                        box for other in range(len(specs))
                        if other != index and other not in done
                        for box, _pt in keep[other]],
                    clearance_si=halves[index] + gap, stub_si=stub_si,
                    bend_cost_si=bend_cost_si, step_si=step_si,
                    max_states=max_states)
            except RouteError as err:
                return done, index, err
            done[index] = route
            placed.extend(_envelope(route, halves[index]))
        return done, None, None

    done, failed, err = attempt(order)
    if failed is not None and err.code == 'no_route':
        retry = [failed] + [i for i in order if i != failed]
        done, failed, err = attempt(retry)
    if failed is not None:
        raise RouteError(f'route_lines: line {failed}: {err}',
                         code=err.code) from None
    return tuple(done[i] for i in range(len(specs)))
