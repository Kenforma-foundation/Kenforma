"""
kenforma.gpu.sparse_mate_solver
===============================
Sparse-Jacobian backend for the assembly mate solver.

Why this exists
---------------
``kenforma.assembly.solver`` minimises E(x) = Σ rᵢ(x)² with L-BFGS-B over
a 6-DOF-per-instance pose vector, differentiated by JAX. That works, and at
four instances it is instant. It does not scale, for two measured reasons.

The JAX residual function is built by a Python loop over the mate list, so
every mate unrolls its own subgraph and XLA's compile time grows faster
than the mate count: 6.3 s to trace and compile 19 mates, 61 s for 61.
Nothing about that is amortised — a different assembly is a different graph,
and a warm start does not help because the cache holds a vector, not a
compiled function.

And L-BFGS-B is a first-order method, so it spends its iteration budget
rediscovering curvature the mate list states outright. Each mate touches
exactly two instances, so a row of the Jacobian has at most 12 non-zeros out
of 6N columns — 0.19% fill at N=1000 (SYMMETRIC is the exception: three
instances and 18 slots). Writing that derivative down by hand
costs nothing to build, evaluates in vectorised numpy (residual and full
Jacobian for 3,097 mates in 2.6 ms, against 59 ms for the dense path's
Python residual loop alone), and turns 67 first-order iterations into 6
second-order ones on the same 10-instance model.

The measurements that motivated this, and the reasoning behind the choice
of step, are in ``docs/phase-g1-sparse-mate-solver-design.md``.

What this module provides
-------------------------
``SparseMateProblem``   residual vector and analytic sparse Jacobian for a
                        list of mates over a list of free instances. This is
                        the part that matters; the step below consumes it.
``minimize_sparse``     Levenberg-Marquardt over that problem, stepping by
                        damped normal equations (SuiteSparse) or, on
                        request, by a box-constrained QP through OSQP.

Neither is a public entry point. ``solve_assembly(..., backend='sparse')``
is; it owns fixed-instance detection, the warm → cold → nudged start
sequence, applying the solution back onto the instances, and the
``MateSolveResult``, so the two backends cannot drift on any of that.

No CUDA
-------
Despite living under ``kenforma/gpu/``, this is CPU code. Sparse
factorisation of a 6000×6000 banded normal-equation matrix is latency-bound,
not throughput-bound, and a GPU would lose to SuiteSparse on a problem this
size. The module sits here because the mate solver is this seat's charter
(docs/team-plan.md §2, seat 4) and because the CUDA batched-solve path, if
it is ever worth having, starts from this Jacobian.

Convention note
---------------
The pose parameterisation is the one ``kenforma.assembly.solver`` already
uses and must not diverge from: x = [tx,ty,tz,rx,ry,rz] per free instance,
SI metres and radians, with R = Rx(rx) @ Ry(ry) @ Rz(rz) — extrinsic ZYX,
which is what ``_unpack_pose`` builds and what ``scipy``'s ``as_euler('XYZ')``
returns in ``_pack_pose``. The residual definitions mirror
``_compute_residuals`` row for row, including which mates it silently
skips; ``tests/test_gpu_sparse_mate_solver.py`` pins that agreement.
"""

from __future__ import annotations

import inspect
import math
import time
from dataclasses import dataclass, field
from typing import Callable, Optional, TYPE_CHECKING

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

if TYPE_CHECKING:
    from kenforma.assembly import PartInstance, MateConstraint


# ── OSQP availability ─────────────────────────────────────────────────────────

def _detect_osqp() -> tuple[bool, str]:
    try:
        import osqp
        return True, getattr(osqp, '__version__', 'unknown')
    except ImportError:
        return False, 'n/a'


OSQP_AVAILABLE, OSQP_VERSION = _detect_osqp()

_OSQP_MISSING_MSG = (
    "backend='osqp' needs the osqp package, which is not installed.\n"
    "    pip install osqp            # or\n"
    "    pip install 'kenforma[gpu]' # the extra that carries it\n"
    "backend='sparse' gives the same sparse Jacobian with a SuiteSparse "
    "factorisation instead and needs nothing beyond scipy."
)


# ── Residual group layout ─────────────────────────────────────────────────────
#
# Mates are bucketed by kind so each bucket evaluates as a handful of numpy
# operations over every mate of that kind at once. Per-mate Python is what
# the dense path spends its time on; there is none of it here after build.
#
# Every residual row carries the same 12-slot derivative block:
#
#     [ d/dta (3) | d/dra (3) | d/dtb (3) | d/drb (3) ]
#
# Slots belonging to a fixed instance are dropped once, at build time, so
# the per-evaluation path is a flat gather into a fixed COO pattern.

_BLOCK = 12


@dataclass
class _Group:
    """One mate kind, vectorised. Empty groups are dropped at build."""
    kind:      str
    rows_per_mate: int
    ia:        np.ndarray            # entity index of a, into the pose table
    ib:        np.ndarray            # entity index of b
    row0:      np.ndarray            # first residual row of each mate
    vec_a:     np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    vec_b:     np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    pt_a:      np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    pt_b:      np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    scalar:    np.ndarray = field(default_factory=lambda: np.zeros(0))
    ic:        np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.intp))
    pt_c:      np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    lock:      np.ndarray = field(default_factory=lambda: np.zeros(0))


class SparseMateProblem:
    """
    Residuals and analytic sparse Jacobian for an assembly mate system.

    Parameters
    ----------
    free_insts : list[PartInstance]
        The instances the solver may move, in the order their poses appear
        in x. Six entries of x per instance.
    all_transforms : dict[str, np.ndarray]
        Every instance's 4×4 transform as of the start of the solve. Fixed
        instances are read from here and never move; free instances are
        overwritten from x. Same dict ``_compute_residuals`` reads, so a
        mate that references an instance the solver has never heard of
        resolves identically in both backends.
    mates : list[MateConstraint]
        The assembly's mates, in declaration order.

    Notes
    -----
    The residual vector matches ``_compute_residuals`` element for element:
    same order, same skips (FIXED mates, mates with a missing entity, and
    mates whose entity types do not match the kind all contribute nothing).
    ``n_residuals`` is therefore the same ``n_constraints`` the dense path
    reports.
    """

    def __init__(
        self,
        free_insts:     list['PartInstance'],
        all_transforms: dict[str, np.ndarray],
        mates:          list['MateConstraint'],
    ):
        from kenforma.assembly import (
            MateType, FaceRef, AxisRef, FrameRef, _angle_direction_local,
            _midplane_pair_faces, _symmetric_entities, _path_entities,
            _path_parameter, _path_validate, angle_align_sense,
        )

        self._n_free = len(free_insts)
        free_index   = {inst.name: i for i, inst in enumerate(free_insts)}

        # Pose table: rows 0..F-1 are the free instances (rewritten on every
        # evaluation), rows F.. are fixed instances (constant). One index
        # space means the group arrays need no branch on fixed-vs-free.
        self._fixed_rot   = []
        self._fixed_trans = []
        fixed_index: dict[str, int] = {}

        def entity_index(entity) -> int:
            name = entity.instance.name
            if name in free_index:
                return free_index[name]
            if name not in fixed_index:
                T = all_transforms.get(name)
                if T is None:
                    T = entity.instance.transform
                fixed_index[name] = self._n_free + len(self._fixed_rot)
                self._fixed_rot.append(np.asarray(T[:3, :3], dtype=np.float64))
                self._fixed_trans.append(np.asarray(T[:3, 3], dtype=np.float64))
            return fixed_index[name]

        buckets: dict[str, dict[str, list]] = {
            'plane':      {'ia': [], 'ib': [], 'vec_a': [], 'pt_a': [],
                           'pt_b': [], 'scalar': [], 'row0': []},
            'aligned':    {'ia': [], 'ib': [], 'vec_a': [], 'vec_b': [],
                           'row0': []},
            'concentric': {'ia': [], 'ib': [], 'vec_a': [], 'vec_b': [],
                           'pt_a': [], 'pt_b': [], 'row0': []},
            'angle':      {'ia': [], 'ib': [], 'vec_a': [], 'vec_b': [],
                           'scalar': [], 'row0': []},
            'angle_align': {'ia': [], 'ib': [], 'vec_a': [], 'vec_b': [],
                            'scalar': [], 'row0': []},
            'hinge':      {'ia': [], 'ib': [], 'vec_a': [], 'pt_a': [],
                           'pt_b': [], 'scalar': [], 'row0': []},
            'tangent':    {'ia': [], 'ib': [], 'vec_a': [], 'vec_b': [],
                           'pt_a': [], 'pt_b': [], 'scalar': [], 'row0': []},
            'midplane':   {'ia': [], 'ib': [], 'vec_a': [], 'pt_a': [],
                           'pt_b': [], 'row0': []},
            'symmetric':  {'ia': [], 'ib': [], 'ic': [], 'vec_a': [],
                           'pt_a': [], 'pt_b': [], 'pt_c': [], 'row0': []},
            'path':       {'ia': [], 'ib': [], 'pt_a': [], 'pt_b': [],
                           'vec_a': [], 'scalar': [], 'lock': [], 'row0': []},
        }

        row = 0
        for mc in mates:
            kind = mc.kind
            if kind == MateType.SYMMETRIC:
                fa, fb, plane = _symmetric_entities(mc)
                b = buckets['symmetric']
                b['ia'].append(entity_index(fa))
                b['ib'].append(entity_index(fb))
                b['ic'].append(entity_index(plane))
                b['vec_a'].append(np.asarray(
                    plane.normal_local, dtype=np.float64))
                b['pt_a'].append(np.asarray(
                    fa.point_local, dtype=np.float64))
                b['pt_b'].append(np.asarray(
                    fb.point_local, dtype=np.float64))
                b['pt_c'].append(np.asarray(
                    plane.point_local, dtype=np.float64))
                b['row0'].append(row)
                row += 1
                continue
            if kind == MateType.PATH:
                pts = _path_validate(mc)
                point, path = _path_entities(mc)
                lock, target = _path_parameter(mc)
                b = buckets['path']
                b['ia'].append(entity_index(point))
                b['ib'].append(entity_index(path))
                b['pt_a'].append(np.asarray(point.point_local, dtype=np.float64))
                b['pt_b'].append(np.asarray(pts[0], dtype=np.float64))
                b['vec_a'].append(np.asarray(pts[1], dtype=np.float64))
                b['scalar'].append(float(target))
                b['lock'].append(float(lock))
                b['row0'].append(row)
                row += 3
                continue
            if kind == MateType.FIXED:
                continue
            ea, eb = mc.entity_a, mc.entity_b
            if ea is None or eb is None:
                continue

            if kind in (MateType.COINCIDENT, MateType.OFFSET):
                if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                    continue
                b = buckets['plane']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(ea.normal_local)
                b['pt_a'].append(ea.point_local)
                b['pt_b'].append(eb.point_local)
                b['scalar'].append(
                    mc.offset_si if kind == MateType.OFFSET else 0.0)
                b['row0'].append(row)
                row += 1
                if kind == MateType.COINCIDENT:
                    sense = getattr(mc, 'sense', None)
                    if sense is None:
                        b2 = buckets['aligned']
                        b2['ia'].append(entity_index(ea))
                        b2['ib'].append(entity_index(eb))
                        b2['vec_a'].append(ea.normal_local)
                        b2['vec_b'].append(eb.normal_local)
                        b2['row0'].append(row)
                    else:
                        b2 = buckets['angle_align']
                        b2['ia'].append(entity_index(ea))
                        b2['ib'].append(entity_index(eb))
                        b2['vec_a'].append(ea.normal_local)
                        b2['vec_b'].append(eb.normal_local)
                        b2['scalar'].append(float(sense))
                        b2['row0'].append(row)
                    row += 3

            elif kind == MateType.ALIGNED:
                if not (isinstance(ea, AxisRef) and isinstance(eb, AxisRef)):
                    continue
                sense = getattr(mc, 'sense', None)
                if sense is not None:
                    b = buckets['angle_align']
                    b['ia'].append(entity_index(ea))
                    b['ib'].append(entity_index(eb))
                    b['vec_a'].append(ea.direction_local)
                    b['vec_b'].append(eb.direction_local)
                    b['scalar'].append(float(sense))
                    b['row0'].append(row)
                else:
                    b = buckets['aligned']
                    b['ia'].append(entity_index(ea))
                    b['ib'].append(entity_index(eb))
                    b['vec_a'].append(ea.direction_local)
                    b['vec_b'].append(eb.direction_local)
                    b['row0'].append(row)
                row += 3

            elif kind == MateType.CONCENTRIC:
                if not (isinstance(ea, AxisRef) and isinstance(eb, AxisRef)):
                    continue
                b = buckets['concentric']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(ea.direction_local)
                b['vec_b'].append(eb.direction_local)
                b['pt_a'].append(ea.point_local)
                b['pt_b'].append(eb.point_local)
                b['row0'].append(row)
                row += 6
                sense = getattr(mc, 'sense', None)
                if sense is not None:
                    b2 = buckets['angle_align']
                    b2['ia'].append(entity_index(ea))
                    b2['ib'].append(entity_index(eb))
                    b2['vec_a'].append(ea.direction_local)
                    b2['vec_b'].append(eb.direction_local)
                    b2['scalar'].append(float(sense))
                    b2['row0'].append(row)
                    row += 3

            elif kind == MateType.FRAME:
                if not (isinstance(ea, FrameRef) and isinstance(eb, FrameRef)):
                    continue
                ia_i, ib_i = entity_index(ea), entity_index(eb)
                for axis_vec in (ea.x_dir_local, ea.y_dir_local, ea.z_dir_local):
                    b = buckets['plane']
                    b['ia'].append(ia_i)
                    b['ib'].append(ib_i)
                    b['vec_a'].append(axis_vec)
                    b['pt_a'].append(ea.origin_local)
                    b['pt_b'].append(eb.origin_local)
                    b['scalar'].append(0.0)
                    b['row0'].append(row)
                    row += 1
                for va, vb in ((ea.x_dir_local, eb.x_dir_local),
                               (ea.y_dir_local, eb.y_dir_local)):
                    b2 = buckets['angle_align']
                    b2['ia'].append(ia_i)
                    b2['ib'].append(ib_i)
                    b2['vec_a'].append(va)
                    b2['vec_b'].append(vb)
                    b2['scalar'].append(1.0)
                    b2['row0'].append(row)
                    row += 3

            elif kind == MateType.ANGLE:
                da = _angle_direction_local(ea)
                db = _angle_direction_local(eb)
                if da is None or db is None:
                    continue
                sense = angle_align_sense(mc.angle_rad)
                if sense is not None:
                    b = buckets['angle_align']
                    b['ia'].append(entity_index(ea))
                    b['ib'].append(entity_index(eb))
                    b['vec_a'].append(da)
                    b['vec_b'].append(db)
                    b['scalar'].append(float(sense))
                    b['row0'].append(row)
                    row += 3
                else:
                    b = buckets['angle']
                    b['ia'].append(entity_index(ea))
                    b['ib'].append(entity_index(eb))
                    b['vec_a'].append(da)
                    b['vec_b'].append(db)
                    b['scalar'].append(math.cos(mc.angle_rad))
                    b['row0'].append(row)
                    row += 1

            elif kind == MateType.PARALLEL:
                if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                    continue
                # Same residual as ALIGNED: the cross product of two
                # unit directions. Face normals rather than axis
                # directions; anti-parallel is a zero just as parallel
                # is, which is the API (two plates facing each other
                # are parallel). Shares the aligned bucket so the
                # Jacobian stays one derivation.
                b = buckets['aligned']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(ea.normal_local)
                b['vec_b'].append(eb.normal_local)
                b['row0'].append(row)
                row += 3

            elif kind == MateType.PERPENDICULAR:
                if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                    continue
                # Same residual as ANGLE at 90°: signed dot(na, nb).
                # Same zeros as the reporting residual |dot(na, nb)|,
                # no cusp at the root. Shares the angle bucket so the
                # Jacobian stays one derivation.
                b = buckets['angle']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(ea.normal_local)
                b['vec_b'].append(eb.normal_local)
                b['scalar'].append(0.0)
                b['row0'].append(row)
                row += 1

            elif kind == MateType.HINGE:
                if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                    continue
                # One-sided plane gap: max(0, sep − offset). Same
                # geometry as OFFSET; already-inside (delta < 0) is a
                # zero residual and a zero Jacobian row. At the kink
                # (delta == 0) the residual is 0 and the slope is 0.5,
                # matching dense JAX — see _group_blocks.
                b = buckets['hinge']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(ea.normal_local)
                b['pt_a'].append(ea.point_local)
                b['pt_b'].append(eb.point_local)
                b['scalar'].append(mc.offset_si)
                b['row0'].append(row)
                row += 1

            elif kind in (MateType.MIDPLANE, MateType.WIDTH):
                if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                    continue
                faces = _midplane_pair_faces(mc)
                if faces is None:
                    continue
                plus_a, minus_a, plus_b, minus_b = faces
                # Current R, no rotation gradient: residual applies R,
                # Jacobian translation columns ±na, rotation columns 0.
                b = buckets['midplane']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(np.asarray(
                    plus_a.normal_local, dtype=np.float64))
                b['pt_a'].append(0.5 * (
                    np.asarray(plus_a.point_local, dtype=np.float64)
                    + np.asarray(minus_a.point_local, dtype=np.float64)))
                b['pt_b'].append(0.5 * (
                    np.asarray(plus_b.point_local, dtype=np.float64)
                    + np.asarray(minus_b.point_local, dtype=np.float64)))
                b['row0'].append(row)
                row += 1

            elif kind == MateType.TANGENT:
                if not (isinstance(ea, FaceRef) and isinstance(eb, AxisRef)):
                    continue
                # Two rows: axis parallel to the plane, and the axis
                # radius_si off it along +na. Dense _compute_residuals
                # is the reference.
                b = buckets['tangent']
                b['ia'].append(entity_index(ea))
                b['ib'].append(entity_index(eb))
                b['vec_a'].append(ea.normal_local)
                b['vec_b'].append(eb.direction_local)
                b['pt_a'].append(ea.point_local)
                b['pt_b'].append(eb.point_local)
                b['scalar'].append(mc.radius_si)
                b['row0'].append(row)
                row += 2

            else:
                # **A kind this backend has no bucket for used to fall
                # off the end of the chain and contribute nothing**, so
                # the mate was in the assembly, reported a residual, and
                # constrained nothing at all under ``backend='sparse'``
                # — while constraining properly under the default dense
                # one. Two backends disagreeing about what a mate means
                # is the same failure as a name and a solid disagreeing
                # about what exists, and it is worse here because the
                # solve *converges*: there is simply one fewer condition
                # in it.
                #
                # PARALLEL shares the aligned residual. PERPENDICULAR
                # shares the angle residual (dot, target 0). HINGE,
                # MIDPLANE (translation-only, own bucket), and TANGENT
                # have their own rows (#2906).
                # Raising keeps the next kind from going latent the
                # same way.
                raise NotImplementedError(
                    f"sparse mate solver: no residual for {kind.name} "
                    f"(mate {mc.name or '<unnamed>'!r}). The dense "
                    f"backend has one, so this assembly would solve "
                    f"with that constraint silently absent. Use "
                    f"backend='dense', or add {kind.name} here.")

        self.n_residuals = row
        self.n_vars      = 6 * self._n_free

        rows_per = {
            'plane': 1, 'aligned': 3, 'concentric': 6, 'angle': 1,
            'angle_align': 3,
            'hinge': 1, 'tangent': 2, 'midplane': 1, 'symmetric': 1,
            'path': 3,
        }
        self._groups: list[_Group] = []
        for kind, b in buckets.items():
            if not b['ia']:
                continue
            self._groups.append(_Group(
                kind          = kind,
                rows_per_mate = rows_per[kind],
                ia     = np.asarray(b['ia'], dtype=np.intp),
                ib     = np.asarray(b['ib'], dtype=np.intp),
                row0   = np.asarray(b['row0'], dtype=np.intp),
                vec_a  = _stack3(b.get('vec_a')),
                vec_b  = _stack3(b.get('vec_b')),
                pt_a   = _stack3(b.get('pt_a')),
                pt_b   = _stack3(b.get('pt_b')),
                scalar = np.asarray(b.get('scalar') or [], dtype=np.float64),
                ic     = np.asarray(b.get('ic') or [], dtype=np.intp),
                pt_c   = _stack3(b.get('pt_c')),
                lock   = np.asarray(b.get('lock') or [], dtype=np.float64),
            ))

        self._n_entities = self._n_free + len(self._fixed_rot)
        self._rot_const   = (np.stack(self._fixed_rot) if self._fixed_rot
                             else np.zeros((0, 3, 3)))
        self._trans_const = (np.stack(self._fixed_trans) if self._fixed_trans
                             else np.zeros((0, 3)))

        self._build_sparsity()

        # Scratch pose tables, reallocated never.
        self._R  = np.zeros((self._n_entities, 3, 3))
        self._t  = np.zeros((self._n_entities, 3))
        self._dR = np.zeros((self._n_entities, 3, 3, 3))
        if self._rot_const.size:
            self._R[self._n_free:] = self._rot_const
            self._t[self._n_free:] = self._trans_const

    # ── Sparsity pattern ─────────────────────────────────────────────────────

    def _build_sparsity(self) -> None:
        """
        Row and column indices of every Jacobian entry, once.

        Every residual row contributes the same 12-slot block; slots on a
        fixed instance get column -1 and are masked out here rather than on
        every evaluation.
        """
        rows_all, cols_all = [], []
        for g in self._groups:
            k = g.rows_per_mate
            # Row index of every slot: each mate's k rows, each repeated
            # 12× (two-body) or 18× (SYMMETRIC, three-body).
            block = 18 if g.kind == 'symmetric' else _BLOCK
            r = (g.row0[:, None] + np.arange(k)[None, :])          # (m, k)
            rows_all.append(np.repeat(r.ravel(), block))
            # Column index: 6*ia + 0..5 then 6*ib + 0..5, or -1 when fixed.
            ca = np.where(g.ia[:, None] < self._n_free,
                          6 * g.ia[:, None] + np.arange(6)[None, :], -1)
            cb = np.where(g.ib[:, None] < self._n_free,
                          6 * g.ib[:, None] + np.arange(6)[None, :], -1)
            parts = [ca[:, :3], ca[:, 3:], cb[:, :3], cb[:, 3:]]
            if g.kind == 'symmetric':
                cc = np.where(g.ic[:, None] < self._n_free,
                              6 * g.ic[:, None] + np.arange(6)[None, :], -1)
                parts.extend([cc[:, :3], cc[:, 3:]])
            blk = np.concatenate(parts, axis=1)
            cols_all.append(np.repeat(blk, k, axis=0).ravel())

        if rows_all:
            rows = np.concatenate(rows_all)
            cols = np.concatenate(cols_all)
        else:
            rows = np.zeros(0, dtype=np.intp)
            cols = np.zeros(0, dtype=np.intp)

        self._keep      = cols >= 0
        self._coo_rows  = rows[self._keep]
        self._coo_cols  = cols[self._keep]

    # ── Pose table ───────────────────────────────────────────────────────────

    def _update_poses(self, x: np.ndarray, want_derivatives: bool) -> None:
        """Fill the rotation / translation tables (and dR/dθ) from x."""
        F = self._n_free
        if F == 0:
            return
        p  = x.reshape(F, 6)
        self._t[:F] = p[:, :3]

        cx, sx = np.cos(p[:, 3]), np.sin(p[:, 3])
        cy, sy = np.cos(p[:, 4]), np.sin(p[:, 4])
        cz, sz = np.cos(p[:, 5]), np.sin(p[:, 5])

        Rx = np.zeros((F, 3, 3)); Ry = np.zeros((F, 3, 3)); Rz = np.zeros((F, 3, 3))
        Rx[:, 0, 0] = 1.0; Rx[:, 1, 1] = cx; Rx[:, 1, 2] = -sx
        Rx[:, 2, 1] = sx;  Rx[:, 2, 2] = cx
        Ry[:, 1, 1] = 1.0; Ry[:, 0, 0] = cy; Ry[:, 0, 2] = sy
        Ry[:, 2, 0] = -sy; Ry[:, 2, 2] = cy
        Rz[:, 2, 2] = 1.0; Rz[:, 0, 0] = cz; Rz[:, 0, 1] = -sz
        Rz[:, 1, 0] = sz;  Rz[:, 1, 1] = cz

        # R = Rx @ Ry @ Rz — the composition _unpack_pose writes out longhand.
        RyRz = Ry @ Rz
        self._R[:F] = Rx @ RyRz

        if not want_derivatives:
            return

        # d/dθ of an elementary rotation is that rotation with (c, s)
        # replaced by (-s, c) — i.e. the same matrix advanced a quarter turn.
        dRx = np.zeros((F, 3, 3)); dRy = np.zeros((F, 3, 3)); dRz = np.zeros((F, 3, 3))
        dRx[:, 1, 1] = -sx; dRx[:, 1, 2] = -cx
        dRx[:, 2, 1] = cx;  dRx[:, 2, 2] = -sx
        dRy[:, 0, 0] = -sy; dRy[:, 0, 2] = cy
        dRy[:, 2, 0] = -cy; dRy[:, 2, 2] = -sy
        dRz[:, 0, 0] = -sz; dRz[:, 0, 1] = -cz
        dRz[:, 1, 0] = cz;  dRz[:, 1, 1] = -sz

        self._dR[:F, 0] = dRx @ RyRz
        self._dR[:F, 1] = Rx @ dRy @ Rz
        self._dR[:F, 2] = Rx @ Ry @ dRz

    # ── Residuals ────────────────────────────────────────────────────────────

    def residuals(self, x: np.ndarray) -> np.ndarray:
        """Residual vector r(x), ordered as ``_compute_residuals`` orders it."""
        self._update_poses(np.asarray(x, dtype=np.float64), want_derivatives=False)
        r = np.zeros(self.n_residuals)
        for g in self._groups:
            self._group_residuals(g, r)
        return r

    def _group_residuals(self, g: _Group, r: np.ndarray) -> None:
        R, t = self._R, self._t
        Ra, Rb = R[g.ia], R[g.ib]

        if g.kind == 'plane':
            na = _mv(Ra, g.vec_a)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            r[g.row0] = np.einsum('mi,mi->m', pb - pa, na) - g.scalar

        elif g.kind == 'aligned':
            da = _mv(Ra, g.vec_a)
            db = _mv(Rb, g.vec_b)
            rows = g.row0[:, None] + np.arange(3)[None, :]
            r[rows.ravel()] = np.cross(da, db).ravel()

        elif g.kind == 'concentric':
            da = _mv(Ra, g.vec_a)
            db = _mv(Rb, g.vec_b)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            rows = g.row0[:, None] + np.arange(3)[None, :]
            r[rows.ravel()] = np.cross(da, db).ravel()
            v = pb - pa
            rows_pt = g.row0[:, None] + np.arange(3, 6)[None, :]
            r[rows_pt.ravel()] = np.cross(v, da).ravel()

        elif g.kind == 'angle':
            na = _mv(Ra, g.vec_a)
            nb = _mv(Rb, g.vec_b)
            # cos-form: g.scalar is cos(angle_rad), stored that way at build.
            r[g.row0] = np.einsum('mi,mi->m', na, nb) - g.scalar

        elif g.kind == 'angle_align':
            na = _mv(Ra, g.vec_a)
            nb = _mv(Rb, g.vec_b)
            # ANGLE at 0/180: na − sense·nb. g.scalar is ±1.
            rows = g.row0[:, None] + np.arange(3)[None, :]
            r[rows.ravel()] = (na - g.scalar[:, None] * nb).ravel()

        elif g.kind == 'hinge':
            na = _mv(Ra, g.vec_a)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            delta = np.einsum('mi,mi->m', pb - pa, na) - g.scalar
            # (delta + |delta|) / 2 is max(0, delta), including at 0.
            r[g.row0] = 0.5 * (delta + np.abs(delta))

        elif g.kind == 'midplane':
            # Current R on the local AABB centre; d/dR is 0 in J.
            na = _mv(Ra, g.vec_a)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            r[g.row0] = np.einsum('mi,mi->m', pb - pa, na)

        elif g.kind == 'symmetric':
            Rc = R[g.ic]
            n = _mv(Rc, g.vec_a)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            pp = _mv(Rc, g.pt_c) + t[g.ic]
            r[g.row0] = np.einsum('mi,mi->m', 0.5 * (pa + pb) - pp, n)

        elif g.kind == 'path':
            p = _mv(Ra, g.pt_a) + t[g.ia]
            p0 = _mv(Rb, g.pt_b) + t[g.ib]
            p1 = _mv(Rb, g.vec_a) + t[g.ib]
            d = p1 - p0
            sq = np.einsum('mi,mi->m', d, d)
            tt = np.clip(np.einsum('mi,mi->m', p - p0, d) / sq, 0.0, 1.0)
            r_free = (p - p0) - tt[:, None] * d
            length = np.linalg.norm(d, axis=1)
            s = np.where(
                g.lock > 1.5,
                np.divide(g.scalar, length, where=length > 1e-15,
                          out=np.zeros_like(g.scalar)),
                g.scalar,
            )
            r_lock = p - (p0 + s[:, None] * d)
            r_vec = np.where(g.lock[:, None] < 0.5, r_free, r_lock)
            rows = g.row0[:, None] + np.arange(3)[None, :]
            r[rows.ravel()] = r_vec.ravel()

        elif g.kind == 'tangent':
            na = _mv(Ra, g.vec_a)
            db = _mv(Rb, g.vec_b)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            r[g.row0] = np.einsum('mi,mi->m', db, na)
            r[g.row0 + 1] = np.einsum('mi,mi->m', pb - pa, na) - g.scalar

    # ── Jacobian ─────────────────────────────────────────────────────────────

    def residuals_and_jacobian(self, x: np.ndarray):
        """
        Return (r, J) with J a CSR matrix of shape (n_residuals, n_vars).

        The pattern is fixed at build time; only the data changes, so this
        is a gather and a COO→CSR conversion, no symbolic work.
        """
        self._update_poses(np.asarray(x, dtype=np.float64), want_derivatives=True)
        r     = np.zeros(self.n_residuals)
        datas = []
        for g in self._groups:
            self._group_residuals(g, r)
            datas.append(self._group_blocks(g))

        data = np.concatenate(datas) if datas else np.zeros(0)
        J = sp.coo_matrix(
            (data[self._keep], (self._coo_rows, self._coo_cols)),
            shape=(self.n_residuals, self.n_vars),
        ).tocsr()
        return r, J

    def jacobian(self, x: np.ndarray):
        """The sparse Jacobian alone. Convenience for tests and diagnostics."""
        return self.residuals_and_jacobian(x)[1]

    def _group_blocks(self, g: _Group) -> np.ndarray:
        """
        Derivative blocks for one group, shape (m * rows_per_mate, 12)
        or (m, 18) for SYMMETRIC, flattened to match the sparsity
        pattern's slot order.
        """
        R, t, dR = self._R, self._t, self._dR
        Ra, Rb   = R[g.ia], R[g.ib]
        dRa, dRb = dR[g.ia], dR[g.ib]          # (m, 3, 3, 3): [mate, dof, i, j]
        m        = g.ia.shape[0]
        k        = g.rows_per_mate
        if g.kind == 'symmetric':
            n = _mv(R[g.ic], g.vec_a)
            blk = np.zeros((m, 1, 18))
            blk[:, 0, 0:3] = 0.5 * n
            blk[:, 0, 6:9] = 0.5 * n
            blk[:, 0, 12:15] = -n
            return blk.reshape(-1)
        blk      = np.zeros((m, k, _BLOCK))

        if g.kind == 'plane':
            na = _mv(Ra, g.vec_a)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            v  = pb - pa
            # d/dta = -na, d/dtb = +na
            blk[:, 0, 0:3] = -na
            blk[:, 0, 6:9] = na
            # d/dra_k = <v, dRa_k n_a> - <dRa_k p_a, na>
            dna = _mv3(dRa, g.vec_a)           # (m, 3dof, 3)
            dpa = _mv3(dRa, g.pt_a)
            blk[:, 0, 3:6] = (np.einsum('mi,mki->mk', v, dna)
                              - np.einsum('mki,mi->mk', dpa, na))
            # d/drb_k = <dRb_k p_b, na>
            dpb = _mv3(dRb, g.pt_b)
            blk[:, 0, 9:12] = np.einsum('mki,mi->mk', dpb, na)

        elif g.kind in ('aligned', 'concentric'):
            da  = _mv(Ra, g.vec_a)
            db  = _mv(Rb, g.vec_b)
            dda = _mv3(dRa, g.vec_a)           # (m, 3dof, 3)
            ddb = _mv3(dRb, g.vec_b)
            # d(da × db)/dra_k = dda_k × db ; /drb_k = da × ddb_k
            # cross over the last axis, broadcasting db across the dof axis.
            ja = np.cross(dda, db[:, None, :])          # (m, 3dof, 3comp)
            jb = np.cross(da[:, None, :], ddb)
            blk[:, 0:3, 3:6] = np.transpose(ja, (0, 2, 1))
            blk[:, 0:3, 9:12] = np.transpose(jb, (0, 2, 1))

            if g.kind == 'concentric':
                pa  = _mv(Ra, g.pt_a) + t[g.ia]
                pb  = _mv(Rb, g.pt_b) + t[g.ib]
                v   = pb - pa
                dpa = _mv3(dRa, g.pt_a)
                dpb = _mv3(dRb, g.pt_b)

                # Rows 3..5 are cross(v, da), the offset's perpendicular
                # part, with v = pb - pa. Until 2026-09 only component [0]
                # of this was a residual, which pinned one direction and
                # left the other free — see the design note, §7.1.
                #
                # cross(v, da) is linear in v with d/dv = -[da]_x, so the
                # translation blocks are that matrix and its negative, and
                # every rotation block is one product rule away.
                dc_dv = -_skew(da)                      # (m, 3out, 3in)
                blk[:, 3:6, 6:9] = dc_dv                # d/dtb
                blk[:, 3:6, 0:3] = -dc_dv               # d/dta

                # d/drb_k = cross(dRb_k p_b, da): b moves v only.
                blk[:, 3:6, 9:12] = np.transpose(
                    np.cross(dpb, da[:, None, :]), (0, 2, 1))

                # d/dra_k = cross(-dRa_k p_a, da) + cross(v, dRa_k d_a):
                # a moves both v and the axis it is measured against.
                blk[:, 3:6, 3:6] = np.transpose(
                    np.cross(-dpa, da[:, None, :])
                    + np.cross(v[:, None, :], dda), (0, 2, 1))

        elif g.kind == 'angle':
            na  = _mv(Ra, g.vec_a)
            nb  = _mv(Rb, g.vec_b)
            dna = _mv3(dRa, g.vec_a)
            dnb = _mv3(dRb, g.vec_b)
            # r = dot(na, nb) - cos(theta), so the derivative is a plain
            # product rule with nothing to clamp. The arccos form this
            # replaced needed a -1/sqrt(1-u**2) factor that ran to infinity
            # as the normals approached parallel.
            blk[:, 0, 3:6] = np.einsum('mki,mi->mk', dna, nb)
            blk[:, 0, 9:12] = np.einsum('mi,mki->mk', na, dnb)

        elif g.kind == 'angle_align':
            dna = _mv3(dRa, g.vec_a)           # (m, 3dof, 3comp)
            dnb = _mv3(dRb, g.vec_b)
            # r = na − sense nb; d/dra = dna, d/drb = −sense dnb.
            # blk[:, row=comp, 3:6] = dna[:, dof, comp]
            blk[:, 0:3, 3:6] = np.transpose(dna, (0, 2, 1))
            blk[:, 0:3, 9:12] = (
                -g.scalar[:, None, None] * np.transpose(dnb, (0, 2, 1)))

        elif g.kind == 'hinge':
            na = _mv(Ra, g.vec_a)
            pa = _mv(Ra, g.pt_a) + t[g.ia]
            pb = _mv(Rb, g.pt_b) + t[g.ib]
            v  = pb - pa
            delta = np.einsum('mi,mi->m', v, na) - g.scalar
            # Active rows (delta > 0) have the plane-gap derivative.
            # Inactive (delta < 0) is a zero row. At the kink
            # (delta == 0) numpy sign(0) is 0, so this factor is 0.5 —
            # the same subgradient JAX uses for (delta+|delta|)/2
            # (grad of abs at 0 is 0, so (1+0)/2 = 0.5). Dense is
            # the reference; do not switch this to (delta > 0).
            slope = 0.5 * (1.0 + np.sign(delta))
            dna = _mv3(dRa, g.vec_a)
            dpa = _mv3(dRa, g.pt_a)
            dpb = _mv3(dRb, g.pt_b)
            blk[:, 0, 0:3] = -na
            blk[:, 0, 6:9] = na
            blk[:, 0, 3:6] = (np.einsum('mi,mki->mk', v, dna)
                              - np.einsum('mki,mi->mk', dpa, na))
            blk[:, 0, 9:12] = np.einsum('mki,mi->mk', dpb, na)
            blk[:, 0, :] *= slope[:, None]

        elif g.kind == 'midplane':
            na = _mv(Ra, g.vec_a)
            blk[:, 0, 0:3] = -na
            blk[:, 0, 6:9] = na

        elif g.kind == 'path':
            p0 = _mv(Rb, g.pt_b) + t[g.ib]
            p1 = _mv(Rb, g.vec_a) + t[g.ib]
            d = p1 - p0
            # Free: J_ta = I - d d^T / |d|^2 inside, I past an end.
            # Locked: I. Jr_tb = -J_ta.
            eye = np.eye(3)[None, :, :].repeat(len(d), axis=0)
            free = g.lock < 0.5
            pa_w = _mv(Ra, g.pt_a) + t[g.ia]
            sq = np.einsum('mi,mi->m', d, d)
            tt = np.einsum('mi,mi->m', pa_w - p0, d) / sq
            inside = (tt > 0.0) & (tt < 1.0)
            perp = eye - np.where(inside, 1.0 / sq, 0.0)[:, None, None] * np.einsum('mi,mj->mij', d, d)
            j_ta = np.where(free[:, None, None], perp, eye)
            blk[:, :, 0:3] = j_ta
            blk[:, :, 6:9] = -j_ta

        elif g.kind == 'tangent':
            na  = _mv(Ra, g.vec_a)
            db  = _mv(Rb, g.vec_b)
            pa  = _mv(Ra, g.pt_a) + t[g.ia]
            pb  = _mv(Rb, g.pt_b) + t[g.ib]
            v   = pb - pa
            dna = _mv3(dRa, g.vec_a)
            ddb = _mv3(dRb, g.vec_b)
            dpa = _mv3(dRa, g.pt_a)
            dpb = _mv3(dRb, g.pt_b)
            # r0 = dot(db, na): rotation only.
            blk[:, 0, 3:6] = np.einsum('mi,mki->mk', db, dna)
            blk[:, 0, 9:12] = np.einsum('mki,mi->mk', ddb, na)
            # r1 is the plane gap, same derivatives as COINCIDENT.
            blk[:, 1, 0:3] = -na
            blk[:, 1, 6:9] = na
            blk[:, 1, 3:6] = (np.einsum('mi,mki->mk', v, dna)
                              - np.einsum('mki,mi->mk', dpa, na))
            blk[:, 1, 9:12] = np.einsum('mki,mi->mk', dpb, na)

        return blk.reshape(-1)


# ── Small vectorised helpers ─────────────────────────────────────────────────

def _stack3(rows) -> np.ndarray:
    """(m, 3) float array from a list of 3-vectors; (0, 3) when empty."""
    if not rows:
        return np.zeros((0, 3))
    return np.asarray(rows, dtype=np.float64).reshape(-1, 3)


def _mv(R: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Batched 3×3 matrix times 3-vector: (m,3,3) @ (m,3) → (m,3)."""
    return np.einsum('mij,mj->mi', R, v)


def _mv3(dR: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Batched derivative stack times 3-vector: (m,3,3,3) @ (m,3) → (m,3,3)."""
    return np.einsum('mkij,mj->mki', dR, v)


def _skew(a: np.ndarray) -> np.ndarray:
    """
    Batched skew-symmetric matrix [a]ₓ, so that [a]ₓ v == cross(a, v).

    Used for the one derivative in this module that is worth writing as a
    matrix: cross(v, a) = −[a]ₓ v is linear in v, so d/dv is −[a]ₓ exactly.
    """
    m = a.shape[0]
    K = np.zeros((m, 3, 3))
    K[:, 0, 1] = -a[:, 2]; K[:, 0, 2] =  a[:, 1]
    K[:, 1, 0] =  a[:, 2]; K[:, 1, 2] = -a[:, 0]
    K[:, 2, 0] = -a[:, 1]; K[:, 2, 1] =  a[:, 0]
    return K


# ── Stepping over the sparse system ──────────────────────────────────────────
#
# Levenberg-Marquardt over the analytic Jacobian, with two choices of step.
# Which one is the default was decided by measurement, not by the roadmap;
# both consume the same Jacobian, and that Jacobian, not the step, is what
# this module is really for.
#
#   'splu'  (backend='sparse', the default) the damped normal equations
#           (JtJ + lam*diag(JtJ)) d = -J'r, factorised by SuiteSparse
#           through scipy.sparse.linalg.splu.
#
#   'osqp'  (backend='osqp') the roadmap's suggestion: the same Gauss-Newton
#           step taken from a box-constrained QP, P = JtJ, q = J'r, box =
#           the trust region. Correct, more accurate, and about 45x slower
#           at N=1000 because it re-factorises its KKT matrix on every outer
#           iteration. Kept because it is a real formulation and because
#           being able to reproduce the comparison matters.
#
# Why not a least-squares step. scipy.optimize.least_squares(method='trf',
# tr_solver='lsmr') fed this same Jacobian reaches RMS 3.8e-17 at N=1000 in
# 123 ms, which looks like the obvious winner until you look at where it
# put the parts: up to 11.9 m from where they started. That is not a bug in
# scipy. The mate system is massively under-determined — see the note on
# CONCENTRIC in docs/phase-g1-sparse-mate-solver-design.md §7 — so
# "the pose with the smallest residual" is a subspace, not a point, and a
# trust-region method will happily walk to the far side of it. Pinning it
# with a Tikhonov term ||x - x0||^2 works in principle and fails in
# practice: at a weight small enough not to bias the constrained directions
# it multiplies the condition number the LSMR step has to cope with, and
# the solve stops converging at all (427 Jacobians, RMS 1.7e-5, 84 s,
# parts 4.7 km out).
#
# LM's damping is the regularisation this problem needs, and it is free:
# lam*diag(JtJ) penalises movement away from the *current* iterate, so an
# unconstrained direction simply does not move, and the solver lands next to
# the pose the user started from. That is the answer a CAD user means, and it
# is what makes the two backends agree on the shipped examples.
#
# docs/phase-g1-sparse-mate-solver-design.md carries the tables.


@dataclass
class SparseSolveOutcome:
    """
    What ``minimize_sparse`` hands back.

    Deliberately shaped like the part of ``scipy.optimize.OptimizeResult``
    that ``solve_assembly`` reads — ``x``, ``nit``, ``message`` — so the
    dispatch in the assembly solver stays a one-line branch rather than a
    translation layer.
    """
    x:          np.ndarray
    nit:        int
    message:    str
    cancelled:  bool  = False
    step_solver: str  = 'splu'


def minimize_sparse(
    x0:            np.ndarray,
    problem:       SparseMateProblem,
    tol:           float = 1e-8,
    max_iter:      int   = 500,
    should_cancel: Optional[Callable[[], bool]] = None,
    verbose:       bool  = False,
    use_osqp:      bool  = False,
    trust_radius:  float = 0.5,
    drift_warn:    float = 1.0,
) -> SparseSolveOutcome:
    """
    Levenberg-Marquardt on the sparse mate system.

    Each iteration forms the normal equations from the analytic Jacobian

        (JᵀJ + λ diag(JᵀJ)) δ = −Jᵀr

    and solves them — with SuiteSparse, or with OSQP over a box trust
    region. The damping term is doing two jobs. It makes the system
    non-singular, which it otherwise is not: a bolted joint leaves the
    rotation about its own axis free, so JᵀJ is singular by construction and
    a plain Gauss-Newton step does not exist. And it keeps the solve near the
    pose it started from along every direction the mates do not constrain,
    which is what makes this backend agree with the dense one.

    Parameters
    ----------
    x0 : np.ndarray
        Starting pose vector, 6 entries per free instance.
    problem : SparseMateProblem
    tol : float
        The assembly solver's tolerance. Convergence is judged against the
        same threshold ``solve_assembly`` applies to the result it gets
        back — see the stopping rules in the body.
    max_iter : int
        Cap on outer iterations (one linear solve each).
    should_cancel : callable, optional
        Polled once per iteration. Returns the best point so far with
        ``cancelled=True``.
    use_osqp : bool
        Take the step from a box-constrained QP solved by OSQP instead of
        from the damped normal equations.
    trust_radius : float
        Box half-width for the OSQP step, in the pose vector's own units
        (metres and radians). Ignored when ``use_osqp`` is False.
    drift_warn : float
        Translation, in metres, above which the returned message says how
        far the solve moved the model. Translation only: a pose's rotation
        components are angles, a few radians of winding is both normal and
        physically identical to the same angle modulo 2π, and counting it
        would make the note fire on every healthy solve.

        This is a diagnostic and deliberately not a limit. A mate system can
        be far more under-constrained than its author believes — see the
        CONCENTRIC defect in §7 of the design note — and a Gauss-Newton step
        along a direction nothing constrains is unbounded. The usual cause
        is the CONCENTRIC defect in §7.1 of the design note: its
        point-on-axis residual constrains one component of the offset, not
        the perpendicular distance, so a stack of concentric mates leaves a
        whole translation direction free. Measured on a stack of plates
        joined only by a bolt axis and a face mate — no datum register — the
        solve reaches a residual of 1e-14 with a plate 915 m from where it
        started at N=1000: a correct answer to the question that was
        actually asked, and not one any CAD user means. A model that genuinely has to move a long way — the
        benchmark's 1000-plate chain closes a metre of accumulated gap —
        trips the note too, which is why it is a note and not a failure.

        Clamping the step was tried and is worse. It does not make the
        solution unique, it only makes it unreachable: with a cap anywhere
        from 0.05 to 10 the same model runs out of iterations at RMS 6e-2
        instead of converging at all, because shortening the step shortens
        its useful component along with the runaway one. Reporting the drift
        leaves the solve alone and puts the fact in front of whoever can act
        on it.

    Returns
    -------
    SparseSolveOutcome
    """
    if use_osqp and not OSQP_AVAILABLE:
        raise ImportError(_OSQP_MISSING_MSG)

    x = np.asarray(x0, dtype=np.float64).copy()
    n_res = problem.n_residuals
    step_solver = 'osqp' if use_osqp else 'splu'
    if n_res == 0 or problem.n_vars == 0:
        return SparseSolveOutcome(x=x, nit=0, message='Nothing to solve.',
                                  step_solver=step_solver)

    # Stopping rules, in the order they are tested.
    #
    # Two are obvious: the residual reaches the numerical floor, or the
    # gradient goes flat. The third is the one worth explaining.
    #
    # The step comes from the damped normal equations, and forming JᵀJ
    # squares the condition number of J. On a long mate graph that costs
    # roughly half the available digits, so past RMS ≈ 1e-8 the iteration
    # stops taking Newton steps and starts creeping — measured at 290
    # iterations to move from 1.9e-8 to 9e-11 on a 100-instance chain, for a
    # residual already a hundred times smaller than anything the caller
    # asked for. So: once the answer is inside the threshold solve_assembly
    # will measure it against, a step buying less than `stall_gain` of the
    # remaining cost ends the solve, and no more than `polish_max` steps are
    # spent there in any case. Above that threshold neither rule can fire
    # and the solver keeps working.
    rms_floor  = tol * 1e-2      # 1e-10 at the default tol: stop, it is solved
    rms_accept = tol * 100.0     # the threshold solve_assembly applies
    ftol_rel   = 1e-12           # a step that buys this little has converged
    gtol_abs   = tol * 1e-3      # a flat gradient is a local minimum
    stall_gain = 0.10            # <10% of the cost per step, and good enough
    stall_rms  = rms_accept / 10 # ...but only once an order inside the line,
                                 # so a stalled solve is never reported sitting
                                 # on the threshold it is measured against
    polish_max = 20              # and never more than this many steps spent
                                 # grinding once the answer is already inside

    r    = problem.residuals(x)
    cost = float(r @ r)
    lam  = 1e-6
    cancelled = False
    message   = f'Reached max_iter ({max_iter}).'
    it     = 0
    polish = 0

    for _outer in range(1, max_iter + 1):
        if math.sqrt(cost / n_res) < rms_floor:
            message = 'Converged: RMS residual at the numerical floor.'
            break

        r, J = problem.residuals_and_jacobian(x)
        g    = J.T @ r
        if g.size and float(np.max(np.abs(g))) < gtol_abs:
            message = 'Converged: gradient below tolerance.'
            break

        it    = _outer
        JtJ   = (J.T @ J).tocsc()
        scale = sp.diags(np.maximum(JtJ.diagonal(), 1e-12))

        cost_prev = cost
        accepted  = False
        for _ in range(12):        # λ escalation within one iteration
            if use_osqp:
                delta = _osqp_step(JtJ, g, lam, scale, trust_radius)
            else:
                delta = _damped_normal_step(JtJ, g, lam, scale)
            if delta is None:
                lam *= 10.0
                continue

            x_try    = x + delta
            r_try    = problem.residuals(x_try)
            cost_try = float(r_try @ r_try)
            if cost_try < cost:
                x, r, cost = x_try, r_try, cost_try
                lam = max(lam / 3.0, 1e-12)
                accepted = True
                break
            lam *= 10.0

        if verbose:
            print(f"    iter {it:4d}: rms={math.sqrt(cost / n_res):.3e}  "
                  f"lambda={lam:.2e}  accepted={accepted}")

        if should_cancel is not None:
            try:
                if should_cancel():
                    cancelled = True
                    message   = 'cancelled by user'
                    break
            except Exception:  # noqa: BLE001
                # A user-supplied cancellation callback must never be the
                # reason a solve dies; same contract as the dense path.
                pass

        if not accepted:
            message = ('Stalled: no step reduced the residual '
                       f'(lambda={lam:.2e}).')
            break

        gain = (cost_prev - cost) / max(cost_prev, 1e-300)
        if gain <= ftol_rel:
            message = 'Converged: cost decrease below tolerance.'
            break

        rms = math.sqrt(cost / n_res)
        if rms < rms_accept:
            polish += 1
            if gain < stall_gain and rms < stall_rms:
                message = ('Converged: inside tolerance, further steps buying '
                           f'{gain:.1%} each.')
                break
            if polish >= polish_max:
                message = ('Converged: inside tolerance, polish budget spent '
                           f'({polish_max} steps).')
                break

    moved = (x - x0).reshape(-1, 6)[:, :3] if x.size else np.zeros((0, 3))
    drift = float(np.max(np.abs(moved))) if moved.size else 0.0
    if drift_warn > 0 and drift > drift_warn and not cancelled:
        message = (f'{message} Note: instances moved up to {drift:.3g} m '
                   f'from the start — check that the mate set does not leave '
                   f'a direction unconstrained.')

    return SparseSolveOutcome(x=x, nit=it, message=message,
                              cancelled=cancelled, step_solver=step_solver)


def _damped_normal_step(JtJ, g, lam: float, scale):
    """
    Solve (JᵀJ + λ·diag(JᵀJ)) δ = −Jᵀr with a sparse LU.

    Returns None when the factorisation fails, which is the caller's signal
    to raise λ and try again.
    """
    A = (JtJ + lam * scale).tocsc()
    try:
        return spla.splu(A).solve(-g)
    except (RuntimeError, ValueError):
        # RuntimeError: SuperLU reports the matrix exactly singular.
        # ValueError: a non-finite entry reached the factorisation (an
        # arccos derivative at the pole, say). Both mean "damp harder".
        return None


def _osqp_step(JtJ, g, lam: float, scale, radius: float):
    """
    Take the Gauss-Newton step from a box-constrained QP:

        min ½ δᵀ(JᵀJ + λ·diag)δ + gᵀδ    s.t.  −radius ≤ δ ≤ radius

    The box is the trust region. Where the damped normal equations globalise
    by inflating λ until the step is short enough, this globalises by
    clipping the step to a region the linearisation is good over — the
    honest version of the same idea, and what ROADMAP.md's "OSQP mate
    solver" item asks for.

    None means "damp harder and retry".
    """
    import osqp

    P = sp.triu((JtJ + lam * scale).tocsc(), format='csc')
    n = P.shape[0]
    A = sp.identity(n, format='csc')
    lo = np.full(n, -radius)
    hi = np.full(n, radius)

    solver = osqp.OSQP()
    # No polish setting is passed: the option was renamed between OSQP 0.6
    # and 1.1, naming either spelling warns on the other version, and the
    # outer accept/reject loop re-linearises anyway — a polished sub-step
    # buys nothing that one more iteration does not.
    solver.setup(P=P, q=np.asarray(g, dtype=np.float64), A=A, l=lo, u=hi,
                 verbose=False, eps_abs=1e-10, eps_rel=1e-10)
    res = _osqp_solve(solver)
    x = getattr(res, 'x', None)
    if x is None or not np.all(np.isfinite(x)):
        return None
    return np.asarray(x, dtype=np.float64)


def _osqp_solve_takes_raise_error(solver) -> bool:
    """Whether this OSQP's ``solve()`` accepts ``raise_error``.

    Cached on the module: the answer depends on the installed version, not
    on the call. OSQP 0.6's solve() takes no arguments; 1.1 added the
    keyword.
    """
    global _OSQP_RAISE_ERROR_SUPPORTED
    if _OSQP_RAISE_ERROR_SUPPORTED is None:
        try:
            params = inspect.signature(solver.solve).parameters
            _OSQP_RAISE_ERROR_SUPPORTED = 'raise_error' in params
        except (TypeError, ValueError):
            _OSQP_RAISE_ERROR_SUPPORTED = False
    return _OSQP_RAISE_ERROR_SUPPORTED


#: Set on first use by the function above; None means "not yet asked".
_OSQP_RAISE_ERROR_SUPPORTED = None


def _osqp_solve(solver):
    """``solver.solve()`` with ``raise_error`` pinned to False.

    OSQP 1.1 warns that ``raise_error``'s default "will change to True in
    the future". This backend depends on the *current* default: a
    non-optimal status is not an error here, it is the signal to take no
    step and damp harder, which is what makes the OSQP path robust on a
    stiff assembly. When that default flips, an unpinned call would raise
    instead, and the solver would go from "retry with more damping" to
    "abort the solve" without a line of this file changing.

    Pinning it also silences the PendingDeprecationWarning that appeared
    in the hardware log for every OSQP test.

    Passed only where the keyword exists, because OSQP 0.6's solve() takes
    no arguments and this backend still supports it — same reason the
    polish option above is left alone.
    """
    if _osqp_solve_takes_raise_error(solver):
        return solver.solve(raise_error=False)
    return solver.solve()


# ── Diagnostics ──────────────────────────────────────────────────────────────

def sparsity_report(problem: SparseMateProblem, x: np.ndarray) -> dict:
    """
    Fill statistics for the Jacobian at ``x``.

    Useful in a benchmark or a bug report: it is the number that justifies
    the whole backend, and it costs one Jacobian build to produce.
    """
    t0 = time.perf_counter()
    J  = problem.jacobian(x)
    build_ms = (time.perf_counter() - t0) * 1000
    dense_entries = J.shape[0] * J.shape[1]
    return {
        'shape':        J.shape,
        'nnz':          int(J.nnz),
        'dense_entries': int(dense_entries),
        'fill_fraction': (J.nnz / dense_entries) if dense_entries else 0.0,
        'build_ms':     build_ms,
    }
