"""
kenforma.gpu.nurbs_gwn
======================
CPU spike: curved containment via generalized winding numbers.

Spainhour / Whitlock / Weiss, *Spatially Accelerated Winding Numbers
for Curved Geometry* (arXiv 2605.19200). Adaptive NURBS subdivision
plus a moment-packed BVH. Far clusters use a Taylor expansion of the
Green kernel (Barill et al. 2018); nearby rational Bézier pieces use
the Spainhour 2024 clip (outside the curve AABB the GWN equals the
endpoint chord).

This is **not** DualBrep and does not train anything. Shipping
containment for the host gate stays AABB-centre + projected-AABB.
:func:`gwn_occupancy_for_nodes` may be passed to
``pvs_lod.host_gate`` as a rescue for the #598 incorrect-drop
(AABB-centre unseen, wall on screen). It does not replace the
AABB-centre test and does not tighten keep-too-much. The TLAS
and every GLSL emit stay as they are.

2D only (extruded as a z-slab for the 8³ PVS). 3D trimmed patches
(Stokes + Gunderman quadrature) are the paper's other half and are
out of this slice.

Containment is ``round(|w|)`` via the usual ``|w| >= 0.5`` threshold.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, Union

import numpy as np

from kenforma.gpu.pvs_lod import DEFAULT_GRID, _origin_span, cell_of, host_gate

#: Paper §3.2: bisect until a primitive's AABB diagonal is under this
#: fraction of the scene AABB diagonal.
DEFAULT_SPLIT_FRAC = 0.10

#: Paper default β for 3D / watertight CAD. Messy overlapping SVG used
#: β=4; our fixtures are closed CAD-like curves, so 2 is the match.
DEFAULT_BETA = 2.0

#: Containment from a rounded GWN.
CONTAINMENT_THRESHOLD = 0.5

_SQRT2_2 = math.sqrt(2.0) * 0.5
_TWO_PI = 2.0 * math.pi


# ── 2D AABB ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Aabb2:
    """Axis-aligned box in the plane. Conservative hull of control points."""
    lo: Tuple[float, float]
    hi: Tuple[float, float]

    def diagonal(self) -> float:
        dx = self.hi[0] - self.lo[0]
        dy = self.hi[1] - self.lo[1]
        return math.hypot(dx, dy)

    def radius(self) -> float:
        """Half-diagonal — same meaning as ``kenforma.bvh.AABB.radius``."""
        return 0.5 * self.diagonal()

    def center(self) -> Tuple[float, float]:
        return (
            0.5 * (self.lo[0] + self.hi[0]),
            0.5 * (self.lo[1] + self.hi[1]),
        )

    def contains(self, q) -> bool:
        return (self.lo[0] <= q[0] <= self.hi[0]
                and self.lo[1] <= q[1] <= self.hi[1])

    def union(self, other: 'Aabb2') -> 'Aabb2':
        return Aabb2(
            lo=(min(self.lo[0], other.lo[0]), min(self.lo[1], other.lo[1])),
            hi=(max(self.hi[0], other.hi[0]), max(self.hi[1], other.hi[1])),
        )

    def padded(self, eps: float = 1e-12) -> 'Aabb2':
        return Aabb2(
            lo=(self.lo[0] - eps, self.lo[1] - eps),
            hi=(self.hi[0] + eps, self.hi[1] + eps),
        )


def union_aabb(boxes: Sequence[Aabb2]) -> Aabb2:
    if not boxes:
        return Aabb2(lo=(0.0, 0.0), hi=(0.0, 0.0))
    out = boxes[0]
    for b in boxes[1:]:
        out = out.union(b)
    return out


# ── Rational Bézier (NURBS after extraction) ─────────────────────────────────


@dataclass(frozen=True)
class RationalBezier:
    """A polynomial or rational Bézier curve in R².

    Positive weights keep the curve inside the control-point hull, so
    the AABB of the controls is a conservative bound. A circle is four
    quadratic rationals — exact NURBS, not a cubic approximation.
    """
    ctrl: np.ndarray          # (n+1, 2)
    weights: np.ndarray       # (n+1,)

    def __post_init__(self):
        object.__setattr__(self, 'ctrl', np.asarray(self.ctrl, dtype=np.float64))
        object.__setattr__(
            self, 'weights', np.asarray(self.weights, dtype=np.float64))
        if self.ctrl.ndim != 2 or self.ctrl.shape[1] != 2:
            raise ValueError(f'ctrl must be (n+1, 2), not {self.ctrl.shape}')
        if self.weights.shape != (self.ctrl.shape[0],):
            raise ValueError('weights must match control-point count')

    @property
    def degree(self) -> int:
        return int(self.ctrl.shape[0]) - 1

    def start(self) -> np.ndarray:
        return self.ctrl[0].copy()

    def end(self) -> np.ndarray:
        return self.ctrl[-1].copy()

    def aabb(self) -> Aabb2:
        lo = self.ctrl.min(axis=0)
        hi = self.ctrl.max(axis=0)
        return Aabb2(lo=(float(lo[0]), float(lo[1])),
                     hi=(float(hi[0]), float(hi[1])))

    def chord_length(self) -> float:
        return float(np.linalg.norm(self.end() - self.start()))

    def midpoint(self) -> np.ndarray:
        return 0.5 * (self.start() + self.end())

    def evaluate(self, t: float) -> np.ndarray:
        """de Casteljau in homogeneous coordinates."""
        pts = self.ctrl * self.weights[:, None]
        w = self.weights.copy()
        n = pts.shape[0]
        u = 1.0 - t
        for r in range(1, n):
            pts = u * pts[:-1] + t * pts[1:]
            w = u * w[:-1] + t * w[1:]
        return pts[0] / w[0]

    def split(self, t: float = 0.5) -> Tuple['RationalBezier', 'RationalBezier']:
        """de Casteljau split. Geometry is unchanged; the union is this curve."""
        n = self.ctrl.shape[0]
        pts = self.ctrl * self.weights[:, None]
        w = self.weights.copy()
        left_p = [pts[0].copy()]
        left_w = [w[0]]
        right_p = [pts[-1].copy()]
        right_w = [w[-1]]
        u = 1.0 - t
        for _ in range(1, n):
            pts = u * pts[:-1] + t * pts[1:]
            w = u * w[:-1] + t * w[1:]
            left_p.append(pts[0].copy())
            left_w.append(w[0])
            right_p.append(pts[-1].copy())
            right_w.append(w[-1])
        left_p_arr = np.stack(left_p)
        left_w_arr = np.asarray(left_w)
        right_p_arr = np.stack(list(reversed(right_p)))
        right_w_arr = np.asarray(list(reversed(right_w)))
        return (
            RationalBezier(left_p_arr / left_w_arr[:, None], left_w_arr),
            RationalBezier(right_p_arr / right_w_arr[:, None], right_w_arr),
        )


def line_segment(a, b) -> RationalBezier:
    return RationalBezier(
        ctrl=np.asarray([a, b], dtype=np.float64),
        weights=np.ones(2, dtype=np.float64),
    )


def _quarter_circle(center, radius, k: int) -> RationalBezier:
    """Exact 90° CCW arc. ``k`` is the starting quadrant, 0 = +X → +Y."""
    c = np.asarray(center, dtype=np.float64)
    r = float(radius)
    # Endpoints and the far corner of the control hull, rotated by k*90°.
    ends = (
        (np.array([r, 0.0]), np.array([r, r]), np.array([0.0, r])),
        (np.array([0.0, r]), np.array([-r, r]), np.array([-r, 0.0])),
        (np.array([-r, 0.0]), np.array([-r, -r]), np.array([0.0, -r])),
        (np.array([0.0, -r]), np.array([r, -r]), np.array([r, 0.0])),
    )[k % 4]
    ctrl = np.stack([c + ends[0], c + ends[1], c + ends[2]])
    return RationalBezier(ctrl, np.array([1.0, _SQRT2_2, 1.0]))


def nurbs_circle(center=(0.0, 0.0), radius: float = 1.0,
                 clockwise: bool = False) -> List[RationalBezier]:
    """Exact circle as four quadratic rational Béziers (Bezier-extracted NURBS).

    The un-extracted circle is the standard nine-point quadratic NURBS
    with knots ``[0,0,0, 1,1, 2,2, 3,3, 4,4,4]`` and alternating
    weights ``1, √2/2``. The paper Bézier-extracts 2D input first;
    we start there.
    """
    arcs = [_quarter_circle(center, radius, k) for k in range(4)]
    if clockwise:
        return [_reversed_bezier(a) for a in reversed(arcs)]
    return arcs


def _reversed_bezier(curve: RationalBezier) -> RationalBezier:
    return RationalBezier(curve.ctrl[::-1].copy(), curve.weights[::-1].copy())


def nurbs_circle_grid(nx: int = 8, ny: int = 8, spacing: float = 4.0,
                      radius: float = 0.8) -> List[RationalBezier]:
    """``nx × ny`` disjoint circles. Enough primitives for far-field to pay."""
    if nx < 1 or ny < 1:
        raise ValueError('grid must be at least 1×1')
    curves: List[RationalBezier] = []
    for j in range(ny):
        for i in range(nx):
            curves.extend(nurbs_circle((i * spacing, j * spacing), radius))
    return curves


def nurbs_annulus(center=(0.0, 0.0), r_in: float = 0.5,
                  r_out: float = 1.0) -> List[RationalBezier]:
    """Closed ring: outer CCW, inner CW. GWN ≈ 1 in the wall, 0 in the hole."""
    if r_in <= 0.0 or r_out <= r_in:
        raise ValueError('need 0 < r_in < r_out')
    return nurbs_circle(center, r_out, clockwise=False) + \
        nurbs_circle(center, r_in, clockwise=True)


def nurbs_half_annulus(center=(0.0, 0.0), r_in: float = 1.0,
                       r_out: float = 2.0) -> List[RationalBezier]:
    """Upper half-ring (a C / crescent bay).

    Outer semicircle CCW, radial cap, inner semicircle CW, radial cap.
    The AABB covers the bay; the solid does not.
    """
    if r_in <= 0.0 or r_out <= r_in:
        raise ValueError('need 0 < r_in < r_out')
    c = np.asarray(center, dtype=np.float64)
    outer = [_quarter_circle(center, r_out, 0),
             _quarter_circle(center, r_out, 1)]
    inner = [_reversed_bezier(_quarter_circle(center, r_in, 1)),
             _reversed_bezier(_quarter_circle(center, r_in, 0))]
    # CCW around the wall: outer right→left, inward left cap, inner
    # left→right (CW on the hole), outward right cap.
    left = line_segment(c + (-r_out, 0.0), c + (-r_in, 0.0))
    right = line_segment(c + (r_in, 0.0), c + (r_out, 0.0))
    return outer + [left] + inner + [right]


# ── Adaptive subdivision ─────────────────────────────────────────────────────


def adaptive_subdivide(curves: Sequence[RationalBezier],
                       split_frac: float = DEFAULT_SPLIT_FRAC,
                       scene: Optional[Aabb2] = None) -> List[RationalBezier]:
    """Paper §3.2: bisect until each AABB diagonal is < ``split_frac`` of the scene.

    Bézier extraction is already done (the input *is* extracted). A
    long sweeping arc whose box spans the shape is the case this
    exists for — without it the leaf AABB is the whole scene and
    every query falls through to direct evaluation.
    """
    if split_frac <= 0.0:
        raise ValueError(f'split_frac must be > 0, not {split_frac!r}')
    if scene is None:
        scene = union_aabb([c.aabb() for c in curves])
    limit = split_frac * scene.diagonal()
    if limit <= 0.0:
        return list(curves)
    out: List[RationalBezier] = []
    stack = list(curves)
    # Hard cap so a degenerate zero-length curve cannot loop.
    budget = max(8, 64 * max(1, len(curves)))
    steps = 0
    while stack:
        steps += 1
        if steps > budget:
            out.extend(stack)
            break
        c = stack.pop()
        if c.aabb().diagonal() <= limit or c.chord_length() < 1e-15:
            out.append(c)
        else:
            a, b = c.split(0.5)
            stack.append(b)
            stack.append(a)
    return out


# ── Direct 2D GWN (Spainhour 2024 clip) ──────────────────────────────────────


def chord_winding(a, b, q) -> float:
    """Signed angle subtended by segment ``a→b`` at ``q``, in turns (not radians)."""
    ax = a[0] - q[0]
    ay = a[1] - q[1]
    bx = b[0] - q[0]
    by = b[1] - q[1]
    return math.atan2(ax * by - ay * bx, ax * bx + ay * by) / _TWO_PI


def direct_winding(curve: RationalBezier, q,
                   depth: int = 0, max_depth: int = 24) -> float:
    """GWN of one rational Bézier at ``q``.

    Outside the (padded) control AABB the paper uses the endpoint
    chord — that identity is exact for a far query. Inside, split
    until the piece is a line or the box is tiny.
    """
    box = curve.aabb().padded(1e-12)
    if not box.contains(q) or curve.degree <= 1 or depth >= max_depth:
        return chord_winding(curve.start(), curve.end(), q)
    if box.diagonal() < 1e-12:
        return chord_winding(curve.start(), curve.end(), q)
    left, right = curve.split(0.5)
    return direct_winding(left, q, depth + 1, max_depth) + \
        direct_winding(right, q, depth + 1, max_depth)


def direct_winding_all(curves: Sequence[RationalBezier], q) -> float:
    return sum(direct_winding(c, q) for c in curves)


def contains_winding(w: float) -> bool:
    return abs(w) >= CONTAINMENT_THRESHOLD


# ── Uncentered moments (paper §3.1, 2D chord form) ───────────────────────────


@dataclass
class Moments:
    """Uncentered 0th / 1st / 2nd moments of a cluster, plus a length mass.

    2D layout is the paper's ``2 + 4 + 8`` values, packed from the
    endpoint chord. Far from a 2D curve the GWN equals that chord, so
    the Taylor coefficients are exact for every query that actually
    uses them.
    """
    m0: np.ndarray            # (2,)     ∫ n
    m1: np.ndarray            # (2, 2)   ∫ x ⊗ n
    m2: np.ndarray            # (2, 2, 2) ∫ x ⊗ x ⊗ n
    mass: float               # chord length, for the cluster centroid
    first: np.ndarray         # length-weighted midpoint sum

    @staticmethod
    def zero() -> 'Moments':
        return Moments(
            m0=np.zeros(2),
            m1=np.zeros((2, 2)),
            m2=np.zeros((2, 2, 2)),
            mass=0.0,
            first=np.zeros(2),
        )

    def plus(self, other: 'Moments') -> 'Moments':
        return Moments(
            m0=self.m0 + other.m0,
            m1=self.m1 + other.m1,
            m2=self.m2 + other.m2,
            mass=self.mass + other.mass,
            first=self.first + other.first,
        )

    def centroid(self) -> np.ndarray:
        if self.mass <= 1e-30:
            return np.zeros(2)
        return self.first / self.mass

    def centered(self, x0) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Translate uncentered moments to expansion centre ``x0``."""
        x0 = np.asarray(x0, dtype=np.float64)
        m0 = self.m0
        m1c = self.m1 - np.outer(x0, m0)
        m2c = np.empty((2, 2, 2), dtype=np.float64)
        for i in range(2):
            for j in range(2):
                for k in range(2):
                    m2c[i, j, k] = (
                        self.m2[i, j, k]
                        - x0[i] * self.m1[j, k]
                        - x0[j] * self.m1[i, k]
                        + x0[i] * x0[j] * m0[k]
                    )
        return m0, m1c, m2c


def chord_moments(a, b) -> Moments:
    """Exact moments of the endpoint line. Paper §3.1, 2D case."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    d = b - a
    # ∫ n ds = R90(b − a) = (dy, −dx)
    m0 = np.array([d[1], -d[0]], dtype=np.float64)
    # x(t) = a + t d, n ds = m0 dt on t ∈ [0, 1]
    # ∫ x ⊗ n = (a + d/2) ⊗ m0
    mid = a + 0.5 * d
    m1 = np.outer(mid, m0)
    # ∫ x_i x_j n_k dt = n_k [a_i a_j + ½(a_i d_j + a_j d_i) + ⅓ d_i d_j]
    m2 = np.empty((2, 2, 2), dtype=np.float64)
    for i in range(2):
        for j in range(2):
            coeff = (a[i] * a[j]
                     + 0.5 * (a[i] * d[j] + a[j] * d[i])
                     + (1.0 / 3.0) * d[i] * d[j])
            m2[i, j, :] = coeff * m0
    length = float(np.linalg.norm(d))
    return Moments(m0=m0, m1=m1, m2=m2, mass=length, first=length * mid)


def curve_moments(curve: RationalBezier) -> Moments:
    return chord_moments(curve.start(), curve.end())


# ── Taylor far-field (Barill 2018 / paper eq. 3) ─────────────────────────────


def _grad_g(r: np.ndarray, rho2: float) -> np.ndarray:
    return r / (_TWO_PI * rho2)


def _hess_g(r: np.ndarray, rho2: float) -> np.ndarray:
    rho4 = rho2 * rho2
    return (np.eye(2) * rho2 - 2.0 * np.outer(r, r)) / (_TWO_PI * rho4)


def _third_g(r: np.ndarray, rho2: float) -> np.ndarray:
    """∂³G / ∂x_i ∂x_j ∂x_k at x = q + r, G = (1/2π) ln ||x−q||."""
    s = rho2
    den = _TWO_PI * s * s
    out = np.empty((2, 2, 2), dtype=np.float64)
    for i in range(2):
        for j in range(2):
            num = ((1.0 if i == j else 0.0) * s) - 2.0 * r[i] * r[j]
            for k in range(2):
                dnum = ((2.0 * r[k] if i == j else 0.0)
                        - 2.0 * ((1.0 if i == k else 0.0) * r[j]
                                 + r[i] * (1.0 if j == k else 0.0)))
                dden = 8.0 * math.pi * s * r[k]
                out[i, j, k] = (dnum * den - num * dden) / (den * den)
    return out


def approx_winding(q, centroid, m0, m1c, m2c) -> float:
    """0th + 1st + 2nd order Taylor of the cluster GWN at ``q``."""
    r = np.asarray(centroid, dtype=np.float64) - np.asarray(q, dtype=np.float64)
    rho2 = float(r @ r)
    if rho2 < 1e-30:
        return 0.0
    w = float(m0 @ _grad_g(r, rho2))
    w += float(np.sum(m1c * _hess_g(r, rho2)))
    w += 0.5 * float(np.sum(m2c * _third_g(r, rho2)))
    return w


# ── Moment-packed BVH ────────────────────────────────────────────────────────


@dataclass
class GwnNode:
    aabb: Aabb2
    centroid: np.ndarray
    radius: float
    m0: np.ndarray
    m1c: np.ndarray
    m2c: np.ndarray
    left: int = -1
    right: int = -1
    leaf: int = -1          # index into the subdivided curve list


@dataclass
class QueryStats:
    n_taylor: int = 0
    n_direct: int = 0
    n_visited: int = 0


@dataclass
class GwnIndex:
    """Binary BVH. Internal nodes carry centered moments; leaves hold a curve."""
    nodes: List[GwnNode]
    curves: List[RationalBezier]
    scene: Aabb2
    beta: float = DEFAULT_BETA
    split_frac: float = DEFAULT_SPLIT_FRAC

    def winding(self, q, stats: Optional[QueryStats] = None) -> float:
        if not self.nodes:
            return 0.0
        w = 0.0
        stack = [0]
        beta = self.beta
        while stack:
            i = stack.pop()
            nd = self.nodes[i]
            if stats is not None:
                stats.n_visited += 1
            if nd.leaf >= 0:
                w += direct_winding(self.curves[nd.leaf], q)
                if stats is not None:
                    stats.n_direct += 1
                continue
            delta = np.asarray(q, dtype=np.float64) - nd.centroid
            if float(delta @ delta) > (beta * nd.radius) ** 2:
                w += approx_winding(q, nd.centroid, nd.m0, nd.m1c, nd.m2c)
                if stats is not None:
                    stats.n_taylor += 1
            else:
                stack.append(nd.right)
                stack.append(nd.left)
        return w

    def contains(self, q, stats: Optional[QueryStats] = None) -> bool:
        return contains_winding(self.winding(q, stats))


def _build_subtree(leaves: Sequence[int],
                   curves: Sequence[RationalBezier],
                   moments: Sequence[Moments],
                   nodes: List[GwnNode]) -> int:
    boxes = [curves[i].aabb() for i in leaves]
    aabb = union_aabb(boxes)
    acc = Moments.zero()
    for i in leaves:
        acc = acc.plus(moments[i])
    x0 = acc.centroid()
    if acc.mass <= 1e-30:
        x0 = np.asarray(aabb.center(), dtype=np.float64)
    m0, m1c, m2c = acc.centered(x0)
    idx = len(nodes)
    nodes.append(GwnNode(
        aabb=aabb, centroid=x0, radius=aabb.radius(),
        m0=m0, m1c=m1c, m2c=m2c,
    ))
    if len(leaves) == 1:
        nodes[idx].leaf = int(leaves[0])
        return idx
    # Longest-axis median split on AABB centres. Not SAH — the paper
    # uses a Karras tree; this is the smallest binary partition that
    # still lets far clusters agglomerate.
    axis = 0 if (aabb.hi[0] - aabb.lo[0]) >= (aabb.hi[1] - aabb.lo[1]) else 1
    order = sorted(leaves, key=lambda i: curves[i].aabb().center()[axis])
    mid = max(1, len(order) // 2)
    if mid == len(order):
        mid -= 1
    left = _build_subtree(order[:mid], curves, moments, nodes)
    right = _build_subtree(order[mid:], curves, moments, nodes)
    nodes[idx].left = left
    nodes[idx].right = right
    return idx


def build_gwn_index(curves: Sequence[RationalBezier],
                    beta: float = DEFAULT_BETA,
                    split_frac: float = DEFAULT_SPLIT_FRAC) -> GwnIndex:
    if beta <= 0.0:
        raise ValueError(f'beta must be > 0, not {beta!r}')
    scene = union_aabb([c.aabb() for c in curves]) if curves else \
        Aabb2(lo=(0.0, 0.0), hi=(0.0, 0.0))
    pieces = adaptive_subdivide(curves, split_frac=split_frac, scene=scene)
    if not pieces:
        return GwnIndex(nodes=[], curves=[], scene=scene,
                        beta=beta, split_frac=split_frac)
    moms = [curve_moments(c) for c in pieces]
    nodes: List[GwnNode] = []
    root = _build_subtree(list(range(len(pieces))), pieces, moms, nodes)
    if root != 0:
        # Keep root at 0 so a query can start there. The recursive
        # builder already appends parents before children, so root is 0.
        raise RuntimeError('GWN BVH root is not node 0')
    return GwnIndex(nodes=nodes, curves=pieces, scene=scene,
                    beta=beta, split_frac=split_frac)


# ── AABB / PVS comparison (the shipping proxy) ───────────────────────────────


def aabb_contains(scene: Aabb2, q) -> bool:
    """Current host-side proxy: the instance *is* its world AABB."""
    return scene.contains(q)


@dataclass
class ContainmentReport:
    """One grid of queries. Counts, not a frame time."""
    n: int
    aabb_inside: int
    gwn_inside: int
    direct_inside: int
    aabb_false_pos: int          # AABB in, GWN out
    aabb_false_neg: int          # AABB out, GWN in (should be 0)
    gwn_vs_direct: int           # containment disagreements
    taylor_uses: int
    direct_uses: int
    visited: int
    max_abs_err: float
    gwn_ms: float
    direct_ms: float
    aabb_ms: float


def _grid(scene: Aabb2, n: int, pad: float = 0.05):
    dx = scene.hi[0] - scene.lo[0]
    dy = scene.hi[1] - scene.lo[1]
    xs = np.linspace(scene.lo[0] - pad * dx, scene.hi[0] + pad * dx, n)
    ys = np.linspace(scene.lo[1] - pad * dy, scene.hi[1] + pad * dy, n)
    return [(float(x), float(y)) for y in ys for x in xs]


def measure_containment(index: GwnIndex, n: int = 33,
                        queries: Optional[Sequence] = None) -> ContainmentReport:
    """AABB vs moment-BVH GWN vs brute-force GWN on one grid.

    Times are ``time.perf_counter`` on this process. Not a GPU frame.
    """
    import time
    pts = list(queries) if queries is not None else _grid(index.scene, n)
    scene = index.scene
    raw = index.curves

    t0 = time.perf_counter()
    aabb_hit = [aabb_contains(scene, q) for q in pts]
    aabb_ms = 1e3 * (time.perf_counter() - t0)

    stats = QueryStats()
    t0 = time.perf_counter()
    gwn = [index.winding(q, stats) for q in pts]
    gwn_ms = 1e3 * (time.perf_counter() - t0)

    t0 = time.perf_counter()
    direct = [direct_winding_all(raw, q) for q in pts]
    direct_ms = 1e3 * (time.perf_counter() - t0)

    gwn_in = [contains_winding(w) for w in gwn]
    dir_in = [contains_winding(w) for w in direct]
    fp = sum(1 for a, g in zip(aabb_hit, gwn_in) if a and not g)
    fn = sum(1 for a, g in zip(aabb_hit, gwn_in) if g and not a)
    disagree = sum(1 for a, b in zip(gwn_in, dir_in) if a != b)
    err = max((abs(a - b) for a, b in zip(gwn, direct)), default=0.0)
    return ContainmentReport(
        n=len(pts),
        aabb_inside=sum(aabb_hit),
        gwn_inside=sum(gwn_in),
        direct_inside=sum(dir_in),
        aabb_false_pos=fp,
        aabb_false_neg=fn,
        gwn_vs_direct=disagree,
        taylor_uses=stats.n_taylor,
        direct_uses=stats.n_direct,
        visited=stats.n_visited,
        max_abs_err=err,
        gwn_ms=gwn_ms,
        direct_ms=direct_ms,
        aabb_ms=aabb_ms,
    )


@dataclass
class PvsCompareReport:
    """AABB-centre cell vs cells that actually hold GWN-interior samples."""
    grid: int
    aabb_center_cell: Tuple[int, int, int]
    gwn_cells: List[Tuple[int, int, int]]
    hole_is_aabb_center: bool
    hole_has_gwn_interior: bool


def _scene_origin_span(scene: Aabb2, z_lo: float = -0.5, z_hi: float = 0.5):
    """Pad the 2D scene the same way :func:`pvs_lod._origin_span` pads a TLAS."""
    origin = [scene.lo[0], scene.lo[1], z_lo]
    span = [scene.hi[0] - scene.lo[0],
            scene.hi[1] - scene.lo[1],
            z_hi - z_lo]
    pad = 1e-6
    origin = [origin[i] - pad for i in range(3)]
    span = [max(span[i] + 2.0 * pad, pad) for i in range(3)]
    return origin, span


def gwn_occupied_cells(index: GwnIndex, origin, span, grid: int,
                       samples: int = 25,
                       zs: Union[float, Sequence[float], None] = None,
                       ) -> List[Tuple[int, int, int]]:
    """PVS cells that contain at least one GWN-interior sample.

    ``origin`` / ``span`` / ``grid`` must be the same triple
    :func:`kenforma.gpu.pvs_lod.host_gate` uses, or the occupancy
    will bin into a different grid. ``zs`` is the extruded slab
    (default ``z = 0``); a 2D profile occupies every listed z.
    """
    if grid < 1:
        raise ValueError(f'grid must be >= 1, not {grid!r}')
    if samples < 1:
        raise ValueError(f'samples must be >= 1, not {samples!r}')
    if zs is None:
        z_list = (0.0,)
    elif isinstance(zs, (int, float)):
        z_list = (float(zs),)
    else:
        z_list = tuple(float(z) for z in zs)
        if not z_list:
            z_list = (0.0,)
    scene = index.scene
    cells = set()
    xs = np.linspace(scene.lo[0], scene.hi[0], samples)
    ys = np.linspace(scene.lo[1], scene.hi[1], samples)
    interiors = [(float(x), float(y))
                 for y in ys for x in xs if index.contains((float(x), float(y)))]
    for x, y in interiors:
        for z in z_list:
            cells.add(cell_of((x, y, z), origin, span, grid))
    return sorted(cells)


def gwn_occupancy_for_nodes(
        indexes: Mapping[int, GwnIndex],
        nodes,
        grid: int = DEFAULT_GRID,
        samples: int = 25,
        ) -> Dict[int, List[Tuple[int, int, int]]]:
    """Per-instance GWN cells in the same origin/span ``host_gate`` uses.

    Instances without a bbox (or an empty index) get an empty list;
    :func:`kenforma.gpu.pvs_lod.host_gate` then does not rescue.
    z is sampled at the instance box lo / mid / hi so a slab
    thicker than one PVS cell is not a single mid-z layer.
    """
    if grid < 1:
        raise ValueError(f'grid must be >= 1, not {grid!r}')
    if samples < 1:
        raise ValueError(f'samples must be >= 1, not {samples!r}')
    if not nodes:
        return {int(i): [] for i in indexes}
    origin, span = _origin_span(nodes)
    bbox = {}
    for nd in nodes:
        i = nd.part_idx
        if i >= 0 and i not in bbox:
            bbox[i] = nd.bbox
    out: Dict[int, List[Tuple[int, int, int]]] = {}
    for i, index in indexes.items():
        bb = bbox.get(i)
        if bb is None:
            zs: Sequence[float] = (0.0,)
        else:
            zs = (bb.min[2], 0.5 * (bb.min[2] + bb.max[2]), bb.max[2])
        out[int(i)] = gwn_occupied_cells(
            index, origin, span, grid, samples=samples, zs=zs)
    return out


def compare_pvs_cells(index: GwnIndex, grid: int = 8,
                      samples: int = 25) -> PvsCompareReport:
    """Shipping PVS assigns an instance to the cell of its AABB centre.

    For a ring that centre sits in the hole. Curved containment puts
    interior samples on the wall, not in that cell.
    """
    scene = index.scene
    origin, span = _scene_origin_span(scene)
    centre = (*scene.center(), 0.0)
    aabb_cell = cell_of(centre, origin, span, grid)
    gwn_cells = gwn_occupied_cells(
        index, origin, span, grid, samples=samples, zs=0.0)
    return PvsCompareReport(
        grid=grid,
        aabb_center_cell=aabb_cell,
        gwn_cells=gwn_cells,
        hole_is_aabb_center=True,
        hole_has_gwn_interior=aabb_cell in gwn_cells,
    )


@dataclass
class HostGateGwnReport:
    """AABB-centre ``host_gate`` vs GWN occupancy on one view.

    Clocks are ``time.perf_counter`` on this process. Not a GPU frame.
    """
    aabb_skipped: bool
    gwn_skipped: bool
    aabb_reason: str
    gwn_reason: str
    aabb_center_cell: Tuple[int, int, int]
    gwn_cells: List[Tuple[int, int, int]]
    n_visible_cells: int
    n_gwn: int
    occupancy_ms: float
    aabb_gate_ms: float
    gwn_gate_ms: float
    wall_saved: bool          # AABB PVS-dropped, GWN kept
    samples: int
    grid: int


def measure_host_gate_gwn(nodes, view, index: GwnIndex,
                          part_idx: int = 0, *,
                          grid: int = DEFAULT_GRID,
                          min_px: float = 0.0,
                          samples: int = 25) -> HostGateGwnReport:
    """The #598 drop case, measured on the #515 gate.

    Camera in the wall looking outward: AABB-centre PVS bins the
    instance to the hole and skips it; GWN occupancy *rescues*
    that drop when a wall cell is visible. Keep-too-much is not
    this helper.
    """
    import time
    t0 = time.perf_counter()
    occ = gwn_occupancy_for_nodes(
        {part_idx: index}, nodes, grid=grid, samples=samples)
    occupancy_ms = 1e3 * (time.perf_counter() - t0)

    t0 = time.perf_counter()
    aabb = host_gate(nodes, view, min_px=min_px, grid=grid)
    aabb_gate_ms = 1e3 * (time.perf_counter() - t0)

    t0 = time.perf_counter()
    gwn = host_gate(nodes, view, min_px=min_px, grid=grid, occupancy=occ)
    gwn_gate_ms = 1e3 * (time.perf_counter() - t0)

    origin, span = _origin_span(nodes)
    centre = None
    for nd in nodes:
        if nd.part_idx == part_idx:
            centre = [(nd.bbox.min[a] + nd.bbox.max[a]) * 0.5
                      for a in range(3)]
            break
    if centre is None:
        raise ValueError(f'no instance {part_idx} in the node list')
    aabb_cell = cell_of(centre, origin, span, grid)
    aabb_skipped = bool(aabb.skipped[part_idx]) if part_idx < aabb.n_instances else True
    gwn_skipped = bool(gwn.skipped[part_idx]) if part_idx < gwn.n_instances else True
    aabb_reason = aabb.reasons[part_idx] if part_idx < len(aabb.reasons) else ''
    gwn_reason = gwn.reasons[part_idx] if part_idx < len(gwn.reasons) else ''
    return HostGateGwnReport(
        aabb_skipped=aabb_skipped,
        gwn_skipped=gwn_skipped,
        aabb_reason=aabb_reason,
        gwn_reason=gwn_reason,
        aabb_center_cell=aabb_cell,
        gwn_cells=list(occ.get(part_idx, ())),
        n_visible_cells=aabb.n_visible_cells,
        n_gwn=gwn.n_gwn,
        occupancy_ms=occupancy_ms,
        aabb_gate_ms=aabb_gate_ms,
        gwn_gate_ms=gwn_gate_ms,
        wall_saved=aabb_skipped and (not gwn_skipped) and aabb_reason == 'pvs',
        samples=samples,
        grid=grid,
    )
