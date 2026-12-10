"""
kenforma.gpu.brick_grid
=======================
The mid tier's cached representation: a sparse brick grid of signed
distances. R1 stage 3's CPU half.

Why a grid, and why here
------------------------
Andrew's Q1 (``docs/phase-r1-renderer-design.md`` §8): brick-grid SDF for
the mid tier, mesh for far only. The grid keeps SDF semantics, so
booleans, picking and the shader that exists all keep working, and one
texture fetch replaces the hundreds of operations an analytic
``sdf_partdef_k`` costs per step.

This module is the **representation** — how a field is subdivided,
which bricks are stored, how a stored brick is read back, and what the
reconstruction is guaranteed to be. It takes the field as a callable and
knows nothing about GL. That split is the one
:mod:`kenforma.gpu.material_texture` already uses, for the same reason:
everything that can be *wrong* about a layout belongs where the cloud
tier can test it, and only the upload needs a GPU.

The guarantee, which is the whole design
----------------------------------------
A sphere trace is correct iff the field it marches never **over**states
the distance to the surface. Overstate it once and the ray steps through
a wall; understate it and the ray is merely slow. So the reconstruction
here is a *conservative lower bound* on the true field, everywhere, by
construction rather than by tuning:

* **Inside a stored brick**, the value is trilinear interpolation of the
  cell's eight corner samples, minus :data:`SAFETY_FACTOR` times the cell
  size. Trilinear interpolation is a convex combination of the corner
  values, so for a 1-Lipschitz field ``f``::

      T(p) = Σ w_c f(c)  ≤  Σ w_c (f(p) + |c − p|)  ≤  f(p) + max|c − p|

  and ``max|c − p|`` over the corners of a cell of side ``h`` is the half
  diagonal, ``(√3/2)·h``. Subtracting that makes ``T`` a lower bound, and
  the same argument from the other side bounds the total error by
  ``√3·h``. Nothing here is fitted.

* **Inside an empty brick**, the value is ``f(centre) − |p − centre|``,
  which is a lower bound by the same Lipschitz argument and is tighter
  than the constant ``f(centre) − R_brick`` everywhere except the brick's
  own corners. An empty brick therefore costs **one float** and still
  guides the march sensibly instead of handing it a flat, pessimistic
  step.

* **Outside the grid's box**, the surface is by construction inside it, so
  the distance to the box is a lower bound; the clamped interior bound
  minus the distance travelled is another. The larger of the two is
  returned, which is the same shape as stage 1's box-distance
  substitution in :mod:`kenforma.bvh`.

What the safety shift costs, and why it is the right cost
---------------------------------------------------------
Subtracting the half diagonal moves the isosurface outward: the cached
part renders very slightly **inflated**, by at most ``(√3/2)·h``. That is
the trade this design makes deliberately. The alternative — the raw
interpolant — can overstep by the same amount, and an overstep punches a
hole through a thin wall. A uniform, bounded, monotone inflation is an
artifact that can be sized; a puncture is not.

And it is what makes stage 3's exit criterion — "a part switching tiers
with no visible pop" — an arithmetic property rather than a matter of
opinion. :func:`resolution_for_pixels` inverts the bound: given the
screen radius at which a part switches to this tier, it returns the grid
resolution that keeps the inflation under a pixel. See its docstring for
what that costs in memory, which is the number that decides whether the
mid tier is affordable.

Where the bound is *tight*, and where it is only safe
-----------------------------------------------------
Accuracy is a promise about the **surface band** only: within
``SURFACE_BAND_BRICKS`` of a brick span of the isosurface, every point is
guaranteed to fall inside a stored brick, so the error is at most
``√3·h``. That band is what :func:`build_brick_grid`'s occupancy test is
derived from, rather than the other way round — a brick is stored exactly
when the band can reach into it.

Outside the band the answer is still a valid lower bound but a looser
one, and the only thing it costs is sphere-tracing steps. The band is
half a brick wide rather than a voxel because the shader does not only
ask for the surface: ``calcNormal``'s central differences and
``calcAO``'s short rays sample around a hit point, and a normal computed
partly from bricked and partly from bounded values would shade wrong at
brick boundaries — a seam that no test of the *distance* would catch.

Cost is per distinct part, not per instance
-------------------------------------------
A grid is built from a part's *local* field, so ten thousand instances of
four parts need four grids. That is the same property stage 1 established
for shader source, and it is why the mid tier scales at all: instance
count buys transforms, not fields.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

#: Cells along one edge of a brick. A brick therefore stores
#: ``(BRICK_EDGE + 1)³`` corner samples: bricks overlap by one plane of
#: samples on each shared face, so trilinear interpolation inside a brick
#: never needs to reach into a neighbour. That costs
#: ``((B+1)/B)³ = 1.42×`` the samples at B = 8 and removes every seam bug
#: an apron-less layout would otherwise produce at brick boundaries.
BRICK_EDGE = 8

#: Half the diagonal of a unit cell, ``√3/2``. The amount a trilinear
#: interpolation of a 1-Lipschitz field can overstate it, in units of the
#: cell size — see the module docstring. It is a bound, not a tuning
#: constant, and it is what :func:`sample` subtracts.
SAFETY_FACTOR = math.sqrt(3.0) / 2.0

#: How wide the accurate band around the surface is, in brick spans. A
#: point within this of the isosurface is guaranteed to be inside a stored
#: brick — the occupancy test in :func:`build_brick_grid` is derived from
#: this number and nothing else. Half a brick covers the shader's normal
#: and AO taps as well as the hit point itself; see the module docstring.
SURFACE_BAND_BRICKS = 0.5

#: How far the isosurface of a cached part may move, in pixels, before
#: the switch into this tier is visible. Half a pixel: below the sampling
#: rate of the image the tier is being chosen for.
POP_BUDGET_PX = 0.5

#: The mid tier's screen band, as a bounding-sphere radius in pixels.
#: §3's table is written in screen *area* — mid is ~16²–64² px — and
#: :func:`kenforma.gpu.culling.projected_radius_px` reports a radius, so
#: these are those bounds halved.
MID_TIER_MIN_RADIUS_PX = 8.0
MID_TIER_MAX_RADIUS_PX = 32.0

#: How much a cached part's silhouette may grow relative to its own
#: width when seen along its thinnest axis. A quarter: enough that a
#: slab still reads as a slab, and derived into
#: :func:`min_cells_across_thinnest` rather than applied by eye.
#:
#: The pop budget above governs *displacement in pixels*, which is the
#: right measure for a compact part and the wrong one for a thin plate
#: seen edge-on: there the whole silhouette is the thickness, so a
#: half-pixel displacement can be a tenfold change in apparent area.
#: Measured — the starfighter's wing covers 2 px at an 8 px switch
#: radius and its cached version covers 22 (`kenforma/gpu/pop_metric.py`).
EDGE_ON_GROWTH_BUDGET = 0.25


def min_cells_across_thinnest(budget: float = EDGE_ON_GROWTH_BUDGET) -> float:
    """How many cells a part's thinnest extent must span to be cacheable.

    The inflation is ``(√3/2)·h`` on each side, so a slab of thickness
    ``T`` grows by ``√3·h`` relative to ``T`` — and with ``cells = T/h``
    that is ``√3 / cells``. Bounding it by ``budget`` gives

        cells ≥ √3 / (2·budget)

    which at the default is **3.46**. That is not a chosen number and it
    is not a fitted one.

    It was first justified by "the wing spans 1.12 cells across its
    thickness at 8 px and 4.44 at 32 px, and 3.46 sits between them".
    Those numbers are ``0.006 / (0.150 / resolution)`` exactly — the
    150 mm × 6 mm plate the tests use as a stand-in, not
    ``starfighter_wing``, whose box is 0.50 × 0.13 × 0.25 m (#3277).
    Measured on the wing's own field by :func:`solid_thickness_cells`
    the same quantity is **0.49** cells at 8 px and **2.67** at 32 px,
    so the floor does not sit between them: the wing is under it at
    both ends of the band and is refused across the whole band.

    That agrees with the pop metric better than the old reading did. The
    wing's measured silhouette displacement at a 32 px switch is 1.00 px
    against a :data:`POP_BUDGET_PX` of 0.5 — over budget, so refusing it
    there is right and caching it was not.

    What still stands is the derivation itself, which is the only reason
    to trust the number: it comes from bounding the edge-on growth, not
    from fitting a curve to two points.
    """
    if budget <= 0.0:
        raise ValueError('budget must be positive')
    return math.sqrt(3.0) / (2.0 * float(budget))


def cells_across_thinnest(bbox_min, bbox_max, resolution: int) -> float:
    """Cells spanning the part's smallest extent at that resolution.

    ``resolution`` is cells across the *largest* extent — which is what
    :func:`resolution_for_pixels` returns and what
    :func:`build_brick_grid` takes — so this is simply the aspect ratio
    times it.
    """
    lo = np.asarray(bbox_min, dtype=np.float64).reshape(3)
    hi = np.asarray(bbox_max, dtype=np.float64).reshape(3)
    extent = np.abs(hi - lo)
    largest = float(np.max(extent))
    if largest <= 0.0:
        return 0.0
    return float(np.min(extent)) / largest * float(resolution)


#: Samples per cell edge in the refinement pass of the thickness
#: measurement. A maximum over samples can only underestimate — the
#: thickest interior point rarely lands on one — and for a 1-Lipschitz
#: field the true maximum is within ``(√3/2)·spacing`` of the best
#: sample. At two per cell that bound is **0.43 cells**, against a floor
#: of 3.46. An unbounded bias would decide the answer.
THICKNESS_SAMPLES_PER_CELL = 2

#: Points evaluated per chunk. The running maximum is all that is kept,
#: so a part of any size costs a bounded amount of memory.
_THICKNESS_WORKSET = 400_000


def _lattice_max_interior(sdf_fn, lo, hi, step):
    """``(best, points, values)`` for a lattice of the given spacing.

    ``best`` is the largest interior clearance found. The samples come
    back too, because the refinement pass needs to know *where* to look.
    """
    counts = [max(1, int(math.ceil(float(e) / step))) for e in (hi - lo)]
    axes = [lo[i] + (np.arange(counts[i]) + 0.5) * step for i in range(3)]
    per_slab = max(1, counts[1] * counts[2])
    slabs = max(1, min(counts[0], _THICKNESS_WORKSET // per_slab))

    best = 0.0
    kept_pts, kept_vals = [], []
    for start in range(0, counts[0], slabs):
        xs = axes[0][start:start + slabs]
        pts = np.stack(np.meshgrid(xs, axes[1], axes[2], indexing='ij'),
                       axis=-1).reshape(-1, 3)
        clearance = -np.asarray(sdf_fn(pts), dtype=np.float64).ravel()
        if not clearance.size:
            continue
        best = max(best, float(np.max(clearance)))
        # Only interior samples can ever be the deepest point, and on a
        # thin part they are a small fraction of the box.
        inside = clearance > 0.0
        if np.any(inside):
            kept_pts.append(pts[inside])
            kept_vals.append(clearance[inside])

    if not kept_pts:
        return 0.0, None, None
    return best, np.concatenate(kept_pts), np.concatenate(kept_vals)


def solid_thickness_cells(sdf_fn, bbox_min, bbox_max, resolution: int,
                          margin: float = 0.05) -> float:
    """Cells spanning the part's **solid** where it is thickest.

    Twice the largest interior clearance, over the cell size — for a slab
    that is its thickness, for a cylinder its diameter, which is the
    quantity :func:`min_cells_across_thinnest` was derived against.

    This exists because :func:`cells_across_thinnest` measures the
    *bounding box* and the thing that pops is the geometry inside it. The
    starfighter wing is an aerofoil in a box that is not thin: at an 8 px
    switch radius its box spans 10.02 cells and its solid spans 0.49, and
    the rule written from the wing's own pop therefore never fired on the
    wing, or on anything else that ships.

    Two passes, because one at the accuracy required cost nineteen times
    what building the grid does. A coarse lattice at one sample per cell
    finds a lower bound ``m``; the field is 1-Lipschitz, so no point
    farther than ``√3·step`` below ``m`` can hold the true maximum, and
    only the samples above that line are resampled at
    :data:`THICKNESS_SAMPLES_PER_CELL` per cell. Discarding the rest is a
    proof, not a heuristic.

    The answer is a lower bound on the truth by at most 0.43 cells, and a
    refusal is the direction that error runs in — a part wrongly refused
    is traced exactly, which is slower and not wrong.

    What it cannot see is a thin *feature* on an otherwise thick part: a
    fin on a fuselage leaves the largest inscribed sphere where it was.
    That is a real limit, and it is smaller than the one it replaces,
    which could not see a thin part at all.
    """
    lo = np.asarray(bbox_min, dtype=np.float64).reshape(3)
    hi = np.asarray(bbox_max, dtype=np.float64).reshape(3)
    if np.any(hi < lo):
        raise ValueError('bbox_max must not be below bbox_min')
    if resolution < 1:
        raise ValueError('resolution must be at least 1')

    largest = float(np.max(hi - lo))
    if largest <= 0.0:
        largest = 1e-3
    pad = largest * float(margin)
    lo, hi = lo - pad, hi + pad
    voxel_m = float(np.max(hi - lo)) / float(resolution)

    coarse_step = voxel_m
    best, pts, vals = _lattice_max_interior(sdf_fn, lo, hi, coarse_step)
    if pts is None:
        return 0.0

    # Every cell whose sample is within √3·step of the best could still
    # contain the maximum; nothing else can.
    live = pts[vals >= best - math.sqrt(3.0) * coarse_step]

    fine_step = voxel_m / float(THICKNESS_SAMPLES_PER_CELL)
    offsets = np.arange(-1, 2) * fine_step
    grid = np.stack(np.meshgrid(offsets, offsets, offsets, indexing='ij'),
                    axis=-1).reshape(-1, 3)
    for start in range(0, len(live), max(1, _THICKNESS_WORKSET // len(grid))):
        block = live[start:start + max(1, _THICKNESS_WORKSET // len(grid))]
        probe = (block[:, None, :] + grid[None, :, :]).reshape(-1, 3)
        clearance = -np.asarray(sdf_fn(probe), dtype=np.float64).ravel()
        if clearance.size:
            best = max(best, float(np.max(clearance)))

    return 2.0 * best / voxel_m


#: Multiplicative dead band on the tier boundaries. An instance drifting
#: across a threshold — a slow orbit, a part at exactly 64 px — would
#: otherwise change representation every frame, and the pop the exit
#: criterion forbids is most visible when it happens repeatedly. An
#: instance already in a tier keeps it until it is this far past the
#: boundary it entered by.
TIER_HYSTERESIS = 1.15


@dataclass(frozen=True)
class BrickGrid:
    """A sparse brick grid over one part's local-space field.

    ``atlas`` is ``(n_stored, B+1, B+1, B+1)`` float32 — one contiguous
    block of corner samples per stored brick, in the order the
    indirection table refers to them. It is deliberately not yet a
    texture: the GL half reshapes it into a 3D atlas at upload, and the
    packing that can be *wrong* is the indexing, which is here.

    ``indirection`` is ``(nbx, nby, nbz)`` int32: the atlas index of that
    brick, or -1 for a brick with no surface in it. ``centre_d`` is the
    same shape, float32, and holds the field at each brick's centre —
    which is all an empty brick needs, since the Lipschitz bound from a
    single sample beats any constant stored for the whole brick.
    """

    origin: np.ndarray          # (3,) world/local position of corner sample 0
    voxel_m: float              # cell size, metres
    brick_dims: tuple           # (nbx, nby, nbz)
    indirection: np.ndarray     # (nbx, nby, nbz) int32
    centre_d: np.ndarray        # (nbx, nby, nbz) float32
    atlas: np.ndarray           # (n_stored, B+1, B+1, B+1) float32
    brick_edge: int = BRICK_EDGE

    @property
    def cell_dims(self) -> tuple:
        """Cells along each axis — bricks times the brick edge."""
        return tuple(n * self.brick_edge for n in self.brick_dims)

    @property
    def bbox_min(self) -> np.ndarray:
        return self.origin.copy()

    @property
    def bbox_max(self) -> np.ndarray:
        return self.origin + np.asarray(self.cell_dims) * self.voxel_m

    @property
    def n_stored(self) -> int:
        return int(self.atlas.shape[0])

    @property
    def n_bricks(self) -> int:
        return int(np.prod(self.brick_dims))

    @property
    def occupancy(self) -> float:
        """Fraction of bricks that hold samples.

        The number that says whether sparsity is paying: a solid block
        would be near 1.0, a thin shell near ``1/nb``. A part is a
        surface, so this should fall as resolution rises.
        """
        return self.n_stored / max(1, self.n_bricks)

    @property
    def brick_span_m(self) -> float:
        """One brick's edge in metres."""
        return self.voxel_m * self.brick_edge

    def surface_band_m(self) -> float:
        """How far from the surface the grid is guaranteed accurate.

        Inside this band a point is certainly in a stored brick, so
        :meth:`max_error_m` applies. Outside it the answer is a valid
        lower bound and nothing more.
        """
        return SURFACE_BAND_BRICKS * self.brick_span_m

    def memory_bytes(self) -> int:
        """What the GPU would hold: the atlas plus both index planes."""
        return int(self.atlas.nbytes + self.indirection.nbytes
                   + self.centre_d.nbytes)

    def max_error_m(self) -> float:
        """Bound on ``true − reconstructed``, in metres.

        ``√3·h``: the interpolant is within ``(√3/2)·h`` either way, and
        the safety shift moves the whole reconstruction down by that much
        again. Every value returned by :func:`sample` is inside
        ``[f(p) − √3·h, f(p)]``.
        """
        return 2.0 * SAFETY_FACTOR * self.voxel_m

    def inflation_m(self) -> float:
        """How far the cached isosurface can sit outside the true one.

        Half of :meth:`max_error_m`, and the one that is visible: the
        error is one-sided by construction, so the part grows and never
        shrinks.
        """
        return SAFETY_FACTOR * self.voxel_m


def _sample_lattice(sdf_fn, origin, voxel_m, shape) -> np.ndarray:
    """Evaluate ``sdf_fn`` on a lattice of corner positions."""
    ix, iy, iz = (np.arange(n, dtype=np.float64) for n in shape)
    gx, gy, gz = np.meshgrid(ix, iy, iz, indexing='ij')
    pts = np.stack([origin[0] + gx * voxel_m,
                    origin[1] + gy * voxel_m,
                    origin[2] + gz * voxel_m], axis=-1)
    return np.asarray(sdf_fn(pts), dtype=np.float64).reshape(shape)


def build_brick_grid(sdf_fn, bbox_min, bbox_max, *,
                     resolution: int = 64,
                     brick_edge: int = BRICK_EDGE,
                     margin: float = 0.05) -> BrickGrid:
    """Build a sparse brick grid for one part's field.

    Parameters
    ----------
    sdf_fn
        ``(..., 3) -> (...)``, the part's signed distance in its own
        local frame. It must be 1-Lipschitz — a true distance, not a
        scaled or clamped one — because every bound here rests on that.
        On the laptop this is the GPU evaluating the same
        ``sdf_partdef_k`` the tracer uses, which is what keeps the cached
        tier and the exact tier from drifting apart; in the cloud tier it
        is an analytic field from :mod:`kenforma.gpu.sdf`.
    bbox_min, bbox_max
        The part's local-space bounds. Expanded by ``margin`` (a fraction
        of the largest extent) so the surface is strictly interior and
        the outside-the-box branch of :func:`sample` is never asked about
        a point near the surface.
    resolution
        Target cells across the largest extent, rounded up to whole
        bricks. :func:`resolution_for_pixels` derives it from the screen
        size at which the tier switches, which is the only principled
        source for it.

    Two passes, and only the second is expensive: brick centres decide
    occupancy (``(n/B)³`` evaluations), then only the surface-crossing
    bricks are sampled at full rate.
    """
    lo = np.asarray(bbox_min, dtype=np.float64).reshape(3)
    hi = np.asarray(bbox_max, dtype=np.float64).reshape(3)
    if np.any(hi < lo):
        raise ValueError('bbox_max must not be below bbox_min')
    if resolution < 1:
        raise ValueError('resolution must be at least 1')
    if brick_edge < 1:
        raise ValueError('brick_edge must be at least 1')

    extent = hi - lo
    largest = float(np.max(extent))
    if largest <= 0.0:
        # A degenerate part — a sketch with no depth, or a single point.
        # Give it one brick of an arbitrary small size rather than
        # dividing by zero; the field is still sampled honestly.
        largest = 1e-3
    pad = largest * float(margin)
    lo = lo - pad
    hi = hi + pad
    extent = hi - lo
    largest = float(np.max(extent))

    voxel_m = largest / float(resolution)

    # Whole bricks in every axis, at least one, and always enough to
    # cover the padded box.
    brick_dims = tuple(
        max(1, int(math.ceil(float(e) / (voxel_m * brick_edge))))
        for e in extent)

    # Pass 1 — occupancy from brick centres.
    #
    # The surface can only enter a brick whose centre is within the
    # brick's own half diagonal of it, because the field is 1-Lipschitz.
    # One extra cell of slack covers the shared sample planes on the
    # brick's faces, which belong to it as well as to its neighbour.
    brick_span = voxel_m * brick_edge
    brick_radius = SAFETY_FACTOR * brick_span   # half diagonal of a brick
    centres_origin = lo + 0.5 * brick_span
    centre_d = _sample_lattice(sdf_fn, centres_origin, brick_span, brick_dims)

    # A brick is stored exactly when the surface band can reach into it.
    # The band is SURFACE_BAND_BRICKS spans wide; a point p in it has
    # |f(p)| <= band, and |f(centre) - f(p)| <= brick_radius because the
    # field is 1-Lipschitz and p is in this brick. So any brick the band
    # touches satisfies |f(centre)| <= brick_radius + band, and this test
    # is that statement with nothing added. Widen the band and more
    # bricks are stored; the two cannot drift apart.
    band = SURFACE_BAND_BRICKS * brick_span
    occupied = np.abs(centre_d) <= (brick_radius + band)

    indirection = np.full(brick_dims, -1, dtype=np.int32)

    idx = np.flatnonzero(occupied.reshape(-1))
    indirection.reshape(-1)[idx] = np.arange(idx.size, dtype=np.int32)

    # Pass 2 — full-rate samples, only where the surface is.
    b1 = brick_edge + 1
    atlas = np.zeros((idx.size, b1, b1, b1), dtype=np.float32)
    if idx.size:
        coords = np.array(np.unravel_index(idx, brick_dims)).T
        for slot, (bi, bj, bk) in enumerate(coords):
            brick_origin = lo + np.array([bi, bj, bk]) * brick_span
            atlas[slot] = _sample_lattice(
                sdf_fn, brick_origin, voxel_m, (b1, b1, b1)).astype(np.float32)

    return BrickGrid(origin=lo, voxel_m=voxel_m, brick_dims=brick_dims,
                     indirection=indirection,
                     centre_d=centre_d.astype(np.float32),
                     atlas=atlas, brick_edge=brick_edge)


def sample(grid: BrickGrid, points) -> np.ndarray:
    """Reconstruct the field at ``points`` — a lower bound, always.

    This is the specification of what the fragment shader will do, in the
    sense ``kenforma.bvh.scene_distance`` is the specification of the
    emitted BVH traversal: the GL half is a transcription of this, and a
    test holds the two together. Everything the module docstring promises
    is promised about this function.
    """
    p = np.asarray(points, dtype=np.float64)
    single = (p.ndim == 1)
    p = p.reshape(-1, 3)

    lo = grid.bbox_min
    hi = grid.bbox_max
    clamped = np.clip(p, lo, hi)
    outside = np.linalg.norm(p - clamped, axis=-1)

    # Cell containing the clamped point, and the fraction within it.
    cells = np.asarray(grid.cell_dims)
    fi = (clamped - lo) / grid.voxel_m
    i0 = np.floor(fi).astype(np.int64)
    i0 = np.clip(i0, 0, cells - 1)          # the far face belongs to the last cell
    frac = fi - i0

    B = grid.brick_edge
    brick = i0 // B
    local = i0 - brick * B

    flat_brick = np.ravel_multi_index(
        (brick[:, 0], brick[:, 1], brick[:, 2]), grid.brick_dims)
    slot = grid.indirection.reshape(-1)[flat_brick]
    filled = slot >= 0

    # Empty brick: the Lipschitz bound from its centre sample. Tighter
    # than any constant stored for the whole brick, and it costs one
    # length() in the shader instead of a fetch.
    span = grid.voxel_m * grid.brick_edge
    centres = lo + (brick.astype(np.float64) + 0.5) * span
    out = (grid.centre_d.reshape(-1)[flat_brick].astype(np.float64)
           - np.linalg.norm(clamped - centres, axis=-1))

    if np.any(filled):
        s = slot[filled]
        lx, ly, lz = local[filled, 0], local[filled, 1], local[filled, 2]
        fx = frac[filled, 0][:, None]
        fy = frac[filled, 1][:, None]
        fz = frac[filled, 2][:, None]

        # The eight corners of the cell, all inside this brick's own block
        # because a brick stores B+1 samples per axis.
        c = grid.atlas[s[:, None],
                       (lx[:, None] + np.array([0, 0, 0, 0, 1, 1, 1, 1])),
                       (ly[:, None] + np.array([0, 0, 1, 1, 0, 0, 1, 1])),
                       (lz[:, None] + np.array([0, 1, 0, 1, 0, 1, 0, 1]))]
        c = c.astype(np.float64)

        w = np.concatenate([
            (1 - fx) * (1 - fy) * (1 - fz), (1 - fx) * (1 - fy) * fz,
            (1 - fx) * fy * (1 - fz),       (1 - fx) * fy * fz,
            fx * (1 - fy) * (1 - fz),       fx * (1 - fy) * fz,
            fx * fy * (1 - fz),             fx * fy * fz,
        ], axis=1)

        interp = np.sum(c * w, axis=1)
        out[filled] = interp - SAFETY_FACTOR * grid.voxel_m

    # Outside the box: the surface is inside it, so the distance to the
    # box is a lower bound; so is the interior bound minus the distance
    # travelled to reach the box. Take the larger — both are valid.
    ext = outside > 0.0
    if np.any(ext):
        out[ext] = np.maximum(outside[ext], out[ext] - outside[ext])

    return float(out[0]) if single else out


def resolution_for_pixels(radius_px: float,
                          budget_px: float = POP_BUDGET_PX) -> int:
    """Cells across the part needed to keep the switch invisible.

    At the moment a part is handed to this tier its bounding sphere
    covers ``radius_px`` pixels, so one pixel is ``R_world / radius_px``
    metres — the projection cancels, which is why no camera is needed
    here. The visible error is the inflation ``(√3/2)·h`` (see the module
    docstring), so::

        (√3/2)·h · radius_px / R_world  ≤  budget_px

    and with the largest extent no more than ``2·R_world``, the cells
    across the part come to ``√3 · radius_px / budget_px``.

    At the top of the mid band — 32 px radius, a 64-pixel part — and half
    a pixel of budget that is **111 cells across, 14 bricks**. Measured
    on a sphere: 874 of 2 744 bricks stored, **2.6 MB per distinct part**.
    At the band's bottom, 8 px radius, it is 28 cells and 175 KB. Ten
    thousand instances of four parts pay the larger figure four times,
    which is nothing; a scene with *hundreds* of distinct parts all at
    the band's top would pay gigabytes, and that — not instance count —
    is the mid tier's real limit.

    Resolution is linear in the switch radius and storage goes as its
    square, so the band's **upper** edge is what costs. Lowering the
    near/mid boundary is therefore the cheapest lever there is on this
    tier, and it is a decision for a measurement rather than for this
    docstring.
    """
    if radius_px <= 0.0:
        return 1
    if budget_px <= 0.0:
        raise ValueError('budget_px must be positive')
    return max(1, int(math.ceil(2.0 * SAFETY_FACTOR
                                * float(radius_px) / float(budget_px))))


def assign_mid_tier(tiers, radii_px, has_grid, previous_tiers=None) -> list:
    """Upgrade traced instances in the mid band to the brick tier.

    Deliberately separate from :func:`kenforma.gpu.culling.select_tiers`
    rather than folded into it. Stage 2's selector is what a scene with
    no cached representation should still get, and an instance may only
    be moved to :data:`kenforma.gpu.culling.TIER_BRICK` when a grid for
    its part actually exists — otherwise the tier names a representation
    the shader cannot fetch, and the part vanishes. ``has_grid`` is that
    fact, per instance, and nothing is upgraded without it.

    ``previous_tiers`` is last frame's assignment, if there is one. With
    it, the band's edges get :data:`TIER_HYSTERESIS` of dead zone in the
    direction that would change the answer, so a part sitting on a
    threshold does not alternate representations every frame.

    Never touches an instance the cull skipped: a skipped instance is
    settled, and re-adding it here would undo an exact decision with an
    approximate one.
    """
    from kenforma.gpu.culling import TIER_BRICK, TIER_TRACE

    out = list(tiers)
    for i, tier in enumerate(out):
        if tier != TIER_TRACE:
            continue
        if i >= len(has_grid) or not has_grid[i]:
            continue
        r = float(radii_px[i]) if i < len(radii_px) else 0.0
        was_brick = (previous_tiers is not None
                     and i < len(previous_tiers)
                     and previous_tiers[i] == TIER_BRICK)
        if was_brick:
            lo_edge = MID_TIER_MIN_RADIUS_PX / TIER_HYSTERESIS
            hi_edge = MID_TIER_MAX_RADIUS_PX * TIER_HYSTERESIS
        else:
            lo_edge = MID_TIER_MIN_RADIUS_PX
            hi_edge = MID_TIER_MAX_RADIUS_PX
        if lo_edge <= r <= hi_edge:
            out[i] = TIER_BRICK
    return out
