"""
kenforma.assembly.solver
========================
Assembly mate constraint solver with warm-start and JAX autodiff.

Architecture
------------
Minimizes the sum of squared residuals over free instance pose vectors:

    E(x) = Σ_i r_i(x)²

    x = [tx₁, ty₁, tz₁, rx₁, ry₁, rz₁, tx₂, ...]   (6 DOF per free instance)

Warm-start strategy
-------------------
Every solve caches the solution x_sol keyed by
(document identity, assembly name, instance names, mate fingerprint).
Document identity is a host token compared by value
(``assembly._warm_document_id``), so a runner rebuild (F5, mate
drag) of the same document stays warm. There is no bare ``id(...)``
in the key. The fingerprint is entity refs (including local
geometry) plus kinds, not OFFSET/ANGLE/TANGENT values. A
well-constrained value edit therefore reuses the seed (K2). An
under-constrained model drops that seed when the values change, so
the warm vector cannot pick a different branch than a cold start.
On the next call the solver starts from the cached x_sol instead of
re-packing from current transforms.  This means:

- Incremental geometry changes (move a part 1mm) converge in 1 iteration
- Only the changed residuals have non-zero gradient — optimizer terminates early
- If the warm start diverges (residual increases) we fall back to cold start
  from current transforms, then a π-flip of wrong-sense ANGLE 0/180 rows,
  then a milliradian rotation nudge of the cold pose. There is no
  identity (origin) start: that snapped free instances onto grounded
  ones. An unconverged solve applies the best attempt only when that
  attempt's RMS is clearly lower than the input RMS
  (``rms_final < rms_in * (1 - 1e-9)``); otherwise the input poses
  stay.

Gradient backends (priority order)
-----------------------------------
1. JAX autodiff — exact gradient via jax.grad, JIT-compiled, GPU when available
2. scipy finite-difference — always available, ~6N extra energy evals per step

JAX autodiff advantage
-----------------------
Finite-difference gradient: O(6N) energy evaluations per step
    where N = number of free instances

JAX autodiff gradient: O(1) — one reverse-mode pass, same cost as one forward pass

For a 4-instance assembly (18 free DOF):
    scipy finite-diff:  ~108 energy evals per gradient
    JAX autodiff:       ~1 energy eval equivalent

The JAX residual is one module-level function
(``kenforma.assembly.batched_mates``). Mates are packed into a
struct-of-arrays per type and evaluated with ``jax.vmap``. Poses and
mate parameters are arguments, padded to size buckets, so a compile
is reused by every assembly and every edit that lands in the same
buckets. The previous per-mate unroll is still reachable as
``solve_assembly(..., graph='unrolled')`` for comparison; it is not
the default.

Residuals per mate type
-----------------------
FIXED       → 0
COINCIDENT  → 1  (signed face-plane separation, b from a along na)
OFFSET      → 1  (that separation − offset_si)
ALIGNED     → 3  (cross product of axis directions)
CONCENTRIC  → 6  (3 cross-product of directions + 3 perpendicular offset)
ANGLE       → 3 at 0/180 (da − s·db, s=±1; linear near the root) or
                 1 elsewhere (dot(da,db) − cos(angle_rad))
PARALLEL      → 3  (cross product of face normals)
PERPENDICULAR → 1  (dot(na, nb); same zeros as |dot(na, nb)|)
TANGENT       → 2  (dot(db,na); dot(pb−pa,na) − radius_si)
HINGE         → 1  (max(0, sep − offset); already-inside inactive;
                    offset = −clearance when the author wrote one;
                    an apart start is pulled back to first contact)
MIDPLANE      → 1  (dot(mid_b − mid_a, n₊) at current R with
                    no rotation gradient; spans stay free;
                    AABB centres)
WIDTH         → 1  (the MIDPLANE row with mid = the midpoint of an
                    authored face pair and n = face_a1's normal)
SYMMETRIC     → 1  (dot((p_a + p_b)/2 − p_plane, n_plane) at
                    current R with no rotation gradient)
PATH          → 3  (free: cross(p − p0, p1 − p0); locked
                    percent/distance: p − q; current R, no
                    rotation gradient; line segment only)
GEAR          → 2  ((sin e, 1 − cos e), e = Δθb + s·(Na/Nb)·Δθa;
                    kenforma.assembly.mechanical)
SCREW         → 8  (CONCENTRIC's 6 + (sin e, 1 − cos e)·pitch/2π,
                    e = Δθrel − s·2π·Δs/pitch)
LIMIT_DISTANCE → 1 (sep − clip(sep, min, max); inactive in range;
                    an out-of-range start is pulled to first contact)
LIMIT_ANGLE   → 1  (θ − clip(θ, min, max), θ unsigned in [0, π])

GEAR, SCREW and the two LIMIT kinds have no packed (batched / numpy)
or sparse rows. ``solve_assembly`` packs the other mates as before and
adds these rows' energy with a central-difference gradient, so an
assembly without them keeps its packed objective byte-for-byte.

PARALLEL and TANGENT, and why they are not spellings of what was here
---------------------------------------------------------------------
PARALLEL is plane–plane and constrains *orientation only*: the two
normals parallel, either sense, at any separation. COINCIDENT is the
other half of that pair — a signed gap that says nothing about
orientation — and ALIGNED is the same idea on *axes*, which is a
different entity type with a different reference frame. None of the
three implies another.

TANGENT is plane–cylinder and is two conditions, not one. The axis has
to lie parallel to the plane, or an infinite cylinder crosses it and
"tangent" has no meaning; and it has to stand ``radius_si`` off the
plane along the plane's +normal, so the cylinder rests on the face's
front. That sign is OFFSET's convention for b relative to a, kept
deliberately so a reader does not have to learn a second one.

Both are written in the cross-product / dot form the rest of this table
uses rather than in angles or distances-with-``abs``: same zero set,
bounded derivative, no cusp for the optimiser to sit in.
"""

from __future__ import annotations

import math
import threading
import time
import weakref
import warnings
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional, TYPE_CHECKING

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from kenforma.assembly.jax_cache import assembly_compilation_cache

if TYPE_CHECKING:
    from kenforma.assembly import Assembly, PartInstance, MateConstraint


# ── JAX detection ─────────────────────────────────────────────────────────────

#: Bump when the cached mate energy changes. That is the unrolled
#: residual built by ``_build_jax_residual_fn``, the batched
#: ``assembly_energy``, or the pack layout (``pack_assembly``'s array
#: order and buckets). The next solve deletes sibling version
#: directories, so an old executable cannot be loaded as if it were
#: this one.
ASSEMBLY_ENERGY_VERSION = 2


def _detect_jax():
    try:
        import jax
    except ImportError:
        # JAX not installed. NumPy finite-difference is the solver.
        return False, False, 'n/a'
    # The compilation cache is not configured here. It has to see the
    # assembly's classification, which this detection does not have, and
    # ``jax.devices()`` does not compile the mate energy.
    try:
        devs = jax.devices()
        gpu  = [d for d in devs if d.platform == 'gpu']
        return True, bool(gpu), jax.__version__
    except (AttributeError, RuntimeError):
        # AttributeError: older JAX without devices(). RuntimeError: JAX
        # present but backend broken (CUDA mismatch, etc.). Both fall
        # back to the NumPy solver path.
        return False, False, 'n/a'


def _jax_state():
    """``(available, gpu, version)``, detected on first use and cached.

    Deliberately *not* run at import. ``jax.devices()`` initialises the
    XLA backend, and XLA's default is to preallocate about 75% of device
    memory there and then. Importing this module therefore used to seize
    most of the GPU — which showed up as pages of

        Failed to allocate 5.65GiB ... CUDA_ERROR_OUT_OF_MEMORY

    when the render benchmark ran on a machine whose desktop session
    already held VRAM. The benchmark never solves a mate; it reached this
    line only because ``kenforma.runner`` imports the solver to build a
    Part. Nothing that merely loads a part should touch CUDA, so the cost
    is now paid by the first caller that actually needs a gradient.

    The result is cached in the module globals under the historical names,
    so ``solver._JAX_AVAILABLE = False`` still forces the NumPy path — the
    detection is lazy, not the override.
    """
    if '_JAX_AVAILABLE' not in globals():
        avail, gpu, version = _detect_jax()
        globals()['_JAX_AVAILABLE'] = avail
        globals()['_JAX_GPU']       = gpu
        globals()['_JAX_VERSION']   = version
    return (globals()['_JAX_AVAILABLE'],
            globals()['_JAX_GPU'],
            globals()['_JAX_VERSION'])


def __getattr__(name):
    """PEP 562: keep ``solver._JAX_AVAILABLE`` readable from outside,
    triggering detection on first access rather than at import."""
    if name in ('_JAX_AVAILABLE', '_JAX_GPU', '_JAX_VERSION'):
        _jax_state()
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ── Warm-start cache ──────────────────────────────────────────────────────────

# Bounded so a long GUI session that solves many distinct documents
# cannot grow the module-level seed store without bound. Same size
# as the auto-fallback LRU; a key that falls out is a cold start,
# which is the same as a new document.
_WARM_CACHE_MAX = 256

# Monotonic fallback for Assemblies that have no host token. Paired
# with weakref.finalize so a dead generation cannot alias a later
# object. Never used as a bare id(...).
_FALLBACK_GEN = 0
_FALLBACK_GEN_LOCK = threading.Lock()
_FALLBACK_KEYS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_FLOPPY_STEP = 1e-6
# Dense FD Jacobian + SVD stay below this packed-free width
# (100 bodies × 6) and this many cells. #2615 is ~28k vars;
# above the cap the check is skipped and the seed is dropped.
_FLOPPY_MAX_VARS = 600
_FLOPPY_MAX_CELLS = 200_000
_FLOPPY_SV_REL = 1e-9


def _evict_document_key(doc_key: object) -> None:
    """Queue a dead fallback generation. Must not take the cache lock."""
    _GLOBAL_CACHE._dead.append(doc_key)


def _document_identity(assembly: 'Assembly') -> object:
    """Stable per-document token, compared by value.

    Host token is a ``str`` (uuid hex). A non-str token is ignored
    (never ``str(token)``, which can embed an address). Untokened
    objects get ``('fallback', gen)`` in a WeakKeyDictionary, so a
    copy/deepcopy mints its own key. ``weakref.finalize`` queues
    eviction; get/set/clear drain that queue under the cache lock.
    """
    token = getattr(assembly, '_warm_document_id', None)
    if isinstance(token, str):
        return token
    with _FALLBACK_GEN_LOCK:
        existing = _FALLBACK_KEYS.get(assembly)
        if existing is not None:
            return existing
        global _FALLBACK_GEN
        _FALLBACK_GEN += 1
        key = ('fallback', _FALLBACK_GEN)
        _FALLBACK_KEYS[assembly] = key
    weakref.finalize(assembly, _evict_document_key, key)
    return key


def _rounded_vec(entity: object, attr: str) -> Optional[tuple]:
    raw = getattr(entity, attr, None)
    if raw is None:
        return None
    arr = np.asarray(raw, dtype=float).reshape(-1)
    if arr.size < 3:
        return None
    return tuple(round(float(x), 9) for x in arr[:3])


def _entity_ref(entity: object) -> Optional[tuple]:
    """Which instance and named face/edge/axis a mate binds, or None.

    Local point / normal / direction are included so a same-name
    re-bind after a part edit (custom face geometry) misses the seed.
    """
    if entity is None:
        return None
    inst = getattr(entity, 'instance', None)
    inst_name = getattr(inst, 'name', None) if inst is not None else None
    if inst_name is None and hasattr(entity, 'name') and not hasattr(entity, 'instance'):
        inst_name = getattr(entity, 'name', None)
    geom = _rounded_vec(entity, 'point_local') or (0.0, 0.0, 0.0)
    direction = (
        _rounded_vec(entity, 'normal_local')
        or _rounded_vec(entity, 'direction_local')
    )
    return (
        inst_name,
        type(entity).__name__,
        getattr(entity, 'name', None),
        geom,
        direction,
    )


def _fingerprint_mates(assembly: 'Assembly'):
    """Parent mates plus flexible descendant mates. No rewrite."""
    mates = list(assembly.mates)
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        if getattr(sub, 'flexible', False) and getattr(sub, 'assembly', None):
            mates.extend(_fingerprint_mates(sub.assembly))
    return mates


def _subassembly_cache_names(sub) -> list:
    """Qualified names for the warm-start key, including nested inserts."""
    names = [f'sub:{sub.name}:{int(bool(sub.flexible))}']
    child = getattr(sub, 'assembly', None)
    if child is None:
        return names
    if getattr(sub, 'flexible', False):
        names.extend(i.name for i in child.instances)
        for nested in getattr(child, 'subassemblies', ()) or ():
            names.extend(_subassembly_cache_names(nested))
    else:
        names.extend(_nested_leaf_names(child))
    return names


def _nested_leaf_names(assembly) -> list:
    names = [i.name for i in getattr(assembly, 'instances', ()) or ()]
    for nested in getattr(assembly, 'subassemblies', ()) or ():
        child = getattr(nested, 'assembly', None)
        names.append(f'sub:{nested.name}:{int(bool(nested.flexible))}')
        if child is not None:
            names.extend(_nested_leaf_names(child))
    return names


def _mate_fingerprint(assembly: 'Assembly') -> tuple:
    """Entity refs plus kinds, in mate order. Values are not included."""
    return tuple(
        (
            _entity_ref(m.entity_a),
            _entity_ref(m.entity_b),
            m.kind.name if hasattr(m.kind, 'name') else str(m.kind),
        ) + _width_extra_refs(m) + _symmetric_extra_refs(m)
        + _path_extra_refs(m) + _mechanical_extra_refs(m)
        for m in _fingerprint_mates(assembly)
    )


def _width_extra_refs(m) -> tuple:
    """WIDTH's second faces; empty for every other kind (keys unchanged)."""
    kind = getattr(m, 'kind', None)
    if getattr(kind, 'name', None) != 'WIDTH':
        return ()
    return (
        _entity_ref(getattr(m, 'entity_a2', None)),
        _entity_ref(getattr(m, 'entity_b2', None)),
    )


def _symmetric_extra_refs(m) -> tuple:
    """SYMMETRIC's plane; empty for every other kind (keys unchanged)."""
    kind = getattr(m, 'kind', None)
    if getattr(kind, 'name', None) != 'SYMMETRIC':
        return ()
    return (_entity_ref(getattr(m, 'entity_plane', None)),)


def _path_extra_refs(m) -> tuple:
    """PATH's path geometry and lock; empty for every other kind."""
    kind = getattr(m, 'kind', None)
    if getattr(kind, 'name', None) != 'PATH':
        return ()
    path = getattr(m, 'entity_b', None)
    pts = getattr(path, 'points_local', None)
    pts_t = tuple(
        tuple(round(float(x), 9) for x in row)
        for row in (pts if pts is not None else ())
    )
    return (
        pts_t,
        getattr(m, 'path_percent', None),
        getattr(m, 'path_distance_si', None),
    )


def _mechanical_extra_refs(m) -> tuple:
    """GEAR / SCREW / LIMIT values and references; empty otherwise."""
    from kenforma.assembly.mechanical import is_mechanical
    if not is_mechanical(m):
        return ()
    mech = getattr(m, 'mech', None)
    return (
        _entity_ref(getattr(m, 'entity_a2', None)),
        _entity_ref(getattr(m, 'entity_b2', None)),
        mech.key() if mech is not None else None,
    )


def _mate_value_fingerprint(assembly: 'Assembly') -> tuple:
    from kenforma.assembly import (
        FaceRef, MateType, _axis_from_canonical_face, _midplane_faces,
    )

    rows = []
    for m in _fingerprint_mates(assembly):
        mid = (0.0, 0.0, 0.0)
        if getattr(m, 'kind', None) == MateType.MIDPLANE:
            ea = getattr(m, 'entity_a', None)
            if isinstance(ea, FaceRef):
                axis = _axis_from_canonical_face(ea.name)
                if axis is not None:
                    plus, minus = _midplane_faces(ea.instance, axis)
                    centre = 0.5 * (plus.point_local + minus.point_local)
                    mid = tuple(round(float(x), 9) for x in centre)
        rows.append((
            float(getattr(m, 'offset_si', 0.0) or 0.0),
            float(getattr(m, 'angle_rad', 0.0) or 0.0),
            float(getattr(m, 'radius_si', 0.0) or 0.0),
            mid,
        ))
    return tuple(rows)


def _grounded_names(assembly: 'Assembly') -> set[str]:
    """Ground set for ``solve_assembly`` and the floppy check.

    FIXED, else remembered / identity-pose inference, then host-follow.
    Inference is stored on ``_inferred_fixed_names``.
    """
    from kenforma.assembly import MateType
    from kenforma.assembly.subassembly import (
        collect_solve_instances, collect_solve_mates,
    )

    instances = collect_solve_instances(assembly)
    mates, _conflicts = collect_solve_mates(assembly)
    fixed_names: set[str] = set()
    for mate in mates:
        if getattr(mate, 'kind', None) != MateType.FIXED:
            continue
        entity = getattr(mate, 'entity_a', None)
        inst = getattr(entity, 'instance', None)
        name = getattr(inst, 'name', None)
        if name:
            fixed_names.add(name)
    if not fixed_names:
        remembered = getattr(assembly, '_inferred_fixed_names', None)
        if remembered is not None:
            fixed_names.update(remembered)
        else:
            identity = [
                i for i in instances
                if np.allclose(i.transform, np.eye(4))
            ]
            moved = [
                i for i in instances
                if not np.allclose(i.transform, np.eye(4))
            ]
            if identity and moved:
                for i in identity:
                    fixed_names.add(i.name)
            try:
                assembly._inferred_fixed_names = frozenset(fixed_names)
            except AttributeError:
                pass
    for inst in instances:
        if getattr(inst, '_follows_host', None):
            fixed_names.add(inst.name)
    return fixed_names


def _free_instances_for_floppy(assembly: 'Assembly') -> list:
    """Instances ``solve_assembly`` would treat as free."""
    from kenforma.assembly.subassembly import collect_solve_instances
    grounded = _grounded_names(assembly)
    return [
        inst for inst in collect_solve_instances(assembly)
        if inst.name not in grounded
    ]


def _assembly_jacobian(assembly: 'Assembly', free, x0=None):
    """Dense residual Jacobian, or None when the cell cap would fire."""
    from kenforma.assembly.subassembly import (
        collect_solve_instances, collect_solve_mates,
    )
    mates, _conflicts = collect_solve_mates(assembly)
    allT = {
        inst.name: inst.transform.copy()
        for inst in collect_solve_instances(assembly)
    }
    n_vars = 6 * len(free)
    if n_vars == 0:
        return np.zeros((0, 0), dtype=float)
    if x0 is None:
        x0 = np.concatenate([_pack_pose(inst) for inst in free])
    else:
        x0 = np.asarray(x0, dtype=float).reshape(n_vars)
    r0 = _compute_residuals(x0, free, allT, mates)
    if r0.size == 0:
        return np.zeros((0, n_vars), dtype=float)
    if r0.size * n_vars > _FLOPPY_MAX_CELLS:
        return None
    jacobian = np.zeros((r0.size, n_vars), dtype=float)
    for index in range(n_vars):
        ahead, behind = x0.copy(), x0.copy()
        ahead[index] += _FLOPPY_STEP
        behind[index] -= _FLOPPY_STEP
        jacobian[:, index] = (
            _compute_residuals(ahead, free, allT, mates)
            - _compute_residuals(behind, free, allT, mates)
        ) / (2.0 * _FLOPPY_STEP)
    return jacobian


def _assembly_is_floppy(assembly: 'Assembly', x_sol=None) -> bool:
    """True when the packed-free Jacobian has a null motion.

    Same free set as ``solve_assembly``. SVD is singular values only.
    Above ``_FLOPPY_MAX_VARS`` / ``_FLOPPY_MAX_CELLS`` returns True
    (cold start). Linearizes at ``x_sol`` (the warm pose) when its
    width matches, so an authored inactive HINGE is not the rank pose.
    """
    free = _free_instances_for_floppy(assembly)
    if not free:
        return False
    n_vars = 6 * len(free)
    if n_vars > _FLOPPY_MAX_VARS:
        return True
    x0 = None
    if x_sol is not None and int(np.asarray(x_sol).size) == n_vars:
        x0 = x_sol
    jacobian = _assembly_jacobian(assembly, free, x0)
    if jacobian is None or jacobian.shape[0] == 0:
        return True
    singular = np.linalg.svd(jacobian, compute_uv=False)
    if singular.size == 0:
        return True
    largest = float(singular[0])
    cutoff = _FLOPPY_SV_REL * largest if largest > 0.0 else 0.0
    rank = int(np.sum(singular > cutoff))
    return rank < jacobian.shape[1]


class _WarmStartCache:
    """
    Per-document warm-start cache.

    Stores the last successful x_sol keyed by
    (document identity, assembly name, instance names, mate fingerprint).
    Document identity is the host token value, not ``id(...)``.
    The fingerprint covers which faces/edges/instances each mate binds
    (plus local geometry) and the mate kinds. OFFSET/ANGLE/TANGENT
    numbers are stored beside the vector, not in the key: a value-only
    edit on a well-constrained model reuses the seed (K2). The same
    edit on a floppy model misses, so the warm vector cannot pick a
    different branch than a cold start.

    Bounded LRU behind a lock. Reads and writes copy the vector so a
    concurrent solve cannot mutate another document's seed. Finalize
    only appends to ``_dead``; this class drains that queue under the
    lock so cyclic GC cannot self-deadlock.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple, tuple[np.ndarray, tuple]] = OrderedDict()
        self._dead: deque = deque()

    def _drain_dead(self) -> None:
        """Evict queued fallback generations. Caller holds ``_lock``."""
        while True:
            try:
                doc_key = self._dead.popleft()
            except IndexError:
                return
            dead = [key for key in self._cache if key and key[0] == doc_key]
            for key in dead:
                self._cache.pop(key, None)

    def key(self, assembly: 'Assembly') -> tuple:
        names = [i.name for i in assembly.instances]
        for sub in getattr(assembly, '_subassemblies', ()) or ():
            names.extend(_subassembly_cache_names(sub))
        return (
            _document_identity(assembly),
            assembly.name,
            tuple(names),
            _mate_fingerprint(assembly),
        )

    def get(self, assembly: 'Assembly') -> Optional[np.ndarray]:
        key = self.key(assembly)
        values = _mate_value_fingerprint(assembly)
        with self._lock:
            self._drain_dead()
            entry = self._cache.get(key)
            if entry is None:
                return None
            x_sol, stored_values = entry
            self._cache.move_to_end(key)
            x_hit = x_sol.copy()
        if stored_values == values:
            return x_hit
        # Value edit: keep the seed only when the pose is unique.
        if _assembly_is_floppy(assembly, x_sol=x_hit):
            return None
        return x_hit

    def set(self, assembly: 'Assembly', x_sol: np.ndarray) -> None:
        key = self.key(assembly)
        values = _mate_value_fingerprint(assembly)
        with self._lock:
            self._drain_dead()
            self._cache[key] = (x_sol.copy(), values)
            self._cache.move_to_end(key)
            while len(self._cache) > _WARM_CACHE_MAX:
                self._cache.popitem(last=False)

    def clear(self, assembly: 'Assembly') -> None:
        key = self.key(assembly)
        with self._lock:
            self._drain_dead()
            self._cache.pop(key, None)

    def __len__(self) -> int:
        with self._lock:
            self._drain_dead()
            return len(self._cache)


# Module-level cache — survives repeated runner calls within one process
_GLOBAL_CACHE = _WarmStartCache()


# ── Solver backends ───────────────────────────────────────────────────────────
#
# Name accepted by solve_assembly(backend=...) → the label that lands in
# MateSolveResult.gradient_backend. 'dense' is the original path; its label
# is overwritten with 'jax' below when the JAX gradient compiles, which is
# the behaviour every existing caller and test already relies on.
#
# The sparse entries dispatch into kenforma/gpu/sparse_mate_solver.py. That
# module is imported lazily, inside solve_assembly, so the assembly package
# keeps importing on a machine with no scipy.sparse-backed extras and an
# unused backend costs nothing.

_BACKENDS = {
    # Default. Remapped to 'dense' or 'sparse' by _select_backend
    # before a gradient is built; the label here is never reported.
    'auto':   'auto',
    'dense':  'scipy',
    # Analytic NumPy gradient, same L-BFGS-B loop as 'dense', no JAX.
    # Selected explicitly. The default is 'auto' — dense below
    # ``_SPARSE_AUTO_MIN_MATES``, sparse at or above it when every
    # mate kind is one the sparse Jacobian implements. See
    # docs/decisions.md (2026-09-29, #2903).
    'numpy':  'numpy-analytic',
    'sparse': 'sparse-lm',
    'osqp':       'sparse-osqp',
    'se3':        'se3-lm',
    'native_se3': 'native-se3',
}

# Mate count at which ``backend='auto'`` (the default, including the
# runner's fallback) may switch to the sparse Jacobian / LM path.
# Counts ``len(assembly.mates)``, including FIXED mates and mates
# that contribute no residual rows. Below this, current mate tests
# stay on L-BFGS-B and keep their recorded poses. At and above, and
# only when every mate kind is in ``_SPARSE_AUTO_KIND_NAMES``, the
# #2615 10k-mate class uses ``scipy.sparse``. An explicit ``dense``
# never remaps. Not a public name: tests import it from this module
# the same way they import ``_BACKENDS``.
_SPARSE_AUTO_MIN_MATES = 256

# Kinds SparseMateProblem implements. Names, not MateType values, so
# this module does not import kenforma.assembly at load (circular:
# assembly imports solver). A kind not in this set keeps 'auto' on
# dense; SparseMateProblem still raises if that kind is asked for
# explicitly via backend='sparse'.
_SPARSE_AUTO_KIND_NAMES = frozenset({
    'FIXED',
    'COINCIDENT',
    'OFFSET',
    'ALIGNED',
    'CONCENTRIC',
    'ANGLE',
    'PARALLEL',
    'PERPENDICULAR',
    'HINGE',
    'MIDPLANE',
    'WIDTH',
    'SYMMETRIC',
    'PATH',
    'TANGENT',
})

# Document identities that have already emitted the auto→dense
# fallback warning this process. One warn per document key (the
# host token, not a rebuilt Assembly id); the note also lands on
# MateSolveResult.message every time. Bounded LRU so a long GUI
# session that edits many documents cannot grow this without bound;
# the lock makes the first-sighting check atomic.
_AUTO_FALLBACK_WARNED_MAX = 256


class _FallbackWarnedLRU:
    """Bounded, thread-safe set of assembly keys already warned.

    ``add`` returns True on a first sighting (the caller should warn)
    and False on a repeat. Evicting the least-recent key is the bound,
    not a behaviour change for a live document: a key that falls out
    may warn once more, which is the same as a new assembly.
    """

    def __init__(self, maxsize: int) -> None:
        self.maxsize = maxsize
        self._lock = threading.Lock()
        self._order: OrderedDict[tuple, None] = OrderedDict()

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._order

    def __len__(self) -> int:
        with self._lock:
            return len(self._order)

    def clear(self) -> None:
        with self._lock:
            self._order.clear()

    def add(self, key: tuple) -> bool:
        """Record *key*. True if this is the first sighting (warn)."""
        with self._lock:
            if key in self._order:
                self._order.move_to_end(key)
                return False
            self._order[key] = None
            while len(self._order) > self.maxsize:
                self._order.popitem(last=False)
            return True


_AUTO_FALLBACK_WARNED = _FallbackWarnedLRU(_AUTO_FALLBACK_WARNED_MAX)


def _reset_auto_fallback_warned() -> None:
    """Test hook: empty the once-per-key fallback-warning set."""
    _AUTO_FALLBACK_WARNED.clear()


def _mate_kind_name(kind: object) -> str:
    return kind.name if hasattr(kind, 'name') else str(kind)


def _select_backend(
    backend: str,
    n_mates: int,
    mate_kinds: Iterable[object] = (),
) -> str:
    """Internal path pick. Only ``auto`` is remapped.

    ``auto`` becomes ``sparse`` at or above ``_SPARSE_AUTO_MIN_MATES``
    when every mate kind is one the sparse Jacobian implements.
    Otherwise ``auto`` is ``dense``. An explicit ``dense``,
    ``numpy``, ``sparse``, or ``osqp`` is left alone. OSQP stays
    opt-in and is never selected here.
    """
    if backend != 'auto':
        return backend
    if n_mates < _SPARSE_AUTO_MIN_MATES:
        return 'dense'
    names = {_mate_kind_name(kind) for kind in mate_kinds}
    if names.issubset(_SPARSE_AUTO_KIND_NAMES):
        return 'sparse'
    return 'dense'


# ── Result ────────────────────────────────────────────────────────────────────

@dataclass
class MateSolveResult:
    """
    Result of the assembly mate solver.

    Attributes
    ----------
    converged : bool
    residual : float           RMS constraint violation at solution
    n_iter : int
    solve_time_ms : float
    residuals : dict[str, float]   per-mate residual at solution
    n_free_instances : int
    n_constraints : int
    warm_start : bool          True if warm-start cache was used
    start : str                Which candidate produced the applied
                               pose: ``warm``, ``cold``, ``flip``
                               (π-flip of a wrong-sense ANGLE 0/180),
                               or ``nudged``. ``cold`` when the input
                               poses were kept.
    gradient_backend : str     Which machinery produced the search
                               direction: 'jax' or 'scipy' for the dense
                               path, 'numpy-analytic' for ``numpy``,
                               'sparse-lm' or 'sparse-osqp' for the
                               sparse Jacobian backends. The default
                               name ``auto`` is remapped before this
                               field is set, so callers that branch on
                               the label see the path that actually ran.
    message : str
    cancelled : bool           True if the solve was interrupted via the
                               should_cancel callback. Use to distinguish
                               'user pressed Esc' from 'solver failed to
                               converge.'
    """
    converged:          bool
    residual:           float
    n_iter:             int
    solve_time_ms:      float
    residuals:          dict[str, float] = field(default_factory=dict)
    n_free_instances:   int              = 0
    n_constraints:      int              = 0
    warm_start:         bool             = False
    start:              str              = 'cold'
    gradient_backend:   str              = 'scipy'
    message:            str              = ''
    cancelled:          bool             = False

    def summary(self) -> str:
        lines = [
            f"Assembly solve: {'CONVERGED' if self.converged else 'NOT CONVERGED'}",
            f"  RMS residual:    {self.residual:.3e}",
            f"  Iterations:      {self.n_iter}",
            f"  Solve time:      {self.solve_time_ms:.1f} ms",
            f"  Free instances:  {self.n_free_instances}",
            f"  Constraints:     {self.n_constraints}",
            f"  Warm start:      {self.warm_start}",
            f"  Start:           {self.start}",
            f"  Gradient:        {self.gradient_backend}",
        ]
        if self.residuals:
            lines.append("  Per-mate residuals:")
            for name, r in self.residuals.items():
                ok = '✓' if abs(r) < 1e-6 else ('~' if abs(r) < 1e-3 else '✗')
                lines.append(f"    {ok} {name:<24s} {r:.3e}")
        return '\n'.join(lines)


# ── Pose packing / unpacking ──────────────────────────────────────────────────

def _pack_pose(inst: 'PartInstance') -> np.ndarray:
    """Extract 6-DOF pose [tx,ty,tz,rx,ry,rz] from instance transform (SI/rad)."""
    T        = inst.transform
    tx,ty,tz = T[:3, 3]
    euler    = Rotation.from_matrix(T[:3, :3]).as_euler('XYZ')
    return np.array([tx, ty, tz, euler[0], euler[1], euler[2]], dtype=np.float64)


def _unpack_pose(pose6: np.ndarray) -> np.ndarray:
    """Build 4×4 homogeneous transform from [tx,ty,tz,rx,ry,rz] (SI/rad)."""
    tx, ty, tz, rx, ry, rz = pose6
    cx,sx = math.cos(rx),math.sin(rx)
    cy,sy = math.cos(ry),math.sin(ry)
    cz,sz = math.cos(rz),math.sin(rz)
    R = np.array([
        [ cy*cz,         -cy*sz,          sy    ],
        [ sx*sy*cz+cx*sz,-sx*sy*sz+cx*cz,-sx*cy ],
        [-cx*sy*cz+sx*sz, cx*sy*sz+sx*cz, cx*cy ],
    ], dtype=np.float64)
    T = np.eye(4, dtype=np.float64)
    T[:3,:3] = R
    T[:3, 3] = [tx, ty, tz]
    return T


# ── JAX-traceable residual computation ───────────────────────────────────────

def _build_jax_residual_fn(
    free_insts:     list['PartInstance'],
    fixed_transforms: dict[str, np.ndarray],
    mates:          list['MateConstraint'],
):
    """
    Legacy unrolled residual, one Python iteration per mate.

    Mate geometry is captured as constants, so each assembly (and each
    edit of a mate value) is a different program and a different XLA
    compile. Kept so a benchmark can time this graph against the
    bucketed one. ``solve_assembly(..., graph='unrolled')`` is the only
    caller that should still build it.

    Returns a Python callable: x (jnp array) → jnp array of residuals.
    """
    import jax.numpy as jnp
    from kenforma.assembly import (
        MateType, FaceRef, AxisRef, FrameRef, PathRef, VertexRef,
        _angle_direction_local, _path_entities, _path_parameter,
        angle_align_sense,
    )

    free_names = [inst.name for inst in free_insts]

    # Pre-extract all static geometry as numpy (captured in closure)
    mate_specs = []
    for mc in mates:
        kind = mc.kind
        if kind == MateType.FIXED:
            continue
        if kind == MateType.SYMMETRIC:
            from kenforma.assembly import _symmetric_entities
            ea, eb, plane = _symmetric_entities(mc)
        elif kind == MateType.PATH:
            ea, eb = _path_entities(mc)
            plane = None
        else:
            ea, eb = mc.entity_a, mc.entity_b
            plane = None
            if ea is None or eb is None:
                continue

        # Which instance index (or None if fixed)
        def inst_idx(entity):
            name = entity.instance.name
            if name in free_names:
                return free_names.index(name)
            return None   # fixed

        def fixed_T(entity):
            return fixed_transforms.get(entity.instance.name, np.eye(4))

        spec = {
            'kind':       kind,
            'ea_idx':     inst_idx(ea),
            'eb_idx':     inst_idx(eb),
            'ea_fixed_T': fixed_T(ea),
            'eb_fixed_T': fixed_T(eb),
            'offset_si':  mc.offset_si,
            'angle_rad':  mc.angle_rad,
            'radius_si':  mc.radius_si,
        }
        if plane is not None:
            spec['ep_idx'] = inst_idx(plane)
            spec['ep_fixed_T'] = fixed_T(plane)
            spec['ep_normal'] = plane.normal_local
            spec['ep_point'] = plane.point_local

        if isinstance(ea, FaceRef):
            spec['ea_normal'] = ea.normal_local
            spec['ea_point']  = ea.point_local
        elif isinstance(ea, AxisRef):
            spec['ea_dir']    = ea.direction_local
            spec['ea_point']  = ea.point_local
        elif isinstance(ea, VertexRef):
            spec['ea_point']  = ea.point_local
        elif isinstance(ea, FrameRef):
            spec['ea_origin'] = ea.origin_local
            spec['ea_x']      = ea.x_dir_local
            spec['ea_y']      = ea.y_dir_local
            spec['ea_z']      = ea.z_dir_local

        if isinstance(eb, FaceRef):
            spec['eb_normal'] = eb.normal_local
            spec['eb_point']  = eb.point_local
        elif isinstance(eb, AxisRef):
            spec['eb_dir']    = eb.direction_local
            spec['eb_point']  = eb.point_local
        elif isinstance(eb, FrameRef):
            spec['eb_origin'] = eb.origin_local
            spec['eb_x']      = eb.x_dir_local
            spec['eb_y']      = eb.y_dir_local
            spec['eb_z']      = eb.z_dir_local
        elif isinstance(eb, PathRef):
            pts = np.asarray(eb.points_local, dtype=np.float64)
            spec['eb_p0'] = pts[0]
            spec['eb_p1'] = pts[1]
            lock, target = _path_parameter(mc)
            spec['path_lock'] = int(lock)
            spec['path_target'] = float(target)

        # MIDPLANE is translational: current R is applied to the
        # local AABB centre, then stop_gradient so a rotation during
        # the solve cannot satisfy the mate. Both ± extents are
        # re-read so a size gap is not stored (AIDL has no size
        # argument).
        if kind in (MateType.MIDPLANE, MateType.WIDTH) \
                and isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
            from kenforma.assembly import _midplane_pair_faces
            faces = _midplane_pair_faces(mc)
            if faces is None:
                continue
            plus_a, minus_a, plus_b, minus_b = faces
            spec['na_local'] = np.asarray(
                plus_a.normal_local, dtype=np.float64)
            spec['mid_a_local'] = np.asarray(
                0.5 * (plus_a.point_local + minus_a.point_local),
                dtype=np.float64,
            )
            spec['mid_b_local'] = np.asarray(
                0.5 * (plus_b.point_local + minus_b.point_local),
                dtype=np.float64,
            )

        # ANGLE reads a direction from either entity kind. The residual
        # below always looks up ea_normal / eb_normal, so an axis mate
        # has to land in those slots or it is a KeyError (dense) or a
        # silent skip (the old sparse FaceRef-only gate).
        if kind == MateType.ANGLE:
            da = _angle_direction_local(ea)
            db = _angle_direction_local(eb)
            if da is None or db is None:
                continue
            spec['ea_normal'] = da
            spec['eb_normal'] = db
            spec['align_sense'] = angle_align_sense(mc.angle_rad)

        if kind in (MateType.COINCIDENT, MateType.ALIGNED, MateType.CONCENTRIC):
            spec['sense'] = getattr(mc, 'sense', None)

        mate_specs.append(spec)

    def get_T(x, idx, fixed_T):
        """Get 4×4 transform: dynamic if free, static if fixed."""
        if idx is None:
            return jnp.array(fixed_T)
        pose6 = x[idx*6 : idx*6 + 6]
        tx,ty,tz = pose6[0],pose6[1],pose6[2]
        rx,ry,rz = pose6[3],pose6[4],pose6[5]
        cx,sx = jnp.cos(rx),jnp.sin(rx)
        cy,sy = jnp.cos(ry),jnp.sin(ry)
        cz,sz = jnp.cos(rz),jnp.sin(rz)
        R = jnp.array([
            [ cy*cz,         -cy*sz,          sy    ],
            [ sx*sy*cz+cx*sz,-sx*sy*sz+cx*cz,-sx*cy ],
            [-cx*sy*cz+sx*sz, cx*sy*sz+sx*cz, cx*cy ],
        ])
        T = jnp.zeros((4,4))
        T = T.at[:3,:3].set(R)
        T = T.at[:3, 3].set(jnp.array([tx,ty,tz]))
        T = T.at[ 3, 3].set(1.0)
        return T

    def residuals_jax(x):
        """JAX-traceable residual vector. x shape: (6*n_free,)"""
        from kenforma.assembly import MateType
        parts = []

        for spec in mate_specs:
            kind  = spec['kind']
            Ta    = get_T(x, spec['ea_idx'], spec['ea_fixed_T'])
            Tb    = get_T(x, spec['eb_idx'], spec['eb_fixed_T'])
            Ra, Rb = Ta[:3,:3], Tb[:3,:3]

            if kind in (MateType.COINCIDENT, MateType.OFFSET):
                na = Ra @ jnp.array(spec['ea_normal'])
                pa = (Ta @ jnp.append(jnp.array(spec['ea_point']), 1.0))[:3]
                pb = (Tb @ jnp.append(jnp.array(spec['eb_point']), 1.0))[:3]
                # Signed separation of b from a along a's normal; a positive
                # offset_si means b sits that far along +na from a.
                sep    = jnp.dot(pb - pa, na)
                target = spec['offset_si'] if kind == MateType.OFFSET else 0.0
                parts.append((sep - target).reshape(1))
                if kind == MateType.COINCIDENT:
                    nb = Rb @ jnp.array(spec['eb_normal'])
                    sense = spec.get('sense')
                    if sense is None:
                        parts.append(jnp.cross(na, nb))
                    else:
                        parts.append(na - float(sense) * nb)

            elif kind == MateType.ALIGNED:
                da = Ra @ jnp.array(spec['ea_dir'])
                db = Rb @ jnp.array(spec['eb_dir'])
                sense = spec.get('sense')
                if sense is not None:
                    parts.append(da - float(sense) * db)
                else:
                    parts.append(jnp.cross(da, db))   # shape (3,)

            elif kind == MateType.CONCENTRIC:
                da = Ra @ jnp.array(spec['ea_dir'])
                db = Rb @ jnp.array(spec['eb_dir'])
                pa = (Ta @ jnp.append(jnp.array(spec['ea_point']), 1.0))[:3]
                pb = (Tb @ jnp.append(jnp.array(spec['eb_point']), 1.0))[:3]
                cross_dir   = jnp.cross(da, db)           # (3,)
                cross_point = jnp.cross(pb - pa, da)      # (3,)
                parts.append(cross_dir)
                parts.append(cross_point)
                sense = spec.get('sense')
                if sense is not None:
                    parts.append(da - float(sense) * db)

            elif kind == MateType.FRAME:
                oa = (Ta @ jnp.append(jnp.array(spec['ea_origin']), 1.0))[:3]
                ob = (Tb @ jnp.append(jnp.array(spec['eb_origin']), 1.0))[:3]
                xa = Ra @ jnp.array(spec['ea_x'])
                ya = Ra @ jnp.array(spec['ea_y'])
                za = Ra @ jnp.array(spec['ea_z'])
                xb = Rb @ jnp.array(spec['eb_x'])
                yb = Rb @ jnp.array(spec['eb_y'])
                dp = ob - oa
                parts.append(jnp.dot(dp, xa).reshape(1))
                parts.append(jnp.dot(dp, ya).reshape(1))
                parts.append(jnp.dot(dp, za).reshape(1))
                parts.append(xa - xb)
                parts.append(ya - yb)

            elif kind == MateType.ANGLE:
                na = Ra @ jnp.array(spec['ea_normal'])
                nb = Rb @ jnp.array(spec['eb_normal'])
                sense = spec.get('align_sense')
                if sense is not None:
                    # 0/180: na − s·nb (3). Linear near the root;
                    # unique at the intended sense.
                    parts.append(na - float(sense) * nb)
                else:
                    target = math.cos(spec['angle_rad'])
                    parts.append((jnp.dot(na, nb) - target).reshape(1))

            elif kind == MateType.PARALLEL:
                na = Ra @ jnp.array(spec['ea_normal'])
                nb = Rb @ jnp.array(spec['eb_normal'])
                parts.append(jnp.cross(na, nb))   # shape (3,)

            elif kind == MateType.PERPENDICULAR:
                # Signed dot — same zeros as |dot(na, nb)|, no cusp
                # at the solution. Shares the angle residual at 90°.
                na = Ra @ jnp.array(spec['ea_normal'])
                nb = Rb @ jnp.array(spec['eb_normal'])
                parts.append(jnp.dot(na, nb).reshape(1))

            elif kind == MateType.TANGENT:
                na = Ra @ jnp.array(spec['ea_normal'])
                db = Rb @ jnp.array(spec['eb_dir'])
                pa = (Ta @ jnp.append(jnp.array(spec['ea_point']), 1.0))[:3]
                pb = (Tb @ jnp.append(jnp.array(spec['eb_point']), 1.0))[:3]
                parts.append(jnp.stack([
                    jnp.dot(db, na),
                    jnp.dot(pb - pa, na) - spec['radius_si'],
                ]))

            elif kind == MateType.HINGE:
                na = Ra @ jnp.array(spec['ea_normal'])
                pa = (Ta @ jnp.append(jnp.array(spec['ea_point']), 1.0))[:3]
                pb = (Tb @ jnp.append(jnp.array(spec['eb_point']), 1.0))[:3]
                sep = jnp.dot(pb - pa, na)
                delta = sep - spec['offset_si']
                # max(0, delta) as (delta + |delta|) / 2 — same hinge
                # the sketch compositional residuals use. Inactive
                # when already on the feasible side.
                parts.append(((delta + jnp.abs(delta)) / 2.0).reshape(1))

            elif kind in (MateType.MIDPLANE, MateType.WIDTH):
                import jax
                Ra_sg = jax.lax.stop_gradient(Ra)
                Rb_sg = jax.lax.stop_gradient(Rb)
                na = Ra_sg @ jnp.array(spec['na_local'])
                mid_a = Ra_sg @ jnp.array(spec['mid_a_local']) + Ta[:3, 3]
                mid_b = Rb_sg @ jnp.array(spec['mid_b_local']) + Tb[:3, 3]
                parts.append(jnp.dot(mid_b - mid_a, na).reshape(1))

            elif kind == MateType.SYMMETRIC:
                import jax
                Tp = get_T(x, spec['ep_idx'], spec['ep_fixed_T'])
                Ra_sg = jax.lax.stop_gradient(Ra)
                Rb_sg = jax.lax.stop_gradient(Rb)
                Rp_sg = jax.lax.stop_gradient(Tp[:3, :3])
                n = Rp_sg @ jnp.array(spec['ep_normal'])
                pa = Ra_sg @ jnp.array(spec['ea_point']) + Ta[:3, 3]
                pb = Rb_sg @ jnp.array(spec['eb_point']) + Tb[:3, 3]
                pp = Rp_sg @ jnp.array(spec['ep_point']) + Tp[:3, 3]
                parts.append(jnp.dot(0.5 * (pa + pb) - pp, n).reshape(1))

            elif kind == MateType.PATH:
                import jax
                Ra_sg = jax.lax.stop_gradient(Ra)
                Rb_sg = jax.lax.stop_gradient(Rb)
                p = Ra_sg @ jnp.array(spec['ea_point']) + Ta[:3, 3]
                p0 = Rb_sg @ jnp.array(spec['eb_p0']) + Tb[:3, 3]
                p1 = Rb_sg @ jnp.array(spec['eb_p1']) + Tb[:3, 3]
                d = p1 - p0
                lock = int(spec['path_lock'])
                target = float(spec['path_target'])
                if lock == 0:
                    tt = jnp.clip(jnp.dot(p - p0, d) / jnp.dot(d, d), 0.0, 1.0)
                    parts.append((p - p0) - tt * d)
                else:
                    if lock == 2:
                        length = jnp.linalg.norm(d)
                        s = jnp.where(length > 1e-15, target / length, 0.0)
                    else:
                        s = target
                    parts.append(p - (p0 + s * d))

        if not parts:
            return jnp.zeros(1)
        return jnp.concatenate(parts)

    return residuals_jax


def _pack_transform(T: np.ndarray) -> np.ndarray:
    """``[tx, ty, tz, rx, ry, rz]`` from a 4×4, matching ``_pack_pose``."""
    tx, ty, tz = T[:3, 3]
    euler = Rotation.from_matrix(T[:3, :3]).as_euler('XYZ')
    return np.array(
        [tx, ty, tz, euler[0], euler[1], euler[2]], dtype=np.float64)


def _body_axis_perp_to(R: np.ndarray, n: np.ndarray) -> np.ndarray:
    """Unit body axis of ``R`` most perpendicular to world direction ``n``.

    Ties prefer local X, then Y, then Z, so ALIGNED mates on the other
    body axes tend to stay put. A world-axis fallback covers a
    degenerate ``R``.
    """
    n = np.asarray(n, dtype=np.float64).reshape(3)
    nn = float(np.linalg.norm(n))
    if nn > 1e-15:
        n = n / nn
    best_s = -1.0
    axis = np.asarray(R[:, 0], dtype=np.float64).copy()
    for i in range(3):
        body = np.asarray(R[:, i], dtype=np.float64)
        s = float(np.linalg.norm(np.cross(n, body)))
        if s > best_s:
            best_s = s
            axis = body
    an = float(np.linalg.norm(axis))
    if an < 1e-15 or best_s < 1e-15:
        for e in np.eye(3):
            c = np.cross(n, e)
            s = float(np.linalg.norm(c))
            if s > 1e-8:
                return c / s
        return np.array([0.0, 1.0, 0.0], dtype=np.float64)
    return axis / an


def _left_rotate_packed(x: np.ndarray, idx: int, R_delta: np.ndarray) -> None:
    """Left-multiply instance ``idx``'s rotation by world-frame ``R_delta``."""
    sl = slice(idx * 6, idx * 6 + 6)
    T = _unpack_pose(x[sl])
    T = np.array(T, dtype=np.float64, copy=True)
    T[:3, :3] = R_delta @ T[:3, :3]
    x[sl] = _pack_transform(T)


def _align_start_offsets(
    x_cold: np.ndarray,
    free_insts: list,
    all_transforms: dict,
    mates: list,
) -> Optional[np.ndarray]:
    """π-flip of wrong-sense ANGLE 0/180 rows.

    For each ANGLE 0/180 row with ``s·(na·nb) < 0`` at the cold pose,
    rotate a free instance by π about a body axis perpendicular to
    the moving direction. Exact antiparallel ANGLE(0) and exact
    parallel ANGLE(180) are energy maxima with zero gradient; a
    milliradian nudge does not leave them on every backend.

    Translation is unchanged. ``None`` when nothing applies.
    """
    from kenforma.assembly import FrameRef, MateType, _angle_direction_local, angle_align_sense

    free_names = [inst.name for inst in free_insts]
    T_current = dict(all_transforms)
    for i, inst in enumerate(free_insts):
        T_current[inst.name] = _unpack_pose(x_cold[i * 6: i * 6 + 6])

    x_flip = np.asarray(x_cold, dtype=np.float64).copy()
    did_flip = False

    for mc in mates:
        kind = getattr(mc, 'kind', None)
        ea, eb = mc.entity_a, mc.entity_b
        if ea is None or eb is None:
            continue

        if kind == MateType.FRAME and isinstance(ea, FrameRef) and isinstance(eb, FrameRef):
            Ta = T_current.get(ea.instance.name, ea.instance.transform)
            Tb = T_current.get(eb.instance.name, eb.instance.transform)
            Ra_f = Ta[:3, :3] @ np.column_stack([ea.x_dir_local, ea.y_dir_local, ea.z_dir_local])
            Rb_f = Tb[:3, :3] @ np.column_stack([eb.x_dir_local, eb.y_dir_local, eb.z_dir_local])
            if float(np.trace(Ra_f.T @ Rb_f)) < 0.0:
                ib = free_names.index(eb.instance.name) if eb.instance.name in free_names else None
                ia = free_names.index(ea.instance.name) if ea.instance.name in free_names else None
                if ib is not None:
                    _left_rotate_packed(x_flip, ib, Ra_f @ Rb_f.T)
                    T_current[eb.instance.name] = _unpack_pose(x_flip[ib * 6: ib * 6 + 6])
                    did_flip = True
                elif ia is not None:
                    _left_rotate_packed(x_flip, ia, Rb_f @ Ra_f.T)
                    T_current[ea.instance.name] = _unpack_pose(x_flip[ia * 6: ia * 6 + 6])
                    did_flip = True
            continue

        if kind == MateType.ANGLE:
            da = _angle_direction_local(ea)
            db = _angle_direction_local(eb)
            sense = angle_align_sense(mc.angle_rad)
        elif kind in (MateType.COINCIDENT, MateType.ALIGNED, MateType.CONCENTRIC):
            sense = getattr(mc, 'sense', None)
            if sense is None:
                continue
            da = _angle_direction_local(ea)
            db = _angle_direction_local(eb)
        else:
            continue

        if da is None or db is None or sense is None:
            continue
        Ta = T_current.get(ea.instance.name, ea.instance.transform)
        Tb = T_current.get(eb.instance.name, eb.instance.transform)
        na = Ta[:3, :3] @ da
        nb = Tb[:3, :3] @ db
        ib = (free_names.index(eb.instance.name)
              if eb.instance.name in free_names else None)
        ia = (free_names.index(ea.instance.name)
              if ea.instance.name in free_names else None)
        if ib is not None:
            idx, n, R = ib, nb, Tb[:3, :3]
        elif ia is not None:
            idx, n, R = ia, na, Ta[:3, :3]
        else:
            continue
        if float(sense) * float(np.dot(na, nb)) < 0.0:
            axis = _body_axis_perp_to(R, n)
            R_delta = 2.0 * np.outer(axis, axis) - np.eye(3)
            _left_rotate_packed(x_flip, idx, R_delta)
            T_current[free_names[idx]] = _unpack_pose(x_flip[idx * 6: idx * 6 + 6])
            did_flip = True

    return x_flip if did_flip else None


def _start_candidates(
    x_cold: np.ndarray,
    cached: Optional[np.ndarray],
    *,
    flip: Optional[np.ndarray] = None,
):
    """Warm → cold → π-flip → milliradian nudge. Never identity (origin).

    Andrew's 7febeb32a last-resort ``x_identity = 0`` snapped every free
    instance onto the origin. That 'satisfies' ANGLE(0)+MIDPLANE by
    stacking the free part on the grounded one and discarding its
    authored translation and rotation. Alternate starts may only
    perturb around the current placement; the milliradian nudge
    (6b08ea9509) does that and stays. ``flip`` is a π rotation of the
    cold pose, not an origin reset.

    ``cached`` is the warm-start vector when its length matches
    ``x_cold``, else ``None``.
    """
    x_nudged = np.asarray(x_cold, dtype=np.float64).copy()
    x_nudged[3::6] += 1e-3
    x_nudged[4::6] += 1e-3
    x_nudged[5::6] += 1e-3
    cold = np.asarray(x_cold, dtype=np.float64)
    cands = []
    if cached is not None and len(cached) == len(cold):
        cands.append(('warm', np.asarray(cached, dtype=np.float64)))
    cands.append(('cold', cold))
    if flip is not None:
        x_flip = np.asarray(flip, dtype=np.float64)
        if (x_flip.shape == cold.shape
                and not np.allclose(x_flip, cold, atol=1e-15, rtol=0.0)):
            cands.append(('flip', x_flip))
    cands.append(('nudged', x_nudged))
    return cands


# ── Numpy residual computation (fallback) ─────────────────────────────────────

def _compute_residuals(
    x:               np.ndarray,
    free_insts:      list['PartInstance'],
    all_transforms:  dict[str, np.ndarray],
    mates:           list['MateConstraint'],
) -> np.ndarray:
    """Pure numpy residual computation — used when JAX is unavailable."""
    from kenforma.assembly import (
        MateType, FaceRef, AxisRef, FrameRef, _angle_direction_local,
        _path_entities, _path_parameter, _path_residual_vector,
        _path_validate,
        angle_residual_components,
    )

    T_current = dict(all_transforms)
    for i, inst in enumerate(free_insts):
        T_current[inst.name] = _unpack_pose(x[i*6 : i*6+6])

    residuals = []
    for mc in mates:
        kind = mc.kind
        if kind == MateType.FIXED:
            continue
        if kind in _MECHANICAL_KINDS():
            from kenforma.assembly.mechanical import mechanical_rows
            residuals.extend(mechanical_rows(
                mc, lambda inst: T_current.get(inst.name, inst.transform)))
            continue
        if kind == MateType.SYMMETRIC:
            from kenforma.assembly import _symmetric_entities
            fa, fb, plane = _symmetric_entities(mc)
            Ta = T_current.get(fa.instance.name, fa.instance.transform)
            Tb = T_current.get(fb.instance.name, fb.instance.transform)
            Tp = T_current.get(plane.instance.name, plane.instance.transform)
            n = Tp[:3, :3] @ plane.normal_local
            pa = (Ta @ np.append(fa.point_local, 1.0))[:3]
            pb = (Tb @ np.append(fb.point_local, 1.0))[:3]
            pp = (Tp @ np.append(plane.point_local, 1.0))[:3]
            residuals.append(float(np.dot(0.5 * (pa + pb) - pp, n)))
            continue
        if kind == MateType.PATH:
            pts = _path_validate(mc)
            point, path = _path_entities(mc)
            Ta = T_current.get(point.instance.name, point.instance.transform)
            Tb = T_current.get(path.instance.name, path.instance.transform)
            p = (Ta @ np.append(point.point_local, 1.0))[:3]
            lock, target = _path_parameter(mc)
            curve = getattr(path, 'curve', None)
            pitch = getattr(mc, 'path_pitch_control', 'free') or 'free'
            if curve is not None or pitch == 'follow_tangent':
                from kenforma.assembly.path_and_holes import (
                    PathCurve, curve_path_residual_vector,
                )
                c_obj = (
                    curve if curve is not None
                    else PathCurve.from_polyline(pts)
                )
                residuals.extend(curve_path_residual_vector(
                    p, Tb, Ta, c_obj, lock, target,
                    pitch_control=pitch,
                    follower_axis_local=getattr(mc, 'path_follower_axis', None),
                ).tolist())
            else:
                p0 = (Tb @ np.append(pts[0], 1.0))[:3]
                p1 = (Tb @ np.append(pts[1], 1.0))[:3]
                residuals.extend(_path_residual_vector(
                    p, p0, p1, lock, target).tolist())
            continue
        ea, eb = mc.entity_a, mc.entity_b
        if ea is None or eb is None:
            continue

        Ta = T_current.get(ea.instance.name, ea.instance.transform)
        Tb = T_current.get(eb.instance.name, eb.instance.transform)

        if kind in (MateType.COINCIDENT, MateType.OFFSET):
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                na = Ta[:3,:3] @ ea.normal_local
                pa = (Ta @ np.append(ea.point_local, 1.0))[:3]
                pb = (Tb @ np.append(eb.point_local, 1.0))[:3]
                # Signed separation of b from a along a's normal; a positive
                # offset_si means b sits that far along +na from a.
                sep    = float(np.dot(pb - pa, na))
                target = mc.offset_si if kind == MateType.OFFSET else 0.0
                residuals.append(sep - target)
                if kind == MateType.COINCIDENT:
                    nb = Tb[:3,:3] @ eb.normal_local
                    sense = getattr(mc, 'sense', None)
                    if sense is None:
                        residuals.extend(np.cross(na, nb).tolist())
                    else:
                        residuals.extend((na - float(sense) * nb).tolist())

        elif kind == MateType.ALIGNED:
            if isinstance(ea, AxisRef) and isinstance(eb, AxisRef):
                da = Ta[:3,:3] @ ea.direction_local
                db = Tb[:3,:3] @ eb.direction_local
                sense = getattr(mc, 'sense', None)
                if sense is not None:
                    residuals.extend((da - float(sense) * db).tolist())
                else:
                    residuals.extend(np.cross(da, db).tolist())

        elif kind == MateType.CONCENTRIC:
            if isinstance(ea, AxisRef) and isinstance(eb, AxisRef):
                da = Ta[:3,:3] @ ea.direction_local
                db = Tb[:3,:3] @ eb.direction_local
                pa = (Ta @ np.append(ea.point_local, 1.0))[:3]
                pb = (Tb @ np.append(eb.point_local, 1.0))[:3]
                residuals.extend(np.cross(da, db).tolist())
                residuals.extend(np.cross(pb-pa, da).tolist())
                sense = getattr(mc, 'sense', None)
                if sense is not None:
                    residuals.extend((da - float(sense) * db).tolist())

        elif kind == MateType.FRAME:
            if isinstance(ea, FrameRef) and isinstance(eb, FrameRef):
                oa = (Ta @ np.append(ea.origin_local, 1.0))[:3]
                ob = (Tb @ np.append(eb.origin_local, 1.0))[:3]
                xa = Ta[:3,:3] @ ea.x_dir_local
                ya = Ta[:3,:3] @ ea.y_dir_local
                za = Ta[:3,:3] @ ea.z_dir_local
                xb = Tb[:3,:3] @ eb.x_dir_local
                yb = Tb[:3,:3] @ eb.y_dir_local
                dp = ob - oa
                residuals.append(float(np.dot(dp, xa)))
                residuals.append(float(np.dot(dp, ya)))
                residuals.append(float(np.dot(dp, za)))
                residuals.extend((xa - xb).tolist())
                residuals.extend((ya - yb).tolist())

        elif kind == MateType.ANGLE:
            da = _angle_direction_local(ea)
            db = _angle_direction_local(eb)
            if da is not None and db is not None:
                na = Ta[:3,:3] @ da
                nb = Tb[:3,:3] @ db
                # 0/180: na − s·nb (3), linear near the root. Elsewhere
                # the cos-form, not acos: d(acos u)/du is unbounded as
                # u → ±1. Face normal or axis/edge direction — the
                # residual does not care which.
                residuals.extend(
                    angle_residual_components(na, nb, mc.angle_rad).tolist())

        elif kind == MateType.PARALLEL:
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                na = Ta[:3,:3] @ ea.normal_local
                nb = Tb[:3,:3] @ eb.normal_local
                residuals.extend(np.cross(na, nb).tolist())

        elif kind == MateType.PERPENDICULAR:
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                na = Ta[:3,:3] @ ea.normal_local
                nb = Tb[:3,:3] @ eb.normal_local
                # Signed dot, matching the JAX residual. The reporting
                # residual on the constraint is |dot|; the squares are
                # the same, and this form has a bounded derivative at
                # the 90° root.
                residuals.append(float(np.dot(na, nb)))

        elif kind == MateType.TANGENT:
            if isinstance(ea, FaceRef) and isinstance(eb, AxisRef):
                na = Ta[:3,:3] @ ea.normal_local
                db = Tb[:3,:3] @ eb.direction_local
                pa = (Ta @ np.append(ea.point_local, 1.0))[:3]
                pb = (Tb @ np.append(eb.point_local, 1.0))[:3]
                residuals.append(float(np.dot(db, na)))
                residuals.append(float(np.dot(pb - pa, na)) - mc.radius_si)

        elif kind == MateType.HINGE:
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                na = Ta[:3,:3] @ ea.normal_local
                pa = (Ta @ np.append(ea.point_local, 1.0))[:3]
                pb = (Tb @ np.append(eb.point_local, 1.0))[:3]
                sep = float(np.dot(pb - pa, na))
                residuals.append(max(0.0, sep - mc.offset_si))

        elif kind in (MateType.MIDPLANE, MateType.WIDTH):
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                from kenforma.assembly import _midplane_pair_faces
                faces = _midplane_pair_faces(mc)
                if faces is not None:
                    plus_a, minus_a, plus_b, minus_b = faces
                    Ra, Rb = Ta[:3, :3], Tb[:3, :3]
                    na = Ra @ plus_a.normal_local
                    mid_a = Ra @ (0.5 * (plus_a.point_local
                                         + minus_a.point_local))
                    mid_b = Rb @ (0.5 * (plus_b.point_local
                                         + minus_b.point_local))
                    residuals.append(float(np.dot(
                        (mid_b + Tb[:3, 3]) - (mid_a + Ta[:3, 3]),
                        na,
                    )))

    return np.array(residuals, dtype=np.float64)


def _MECHANICAL_KINDS() -> tuple:
    from kenforma.assembly import MateType
    return (MateType.GEAR, MateType.SCREW,
            MateType.LIMIT_DISTANCE, MateType.LIMIT_ANGLE)


#: Central-difference step for the mechanical rows' energy gradient
#: (packed pose units: metres and radians).
_MECH_FD_STEP = 1e-7


def _with_mechanical_energy(val_and_grad_fn, mech_mates, free_insts,
                            all_transforms):
    """``val_and_grad_fn`` plus the GEAR / SCREW / LIMIT energy.

    The packed objective has no rows for these kinds. Their energy
    ``Σ r²`` is added with a central-difference gradient (2·6N
    residual evaluations of these mates only).
    """
    if not mech_mates:
        return val_and_grad_fn

    def _e(x):
        r = _compute_residuals(x, free_insts, all_transforms, mech_mates)
        return float(np.dot(r, r))

    def wrapped(x_np, _fn=val_and_grad_fn):
        x_np = np.asarray(x_np, dtype=np.float64)
        if _fn is None:
            val, grad = 0.0, np.zeros_like(x_np)
        else:
            val, grad = _fn(x_np)
            grad = np.array(grad, dtype=np.float64, copy=True)
        h = _MECH_FD_STEP
        g = np.empty_like(x_np)
        for i in range(x_np.size):
            xp = x_np.copy()
            xm = x_np.copy()
            xp[i] += h
            xm[i] -= h
            g[i] = (_e(xp) - _e(xm)) / (2.0 * h)
        return float(val) + _e(x_np), grad + g

    return wrapped


def _energy_np(x, free_insts, all_transforms, mates):
    r = _compute_residuals(x, free_insts, all_transforms, mates)
    return float(np.dot(r, r))


def _transforms_at_pose(x, free_insts, all_transforms):
    """World transforms at packed pose ``x``; fixed instances stay put."""
    T_current = dict(all_transforms)
    for i, inst in enumerate(free_insts):
        T_current[inst.name] = _unpack_pose(x[i * 6: i * 6 + 6])
    return T_current


def _hinge_face_ref_mates(mates):
    """HINGE mates whose entities are FaceRefs. No pose unpacking."""
    from kenforma.assembly import FaceRef, MateType

    return [
        mc for mc in mates
        if mc.kind in (MateType.HINGE, MateType.LIMIT_DISTANCE)
        and isinstance(mc.entity_a, FaceRef)
        and isinstance(mc.entity_b, FaceRef)
    ]


def _one_sided_delta(mc, sep, sides):
    """HINGE: ``sep − offset``. LIMIT_DISTANCE: the gap past one limit.

    A limit's side (+1 = past maximum, −1 = below minimum) comes from
    ``sides`` (the start pose's) when given, else from ``sep`` itself.
    Positive means violated; a limit inside its range is ≤ 0.
    """
    if mc.kind.name != 'LIMIT_DISTANCE':
        return sep - mc.offset_si
    lo, hi = mc.mech.lo, mc.mech.hi
    side = None if sides is None else sides.get(id(mc))
    if side is None:
        side = -1 if sep < lo else 1
    return sep - hi if side > 0 else lo - sep


def _limit_sides(deltas_at_start, x0, free_insts, all_transforms, mates):
    """Start-pose side of every LIMIT_DISTANCE (for ``_one_sided_delta``)."""
    T0 = _transforms_at_pose(x0, free_insts, all_transforms)
    sides = {}
    for mc, _d in deltas_at_start:
        if mc.kind.name != 'LIMIT_DISTANCE':
            continue
        from kenforma.assembly.mechanical import limit_distance_sep
        sep = limit_distance_sep(
            mc, lambda inst: T0.get(inst.name, inst.transform))
        sides[id(mc)] = -1 if sep < mc.mech.lo else 1
    return sides


def _hinge_signed_deltas(x, free_insts, all_transforms, mates, sides=None):
    """``(mate, sep − offset_si)`` for every HINGE FaceRef pair at ``x``.

    Signed gap, not ``max(0, ·)``. Inactive / already-inside hinges
    report a non-positive value. Returns an empty list when the
    assembly has no HINGE FaceRef pair, without unpacking poses.
    """
    hinge_mates = _hinge_face_ref_mates(mates)
    if not hinge_mates:
        return []

    T_current = _transforms_at_pose(x, free_insts, all_transforms)
    out = []
    for mc in hinge_mates:
        ea, eb = mc.entity_a, mc.entity_b
        Ta = T_current.get(ea.instance.name, ea.instance.transform)
        Tb = T_current.get(eb.instance.name, eb.instance.transform)
        na = Ta[:3, :3] @ ea.normal_local
        pa = (Ta @ np.append(ea.point_local, 1.0))[:3]
        pb = (Tb @ np.append(eb.point_local, 1.0))[:3]
        sep = float(np.dot(pb - pa, na))
        out.append((mc, _one_sided_delta(mc, sep, sides)))
    return out


def _hinge_delta_of(mc, x, free_insts, all_transforms, mates, sides=None):
    for hinge, delta in _hinge_signed_deltas(
            x, free_insts, all_transforms, mates, sides):
        if hinge is mc:
            return delta
    return None


def _hinge_move_indices(mc, name_to_i):
    """Packed-pose instance slots to interpolate for one hinge.

    Entity_b first when it is free so a chain ``a←b←c`` pulls one
    body at a time (b onto a, then c onto b). One body: that body.
    """
    ib = name_to_i.get(mc.entity_b.instance.name)
    if ib is not None:
        return (ib,)
    ia = name_to_i.get(mc.entity_a.instance.name)
    if ia is not None:
        return (ia,)
    return ()


def _blend_instance_slots(x0, x, idxs, t, *, rotation='solved'):
    """``x`` with packed translation of ``idxs`` interpolated from cold.

    ``rotation='solved'`` keeps those instances' Euler angles at ``x``
    (needed when another mate required that rotation). ``rotation='cold'``
    uses ``x0``. Pull-back tries solved first; falls back to cold if
    that candidate is rejected; prefers cold when both are acceptable
    so L-BFGS-B finite-diff tilt does not knock a later hinge off its
    plane.
    """
    out = x.copy()
    rot_src = x if rotation == 'solved' else x0
    for i in idxs:
        tsl = slice(i * 6, i * 6 + 3)
        rsl = slice(i * 6 + 3, i * 6 + 6)
        out[tsl] = x0[tsl] + t * (x[tsl] - x0[tsl])
        out[rsl] = rot_src[rsl]
    return out


def _pull_back_hinge_overshoot(
    x0, x_sol, free_insts, all_transforms, mates, residuals_fn, tol,
):
    """Pull an apart HINGE that overshot the flat zero back to first contact.

    L-BFGS-B's first trial step is 1 m in pose units. HINGE energy is
    exactly 0 on the whole feasible half-space, so that step can accept
    any ``E = 0`` point past the touching boundary.

    Interpolation always starts from the cold pose ``x0`` (the packed
    transforms at the call, not a warm / identity / nudged candidate).
    A single packed-vector ``t`` cannot put every hinge of a chain on
    its own boundary, so each violated hinge is pulled on its moving
    instance and the scan repeats (at most 80 rounds) until none remain
    through the plane. ``t*`` for one hinge is ``δ_mixed / (δ_mixed −
    δ_now)`` with that instance's translation at the cold pose and the
    others held.

    Each pulled instance tries the solved rotation first so an
    orientation mate that needed that rotation still holds, then falls
    back to the cold rotation if that candidate is rejected. When both
    are acceptable, cold wins — L-BFGS-B finite-diff tilt must not
    knock a later hinge in the chain off its plane.

    A candidate is kept only if no mate residual grows by more than
    ``1e-12`` m and the pulled hinge has ``δ ≤ 0``. Rotation can make
    ``δ(t)`` non-linear: bisect on ``[t*, 1]`` (at most 80 steps) for
    the smallest acceptable ``t``. If nothing strictly before ``t = 1``
    is acceptable, that hinge is left. The result is never worse than
    today. A HINGE inactive at the start (``δ0 ≤ tol``) is not a reason
    to move. Assemblies without a HINGE return ``x_sol`` as-is (same
    object) without unpacking poses.
    """
    if not _hinge_face_ref_mates(mates):
        return x_sol

    start_deltas = _hinge_signed_deltas(
        x0, free_insts, all_transforms, mates)
    if not start_deltas:
        return x_sol
    sides = _limit_sides(start_deltas, x0, free_insts, all_transforms, mates)

    end_deltas = _hinge_signed_deltas(
        x_sol, free_insts, all_transforms, mates, sides)
    if not any(d0 > tol and dend < -tol
               for (_, d0), (_, dend) in zip(start_deltas, end_deltas)):
        return x_sol

    r_sol = np.asarray(residuals_fn(x_sol), dtype=np.float64)
    r_lim = np.abs(r_sol) + 1e-12
    name_to_i = {inst.name: i for i, inst in enumerate(free_insts)}
    x = np.array(x_sol, dtype=np.float64, copy=True)
    moved = False
    args = (free_insts, all_transforms, mates)

    def _residuals_ok(xt):
        r = np.asarray(residuals_fn(xt), dtype=np.float64)
        return r.shape == r_sol.shape and not np.any(np.abs(r) > r_lim)

    def _try_rotation(mc, idxs, dnow, rotation):
        x_mixed = _blend_instance_slots(
            x0, x, idxs, 0.0, rotation=rotation)
        d_mixed = _hinge_delta_of(mc, x_mixed, *args, sides)
        if d_mixed is None or d_mixed <= 0.0:
            return None
        denom = d_mixed - dnow
        if denom == 0.0:
            return None
        t_star = d_mixed / denom
        if not (0.0 < t_star < 1.0):
            return None

        def _at(t, _idxs=idxs, _rot=rotation):
            return _blend_instance_slots(x0, x, _idxs, t, rotation=_rot)

        def _ok(t, _mc=mc):
            xt = _at(t)
            if not _residuals_ok(xt):
                return False
            delta = _hinge_delta_of(_mc, xt, *args, sides)
            return delta is not None and delta <= 0.0

        if _ok(t_star):
            return _at(t_star)
        t_lo, t_hi = t_star, 1.0
        t_acc = 1.0
        found = False
        for _bisect in range(80):
            t_mid = 0.5 * (t_lo + t_hi)
            if _ok(t_mid):
                found = True
                t_acc = t_mid
                t_hi = t_mid
            else:
                t_lo = t_mid
        if found and t_acc < 1.0:
            return _at(t_acc)
        return None

    for _ in range(80):
        now = _hinge_signed_deltas(x, *args, sides)
        pulled = False
        for (mc, dnow), (_, d0) in zip(now, start_deltas):
            if not (d0 > tol and dnow < -tol):
                continue
            idxs = _hinge_move_indices(mc, name_to_i)
            if not idxs:
                continue
            xt_solved = _try_rotation(mc, idxs, dnow, 'solved')
            xt_cold = _try_rotation(mc, idxs, dnow, 'cold')
            if xt_solved is not None and xt_cold is not None:
                x = xt_cold
            elif xt_solved is not None:
                x = xt_solved
            elif xt_cold is not None:
                x = xt_cold
            else:
                continue
            pulled = True
            moved = True
            break
        if not pulled:
            break
    if not moved:
        return x_sol
    return x


def _limit_angle_delta(mc, x, free_insts, all_transforms, side):
    """Gap past one LIMIT_ANGLE bound at ``x`` (positive = violated)."""
    from kenforma.assembly import _angle_direction_local
    from kenforma.assembly.mechanical import _unsigned_angle
    T = _transforms_at_pose(x, free_insts, all_transforms)
    ea, eb = mc.entity_a, mc.entity_b
    Ta = T.get(ea.instance.name, ea.instance.transform)
    Tb = T.get(eb.instance.name, eb.instance.transform)
    th = _unsigned_angle(Ta[:3, :3] @ _angle_direction_local(ea),
                         Tb[:3, :3] @ _angle_direction_local(eb))
    return th - mc.mech.hi if side > 0 else mc.mech.lo - th


def _slerp_instance_slots(x0, x, idxs, t):
    """``x`` with ``idxs`` moved back toward ``x0``: lerp + slerp at ``t``."""
    from scipy.spatial.transform import Slerp
    out = x.copy()
    for i in idxs:
        tsl = slice(i * 6, i * 6 + 3)
        rsl = slice(i * 6 + 3, i * 6 + 6)
        out[tsl] = x0[tsl] + t * (x[tsl] - x0[tsl])
        rots = Rotation.from_euler('XYZ', np.vstack([x0[rsl], x[rsl]]))
        out[rsl] = Slerp([0.0, 1.0], rots)([t]).as_euler('XYZ')[0]
    return out


def _pull_back_limit_angle_overshoot(
    x0, x_sol, free_insts, all_transforms, mates, residuals_fn, tol,
):
    """Stop an out-of-range LIMIT_ANGLE at the bound it started past.

    LIMIT_ANGLE energy is 0 on the whole range, so L-BFGS-B's first
    rotation step can land anywhere inside it (or at the far bound).
    For a limit violated at the cold pose and strictly inside its
    range at the solution, the moving instance (entity_b's if free,
    else entity_a's) is interpolated from the cold pose to the solved
    one (translation lerp, rotation slerp) and bisected for the first
    ``t`` on the bound. A candidate is kept only if no residual grows
    by more than 1e-12. Assemblies without a LIMIT_ANGLE return
    ``x_sol`` as-is.
    """
    from kenforma.assembly import MateType
    limits = [m for m in mates if m.kind == MateType.LIMIT_ANGLE]
    if not limits:
        return x_sol
    name_to_i = {inst.name: i for i, inst in enumerate(free_insts)}
    r_sol = np.asarray(residuals_fn(x_sol), dtype=np.float64)
    r_lim = np.abs(r_sol) + 1e-12
    x = np.array(x_sol, dtype=np.float64, copy=True)
    moved = False
    args = (free_insts, all_transforms)
    for mc in limits:
        hi_d0 = _limit_angle_delta(mc, x0, *args, +1)
        side = +1 if hi_d0 > 0.0 else -1
        d0 = _limit_angle_delta(mc, x0, *args, side)
        dnow = _limit_angle_delta(mc, x, *args, side)
        if not (d0 > tol and dnow < -tol):
            continue
        ib = name_to_i.get(mc.entity_b.instance.name)
        ia = name_to_i.get(mc.entity_a.instance.name)
        idxs = (ib,) if ib is not None else ((ia,) if ia is not None else ())
        if not idxs:
            continue
        lo_t, hi_t = 0.0, 1.0   # δ(lo_t) > 0, δ(hi_t) ≤ 0
        for _ in range(80):
            mid = 0.5 * (lo_t + hi_t)
            if _limit_angle_delta(
                    mc, _slerp_instance_slots(x0, x, idxs, mid),
                    *args, side) > 0.0:
                lo_t = mid
            else:
                hi_t = mid
        xt = _slerp_instance_slots(x0, x, idxs, hi_t)
        r = np.asarray(residuals_fn(xt), dtype=np.float64)
        if r.shape == r_sol.shape and not np.any(np.abs(r) > r_lim):
            x = xt
            moved = True
    return x if moved else x_sol


# Last solve_assembly call in this process. Read by last_solve_split.
# The solver does not read it back. Kernel seat: QA's open-scale ladder
# splits XLA compile time from the iterate loop. Measurement only.
_LAST_SOLVE_SPLIT: dict | None = None


def last_solve_split() -> dict | None:
    """Compile versus iterate times from the most recent ``solve_assembly``.

    Keys: ``backend``, ``gradient_backend``, ``graph`` (``batched``,
    ``unrolled``, or ``sparse``), ``compile_s``, ``iterate_s``.
    ``compile_s`` is the wall time of the JAX warmup, or 0 when that
    warmup did not run. NumPy and the sparse backends stay at 0.
    Returns a copy, or None if this process has not solved yet.
    """
    if _LAST_SOLVE_SPLIT is None:
        return None
    return dict(_LAST_SOLVE_SPLIT)


def _remember_solve_split(*, backend, gradient_backend, compile_s, iterate_s,
                          graph):
    global _LAST_SOLVE_SPLIT
    # Sparse and OSQP do not build the dense JAX graph. The dense
    # backend reports the graph argument (batched or unrolled).
    stored_graph = 'sparse' if backend != 'dense' else graph
    _LAST_SOLVE_SPLIT = {
        'backend': backend,
        'gradient_backend': gradient_backend,
        'graph': stored_graph,
        'compile_s': float(compile_s),
        'iterate_s': float(iterate_s),
    }


# ── Main solver ───────────────────────────────────────────────────────────────

def solve_assembly(
    assembly:      'Assembly',
    tol:           float = 1e-8,
    max_iter:      int   = 500,
    verbose:       bool  = False,
    should_cancel: 'Optional[Callable[[], bool]]' = None,
    backend:       str   = 'auto',
    graph:         str   = 'batched',
    timings:       Optional[dict] = None,
) -> MateSolveResult:
    """
    Solve assembly mate constraints.

    Starts: tries the cached x_sol from the last successful solve first
    (warm). If it does not converge, tries the current transforms (cold),
    then a pi-flip of the cold pose for wrong-sense ANGLE 0/180 rows, then
    a milliradian rotation nudge of the cold pose. There is no identity
    (origin) start.

    Gradient: JAX autodiff when available (exact, fast), scipy finite-diff otherwise.

    Backends
    --------
    ``backend='auto'`` (the default) is dense L-BFGS-B below
    ``_SPARSE_AUTO_MIN_MATES`` (256). At or above that count it is
    the sparse Jacobian / LM path, but only when every mate kind is
    one that path implements (FIXED, COINCIDENT, OFFSET, ALIGNED,
    CONCENTRIC, ANGLE, PARALLEL, PERPENDICULAR, HINGE, MIDPLANE,
    TANGENT). A kind not in that set keeps ``auto`` on dense. A
    sparse-build error on the auto path falls back to dense and
    records the reason on ``MateSolveResult.message`` (and warns
    once per assembly key). ``graph='batched'`` (the default)
    is the bucketed, data-driven JAX residual: one compile per size
    bucket, shared across assemblies and edits.
    ``graph='unrolled'`` is the previous per-mate graph, kept for
    comparison. Grounding, the warm/cold/flip/nudged start
    sequence, and the result object do not depend on ``graph``.

    On an under-constrained assembly the contract is residual and
    ``converged`` parity with the other backends; poses may differ
    along free directions (the bolted chain leaves spin about Z
    free). Well-constrained models agree on poses too.

    ``backend='dense'`` is L-BFGS-B over the packed pose vector at
    every size, with no silent reroute. The gradient is JAX when JAX
    imports, and scipy finite differences otherwise.

    ``backend='numpy'`` is the same L-BFGS-B loop with an analytic
    NumPy gradient and no JAX. It is the escape hatch that stays
    L-BFGS-B above the auto threshold.

    ``backend='sparse'`` hands the inner minimisation to
    :mod:`kenforma.gpu.sparse_mate_solver`, which builds an analytic sparse
    Jacobian from the same mate list and runs Levenberg-Marquardt over it.
    Same residuals, same convergence threshold, same result object; it wins
    on assemblies large enough for the dense path's per-mate Python to
    dominate. ``backend='osqp'`` is the same Jacobian with the trust-region
    step taken by OSQP, and needs the optional ``osqp`` package.
    See ``docs/phase-g1-sparse-mate-solver-design.md`` for the measurements.

    Everything outside the minimisation — fixed-instance detection, the
    warm / cold / flip / nudged start sequence, applying the solution back onto
    the instances, the warm-start cache and the returned
    :class:`MateSolveResult` — is shared by every backend, so they cannot
    drift apart on any of it. Alternate starts only perturb the current
    placement (a pi-flip or a milliradian rotation of the cold pose). An
    identity (origin) start used to exist (Andrew, 7febeb32a) as a
    last-resort basin; it snapped free instances onto grounded ones and
    is gone. If no start meets tolerance, the solve returns
    ``converged=False``. It applies the lowest-RMS attempt only when that
    RMS is clearly lower than the input
    (``rms_final < rms_in * (1 - 1e-9)``) and writes the warm cache
    for it; otherwise the parts stay at their input poses and no cache
    is written.

    After a converged (and not cancelled) solve, an open HINGE that
    overshot through the flat zero is pulled back along the packed pose
    from the cold pose (the call's current transforms, not a warm /
    nudged candidate) to first contact. Already-inside and
    touching starts are left alone. Assemblies without a HINGE are
    unchanged.

    Float64
    -------
    The JAX path enables ``jax_enable_x64`` for the whole process and
    never restores it. That is a one-way switch: after the first JAX
    solve the process stays in x64, and a later ``jnp.array`` of a
    Python float is float64. Acceptable because the GUI and the sketch
    solver already set the same flag, so an interactive process is
    already in x64 and a headless solve now matches it. A sketch kernel
    traced before this call recompiles 0 times afterwards, and its
    value and gradient stay bit-identical. An f32 JAX function traced
    before the flip recompiles once, on its first call after, and then
    stays cached.

    Cancellation
    ------------
    The optional ``should_cancel`` callback is polled once per scipy
    iteration. If it returns True, the solver bails out at the next
    iteration boundary and returns the best-so-far solution with
    ``MateSolveResult.cancelled=True``. The callable must be cheap —
    it runs every L-BFGS-B step.

    Pragmatic note for GUI integration: scipy.optimize.minimize runs
    on whatever thread invoked solve_assembly. If invoked from the Qt
    main thread, the GUI is frozen for the duration; the callback can
    drive QApplication.processEvents() to keep Esc presses flowing.
    See kenforma/ui/mainwindow.py for the wiring.

    Modifies assembly.instances[*].transform in place for free instances.
    """
    if backend not in _BACKENDS:
        raise ValueError(
            f"Unknown assembly solver backend {backend!r}. "
            f"Choose one of: {', '.join(sorted(_BACKENDS))}."
        )
    if graph not in ('batched', 'unrolled'):
        raise ValueError(
            f"Unknown assembly solver graph {graph!r}. "
            f"Choose one of: batched, unrolled."
        )

    t_start   = time.perf_counter()
    from kenforma.assembly.subassembly import (
        SUBASSEMBLY_RIGID, apply_rigid_child_poses, collect_solve_graph,
    )
    instances, mates, sub_conflicts = collect_solve_graph(assembly)
    requested_backend = backend
    backend   = _select_backend(
        backend, len(mates), (m.kind for m in mates),
    )
    if verbose and requested_backend == 'auto' and backend != 'auto':
        print(
            f"  Auto-selected {backend} "
            f"({len(mates)} mates, threshold {_SPARSE_AUTO_MIN_MATES})"
        )

    def _trivial_split(elapsed: float) -> None:
        # The JAX warmup has not run on these returns. 0 is measured
        # absence, not a compile that finished instantly.
        _remember_solve_split(
            backend=backend,
            gradient_backend=_BACKENDS[backend],
            compile_s=0.0,
            iterate_s=elapsed,
            graph=graph,
        )

    def _stamp(result: MateSolveResult) -> MateSolveResult:
        apply_rigid_child_poses(assembly)
        if sub_conflicts:
            result.message = (
                SUBASSEMBLY_RIGID if not result.message
                else f'{SUBASSEMBLY_RIGID}. {result.message}'
            )
        return result

    # ── Fixed instance detection ──────────────────────────────────────────────
    from kenforma.assembly import refuse_mates_on_followers
    refuse_mates_on_followers(assembly)

    # FIXED, identity-pose inference (remembered), host-follow. One
    # helper so the floppy check cannot disagree with this solve.
    fixed_names = _grounded_names(assembly)
    free_insts = [i for i in instances if i.name not in fixed_names]

    # ── Trivial cases ─────────────────────────────────────────────────────────
    if not free_insts:
        residuals = {(m.name or f'm{i}'): m.residual() for i,m in enumerate(mates)}
        rms = math.sqrt(sum(r**2 for r in residuals.values()) / max(len(residuals),1))
        elapsed = time.perf_counter() - t_start
        _trivial_split(elapsed)
        return _stamp(MateSolveResult(
            converged=rms<tol, residual=rms, n_iter=0,
            solve_time_ms=elapsed * 1000,
            residuals=residuals, n_free_instances=0,
            message='No free instances.',
        ))

    if not mates:
        elapsed = time.perf_counter() - t_start
        _trivial_split(elapsed)
        return _stamp(MateSolveResult(
            converged=True, residual=0.0, n_iter=0,
            solve_time_ms=elapsed * 1000,
            message='No mates declared.',
        ))

    # Fixed transforms (constant throughout solve)
    fixed_transforms = {
        inst.name: inst.transform.copy()
        for inst in instances
        if inst.name in fixed_names
    }
    all_transforms = {inst.name: inst.transform.copy() for inst in instances}

    # ── Backend selection ─────────────────────────────────────────────────────
    # The one dispatch point. A sparse backend supplies its own residual
    # evaluator and its own minimiser; everything else below is shared.
    sparse_problem = None
    auto_fallback_note = None
    if backend in ('sparse', 'osqp'):
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem
        try:
            sparse_problem = SparseMateProblem(
                free_insts, all_transforms, mates)
        except (NotImplementedError, ValueError, TypeError, RuntimeError) as e:
            # Auto picked sparse and the Jacobian could not be built
            # (unsupported kind that slipped the gate, or a factorisation
            # setup error). Fall back to dense rather than raising on
            # the default path. An explicit 'sparse' / 'osqp' still
            # raises — the caller asked for that backend.
            if requested_backend == 'auto':
                auto_fallback_note = (
                    f"Sparse build failed ({e}); falling back to dense"
                )
                if verbose:
                    print(f"  {auto_fallback_note}")
                doc_key = (_document_identity(assembly),)
                if _AUTO_FALLBACK_WARNED.add(doc_key):
                    warnings.warn(auto_fallback_note, UserWarning, stacklevel=2)
                backend = 'dense'
                sparse_problem = None
            else:
                raise

    def _with_fallback_note(message: str) -> str:
        if not auto_fallback_note:
            return message
        if not message:
            return auto_fallback_note
        return f'{auto_fallback_note}. {message}'

    def _residuals(x: np.ndarray) -> np.ndarray:
        if sparse_problem is not None:
            return sparse_problem.residuals(x)
        return _compute_residuals(x, free_insts, all_transforms, mates)

    # Count constraints
    x_test = np.concatenate([_pack_pose(i) for i in free_insts])
    n_constraints = (sparse_problem.n_residuals if sparse_problem is not None
                     else len(_compute_residuals(x_test, free_insts,
                                                 all_transforms, mates)))
    if n_constraints == 0:
        from kenforma.assembly import (
            MateType as _GuardMateType,
            WIDTH_MISSING_SECOND_FACES,
            SYMMETRIC_MISSING_PLANE,
            PATH_MISSING_ENTITIES,
        )
        for m in mates:
            kind = getattr(m, 'kind', None)
            name = getattr(m, 'name', None) or '<unnamed>'
            if kind == _GuardMateType.WIDTH:
                raise ValueError(WIDTH_MISSING_SECOND_FACES.format(
                    name=name))
            if kind == _GuardMateType.SYMMETRIC:
                raise ValueError(SYMMETRIC_MISSING_PLANE.format(
                    name=name))
            if kind == _GuardMateType.PATH:
                raise ValueError(PATH_MISSING_ENTITIES.format(
                    name=name))
        elapsed = time.perf_counter() - t_start
        _trivial_split(elapsed)
        return _stamp(MateSolveResult(
            converged=True, residual=0.0, n_iter=0,
            solve_time_ms=elapsed * 1000,
            n_free_instances=len(free_insts),
            message=_with_fallback_note('No scalar residuals from mates.'),
        ))

    if verbose:
        print(f"Assembly solver: {len(free_insts)} free, {n_constraints} constraints")

    # ── Candidate starting points (warm → cold → flip → nudged) ────────────
    x_cold = np.concatenate([_pack_pose(i) for i in free_insts])
    cached = _GLOBAL_CACHE.get(assembly)
    if cached is not None and len(cached) != len(x_cold):
        cached = None
    x_flip = _align_start_offsets(
        x_cold, free_insts, all_transforms, mates)
    x_candidates = _start_candidates(x_cold, cached, flip=x_flip)
    r_in = _residuals(x_cold)
    rms_in = math.sqrt(float(np.dot(r_in, r_in)) / n_constraints)

    # ── Native C++20/Eigen/OpenMP SE(3) fast path (zero JAX compile) ──────────
    if requested_backend in ('auto', 'se3', 'native_se3') and should_cancel is None:
        from kenforma._native.mate_solver_bridge import (
            can_solve_mates_native,
            is_mate_solver_native_available,
            solve_assembly_mates_native,
        )
        if is_mate_solver_native_available() and can_solve_mates_native(mates):
            t_nat = time.perf_counter()
            for label, x0 in x_candidates:
                init_T = (
                    all_transforms if label == 'cold'
                    else _transforms_at_pose(x0, free_insts, all_transforms)
                )
                nat = solve_assembly_mates_native(
                    free_insts, all_transforms, mates,
                    initial_transforms=init_T,
                    tol=tol, max_iter=max_iter,
                )
                if nat is None:
                    break
                x_nat = np.concatenate([
                    _pack_transform(nat.transforms[inst.name])
                    for inst in free_insts
                ])
                r_nat = _residuals(x_nat)
                rms_nat = math.sqrt(float(np.dot(r_nat, r_nat)) / n_constraints)
                if rms_nat < tol * 100:
                    for inst in free_insts:
                        inst.transform = nat.transforms[inst.name]
                        inst._pose_solved = True
                    _GLOBAL_CACHE.set(assembly, x_nat)
                    mate_residuals = {
                        (mc.name or f'mate_{idx}'): mc.residual()
                        for idx, mc in enumerate(mates)
                    }
                    iterate_s = time.perf_counter() - t_nat
                    solve_ms = (time.perf_counter() - t_start) * 1000.0
                    _remember_solve_split(
                        backend='native_se3',
                        gradient_backend='native-se3',
                        compile_s=0.0,
                        iterate_s=iterate_s,
                        graph=graph,
                    )
                    return _stamp(MateSolveResult(
                        converged        = True,
                        residual         = rms_nat,
                        n_iter           = nat.n_iter,
                        solve_time_ms    = solve_ms,
                        residuals        = mate_residuals,
                        n_free_instances = len(free_insts),
                        n_constraints    = n_constraints,
                        warm_start       = (label == 'warm'),
                        start            = label,
                        gradient_backend = 'native-se3',
                        message          = _with_fallback_note('Converged via native C++20 SE(3) LM'),
                        cancelled        = False,
                    ))
            if requested_backend == 'native_se3':
                backend = 'se3'
    elif requested_backend == 'native_se3':
        backend = 'se3'

    # ── Build the gradient (JAX, analytic NumPy, or finite differences) ──
    # 'dense' reports 'scipy' until a JAX gradient actually compiles, which
    # is the label every existing caller checks. 'numpy' never tries JAX.
    # sparse/osqp keep the labels in _BACKENDS and do not build a dense
    # gradient at all.
    gradient_backend = _BACKENDS[backend]
    val_and_grad_fn = None
    if timings is not None:
        # Overwritten when a JIT actually runs. NumPy and the sparse
        # backends leave these at zero: there is no XLA program.
        timings['compile_s'] = 0.0
        timings['lowered_ops'] = 0

    compile_s = 0.0
    # GEAR / SCREW / LIMIT rows are not packed; their energy is added
    # to the packed objective below (``_with_mechanical_energy``).
    from kenforma.assembly.mechanical import is_mechanical
    from kenforma.assembly import MateType as _PathMateType
    has_curve_path = any(
        m.kind == _PathMateType.PATH and (
            getattr(getattr(m, 'entity_b', None), 'curve', None) is not None
            or (getattr(m, 'path_pitch_control', 'free') or 'free') == 'follow_tangent'
        )
        for m in mates
    )
    mech_mates = [m for m in mates if is_mechanical(m)]
    pack_mates = ([m for m in mates if not is_mechanical(m)]
                  if mech_mates else mates)
    if has_curve_path:
        # Curve-following PATH mates (polylines/arcs/splines or follow_tangent)
        # evaluate exact curve projections via _energy_np (scipy L-BFGS-B FD).
        val_and_grad_fn = None
    elif backend == 'numpy':
        from kenforma.assembly.batched_mates import (
            pack_assembly, make_numpy_objective,
        )
        pack = pack_assembly(
            free_insts, fixed_transforms, pack_mates, pad=False)
        val_and_grad_fn = make_numpy_objective(pack)
        if verbose:
            print("  Gradient: analytic NumPy")
    elif backend == 'se3':
        # Lie-group SE(3) tangent-space LM solver builds its own analytic
        # sparse Jacobian per cluster and never compiles a JAX graph.
        pass
    elif _jax_state()[0] and sparse_problem is None:
        try:
            import jax
            import jax.numpy as jnp

            # Float64 before any array this solve builds. The GUI and the
            # sketch solver already turn this on; a headless solve does
            # not, and the flag is then whatever the process did earlier.
            # Left off, the energy compiles in float32. A 30-part chain
            # whose base sits at 5 m then stops several micrometres off
            # and still reports converged, because acceptance is
            # ``rms < tol * 100``. Idempotent. The dtype is part of the
            # compile key, so it has to be chosen here rather than inherited.
            jax.config.update('jax_enable_x64', True)

            # On only for this warm-up. The context holds the compile
            # lock and restores the cache directory, the thresholds, and
            # the enable flag afterwards, including when the compile
            # raises, so a later sketch solve does not write into this
            # directory. Both graph branches compile inside the block, so
            # the batched energy and the unrolled one take the same root.
            # The helper never raises out of its setup.
            from kenforma.collab._cache import is_controlled
            with assembly_compilation_cache(
                jax,
                controlled=is_controlled(assembly.classification_level),
                energy_version=ASSEMBLY_ENERGY_VERSION,
            ):
                if graph == 'unrolled':
                    res_fn = _build_jax_residual_fn(
                        free_insts, fixed_transforms, pack_mates)

                    # E(x) = Σ r_i(x)². The residual closes over this mate
                    # list, so this jit is a different program every call.
                    def energy_jax(x):
                        r = res_fn(x)
                        return jnp.dot(r, r)

                    jax_val_grad = jax.jit(jax.value_and_grad(energy_jax))
                    t_compile = time.perf_counter()
                    # jnp.array of the NumPy pose is a second XLA executable
                    # (convert_element_type on JAX 0.10, stage on 0.11),
                    # even after jax_enable_x64 is on. An identity on this
                    # vector, not another mate graph. One solve_assembly
                    # therefore shows up as two compiles of
                    # backend_compile_and_load. The batched path does not
                    # do this. Kept here so the comparison graph still does.
                    _ = jax_val_grad(jnp.array(x_test))
                    compile_s = time.perf_counter() - t_compile
                    if timings is not None:
                        timings['compile_s'] = compile_s
                        from kenforma.assembly.batched_mates import (
                            hlo_instruction_count,
                        )
                        timings['lowered_ops'] = hlo_instruction_count(
                            jax_val_grad.lower(jnp.array(x_test)).compile().as_text())

                    def val_and_grad_fn(x_np, _fn=jax_val_grad):
                        val, grad = _fn(jnp.array(x_np))
                        return float(val), np.asarray(grad, dtype=np.float64)
                else:
                    from kenforma.assembly.batched_mates import (
                        pack_assembly, make_batched_objective,
                    )
                    pack = pack_assembly(
                        free_insts, fixed_transforms, pack_mates, pad=True)
                    val_and_grad_fn = make_batched_objective(pack)
                    # Warmup: traces and compiles for this bucket, or hits
                    # the specialization a previous assembly already paid for.
                    t_compile = time.perf_counter()
                    val_and_grad_fn(x_test)
                    compile_s = time.perf_counter() - t_compile
                    if timings is not None:
                        timings['compile_s'] = compile_s
                        from kenforma.assembly.batched_mates import (
                            batched_lowered_ops,
                        )
                        timings['lowered_ops'] = batched_lowered_ops(pack, x_test)
                    if verbose:
                        print(f"  Graph buckets: {pack.buckets}")
            gradient_backend = 'jax'
            if verbose:
                print(f"  Gradient: JAX autodiff ({_jax_state()[2]}, {graph})")
        except (ImportError, RuntimeError, TypeError, ValueError) as e:
            # ImportError: jax.numpy/jax.jit missing. RuntimeError: JIT
            # compile or device init failed. TypeError/ValueError: residual
            # function shape incompatible with JAX tracing. All fall back
            # to scipy finite-difference solver path.
            val_and_grad_fn = None
            if verbose:
                print(f"  JAX failed ({e}), falling back to scipy finite-diff")

    # Dense without JAX finite-diffs _energy_np. MIDPLANE's residual
    # uses current R but must not pull on rotation (stop_gradient);
    # FD of the forward value would still see d/dR and recreate the
    # K-1 tilt. Assemblies that have a MIDPLANE therefore use the
    # analytic numpy objective (dE/dR identically 0). Other mates
    # keep the scipy FD path so their poses stay bit-identical.
    if val_and_grad_fn is None and backend == 'dense' and not has_curve_path:
        from kenforma.assembly import MateType as _MateType
        if any(m.kind in (_MateType.MIDPLANE, _MateType.WIDTH,
                          _MateType.SYMMETRIC, _MateType.PATH)
               for m in mates):
            from kenforma.assembly.batched_mates import (
                pack_assembly, make_numpy_objective,
            )
            pack = pack_assembly(
                free_insts, fixed_transforms, pack_mates, pad=False)
            val_and_grad_fn = make_numpy_objective(pack)
    if mech_mates and val_and_grad_fn is not None:
        val_and_grad_fn = _with_mechanical_energy(
            val_and_grad_fn, mech_mates, free_insts, all_transforms)

    # ── Try each starting point ───────────────────────────────────────────────
    t_iterate = time.perf_counter()
    best_result  = None
    warm_used    = False
    # Cross-attempt cancellation flag. Set when should_cancel() returns
    # True during any attempt; checked after each attempt so we don't try
    # warm → cold → flip → nudged fallbacks after the user
    # already pressed Esc.
    was_cancelled = False

    t_minimize = time.perf_counter()
    for label, x0 in x_candidates:
        if verbose:
            r0  = _residuals(x0)
            rms0 = math.sqrt(float(np.dot(r0,r0))/n_constraints)
            print(f"  Trying {label} start  RMS={rms0:.3e}")

        history = []
        n_iter  = [0]
        # Per-attempt closure flag — bubbles up to was_cancelled below.
        cancelled = [False]

        def callback(xk):
            n_iter[0] += 1
            r   = _residuals(xk)
            rms = math.sqrt(float(np.dot(r,r))/n_constraints)
            history.append(rms)
            if verbose:
                print(f"    iter {n_iter[0]:4d}: rms={rms:.3e}")
            # Cancellation poll. The callback contract for scipy 1.11+ is
            # to return True to abort; older scipy ignores the return value
            # but still aborts because the next line of L-BFGS-B trips an
            # internal check. We guard the user callback to never propagate
            # an exception out of the optimizer — the worst case is the
            # solve runs to completion and reports cancelled=False.
            if should_cancel is not None:
                try:
                    if should_cancel():
                        cancelled[0] = True
                        return True
                except Exception:  # noqa: BLE001
                    # Cancellation callback should never break the solve.
                    # Wrap broadly because the callback is user-supplied.
                    pass
            return False

        se3_transforms_opt = None
        if backend == 'se3':
            from kenforma.assembly._se3_solver import minimize_se3
            opt = minimize_se3(
                x0, free_insts, all_transforms, mates,
                initial_transforms=(all_transforms if label == 'cold' else None),
                tol=tol, max_iter=max_iter, should_cancel=should_cancel,
            )
            n_iter[0]    = opt.nit
            cancelled[0] = opt.cancelled
            se3_transforms_opt = opt.transforms
        elif sparse_problem is not None:
            # The sparse backend counts its own iterations and polls
            # should_cancel itself: the dense callback above re-evaluates
            # every residual in Python once per step, which is the cost
            # this backend exists to remove.
            from kenforma.gpu.sparse_mate_solver import minimize_sparse
            opt = minimize_sparse(
                x0, sparse_problem, tol=tol, max_iter=max_iter,
                should_cancel=should_cancel, verbose=verbose,
                use_osqp=(backend == 'osqp'),
            )
            n_iter[0]    = opt.nit
            cancelled[0] = opt.cancelled
        elif val_and_grad_fn is not None:
            def scipy_obj(x_np, _fn=val_and_grad_fn):
                val, grad = _fn(x_np)
                return float(val), np.asarray(grad, dtype=np.float64)

            opt = minimize(
                fun=scipy_obj, x0=x0, jac=True, method='L-BFGS-B',
                callback=callback,
                options={'maxiter':max_iter,'ftol':tol**2,'gtol':tol},
            )
        else:
            opt = minimize(
                fun=_energy_np, x0=x0,
                args=(free_insts, all_transforms, mates),
                method='L-BFGS-B', callback=callback,
                options={'maxiter':max_iter,'ftol':tol**2,'gtol':tol},
            )

        x_sol  = opt.x
        r_fin  = _residuals(x_sol)
        rms    = math.sqrt(float(np.dot(r_fin,r_fin))/n_constraints)
        conv   = rms < tol * 100

        if verbose:
            print(f"  {label}: RMS={rms:.3e}  converged={conv}  iter={n_iter[0]}")

        if best_result is None or rms < best_result[0]:
            # The message travels with the attempt it came from. It used
            # to be read off `opt` after the loop — from whichever candidate
            # ran *last*, not the one whose solution is returned. Those
            # agree whenever the loop breaks on success, so the mismatch
            # only shows when no candidate converges and an earlier one had
            # the lower residual: the result then carried the last
            # attempt's message over the returned attempt's numbers. Adding
            # a later candidate below widens exactly that window.
            best_result = (rms, x_sol, conv, n_iter[0], history, label,
                           opt.message, se3_transforms_opt)

        if cancelled[0]:
            # User pressed Esc (or programmatic cancel). Don't try further
            # fallbacks; surface the best-so-far solution with cancelled=True.
            was_cancelled = True
            break

        if conv:
            warm_used = (label == 'warm')
            break   # good enough — don't try further fallbacks

    if timings is not None:
        timings['minimize_s'] = time.perf_counter() - t_minimize

    (rms_final, x_sol, converged, n_iters, history, label_used,
     message_used, best_se3_transforms) = best_result

    # HINGE energy is identically 0 on the feasible half-space, so
    # L-BFGS-B can walk through the touching boundary. Pull an apart
    # start back to first contact before poses are applied or cached.
    # No HINGE, a cancelled solve, or a non-converged attempt: skip.
    # Free PATH is not pulled to an end: any point of the closed
    # segment is a valid free solution, and snapping would unsatisfy
    # other mates while leaving converged=True.
    if converged and not was_cancelled:
        x_accepted = _pull_back_hinge_overshoot(
            x_cold, x_sol, free_insts, all_transforms, mates,
            _residuals, tol,
        )
        if mech_mates:
            x_accepted = _pull_back_limit_angle_overshoot(
                x_cold, x_accepted, free_insts, all_transforms, mates,
                _residuals, tol,
            )
        if x_accepted is not x_sol:
            x_sol = x_accepted
            best_se3_transforms = None
            r_acc = _residuals(x_sol)
            rms_final = math.sqrt(
                float(np.dot(r_acc, r_acc)) / n_constraints)
            converged = rms_final < tol * 100

    # ── Apply solution ────────────────────────────────────────────────────────
    # Unconverged: apply the best attempt only if it clearly beats
    # the input RMS (Andrew 2026-11-15; margin 1e-9 relative so a
    # ~1e-18 floating-point 'win' does not rotate a rigid sub).
    # Always keep converged=False and report the applied pose's
    # residual. Never an origin snap — identity is not a candidate.
    # Cache matches the applied pose: write the attempt we kept,
    # skip the write when the input poses stay.
    apply = was_cancelled or converged or (
        rms_final < rms_in * (1.0 - 1e-9))
    if apply:
        for i, inst in enumerate(free_insts):
            if best_se3_transforms is not None and inst.name in best_se3_transforms:
                inst.transform = best_se3_transforms[inst.name]
            else:
                inst.transform = _unpack_pose(x_sol[i*6 : i*6+6])
            inst._pose_solved = True
        if not was_cancelled:
            _GLOBAL_CACHE.set(assembly, x_sol)
    else:
        rms_final = rms_in
        label_used = 'cold'

    # Per-mate residuals (post-solve)
    mate_residuals = {}
    for idx, mc in enumerate(mates):
        name = mc.name or f'mate_{idx}'
        mate_residuals[name] = mc.residual()

    iterate_s = time.perf_counter() - t_iterate
    solve_ms = (time.perf_counter() - t_start) * 1000
    _remember_solve_split(
        backend=backend,
        gradient_backend=gradient_backend,
        compile_s=compile_s,
        iterate_s=iterate_s,
        graph=graph,
    )

    if verbose:
        print(f"  Final RMS={rms_final:.3e}  time={solve_ms:.1f}ms  "
              f"warm={warm_used}  backend={gradient_backend}")

    return _stamp(MateSolveResult(
        converged        = converged,
        residual         = rms_final,
        n_iter           = n_iters,
        solve_time_ms    = solve_ms,
        residuals        = mate_residuals,
        n_free_instances = len(free_insts),
        n_constraints    = n_constraints,
        warm_start       = warm_used,
        start            = label_used,
        gradient_backend = gradient_backend,
        message          = _with_fallback_note(
            'cancelled by user' if was_cancelled else message_used),
        cancelled        = was_cancelled,
    ))
