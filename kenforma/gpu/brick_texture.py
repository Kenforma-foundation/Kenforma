"""
kenforma.gpu.brick_texture
==========================
A scene's brick grids, packed into the three textures the shader will
read. R1 stage 3c's CPU half.

The division of labour
----------------------
:mod:`kenforma.gpu.brick_grid` owns *what one grid is* — how a part's
field is subdivided and what the reconstruction is guaranteed to be.
This owns *how several grids become GPU state*: where each part's bricks
live in a shared atlas, how a fetch finds them, and what the per-part
constants are. As with :mod:`kenforma.gpu.material_texture`, the upload
itself needs a context and lives in the viewport; everything that can be
*wrong* about the addressing is here, where the cloud tier can test it.

Three textures, and why three
-----------------------------
``GL_TEXTURE_3D`` and ``texelFetch`` are core GL 3.3, so none of this
needs an extension or a compute shader.

**The sample atlas** — ``R32F``, 3-D. Every stored brick of every
distinct part, each occupying a ``(B+1)³`` slot. Slots are packed in
scan order into a roughly cubic arrangement, so the atlas stays small in
every axis rather than long in one.

**The index texture** — ``RG32F``, 3-D. One texel per brick of every
part, parts stacked along Z. ``R`` is the brick's slot in the sample
atlas, or ``EMPTY_SLOT`` for a brick with no surface in it; ``G`` is that
brick's centre distance, which is what an empty brick answers from.

Those two are one texture rather than two **because they must agree**. A
brick's slot and its centre bound are read in a single fetch, so a
resize, a reorder or a partial upload cannot leave one describing a grid
the other has moved on from — the same failure the design doc records
for per-instance transforms and BVH bounds, which "must move together"
because bounds gone stale against transforms make the prune wrong.

**The part parameter texture** — ``RGBA32F``, 2-D, three texels per
distinct part: grid origin and voxel size, brick dimensions and the
part's Z offset into the index texture, and the atlas dimensions in
slots. Everything a fetch needs that is not per-brick.

Keeping the guarantee across the texture boundary
--------------------------------------------------
:mod:`kenforma.gpu.brick_grid` promises one thing: the reconstruction
never *over*states the distance, so a sphere trace cannot step through a
surface. A texture is float32, and the grid's origin and voxel size are
float64 in memory, so storing them costs a little precision — and a
perturbed origin is equivalent to querying the field a few nanometres
away from where the caller asked. The field is 1-Lipschitz, so the answer
can then exceed the true distance by that same few nanometres, and the
guarantee would hold "approximately", which is a different and much
weaker claim.

So :func:`pack_brick_textures` subtracts that error from every stored
sample, bounded from the values themselves rather than guessed::

    eps = eps32 * (√3 · max|origin| + |extent|)

— the first term the origin's rounding, the second the voxel size's
rounding accumulated across the grid — times
:data:`PACK_MARGIN_FACTOR`. For a part 100 mm across that is about
**0.1 nm**, against a grid error measured in *millimetres*: it costs
nothing and it means the packed reconstruction is a lower bound in the
same strict sense the unpacked one is, which is what a test can then
assert as an inequality rather than as a tolerance.

What the ceiling actually is
----------------------------
GL 3.3 guarantees ``GL_MAX_3D_TEXTURE_SIZE`` of only **256**, so the
atlas is sized to that by default (:data:`MAX_ATLAS_EDGE`) rather than to
whatever a desktop card happens to allow. At ``B = 8`` a slot is 9
voxels, so 256 gives 28 slots per axis and **21 952 slots** in total —
67 MB at ``R32F``.

Stage 3b measured the mid tier at 874 stored bricks per part at the top
of its screen band, so that budget is about **25 distinct parts** at full
resolution, and proportionally more lower down the band. This is the same
limit stage 3a's memory table implies, arrived at from the other
direction, and it is worth stating plainly: **the mid tier's ceiling is
distinct-part count, not instance count**. Ten thousand instances of four
parts fit easily; four hundred distinct parts all at the band's top do
not. :func:`plan_atlas` reports the overflow rather than silently
truncating, because a truncated atlas is parts rendering as empty space.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.gpu.brick_grid import BrickGrid

#: What the index texture's R channel holds for a brick with no surface
#: in it. Negative, so a shader can branch on ``< 0.0`` without knowing
#: how many slots exist. Exactly representable in float32, as every slot
#: index below 2^24 is.
EMPTY_SLOT = -1.0

#: Texels per distinct part in the parameter texture.
PARAM_TEXELS = 3

#: Parameter texel layout. Named so the packer and the shader cannot
#: drift apart silently; a test asserts the shader fetches these.
ORIGIN_TEXEL = 0        # origin.xyz, voxel_m
BRICK_DIMS_TEXEL = 1    # brick_dims.xyz, index-texture z offset
ATLAS_TEXEL = 2         # atlas slot dims.xyz, brick_edge

#: Multiplier on the float32 addressing error the packing introduces.
#: Four, because the derivation below bounds the error and the margin
#: should be comfortably clear of the bound rather than exactly on it;
#: what it buys costs a few nanometres of extra inflation.
PACK_MARGIN_FACTOR = 4.0

#: The GL 3.3 guarantee for ``GL_MAX_3D_TEXTURE_SIZE``. The atlas is
#: sized to this rather than to a particular card's limit: a scene that
#: fits here fits everywhere, and one that does not is a scene to report
#: rather than to hope about.
MAX_ATLAS_EDGE = 256


def _slot_dims(n_slots: int, slot_edge: int,
               max_edge: int = MAX_ATLAS_EDGE) -> tuple:
    """A roughly cubic slot arrangement holding ``n_slots``.

    Cubic rather than a long strip because a 3-D texture is allocated in
    every axis at once: 21 952 slots in one row would need an axis of
    197 568 voxels, which no driver will give and which wastes nothing
    only if the other two axes are one slot deep.
    """
    per_axis = max(1, max_edge // slot_edge)
    if n_slots <= 0:
        return (1, 1, 1)
    side = int(math.ceil(n_slots ** (1.0 / 3.0)))
    sx = min(side, per_axis)
    sy = min(max(1, int(math.ceil(math.sqrt(n_slots / sx)))), per_axis)
    sz = int(math.ceil(n_slots / (sx * sy)))
    return (sx, sy, sz)


def pack_margin(origin, voxel_m: float, cell_dims) -> float:
    """How far float32 parameters can move a query point, in metres.

    The origin rounds to float32 with a relative error of one machine
    epsilon per component, and the voxel size does too — the latter
    accumulating across the grid's whole extent. Both act as a
    displacement of the point being asked about, and a 1-Lipschitz field
    answers a displaced question with a proportionally displaced answer.

    Written in terms of the three values the **parameter texture already
    carries**, deliberately: the shader can recompute it in three lines
    rather than being handed a fourth texel to keep in step with the
    first three. One formula, two languages, pinned by a test.
    """
    eps32 = float(np.finfo(np.float32).eps)
    origin_err = math.sqrt(3.0) * float(np.max(np.abs(origin))) * eps32
    extent = float(np.max(np.asarray(cell_dims))) * float(voxel_m)
    return PACK_MARGIN_FACTOR * (origin_err + extent * eps32)


def _pack_margin(grid: BrickGrid) -> float:
    """:func:`pack_margin` for a grid that has not been packed yet."""
    return pack_margin(grid.origin, grid.voxel_m, grid.cell_dims)


def plan_atlas(grids, max_edge: int = MAX_ATLAS_EDGE) -> dict:
    """How the scene's grids would be laid out, and whether they fit.

    Separate from :func:`pack_brick_textures` so a caller can find out
    what a tier assignment would cost before paying for it — and so the
    overflow case has a name. A scene that does not fit is reported, not
    truncated: a truncated atlas renders parts as empty space, which
    reads as a modelling bug rather than as a budget.
    """
    grids = list(grids)
    if not grids:
        return {'n_parts': 0, 'n_slots': 0, 'slot_edge': 0,
                'atlas_slots': (0, 0, 0), 'atlas_voxels': (0, 0, 0),
                'atlas_bytes': 0, 'index_texels': (0, 0, 0),
                'index_bytes': 0, 'fits': True, 'overflow_slots': 0}

    edges = {g.brick_edge for g in grids}
    if len(edges) != 1:
        raise ValueError(f'grids disagree on brick_edge: {sorted(edges)}')
    slot_edge = grids[0].brick_edge + 1

    n_slots = sum(g.n_stored for g in grids)
    per_axis = max(1, max_edge // slot_edge)
    capacity = per_axis ** 3
    slots = _slot_dims(min(n_slots, capacity), slot_edge, max_edge)
    voxels = tuple(s * slot_edge for s in slots)

    ix = max(g.brick_dims[0] for g in grids)
    iy = max(g.brick_dims[1] for g in grids)
    iz = sum(g.brick_dims[2] for g in grids)

    return {
        'n_parts': len(grids),
        'n_slots': n_slots,
        'slot_edge': slot_edge,
        'atlas_slots': slots,
        'atlas_voxels': voxels,
        'atlas_bytes': int(np.prod(voxels)) * 4,
        'index_texels': (ix, iy, iz),
        'index_bytes': ix * iy * iz * 2 * 4,
        'fits': n_slots <= capacity,
        'overflow_slots': max(0, n_slots - capacity),
    }


class PackedBrickTextures:
    """The three arrays, ready for ``glTexImage3D``/``glTexImage2D``.

    ``atlas`` is ``(z, y, x)`` float32 in the order GL wants for a 3-D
    texture upload; ``index`` is ``(z, y, x, 2)`` float32; ``params`` is
    ``(n_parts, PARAM_TEXELS, 4)`` float32.
    """

    __slots__ = ('atlas', 'index', 'params', 'plan')

    def __init__(self, atlas, index, params, plan):
        self.atlas = atlas
        self.index = index
        self.params = params
        self.plan = plan

    def memory_bytes(self) -> int:
        return int(self.atlas.nbytes + self.index.nbytes
                   + self.params.nbytes)


def pack_brick_textures(grids, max_edge: int = MAX_ATLAS_EDGE
                        ) -> PackedBrickTextures:
    """Pack one grid per distinct part into the three textures.

    ``grids`` is indexed by *distinct part*, not by instance: an instance
    carries the index of its part's row in ``params``, and ten thousand
    instances of four parts pack four grids. That is the property the
    whole tier rests on, and it is why this function has no notion of an
    instance at all.

    Raises :class:`ValueError` if the scene does not fit — see
    :func:`plan_atlas` for why that is not a truncation.
    """
    grids = list(grids)
    plan = plan_atlas(grids, max_edge)
    if not plan['fits']:
        raise ValueError(
            f"{plan['n_slots']} bricks exceed the atlas's "
            f"{plan['n_slots'] - plan['overflow_slots']} slots at "
            f"max_edge={max_edge}; reduce the mid tier's resolution or "
            f"its screen band")

    if not grids:
        return PackedBrickTextures(
            np.zeros((1, 1, 1), dtype=np.float32),
            np.zeros((1, 1, 1, 2), dtype=np.float32),
            np.zeros((1, PARAM_TEXELS, 4), dtype=np.float32), plan)

    slot_edge = plan['slot_edge']
    sx, sy, sz = plan['atlas_slots']
    ax, ay, az = plan['atlas_voxels']
    atlas = np.zeros((az, ay, ax), dtype=np.float32)

    ix, iy, iz = plan['index_texels']
    index = np.zeros((iz, iy, ix, 2), dtype=np.float32)
    index[..., 0] = EMPTY_SLOT

    params = np.zeros((len(grids), PARAM_TEXELS, 4), dtype=np.float32)

    slot = 0
    z_off = 0
    for part, g in enumerate(grids):
        # See "Keeping the guarantee across the texture boundary": the
        # float32 origin and voxel size move the query point by up to
        # this much, and a 1-Lipschitz field can then read that much
        # high. Taken off the stored values so the packed reconstruction
        # stays a lower bound in the strict sense, not the approximate
        # one.
        margin = _pack_margin(g)

        # Sample slots, in the grid's own atlas order.
        for local in range(g.n_stored):
            s = slot + local
            cx = s % sx
            cy = (s // sx) % sy
            cz = s // (sx * sy)
            block = g.atlas[local] - margin           # (b1, b1, b1) in x,y,z
            atlas[cz * slot_edge:(cz + 1) * slot_edge,
                  cy * slot_edge:(cy + 1) * slot_edge,
                  cx * slot_edge:(cx + 1) * slot_edge] = block.transpose(2, 1, 0)

        # Index texels: this part's bricks, offset in z, slot indices
        # shifted into the shared atlas.
        bx, by, bz = g.brick_dims
        local_idx = g.indirection.astype(np.float64)
        shifted = np.where(local_idx >= 0, local_idx + slot, EMPTY_SLOT)
        # (x, y, z) -> (z, y, x) for the texture's own order.
        index[z_off:z_off + bz, :by, :bx, 0] = shifted.transpose(2, 1, 0)
        index[z_off:z_off + bz, :by, :bx, 1] = \
            (g.centre_d.astype(np.float64)
             - margin).astype(np.float32).transpose(2, 1, 0)

        params[part, ORIGIN_TEXEL, 0:3] = g.origin
        params[part, ORIGIN_TEXEL, 3] = g.voxel_m
        params[part, BRICK_DIMS_TEXEL, 0:3] = (bx, by, bz)
        params[part, BRICK_DIMS_TEXEL, 3] = z_off
        params[part, ATLAS_TEXEL, 0:3] = (sx, sy, sz)
        params[part, ATLAS_TEXEL, 3] = g.brick_edge

        slot += g.n_stored
        z_off += bz

    return PackedBrickTextures(atlas, index, params, plan)


def unpack_part_params(params: np.ndarray, part: int) -> dict:
    """One part's constants, decoded the way the shader will decode them.

    Written once so a test reads the layout rather than restating it —
    the same reason :func:`kenforma.gpu.material_texture.unpack_material`
    exists.
    """
    row = params[part]
    return {
        'origin': np.array(row[ORIGIN_TEXEL, 0:3], dtype=np.float64),
        'voxel_m': float(row[ORIGIN_TEXEL, 3]),
        'brick_dims': tuple(int(round(float(v)))
                            for v in row[BRICK_DIMS_TEXEL, 0:3]),
        'z_offset': int(round(float(row[BRICK_DIMS_TEXEL, 3]))),
        'atlas_slots': tuple(int(round(float(v)))
                             for v in row[ATLAS_TEXEL, 0:3]),
        'brick_edge': int(round(float(row[ATLAS_TEXEL, 3]))),
    }


def sample_packed(packed: PackedBrickTextures, part: int, points):
    """Reconstruct a part's field from the *packed textures*.

    The specification of what the fragment shader will do, in the sense
    ``kenforma.bvh.scene_distance`` is the specification of the emitted
    BVH traversal. It deliberately reads only what a shader can read —
    the three arrays and the part index — so that a test can assert it
    agrees with :func:`kenforma.gpu.brick_grid.sample` on the original
    grid. Where the two disagree, the packing is wrong; nothing else can
    catch that without a GPU.
    """
    from kenforma.gpu.brick_grid import SAFETY_FACTOR

    p = np.asarray(points, dtype=np.float64)
    single = (p.ndim == 1)
    p = p.reshape(-1, 3)

    cfg = unpack_part_params(packed.params, part)
    origin = cfg['origin']
    h = cfg['voxel_m']
    B = cfg['brick_edge']
    bdims = np.asarray(cfg['brick_dims'])
    sx, sy, _sz = cfg['atlas_slots']
    slot_edge = B + 1

    cells = bdims * B
    hi = origin + cells * h
    clamped = np.clip(p, origin, hi)
    outside = np.linalg.norm(p - clamped, axis=-1)

    fi = (clamped - origin) / h
    i0 = np.clip(np.floor(fi).astype(np.int64), 0, cells - 1)
    frac = fi - i0
    brick = i0 // B
    local = i0 - brick * B

    texel = packed.index[cfg['z_offset'] + brick[:, 2],
                         brick[:, 1], brick[:, 0]]
    slot = texel[:, 0]
    centre_d = texel[:, 1].astype(np.float64)

    span = h * B
    centres = origin + (brick.astype(np.float64) + 0.5) * span
    out = centre_d - np.linalg.norm(clamped - centres, axis=-1)

    filled = slot >= 0.0
    if np.any(filled):
        s = slot[filled].astype(np.int64)
        base_x = (s % sx) * slot_edge
        base_y = ((s // sx) % sy) * slot_edge
        base_z = (s // (sx * sy)) * slot_edge
        lx = local[filled, 0] + base_x
        ly = local[filled, 1] + base_y
        lz = local[filled, 2] + base_z

        ox = np.array([0, 0, 0, 0, 1, 1, 1, 1])
        oy = np.array([0, 0, 1, 1, 0, 0, 1, 1])
        oz = np.array([0, 1, 0, 1, 0, 1, 0, 1])
        c = packed.atlas[lz[:, None] + oz, ly[:, None] + oy,
                         lx[:, None] + ox].astype(np.float64)

        fx = frac[filled, 0][:, None]
        fy = frac[filled, 1][:, None]
        fz = frac[filled, 2][:, None]
        w = np.concatenate([
            (1 - fx) * (1 - fy) * (1 - fz), (1 - fx) * (1 - fy) * fz,
            (1 - fx) * fy * (1 - fz),       (1 - fx) * fy * fz,
            fx * (1 - fy) * (1 - fz),       fx * (1 - fy) * fz,
            fx * fy * (1 - fz),             fx * fy * fz,
        ], axis=1)
        out[filled] = np.sum(c * w, axis=1) - SAFETY_FACTOR * h

    # Outside the box, the same float32 slack applies to the box itself:
    # a box whose corner has rounded outward would let `outside`
    # overstate the distance to a surface that is inside it. Take the
    # margin off here too, so the guarantee holds by the same argument
    # everywhere rather than inside the grid only.
    ext = outside > 0.0
    if np.any(ext):
        margin = pack_margin(origin, h, cells)
        out[ext] = np.maximum(outside[ext] - margin,
                              out[ext] - outside[ext])

    return float(out[0]) if single else out


def build_scene_grids(fields, bounds, radii_px, *,
                      budget_px=None, max_edge: int = MAX_ATLAS_EDGE):
    """One grid per distinct part, sized by where each part sits on screen.

    ``fields`` and ``bounds`` are per distinct part;
    ``radii_px`` is the screen radius each part should be *cached for* —
    normally the largest radius any of its instances reaches in the mid
    band, because a grid too coarse for the nearest instance is the one
    that pops.

    Returns ``(grids, plan)``. The plan is reported even when the scene
    does not fit, so a caller can say by how much.
    """
    from kenforma.gpu import brick_grid as bg

    budget = bg.POP_BUDGET_PX if budget_px is None else budget_px
    grids = []
    for field, (lo, hi), r_px in zip(fields, bounds, radii_px):
        res = bg.resolution_for_pixels(r_px, budget)
        grids.append(bg.build_brick_grid(field, lo, hi, resolution=res))
    return grids, plan_atlas(grids, max_edge)
