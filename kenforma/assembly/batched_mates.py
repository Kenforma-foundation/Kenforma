"""
kenforma.assembly.batched_mates
===============================
Data-driven mate residuals for the assembly solver.

The dense JAX path used to close over each mate as a Python constant and
unroll a residual per mate. That graph is a different program for every
assembly and every edit, so XLA compiled again on every open. This module
packs the mates into one struct-of-arrays per mate type and evaluates each
type with ``jax.vmap``. Instance poses and every mate parameter are
arguments of one module-level jitted function. The compiled program
depends on the *shapes* of those arguments, not on their values.

Bucket policy
-------------
``bucket_size(n)``:

* ``0`` stays ``0``. An unused mate type is a zero-length array, not a
  missing argument. The jitted function always receives every type, so
  two assemblies that both lack a type share that zero-length shape and
  do not trace a new specialization for it.
* ``1 .. BUCKET_MIN`` (8) round up to 8.
* above that, the next power of two (16, 32, 64, ...).

Applied independently to the free-instance count, the fixed-instance
count, and each mate type's count. A compile is keyed by that whole
tuple of shapes. Every assembly and every edit that lands in the same
buckets reuses it. A value edit (an offset, an angle, a local frame,
which instance a row points at) changes array *values* and does not
retrace.

Padded rows carry a mask of exactly 0; live rows carry exactly 1. The
residual is multiplied by the mask, so a padded row is exactly 0 and
adds nothing to the energy or the gradient. Masks are only ever 0 or 1
— a fractional weight would not match ``(raw * mask)`` differentiated
under that rule, and nothing here emits one.

Risks
-----
* Crossing a boundary (the 8th to the 9th coincident mate, the 16th
  free instance, the first grounded instance, or the first mate of a
  type that had been absent) changes a shape and compiles a new
  specialization. Edits that stay inside the bucket do not.
* Padding stores the bucket, not the true count. The wasted fraction
  is just under one half at the start of a bucket (9 rows stored as
  16). Cost is linear in the bucket, one array per field.

The NumPy analytic gradient implements the same residuals for
``solve_assembly(backend='numpy')``. It does not pad: there is no
compile to stabilise. ``docs`` for the measurement live on the bench
script, not here.

The second compile on the old graph
-----------------------------------
One ``solve_assembly`` of the unrolled graph calls XLA twice. The file
does not have to call ``solve()``; the runner calls ``solve_assembly``
once, and both compiles happen inside that call. They are not a
grounding retry, not a DOF or redundancy pass, and not a second entry
point.

The warmup is ``jit(value_and_grad(energy_jax))(jnp.array(x_test))``.
``jnp.array`` of the NumPy pose is its own program even after
``jax_enable_x64`` is on: ``jit_convert_element_type`` on JAX 0.10,
``jit_stage`` on JAX 0.11. An identity on the pose vector.
The other executable is the unrolled mate energy. cProfile reports
``backend_compile_and_load`` with ``ncalls=2``. The cast is a few
hundred bytes of IR. The mate graph is the one whose cost scales with
the mate count.

This module does not build that cast. Inputs are ``jax.device_put`` of
the NumPy arrays, which copies them onto the device without compiling
an identity. The only executable is ``jit(value_and_grad(assembly_energy))``,
and a second assembly or an edit in the same buckets does not compile
another one. ``graph='unrolled'`` still has the cast, because that path
is the old warmup kept for comparison.

``solve_assembly`` enables ``jax_enable_x64`` before the first array is
built, the same call the GUI and the sketch solver make. Packed float
arrays are float64. A process that has not solved a sketch and has not
opened the GUI still gets that dtype, so the compile key does not
depend on what ran earlier.

Persistent compilation cache
----------------------------
A separate change turns JAX's on-disk compilation cache on for the
process. This module does not. Because mate values are arguments, the
lowered HLO for a bucket does not contain them, so that cache hits
across processes for the same buckets. The compiled dtype is float64,
because ``solve_assembly`` turns ``jax_enable_x64`` on first.
"""

from __future__ import annotations

import re
from typing import Optional

import numpy as np

# Minimum positive bucket. Powers of two from here. See the module docstring.
BUCKET_MIN = 8

# Residual rows per live mate, in the order ``_compute_residuals`` counts
# them. Padded rows are extra and are not part of ``n_residuals``.
ROWS_PER = {
    'coincident': 1,
    'offset': 1,
    'aligned': 3,
    'concentric': 6,
    'angle': 1,
    'angle_align': 3,
    'parallel': 3,
    'perpendicular': 1,
    'tangent': 2,
    'hinge': 1,
    'midplane': 1,
    'symmetric': 1,
    'path': 3,
}

# Fixed argument order. The jitted function always receives every key;
# a missing key would be a different pytree and a new trace.
MATE_TYPES = (
    'coincident', 'offset', 'aligned', 'concentric', 'angle',
    'angle_align',
    'parallel', 'perpendicular', 'tangent', 'hinge', 'midplane',
    'symmetric', 'path',
)

_VEC_FIELDS = frozenset({'na', 'nb', 'da', 'db', 'pa', 'pb', 'pp', 'p0', 'p1'})
_INDEX_FIELDS = frozenset({'ia', 'ib', 'ic'})


def bucket_size(n: int) -> int:
    """Pad ``n`` to a compile bucket. ``0`` stays ``0``.

    See the module docstring for the policy this implements.
    """
    if n <= 0:
        return 0
    b = BUCKET_MIN
    while b < n:
        b *= 2
    return b


def _empty_group(kind: str, n: int) -> dict[str, np.ndarray]:
    """Zero arrays of length ``n`` for one mate type. ``n`` may be 0."""
    fields = _FIELDS[kind]
    out: dict[str, np.ndarray] = {}
    for name in fields:
        if name in _INDEX_FIELDS:
            out[name] = np.zeros(n, dtype=np.int32)
        elif name in _VEC_FIELDS:
            out[name] = np.zeros((n, 3), dtype=np.float64)
        else:
            out[name] = np.zeros(n, dtype=np.float64)
    return out


# Field order per type. ``mask`` is 1 for a live row and 0 for padding.
_FIELDS: dict[str, tuple[str, ...]] = {
    'coincident':    ('ia', 'ib', 'mask', 'na', 'pa', 'pb'),
    'offset':        ('ia', 'ib', 'mask', 'na', 'pa', 'pb', 'target'),
    'aligned':       ('ia', 'ib', 'mask', 'da', 'db'),
    'concentric':    ('ia', 'ib', 'mask', 'da', 'db', 'pa', 'pb'),
    'angle':         ('ia', 'ib', 'mask', 'na', 'nb', 'target'),
    # ANGLE at 0/180: na − sense·nb (3). sense is ±1.
    'angle_align':   ('ia', 'ib', 'mask', 'na', 'nb', 'sense'),
    'parallel':      ('ia', 'ib', 'mask', 'na', 'nb'),
    'perpendicular': ('ia', 'ib', 'mask', 'na', 'nb'),
    'tangent':       ('ia', 'ib', 'mask', 'na', 'db', 'pa', 'pb', 'radius'),
    'hinge':         ('ia', 'ib', 'mask', 'na', 'pa', 'pb', 'offset'),
    # na / pa / pb are local AABB centre and plus-normal. Residual
    # applies current R with stop_gradient / dE/dR = 0.
    'midplane':      ('ia', 'ib', 'mask', 'na', 'pa', 'pb'),
    # na / pp are the plane; pa / pb are the two face points.
    # Residual at current R, dE/dR = 0. Three instance slots.
    'symmetric':     ('ia', 'ib', 'ic', 'mask', 'na', 'pa', 'pb', 'pp'),
    # pa is the point; p0 / p1 are the segment ends. lock 0/1/2 =
    # free / percent / distance; target is the parameter.
    'path':          ('ia', 'ib', 'mask', 'pa', 'p0', 'p1', 'lock', 'target'),
}


class MatePack:
    """Packed mates and the instance table they index.

    Parameters
    ----------
    n_free, n_fixed :
        Live counts, before padding.
    free_bucket, fixed_bucket :
        Padded counts. Equal to the live counts when ``pad`` was false.
    fixed_R, fixed_t :
        Fixed-instance rotation and translation, padded with identity
        and zeros. Shape ``(fixed_bucket, 3, 3)`` and ``(fixed_bucket, 3)``.
    mates :
        One group per :data:`MATE_TYPES`. Live rows first, then mask-0
        padding out to that type's bucket.
    n_residuals :
        Live scalar residuals, matching ``len(_compute_residuals(...))``.
        Padded rows are not included.
    buckets :
        ``{'free': ..., 'fixed': ..., <mate type>: ...}`` after padding.
    """

    def __init__(
        self,
        n_free: int,
        n_fixed: int,
        free_bucket: int,
        fixed_bucket: int,
        fixed_R: np.ndarray,
        fixed_t: np.ndarray,
        mates: dict[str, dict[str, np.ndarray]],
        n_residuals: int,
        buckets: dict[str, int],
    ):
        self.n_free = n_free
        self.n_fixed = n_fixed
        self.free_bucket = free_bucket
        self.fixed_bucket = fixed_bucket
        self.fixed_R = fixed_R
        self.fixed_t = fixed_t
        self.mates = mates
        self.n_residuals = n_residuals
        self.buckets = buckets

    def pad_x(self, x_flat: np.ndarray) -> np.ndarray:
        """Place the live pose vector into a ``(free_bucket, 6)`` array.

        Rows past ``n_free`` stay zero. No live mate indexes them.
        """
        x_pad = np.zeros((self.free_bucket, 6), dtype=np.float64)
        if self.n_free:
            x_pad[:self.n_free] = np.asarray(
                x_flat, dtype=np.float64).reshape(self.n_free, 6)
        return x_pad


def pack_assembly(
    free_insts: list,
    fixed_transforms: dict[str, np.ndarray],
    mates: list,
    *,
    pad: bool = True,
) -> MatePack:
    """Pack ``mates`` into per-type arrays.

    ``pad=True`` is the JAX path: counts round up to :func:`bucket_size`
    and spare rows are mask 0. ``pad=False`` is the NumPy path: the
    arrays are exactly as long as the live mates, still with a mask of
    1 so the same kernels run.

    Index space, live rows:

    * free instance ``i`` is index ``i`` (``0 .. n_free-1``);
    * a fixed instance's index is ``free_base + j``, where ``free_base``
      is the free *bucket* when padding (so the split is a shape, and
      the index values are data) and ``n_free`` when not.

    Skips follow ``_compute_residuals``: FIXED, a missing entity, a
    mate whose entity types do not match the kind, an ANGLE with no
    direction, a MIDPLANE whose face is not a canonical axis. Those
    contribute no row, here or there.
    """
    from kenforma.assembly import (
        MateType, FaceRef, AxisRef, FrameRef, _angle_direction_local,
        _midplane_pair_faces, _symmetric_entities, _path_entities,
        _path_parameter, _path_validate, angle_align_sense,
    )

    n_free = len(free_insts)
    free_bucket = bucket_size(n_free) if pad else n_free
    free_index = {inst.name: i for i, inst in enumerate(free_insts)}

    # Fixed instances are appended in first-reference order. The index
    # values are data; only the base (the free bucket) is a shape.
    fixed_Ts: list[np.ndarray] = []
    fixed_index: dict[str, int] = {}
    free_base = free_bucket if pad else n_free

    def entity_index(entity) -> int:
        name = entity.instance.name
        if name in free_index:
            return free_index[name]
        if name not in fixed_index:
            T = fixed_transforms.get(name)
            if T is None:
                T = entity.instance.transform
            fixed_index[name] = free_base + len(fixed_Ts)
            fixed_Ts.append(np.asarray(T, dtype=np.float64))
        return fixed_index[name]

    rows: dict[str, dict[str, list]] = {k: {} for k in MATE_TYPES}

    def add(kind: str, **fields) -> None:
        bucket = rows[kind]
        for key, value in fields.items():
            bucket.setdefault(key, []).append(value)

    n_residuals = 0
    for mc in mates:
        kind = mc.kind
        if kind == MateType.SYMMETRIC:
            fa, fb, plane = _symmetric_entities(mc)
            add('symmetric',
                ia=entity_index(fa), ib=entity_index(fb),
                ic=entity_index(plane),
                na=np.asarray(plane.normal_local, dtype=np.float64),
                pa=np.asarray(fa.point_local, dtype=np.float64),
                pb=np.asarray(fb.point_local, dtype=np.float64),
                pp=np.asarray(plane.point_local, dtype=np.float64))
            n_residuals += 1
            continue
        if kind == MateType.PATH:
            pts = _path_validate(mc)
            point, path = _path_entities(mc)
            lock, target = _path_parameter(mc)
            add('path',
                ia=entity_index(point), ib=entity_index(path),
                pa=np.asarray(point.point_local, dtype=np.float64),
                p0=np.asarray(pts[0], dtype=np.float64),
                p1=np.asarray(pts[1], dtype=np.float64),
                lock=float(lock), target=float(target))
            n_residuals += 3
            continue
        if kind == MateType.FIXED:
            continue
        ea, eb = mc.entity_a, mc.entity_b
        if ea is None or eb is None:
            continue

        if kind in (MateType.COINCIDENT, MateType.OFFSET):
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                continue
            name = 'offset' if kind == MateType.OFFSET else 'coincident'
            fields = dict(
                ia=entity_index(ea), ib=entity_index(eb),
                na=np.asarray(ea.normal_local, dtype=np.float64),
                pa=np.asarray(ea.point_local, dtype=np.float64),
                pb=np.asarray(eb.point_local, dtype=np.float64),
            )
            if name == 'offset':
                fields['target'] = float(mc.offset_si)
            add(name, **fields)
            n_residuals += 1
            if kind == MateType.COINCIDENT:
                sense = getattr(mc, 'sense', None)
                if sense is None:
                    add('parallel',
                        ia=entity_index(ea), ib=entity_index(eb),
                        na=np.asarray(ea.normal_local, dtype=np.float64),
                        nb=np.asarray(eb.normal_local, dtype=np.float64))
                else:
                    add('angle_align',
                        ia=entity_index(ea), ib=entity_index(eb),
                        na=np.asarray(ea.normal_local, dtype=np.float64),
                        nb=np.asarray(eb.normal_local, dtype=np.float64),
                        sense=float(sense))
                n_residuals += 3

        elif kind == MateType.ALIGNED:
            if not (isinstance(ea, AxisRef) and isinstance(eb, AxisRef)):
                continue
            sense = getattr(mc, 'sense', None)
            if sense is not None:
                add('angle_align',
                    ia=entity_index(ea), ib=entity_index(eb),
                    na=np.asarray(ea.direction_local, dtype=np.float64),
                    nb=np.asarray(eb.direction_local, dtype=np.float64),
                    sense=float(sense))
            else:
                add('aligned',
                    ia=entity_index(ea), ib=entity_index(eb),
                    da=np.asarray(ea.direction_local, dtype=np.float64),
                    db=np.asarray(eb.direction_local, dtype=np.float64))
            n_residuals += 3

        elif kind == MateType.CONCENTRIC:
            if not (isinstance(ea, AxisRef) and isinstance(eb, AxisRef)):
                continue
            add('concentric',
                ia=entity_index(ea), ib=entity_index(eb),
                da=np.asarray(ea.direction_local, dtype=np.float64),
                db=np.asarray(eb.direction_local, dtype=np.float64),
                pa=np.asarray(ea.point_local, dtype=np.float64),
                pb=np.asarray(eb.point_local, dtype=np.float64))
            n_residuals += 6
            sense = getattr(mc, 'sense', None)
            if sense is not None:
                add('angle_align',
                    ia=entity_index(ea), ib=entity_index(eb),
                    na=np.asarray(ea.direction_local, dtype=np.float64),
                    nb=np.asarray(eb.direction_local, dtype=np.float64),
                    sense=float(sense))
                n_residuals += 3

        elif kind == MateType.FRAME:
            if not (isinstance(ea, FrameRef) and isinstance(eb, FrameRef)):
                continue
            ia_i, ib_i = entity_index(ea), entity_index(eb)
            oa = np.asarray(ea.origin_local, dtype=np.float64)
            ob = np.asarray(eb.origin_local, dtype=np.float64)
            for axis_vec in (ea.x_dir_local, ea.y_dir_local, ea.z_dir_local):
                add('coincident', ia=ia_i, ib=ib_i,
                    na=np.asarray(axis_vec, dtype=np.float64), pa=oa, pb=ob)
            add('angle_align', ia=ia_i, ib=ib_i,
                na=np.asarray(ea.x_dir_local, dtype=np.float64),
                nb=np.asarray(eb.x_dir_local, dtype=np.float64), sense=1.0)
            add('angle_align', ia=ia_i, ib=ib_i,
                na=np.asarray(ea.y_dir_local, dtype=np.float64),
                nb=np.asarray(eb.y_dir_local, dtype=np.float64), sense=1.0)
            n_residuals += 9

        elif kind == MateType.ANGLE:
            da = _angle_direction_local(ea)
            db = _angle_direction_local(eb)
            if da is None or db is None:
                continue
            sense = angle_align_sense(mc.angle_rad)
            if sense is not None:
                add('angle_align',
                    ia=entity_index(ea), ib=entity_index(eb),
                    na=np.asarray(da, dtype=np.float64),
                    nb=np.asarray(db, dtype=np.float64),
                    sense=float(sense))
                n_residuals += 3
            else:
                add('angle',
                    ia=entity_index(ea), ib=entity_index(eb),
                    na=np.asarray(da, dtype=np.float64),
                    nb=np.asarray(db, dtype=np.float64),
                    target=float(np.cos(mc.angle_rad)))
                n_residuals += 1

        elif kind == MateType.PARALLEL:
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                continue
            add('parallel',
                ia=entity_index(ea), ib=entity_index(eb),
                na=np.asarray(ea.normal_local, dtype=np.float64),
                nb=np.asarray(eb.normal_local, dtype=np.float64))
            n_residuals += 3

        elif kind == MateType.PERPENDICULAR:
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                continue
            add('perpendicular',
                ia=entity_index(ea), ib=entity_index(eb),
                na=np.asarray(ea.normal_local, dtype=np.float64),
                nb=np.asarray(eb.normal_local, dtype=np.float64))
            n_residuals += 1

        elif kind == MateType.TANGENT:
            if not (isinstance(ea, FaceRef) and isinstance(eb, AxisRef)):
                continue
            add('tangent',
                ia=entity_index(ea), ib=entity_index(eb),
                na=np.asarray(ea.normal_local, dtype=np.float64),
                db=np.asarray(eb.direction_local, dtype=np.float64),
                pa=np.asarray(ea.point_local, dtype=np.float64),
                pb=np.asarray(eb.point_local, dtype=np.float64),
                radius=float(mc.radius_si))
            n_residuals += 2

        elif kind == MateType.HINGE:
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                continue
            add('hinge',
                ia=entity_index(ea), ib=entity_index(eb),
                na=np.asarray(ea.normal_local, dtype=np.float64),
                pa=np.asarray(ea.point_local, dtype=np.float64),
                pb=np.asarray(eb.point_local, dtype=np.float64),
                offset=float(mc.offset_si))
            n_residuals += 1

        elif kind in (MateType.MIDPLANE, MateType.WIDTH):
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                continue
            faces = _midplane_pair_faces(mc)
            if faces is None:
                continue
            plus_a, minus_a, plus_b, minus_b = faces
            add('midplane',
                ia=entity_index(ea), ib=entity_index(eb),
                na=np.asarray(plus_a.normal_local, dtype=np.float64),
                pa=0.5 * (np.asarray(plus_a.point_local, dtype=np.float64)
                          + np.asarray(minus_a.point_local, dtype=np.float64)),
                pb=0.5 * (np.asarray(plus_b.point_local, dtype=np.float64)
                          + np.asarray(minus_b.point_local, dtype=np.float64)))
            n_residuals += 1

        else:
            raise NotImplementedError(
                f"batched mate pack: no residual for {kind.name} "
                f"(mate {mc.name or '<unnamed>'!r})."
            )

    n_fixed = len(fixed_Ts)
    fixed_bucket = bucket_size(n_fixed) if pad else n_fixed
    fixed_R = np.zeros((fixed_bucket, 3, 3), dtype=np.float64)
    fixed_t = np.zeros((fixed_bucket, 3), dtype=np.float64)
    for j in range(fixed_bucket):
        fixed_R[j] = np.eye(3)
    for j, T in enumerate(fixed_Ts):
        fixed_R[j] = T[:3, :3]
        fixed_t[j] = T[:3, 3]

    groups: dict[str, dict[str, np.ndarray]] = {}
    buckets: dict[str, int] = {'free': free_bucket, 'fixed': fixed_bucket}
    for kind in MATE_TYPES:
        live = len(rows[kind].get('ia', ()))
        n = bucket_size(live) if pad else live
        buckets[kind] = n
        group = _empty_group(kind, n)
        if live:
            group['mask'][:live] = 1.0
            for key, values in rows[kind].items():
                arr = np.asarray(values)
                if key in _INDEX_FIELDS:
                    group[key][:live] = arr.astype(np.int32, copy=False)
                elif key in _VEC_FIELDS:
                    group[key][:live] = arr.reshape(live, 3)
                else:
                    group[key][:live] = arr.reshape(live)
        groups[kind] = group

    return MatePack(
        n_free=n_free,
        n_fixed=n_fixed,
        free_bucket=free_bucket,
        fixed_bucket=fixed_bucket,
        fixed_R=fixed_R,
        fixed_t=fixed_t,
        mates=groups,
        n_residuals=n_residuals,
        buckets=buckets,
    )


# ── JAX energy ───────────────────────────────────────────────────────────────
#
# One function object for the process. ``jax.jit`` caches by this object's
# identity and by the shapes and dtypes of the arguments. Callers must not
# wrap it again per assembly.

_COMPILED = None


def compiled_value_and_grad():
    """The process-wide ``jit(value_and_grad(assembly_energy))``.

    Created on first use so importing this module does not initialise
    JAX. ``clear_cache`` on the returned function drops the
    specializations; the persistent on-disk cache, if a caller has
    turned it on, is separate and is not touched here.
    """
    global _COMPILED
    if _COMPILED is None:
        import jax
        _COMPILED = jax.jit(jax.value_and_grad(assembly_energy, argnums=0))
    return _COMPILED


def assembly_energy(x, fixed_R, fixed_t, mates):
    """Sum of squared mate residuals.

    ``x`` is ``(free_bucket, 6)`` — tx, ty, tz, rx, ry, rz per free
    slot, padded slots zero. ``fixed_R`` / ``fixed_t`` are the fixed
    instance frames. ``mates`` is the dict :func:`pack_assembly` built.
    Every one of those is a dynamic argument. Nothing about a particular
    mate is closed over.
    """
    import jax.numpy as jnp

    dtype = x.dtype
    R_free, t_free = _poses_to_Rt(x)
    R = jnp.concatenate([R_free, fixed_R.astype(dtype)], axis=0)
    t = jnp.concatenate([t_free, fixed_t.astype(dtype)], axis=0)

    e = jnp.zeros((), dtype=dtype)
    e = e + _gap_energy(R, t, mates['coincident'], target=None)
    e = e + _gap_energy(R, t, mates['offset'], target='target')
    e = e + _cross_energy(R, mates['aligned'], 'da', 'db')
    e = e + _concentric_energy(R, t, mates['concentric'])
    e = e + _dot_energy(R, mates['angle'], target='target')
    e = e + _align_energy(R, mates['angle_align'])
    e = e + _cross_energy(R, mates['parallel'], 'na', 'nb')
    e = e + _dot_energy(R, mates['perpendicular'], target=None)
    e = e + _tangent_energy(R, t, mates['tangent'])
    e = e + _hinge_energy(R, t, mates['hinge'])
    e = e + _midplane_energy(R, t, mates['midplane'])
    e = e + _symmetric_energy(R, t, mates['symmetric'])
    e = e + _path_energy(R, t, mates['path'])
    return e


def _poses_to_Rt(poses):
    """``(N, 6)`` XYZ-euler poses → ``R (N, 3, 3)``, ``t (N, 3)``.

    The element order is ``_unpack_pose``: ``R = Rx(rx) @ Ry(ry) @ Rz(rz)``.
    """
    import jax.numpy as jnp

    tx, ty, tz = poses[:, 0], poses[:, 1], poses[:, 2]
    rx, ry, rz = poses[:, 3], poses[:, 4], poses[:, 5]
    cx, sx = jnp.cos(rx), jnp.sin(rx)
    cy, sy = jnp.cos(ry), jnp.sin(ry)
    cz, sz = jnp.cos(rz), jnp.sin(rz)
    row0 = jnp.stack([cy * cz, -cy * sz, sy], axis=-1)
    row1 = jnp.stack([
        sx * sy * cz + cx * sz,
        -sx * sy * sz + cx * cz,
        -sx * cy,
    ], axis=-1)
    row2 = jnp.stack([
        -cx * sy * cz + sx * sz,
        cx * sy * sz + sx * cz,
        cx * cy,
    ], axis=-1)
    R = jnp.stack([row0, row1, row2], axis=-2)
    t = jnp.stack([tx, ty, tz], axis=-1)
    return R, t


def _gap_energy(R, t, g, target: Optional[str]):
    """``(dot(pb - pa, na) - target) * mask``, summed in squares.

    ``target is None`` means the target is 0 (coincident). MIDPLANE
    uses ``_midplane_energy`` (current R, stop_gradient).
    """
    import jax
    import jax.numpy as jnp

    def one(ia, ib, na, pa, pb, tgt, mask):
        na_w = R[ia] @ na
        pa_w = R[ia] @ pa + t[ia]
        pb_w = R[ib] @ pb + t[ib]
        sep = jnp.dot(pb_w - pa_w, na_w) - tgt
        r = sep * mask
        return r * r

    tgt = g['target'] if target else jnp.zeros(g['ia'].shape, dtype=R.dtype)
    terms = jax.vmap(one)(g['ia'], g['ib'], g['na'], g['pa'], g['pb'], tgt, g['mask'])
    return jnp.sum(terms)


def _midplane_energy(R, t, g):
    """MIDPLANE at current R with ``stop_gradient`` on R.

    ``r = dot((Rb @ pb + tb) − (Ra @ pa + ta), Ra @ na) * mask``.
    d/dR is identically 0; d/dt is ``±(Ra @ na)``.
    """
    import jax
    import jax.numpy as jnp

    R_sg = jax.lax.stop_gradient(R)

    def one(ia, ib, na, pa, pb, mask):
        na_w = R_sg[ia] @ na
        pa_w = R_sg[ia] @ pa + t[ia]
        pb_w = R_sg[ib] @ pb + t[ib]
        r = jnp.dot(pb_w - pa_w, na_w) * mask
        return r * r

    terms = jax.vmap(one)(g['ia'], g['ib'], g['na'], g['pa'], g['pb'], g['mask'])
    return jnp.sum(terms)



def _symmetric_energy(R, t, g):
    """SYMMETRIC at current R with ``stop_gradient`` on R.

    ``r = dot(((Ra@pa+ta) + (Rb@pb+tb))/2 − (Rc@pp+tc), Rc@na) * mask``.
    d/dR is identically 0; d/dt is ``0.5 n``, ``0.5 n``, ``−n``.
    """
    import jax
    import jax.numpy as jnp

    R_sg = jax.lax.stop_gradient(R)

    def one(ia, ib, ic, na, pa, pb, pp, mask):
        n = R_sg[ic] @ na
        mid = 0.5 * ((R_sg[ia] @ pa + t[ia]) + (R_sg[ib] @ pb + t[ib]))
        plane = R_sg[ic] @ pp + t[ic]
        r = jnp.dot(mid - plane, n) * mask
        return r * r

    terms = jax.vmap(one)(
        g['ia'], g['ib'], g['ic'], g['na'], g['pa'], g['pb'], g['pp'],
        g['mask'],
    )
    return jnp.sum(terms)


def _path_energy(R, t, g):
    """PATH at current R with ``stop_gradient`` on R.

    Free residual is the clamped projection in metres; locked
    residual is ``p - q``. Pad rows use a double-where safe
    ``|d|²`` so a zero-length pad does not NaN the gradient.
    d/dR is identically 0.
    """
    import jax
    import jax.numpy as jnp

    R_sg = jax.lax.stop_gradient(R)

    def one(ia, ib, pa, p0, p1, lock, target, mask):
        p = R_sg[ia] @ pa + t[ia]
        p0w = R_sg[ib] @ p0 + t[ib]
        p1w = R_sg[ib] @ p1 + t[ib]
        d = p1w - p0w
        sq = jnp.dot(d, d)
        ok = sq > 1e-30
        sq_safe = jnp.where(ok, sq, 1.0)
        tt = jnp.clip(jnp.dot(p - p0w, d) / sq_safe, 0.0, 1.0)
        r_free = (p - p0w) - tt * d
        length = jnp.sqrt(sq_safe)
        s = jnp.where(lock > 1.5, jnp.where(ok, target / length, 0.0), target)
        r_lock = p - (p0w + s * d)
        r = jnp.where(lock < 0.5, r_free, r_lock) * mask
        return jnp.dot(r, r)

    terms = jax.vmap(one)(
        g['ia'], g['ib'], g['pa'], g['p0'], g['p1'],
        g['lock'], g['target'], g['mask'],
    )
    return jnp.sum(terms)


def _cross_energy(R, g, key_a: str, key_b: str):
    """``cross(Ra @ a, Rb @ b) * mask``, three components, summed in squares."""
    import jax
    import jax.numpy as jnp

    def one(ia, ib, a, b, mask):
        c = jnp.cross(R[ia] @ a, R[ib] @ b) * mask
        return jnp.dot(c, c)

    terms = jax.vmap(one)(g['ia'], g['ib'], g[key_a], g[key_b], g['mask'])
    return jnp.sum(terms)


def _dot_energy(R, g, target: Optional[str]):
    """``(dot(Ra @ na, Rb @ nb) - target) * mask``."""
    import jax
    import jax.numpy as jnp

    def one(ia, ib, na, nb, tgt, mask):
        r = (jnp.dot(R[ia] @ na, R[ib] @ nb) - tgt) * mask
        return r * r

    tgt = g['target'] if target else jnp.zeros(g['ia'].shape, dtype=R.dtype)
    terms = jax.vmap(one)(g['ia'], g['ib'], g['na'], g['nb'], tgt, g['mask'])
    return jnp.sum(terms)


def _align_energy(R, g):
    """``(Ra @ na − sense · Rb @ nb) * mask``, three components.

    ANGLE at 0/180. ``sense`` is +1 (parallel) or −1 (anti-parallel).
    Energy is |na − s nb|² = 2(1 − s na·nb) ~ φ², linear residual,
    unique at the intended sense. PARALLEL's cross is zero at both.
    """
    import jax
    import jax.numpy as jnp

    def one(ia, ib, na, nb, sense, mask):
        d = (R[ia] @ na - sense * (R[ib] @ nb)) * mask
        return jnp.dot(d, d)

    terms = jax.vmap(one)(
        g['ia'], g['ib'], g['na'], g['nb'], g['sense'], g['mask'])
    return jnp.sum(terms)


def _concentric_energy(R, t, g):
    """Direction cross (3) plus ``cross(pb - pa, da)`` (3)."""
    import jax
    import jax.numpy as jnp

    def one(ia, ib, da, db, pa, pb, mask):
        da_w = R[ia] @ da
        db_w = R[ib] @ db
        pa_w = R[ia] @ pa + t[ia]
        pb_w = R[ib] @ pb + t[ib]
        c = jnp.concatenate([
            jnp.cross(da_w, db_w),
            jnp.cross(pb_w - pa_w, da_w),
        ]) * mask
        return jnp.dot(c, c)

    terms = jax.vmap(one)(
        g['ia'], g['ib'], g['da'], g['db'], g['pa'], g['pb'], g['mask'])
    return jnp.sum(terms)


def _tangent_energy(R, t, g):
    """``dot(db, na)`` and ``dot(pb - pa, na) - radius``."""
    import jax
    import jax.numpy as jnp

    def one(ia, ib, na, db, pa, pb, radius, mask):
        na_w = R[ia] @ na
        db_w = R[ib] @ db
        pa_w = R[ia] @ pa + t[ia]
        pb_w = R[ib] @ pb + t[ib]
        r0 = jnp.dot(db_w, na_w) * mask
        r1 = (jnp.dot(pb_w - pa_w, na_w) - radius) * mask
        return r0 * r0 + r1 * r1

    terms = jax.vmap(one)(
        g['ia'], g['ib'], g['na'], g['db'], g['pa'], g['pb'],
        g['radius'], g['mask'])
    return jnp.sum(terms)


def _hinge_energy(R, t, g):
    """``max(0, sep - offset)`` as ``(delta + |delta|) / 2``, times mask."""
    import jax
    import jax.numpy as jnp

    def one(ia, ib, na, pa, pb, offset, mask):
        na_w = R[ia] @ na
        pa_w = R[ia] @ pa + t[ia]
        pb_w = R[ib] @ pb + t[ib]
        delta = jnp.dot(pb_w - pa_w, na_w) - offset
        r = 0.5 * (delta + jnp.abs(delta)) * mask
        return r * r

    terms = jax.vmap(one)(
        g['ia'], g['ib'], g['na'], g['pa'], g['pb'], g['offset'], g['mask'])
    return jnp.sum(terms)


def make_batched_objective(pack: MatePack):
    """``(x_flat) -> (energy, grad)`` for L-BFGS-B, JIT compiled.

    Mate arrays and fixed frames are converted once, here, and captured.
    They are still *arguments* of the jitted function — captured device
    arrays, not Python constants baked into a fresh function — so a later
    call with different values and the same shapes hits the same
    specialization. The first call compiles; this wrapper does not call
    it. ``solve_assembly`` does, as the warmup the unrolled path did.
    """
    fn = compiled_value_and_grad()
    # device_put, not jnp.array / jnp.asarray. Those two compile an
    # identity (convert_element_type on JAX 0.10, stage on 0.11) for
    # every new shape, which is the second executable the unrolled
    # warmup pays beside the mate energy. device_put does not.
    fixed_R = _device(pack.fixed_R)
    fixed_t = _device(pack.fixed_t)
    mates = _mates_on_device(pack.mates)
    n_free = pack.n_free

    def val_and_grad(x_flat):
        val, g = fn(_device(pack.pad_x(x_flat)), fixed_R, fixed_t, mates)
        grad = np.asarray(g, dtype=np.float64)[:n_free].reshape(-1)
        return float(val), grad

    return val_and_grad


def hlo_instruction_count(text: str) -> int:
    """How many HLO instructions a compiled module contains.

    ``compile().as_text()`` is the lowered, scheduled HLO. An instruction
    is a line of the form ``%name = ...``. Constants and parameters count;
    they are part of the program the compiler produced. This is the
    "lowered op count" the assembly-compile bench reports.
    """
    return len(re.findall(r'^\s*%[\w.]+ = ', text, re.M))


def batched_lowered_ops(pack: MatePack, x_flat: np.ndarray) -> int:
    """HLO instruction count of the bucketed energy's value-and-grad.

    Calls ``lower`` on the process-wide jitted function. If that shape
    was already compiled, this reuses it rather than tracing a new one.
    """
    fn = compiled_value_and_grad()
    text = fn.lower(
        _device(pack.pad_x(x_flat)),
        _device(pack.fixed_R),
        _device(pack.fixed_t),
        _mates_on_device(pack.mates),
    ).compile().as_text()
    return hlo_instruction_count(text)


def _device(arr: np.ndarray):
    """A device array, without compiling an identity to build it.

    ``jnp.array`` / ``jnp.asarray`` of a NumPy array outside a trace
    lowers through ``lax.convert_element_type`` (JAX 0.10) or
    ``lax.stage`` (JAX 0.11). Each new shape is its own XLA executable.
    That is the extra compile beside the unrolled energy. ``device_put``
    copies the buffer and does not compile.

    Float arrays are float64. ``solve_assembly`` turns
    ``jax_enable_x64`` on before it gets here; this repeats that call so
    a direct use of the objective cannot pack float32. The assert is
    the check that the flag took effect before the copy.
    """
    import jax
    jax.config.update('jax_enable_x64', True)
    out = jax.device_put(np.asarray(arr))
    if np.issubdtype(np.asarray(arr).dtype, np.floating) and out.dtype != np.float64:
        raise AssertionError(
            f'packed array has dtype {out.dtype}, not float64. '
            f'jax_enable_x64 must be on before the pack.'
        )
    return out


def _mates_on_device(mates: dict) -> dict:
    return {
        kind: {key: _device(arr) for key, arr in group.items()}
        for kind, group in mates.items()
    }


# ── NumPy analytic gradient ──────────────────────────────────────────────────
#
# Same residuals as the JAX energy, differentiated by hand. Checked
# against a central difference of ``_compute_residuals`` in the tests.
# Masks are 0 or 1; see the module docstring for why that is load-bearing.

def numpy_value_and_grad(x_flat: np.ndarray, pack: MatePack):
    """``(energy, d(energy)/d x_flat)`` for the live pose vector."""
    x_pad = pack.pad_x(x_flat)
    R, t, dR = _entity_frames(x_pad, pack)
    grad = np.zeros((pack.n_free, 6), dtype=np.float64)
    energy = 0.0
    energy += _accum_gap(grad, R, t, dR, pack, 'coincident', target=None)
    energy += _accum_gap(grad, R, t, dR, pack, 'offset', target='target')
    energy += _accum_cross(grad, R, dR, pack, 'aligned', 'da', 'db')
    energy += _accum_concentric(grad, R, t, dR, pack)
    energy += _accum_dot(grad, R, dR, pack, 'angle', target='target')
    energy += _accum_align(grad, R, dR, pack)
    energy += _accum_cross(grad, R, dR, pack, 'parallel', 'na', 'nb')
    energy += _accum_dot(grad, R, dR, pack, 'perpendicular', target=None)
    energy += _accum_tangent(grad, R, t, dR, pack)
    energy += _accum_hinge(grad, R, t, dR, pack)
    energy += _accum_midplane(grad, R, t, pack)
    energy += _accum_symmetric(grad, R, t, pack)
    energy += _accum_path(grad, R, t, pack)
    return float(energy), grad.reshape(-1)


def make_numpy_objective(pack: MatePack):
    """``(x_flat) -> (energy, grad)`` with no JAX involved."""
    def val_and_grad(x_flat):
        return numpy_value_and_grad(x_flat, pack)
    return val_and_grad


def _entity_frames(x_pad: np.ndarray, pack: MatePack):
    """Full instance table: free slots from ``x_pad``, then fixed frames.

    ``dR`` is zero on fixed instances — they are not variables. Shape
    ``(n_entities, 3, 3, 3)`` with axis 1 the rotation-angle index.
    """
    R_free, t_free, dR_free = _free_frames(x_pad)
    if pack.fixed_bucket:
        R = np.concatenate([R_free, pack.fixed_R], axis=0)
        t = np.concatenate([t_free, pack.fixed_t], axis=0)
    else:
        R, t = R_free, t_free
    dR = np.zeros((R.shape[0], 3, 3, 3), dtype=np.float64)
    dR[:R_free.shape[0]] = dR_free
    return R, t, dR


def _free_frames(poses: np.ndarray):
    """``(F, 6) -> R (F,3,3), t (F,3), dR (F,3,3,3)``.

    ``dR[:, k]`` is ``dR/dθ_k``. Same factorisation as
    ``kenforma.gpu.sparse_mate_solver`` and the same matrix as
    ``_unpack_pose``.
    """
    F = poses.shape[0]
    t = np.asarray(poses[:, :3], dtype=np.float64)
    rx, ry, rz = poses[:, 3], poses[:, 4], poses[:, 5]
    cx, sx = np.cos(rx), np.sin(rx)
    cy, sy = np.cos(ry), np.sin(ry)
    cz, sz = np.cos(rz), np.sin(rz)

    Rx = np.zeros((F, 3, 3))
    Ry = np.zeros((F, 3, 3))
    Rz = np.zeros((F, 3, 3))
    Rx[:, 0, 0] = 1.0
    Rx[:, 1, 1] = cx
    Rx[:, 1, 2] = -sx
    Rx[:, 2, 1] = sx
    Rx[:, 2, 2] = cx
    Ry[:, 1, 1] = 1.0
    Ry[:, 0, 0] = cy
    Ry[:, 0, 2] = sy
    Ry[:, 2, 0] = -sy
    Ry[:, 2, 2] = cy
    Rz[:, 2, 2] = 1.0
    Rz[:, 0, 0] = cz
    Rz[:, 0, 1] = -sz
    Rz[:, 1, 0] = sz
    Rz[:, 1, 1] = cz

    RyRz = Ry @ Rz
    R = Rx @ RyRz

    dRx = np.zeros((F, 3, 3))
    dRy = np.zeros((F, 3, 3))
    dRz = np.zeros((F, 3, 3))
    dRx[:, 1, 1] = -sx
    dRx[:, 1, 2] = -cx
    dRx[:, 2, 1] = cx
    dRx[:, 2, 2] = -sx
    dRy[:, 0, 0] = -sy
    dRy[:, 0, 2] = cy
    dRy[:, 2, 0] = -cy
    dRy[:, 2, 2] = -sy
    dRz[:, 0, 0] = -sz
    dRz[:, 0, 1] = -cz
    dRz[:, 1, 0] = cz
    dRz[:, 1, 1] = -sz

    dR = np.zeros((F, 3, 3, 3))
    dR[:, 0] = dRx @ RyRz
    dR[:, 1] = Rx @ (dRy @ Rz)
    dR[:, 2] = Rx @ (Ry @ dRz)
    return R, t, dR


def _mv(R, v):
    return np.einsum('mij,mj->mi', R, v)


def _mv3(dR, v):
    return np.einsum('mkij,mj->mki', dR, v)


def _skew(a):
    """``[a]_x`` so that ``[a]_x v == cross(a, v)``."""
    m = a.shape[0]
    K = np.zeros((m, 3, 3))
    K[:, 0, 1] = -a[:, 2]
    K[:, 0, 2] = a[:, 1]
    K[:, 1, 0] = a[:, 2]
    K[:, 1, 2] = -a[:, 0]
    K[:, 2, 0] = -a[:, 1]
    K[:, 2, 1] = a[:, 0]
    return K


def _add_t(grad, idx, contrib, n_free):
    free = idx < n_free
    if np.any(free):
        np.add.at(grad[:, 0:3], idx[free], contrib[free])


def _add_r(grad, idx, contrib, n_free):
    free = idx < n_free
    if np.any(free):
        np.add.at(grad[:, 3:6], idx[free], contrib[free])


def _accum_gap(grad, R, t, dR, pack, kind, target: Optional[str]) -> float:
    g = pack.mates[kind]
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    Ra, Rb = R[ia], R[ib]
    na = _mv(Ra, g['na'])
    pa = _mv(Ra, g['pa']) + t[ia]
    pb = _mv(Rb, g['pb']) + t[ib]
    v = pb - pa
    tgt = g[target] if target else 0.0
    r = (np.einsum('mi,mi->m', v, na) - tgt) * mask
    # d(sep)/dta = -na, d/dtb = na
    # d(sep)/dra_k = <v, dRa_k na> - <dRa_k pa, na>
    # d(sep)/drb_k = <dRb_k pb, na>
    dna = _mv3(dR[ia], g['na'])
    dpa = _mv3(dR[ia], g['pa'])
    dpb = _mv3(dR[ib], g['pb'])
    d_ra = (np.einsum('mi,mki->mk', v, dna)
            - np.einsum('mki,mi->mk', dpa, na))
    d_rb = np.einsum('mki,mi->mk', dpb, na)
    # r already carries the 0/1 mask, and d(r)/dθ = mask * d(sep).
    # For a 0/1 mask that product is 2 * r * d(sep).
    w = 2.0 * r
    n = pack.n_free
    _add_t(grad, ia, -w[:, None] * na, n)
    _add_t(grad, ib, w[:, None] * na, n)
    _add_r(grad, ia, w[:, None] * d_ra, n)
    _add_r(grad, ib, w[:, None] * d_rb, n)
    return float(np.dot(r, r))


def _accum_midplane(grad, R, t, pack) -> float:
    """MIDPLANE energy at current R; dE/dt only (dE/dR is 0)."""
    g = pack.mates['midplane']
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    na = _mv(R[ia], g['na'])
    pa = _mv(R[ia], g['pa']) + t[ia]
    pb = _mv(R[ib], g['pb']) + t[ib]
    r = np.einsum('mi,mi->m', pb - pa, na) * mask
    w = 2.0 * r
    n = pack.n_free
    _add_t(grad, ia, -w[:, None] * na, n)
    _add_t(grad, ib, w[:, None] * na, n)
    return float(np.dot(r, r))



def _accum_symmetric(grad, R, t, pack) -> float:
    """SYMMETRIC energy at current R; dE/dt only (dE/dR is 0)."""
    g = pack.mates['symmetric']
    ia, ib, ic = g['ia'], g['ib'], g['ic']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    n = _mv(R[ic], g['na'])
    pa = _mv(R[ia], g['pa']) + t[ia]
    pb = _mv(R[ib], g['pb']) + t[ib]
    pp = _mv(R[ic], g['pp']) + t[ic]
    r = np.einsum('mi,mi->m', 0.5 * (pa + pb) - pp, n) * mask
    w = 2.0 * r
    n_free = pack.n_free
    _add_t(grad, ia, (0.5 * w)[:, None] * n, n_free)
    _add_t(grad, ib, (0.5 * w)[:, None] * n, n_free)
    _add_t(grad, ic, -w[:, None] * n, n_free)
    return float(np.dot(r, r))


def _accum_path(grad, R, t, pack) -> float:
    """PATH energy at current R; dE/dt only (dE/dR is 0)."""
    g = pack.mates['path']
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    p = _mv(R[ia], g['pa']) + t[ia]
    p0 = _mv(R[ib], g['p0']) + t[ib]
    p1 = _mv(R[ib], g['p1']) + t[ib]
    d = p1 - p0
    lock = g['lock']
    target = g['target']
    sq = np.einsum('mi,mi->m', d, d)
    sq_safe = np.where(sq > 1e-30, sq, 1.0)
    tt = np.einsum('mi,mi->m', p - p0, d) / sq_safe
    inside = (tt > 0.0) & (tt < 1.0)
    r_free = (p - p0) - np.clip(tt, 0.0, 1.0)[:, None] * d
    length = np.linalg.norm(d, axis=1)
    s = np.where(lock > 1.5, np.divide(target, length, where=length > 1e-15, out=np.zeros_like(target)), target)
    r_lock = p - (p0 + s[:, None] * d)
    r = np.where(lock[:, None] < 0.5, r_free, r_lock) * mask[:, None]
    # E = ||r||^2. Locked: Jr_ta = I so dE/dta = 2 r.
    # Free: J_ta = I - d d^T / |d|^2 inside the segment, I past an end.
    free = lock < 0.5
    proj = np.einsum('mi,mi->m', d, r) / sq_safe
    g_free = 2.0 * (r - np.where(inside, proj, 0.0)[:, None] * d)
    g_ta = np.where(free[:, None], g_free, 2.0 * r)
    g_tb = -g_ta
    n = pack.n_free
    _add_t(grad, ia, g_ta, n)
    _add_t(grad, ib, g_tb, n)
    return float(np.sum(r * r))


def _accum_cross(grad, R, dR, pack, kind, key_a, key_b) -> float:
    g = pack.mates[kind]
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    Ra, Rb = R[ia], R[ib]
    da = _mv(Ra, g[key_a])
    db = _mv(Rb, g[key_b])
    r = np.cross(da, db) * g['mask'][:, None]
    dda = _mv3(dR[ia], g[key_a])
    ddb = _mv3(dR[ib], g[key_b])
    ja = np.cross(dda, db[:, None, :])
    jb = np.cross(da[:, None, :], ddb)
    g_ra = 2.0 * np.einsum('mkc,mc->mk', ja, r)
    g_rb = 2.0 * np.einsum('mkc,mc->mk', jb, r)
    n = pack.n_free
    _add_r(grad, ia, g_ra, n)
    _add_r(grad, ib, g_rb, n)
    return float(np.sum(r * r))


def _accum_dot(grad, R, dR, pack, kind, target: Optional[str]) -> float:
    g = pack.mates[kind]
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    Ra, Rb = R[ia], R[ib]
    na = _mv(Ra, g['na'])
    nb = _mv(Rb, g['nb'])
    tgt = g[target] if target else 0.0
    r = (np.einsum('mi,mi->m', na, nb) - tgt) * g['mask']
    dna = _mv3(dR[ia], g['na'])
    dnb = _mv3(dR[ib], g['nb'])
    d_ra = np.einsum('mki,mi->mk', dna, nb)
    d_rb = np.einsum('mi,mki->mk', na, dnb)
    w = 2.0 * r
    n = pack.n_free
    _add_r(grad, ia, w[:, None] * d_ra, n)
    _add_r(grad, ib, w[:, None] * d_rb, n)
    return float(np.dot(r, r))


def _accum_align(grad, R, dR, pack) -> float:
    """ANGLE at 0/180: r = na − sense·nb, three components."""
    g = pack.mates['angle_align']
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    Ra, Rb = R[ia], R[ib]
    na = _mv(Ra, g['na'])
    nb = _mv(Rb, g['nb'])
    sense = g['sense']
    r = (na - sense[:, None] * nb) * g['mask'][:, None]
    dna = _mv3(dR[ia], g['na'])
    dnb = _mv3(dR[ib], g['nb'])
    # dE/dra_k = 2 r · dna_k; dE/drb_k = 2 r · (−sense dnb_k)
    g_ra = 2.0 * np.einsum('mc,mkc->mk', r, dna)
    g_rb = -2.0 * sense[:, None] * np.einsum('mc,mkc->mk', r, dnb)
    n = pack.n_free
    _add_r(grad, ia, g_ra, n)
    _add_r(grad, ib, g_rb, n)
    return float(np.sum(r * r))


def _accum_concentric(grad, R, t, dR, pack) -> float:
    g = pack.mates['concentric']
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    Ra, Rb = R[ia], R[ib]
    da = _mv(Ra, g['da'])
    db = _mv(Rb, g['db'])
    pa = _mv(Ra, g['pa']) + t[ia]
    pb = _mv(Rb, g['pb']) + t[ib]
    v = pb - pa
    r_dir = np.cross(da, db) * mask[:, None]
    r_pt = np.cross(v, da) * mask[:, None]

    dda = _mv3(dR[ia], g['da'])
    ddb = _mv3(dR[ib], g['db'])
    # Direction block: same cross as ALIGNED.
    ja = np.cross(dda, db[:, None, :])
    jb = np.cross(da[:, None, :], ddb)
    g_ra = 2.0 * np.einsum('mkc,mc->mk', ja, r_dir)
    g_rb = 2.0 * np.einsum('mkc,mc->mk', jb, r_dir)

    # Point block: cross(v, da), v = pb - pa.
    # d/dv = -[da]_x, so d/dtb = that and d/dta = its negative.
    dc_dv = -_skew(da)
    g_tb = 2.0 * np.einsum('moi,mo->mi', dc_dv, r_pt)
    g_ta = -g_tb
    dpa = _mv3(dR[ia], g['pa'])
    dpb = _mv3(dR[ib], g['pb'])
    jb_pt = np.cross(dpb, da[:, None, :])
    ja_pt = (np.cross(-dpa, da[:, None, :])
             + np.cross(v[:, None, :], dda))
    g_ra = g_ra + 2.0 * np.einsum('mkc,mc->mk', ja_pt, r_pt)
    g_rb = g_rb + 2.0 * np.einsum('mkc,mc->mk', jb_pt, r_pt)

    n = pack.n_free
    _add_t(grad, ia, g_ta, n)
    _add_t(grad, ib, g_tb, n)
    _add_r(grad, ia, g_ra, n)
    _add_r(grad, ib, g_rb, n)
    return float(np.sum(r_dir * r_dir) + np.sum(r_pt * r_pt))


def _accum_tangent(grad, R, t, dR, pack) -> float:
    g = pack.mates['tangent']
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    Ra, Rb = R[ia], R[ib]
    na = _mv(Ra, g['na'])
    db = _mv(Rb, g['db'])
    pa = _mv(Ra, g['pa']) + t[ia]
    pb = _mv(Rb, g['pb']) + t[ib]
    v = pb - pa
    r0 = np.einsum('mi,mi->m', db, na) * mask
    r1 = (np.einsum('mi,mi->m', v, na) - g['radius']) * mask

    dna = _mv3(dR[ia], g['na'])
    ddb = _mv3(dR[ib], g['db'])
    # r0 = dot(db, na): rotation only.
    d0_ra = np.einsum('mi,mki->mk', db, dna)
    d0_rb = np.einsum('mki,mi->mk', ddb, na)
    # r1 is the plane gap, same derivatives as COINCIDENT.
    dpa = _mv3(dR[ia], g['pa'])
    dpb = _mv3(dR[ib], g['pb'])
    d1_ra = (np.einsum('mi,mki->mk', v, dna)
             - np.einsum('mki,mi->mk', dpa, na))
    d1_rb = np.einsum('mki,mi->mk', dpb, na)

    w0 = 2.0 * r0
    w1 = 2.0 * r1
    n = pack.n_free
    _add_t(grad, ia, -w1[:, None] * na, n)
    _add_t(grad, ib, w1[:, None] * na, n)
    _add_r(grad, ia, w0[:, None] * d0_ra + w1[:, None] * d1_ra, n)
    _add_r(grad, ib, w0[:, None] * d0_rb + w1[:, None] * d1_rb, n)
    return float(np.dot(r0, r0) + np.dot(r1, r1))


def _accum_hinge(grad, R, t, dR, pack) -> float:
    """Squared hinge residual.

    ``r = max(0, delta)`` with the same ``(delta + |delta|) / 2`` the
    JAX residual uses. The energy gradient is ``2 r dr``, and ``r`` is
    0 on the inactive side and at the kink, so the subgradient of
    ``abs`` at 0 does not contribute. Active rows (``delta > 0``) have
    the plane-gap derivative.
    """
    g = pack.mates['hinge']
    ia, ib = g['ia'], g['ib']
    if ia.size == 0:
        return 0.0
    mask = g['mask']
    Ra, Rb = R[ia], R[ib]
    na = _mv(Ra, g['na'])
    pa = _mv(Ra, g['pa']) + t[ia]
    pb = _mv(Rb, g['pb']) + t[ib]
    v = pb - pa
    delta = np.einsum('mi,mi->m', v, na) - g['offset']
    # Match (delta + |delta|) / 2 exactly, including at 0.
    raw = 0.5 * (delta + np.abs(delta))
    r = raw * mask
    # dr/d(delta) = 0.5 * (1 + sign(delta)); sign(0) = 0, and r is 0
    # there, so 2 * r * dr is 0 at the kink either way. Using the
    # explicit factor keeps a nonzero residual's slope honest.
    slope = 0.5 * (1.0 + np.sign(delta))
    dna = _mv3(dR[ia], g['na'])
    dpa = _mv3(dR[ia], g['pa'])
    dpb = _mv3(dR[ib], g['pb'])
    d_ra = (np.einsum('mi,mki->mk', v, dna)
            - np.einsum('mki,mi->mk', dpa, na))
    d_rb = np.einsum('mki,mi->mk', dpb, na)
    # d(r_stored)/dθ = mask * slope * d(sep). r_stored = raw * mask,
    # and for a 0/1 mask 2 * r * slope * d(sep) is that product.
    w = 2.0 * r * slope
    n = pack.n_free
    _add_t(grad, ia, -w[:, None] * na, n)
    _add_t(grad, ib, w[:, None] * na, n)
    _add_r(grad, ia, w[:, None] * d_ra, n)
    _add_r(grad, ib, w[:, None] * d_rb, n)
    return float(np.dot(r, r))
