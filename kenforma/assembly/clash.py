"""
kenforma.assembly.clash
=======================
Volume interference between two placed ``PartInstance`` solids.

What this is
------------
A pairwise query: do these two instances occupy overlapping volume?
``clash(a, b)`` answers for one pair; ``Assembly.clashes()`` walks every
pair. The result is a :class:`Clash` or nothing — names, and the B-rep
distance we already had to compute. There is no clash volume, no
highlight solid, and no mate residual.

What this is not
----------------
* A boolean. ``BRepAlgoAPI_Common`` / ``Fuse`` / ``Cut`` are not
  called here. Authored ``Part.union`` / ``difference`` /
  ``intersection`` build on the feature-tree path; this query
  does not.
* An AABB test. ``Part.bbox_si`` says it is not collision detection,
  and two L-shaped parts can share a box without sharing material.
* Contact. Face-to-face mates sit at distance zero and are *supposed*
  to. A point strictly inside both solids is a clash; a point on the
  shared face is not.
* A solver. Instance transforms are read, not written.

How it decides
--------------
Each instance's part is evaluated to a B-rep (``FeatureEvaluator``,
millimetres, same solid the STEP writer and assembly drawings use)
and moved by the instance's 4×4 (translation scaled m → mm, same
convention as ``drawing.view.assembly``). Then:

1. OCC ``Bnd_Box`` — if the boxes miss, the pair is clear.
2. A lower bound on the boundary distance. Face boxes first. When
   those still overlap, (r, z) shells about an axis both solids
   actually share. A shell is used only when it contains the face:
   an exactly shared cylinder or cone, or the face's own bounding
   box. A near-parallel tilt is not snapped onto that axis. The
   bound is never reported as the distance. The pair is skipped
   only when the bound clears the contact band and every shell of
   each solid is ``OUT`` of the other. The mass centroid is not
   part of that decision. One sample comes from every shell,
   including a void shell and a shell with no vertex (a sphere or
   a torus, sampled at a face's UV mid-parameter). A compound is
   walked solid by solid.
3. ``BRepExtrema_DistShapeShape`` — the minimum boundary distance.
4. If that distance is greater than the contact band, the boundaries
   do not meet. Each shell is then entirely inside the other solid's
   material or entirely outside it. The pair interferes if and only
   if at least one shell of A is classified in B, or at least one
   shell of B is classified in A. ``ON`` and ``UNKNOWN`` count as
   in, so a classifier that will not answer still reports. A tube
   around a shaft, a part in a cavity, or a liner in a casing is
   clear. A contained interference is a volume overlap and reports
   distance 0, the same as every other volume hit, not the boundary
   gap.
5. If the distance is at or under the band, the boundaries touch
   *or* cross. A small
   grid in the overlapping AABB, plus both centroids, is classified
   against both solids. A vertex of a solid is ``ON`` that solid, so
   the same inside test never counts it. When the grid finds nothing,
   each vertex is a candidate: ``ON`` its own solid counts as inside,
   and ``IN`` or ``ON`` the other solid is what makes the candidate.
   It is a hit only when its depth in the other solid is past the
   contact band. ``ON`` is depth 0, so a vertex on the other face is
   not a clash. Vertices catch a corner buried in the other solid
   when that depth clears the band. Vertices ``IN`` or ``ON`` the
   other solid then seed samples: a point on each edge they bound,
   then, only when no edge sample is strictly inside the other
   solid's box, a point on each adjacent face. Samples strictly
   inside that box are tried deepest box margin first, at most
   three edge and three face samples, and one that is ``IN`` with
   boundary depth past the band is a hit. This catches a buried
   edge, slab or pressed pin whose vertices sit at depth 0, with
   the probe off. When that finds nothing, the
   faces named by that same distance query — a vertex or an edge
   expanded to the faces it bounds — are intersected with
   ``IntTools_FaceFace`` (not a boolean). If those faces do not
   produce a point inside both solids, face pairs whose boxes meet
   are intersected too, up to a logged cap. At the middle of each
   crossing curve a point offset along both face normals, on both
   sides, is classified. The offset is half the contact band, or
   twice the looser tolerance on the two faces — the face itself
   or an edge or vertex of it — when that is larger. A point
   strictly ``IN`` both, and not a graze of the shell, is a clash.
   Depth is the distance to a compound of the solid's shells, so a
   point inside a cylinder is a real depth. Distance to the solid
   itself is 0 there. Flush contact produces no such point.
   Classification is ``BRepClass3d`` only. The thin probe runs
   inside :func:`clash_placed_solids`, which the pool worker calls
   with the probe on, under that worker's per-pair time cap. A
   part build and an assembly build do not call it.
   ``report_clashes`` leaves the probe on unless the caller passes
   ``thin=False``. The viewport does not call ``report_clashes``.

Honesty
-------
On faces finer than the probe offset, the zero-distance probe
reports a real volume overlap down to 1e-4 mm
(``_MIN_INTERFERENCE_MM``), the same width as the contact band.
Inside that band a perpendicular overlap of 1e-5 mm and of
4e-5 mm is not reported, and 9e-5 mm is. Traced on OCC 7.9.0,
both argument orders, pre-check on and off, that pair is clear
through 4.95e-5 mm and a clash from 5e-5 mm. The step is the
probe offset, with no margin under it, so 5e-5 mm is not a pin.
On paper the offset plus half a depth step is near 7.5e-5 mm.
The classifier accepts the first sample, which sits on the offset,
so the traced step at 5.00e-5 mm is the floor that fires. The
named depth constant does not raise that floor: it equals half
the probe offset, and the offset never goes below that.
A face, edge, or vertex tolerance looser than that offset raises
the floor. The 5×5×5 grid still runs first. Contact faces are tried
before the box walk; a box walk longer than ``_MAX_BOX_PAIRS``,
or more crossings than ``_PROBE_POINTS``, is logged and the rest
are not classified, so a sliver past that cap can still be missed.
A missing boundary distance raises :class:`NoBoundaryDistance`.
It is not an infinite clearance. pythonocc-core is required;
without it the query raises :class:`ClashUnavailableError`
rather than guessing from boxes.
"""

from __future__ import annotations

import logging
import math
import os
import time
import weakref
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

_LOG = logging.getLogger('kenforma.assembly.clash')

if TYPE_CHECKING:
    from kenforma.assembly import Assembly, PartInstance


#: Classifier tolerance, millimetres. Same value
#: ``drawing.binding.solid_probe`` hands OCC; the sample points, not
#: this number, are what separate interior from contact.
_CLASSIFIER_TOL_MM = 1e-7

#: An overlap-box axis shorter than this (mm) is treated as a contact
#: plane, not a volume. Well above OCC's 1e-7 modelling precision and
#: well below any feature anyone machines.
_DEGENERATE_MM = 1e-4

#: Samples along each axis of a non-degenerate overlap box, inclusive.
#: 5³ = 125 classifier pairs; cheap next to evaluating the solid.
_GRID = 5

#: Thinnest overlap the crossing probe claims to report, millimetres.
#: The contact band. A sliver thinner than this can put every offset
#: past its far side. Pinned by the interference-fit test.
_MIN_INTERFERENCE_MM = _DEGENERATE_MM

#: Eccentric pressed pins (#4556 follow-up): cylindrical faces whose
#: axes are within about 8 degrees of parallel, sampled at these
#: fractions of the shared axial span. The span ends sit in the other
#: part's end faces, where a wall point is ON, so they are not used.
_COAXIAL_DOT = 0.99
_ECCENTRIC_HEIGHTS = (0.1, 0.5, 0.9)

#: How far off a crossing to sample, millimetres. Half the minimum
#: thickness, so the point sits inside a sliver of that thickness
#: and past a thinner one.
_PROBE_OFFSET_MM = 0.5 * _MIN_INTERFERENCE_MM

#: Half the probe offset. ``_sample_scales`` takes ``0.5 * scale``,
#: and ``scale`` is at least ``_PROBE_OFFSET_MM``, so this value
#: never raises the depth floor. It stays so a reader can see the
#: nominal number the ``max`` used to name.
_MIN_DEPTH_MM = 0.5 * _PROBE_OFFSET_MM

#: Crossing points classified per pair once the grid has missed.
#: Curves whose normals are not opposed are first, so a real wedge
#: is not stuck behind a run of flush contact. Past this cap the
#: extra curves repeat a mate, and classifying them is what makes
#: a manifold expensive. A longer list is logged, not dropped quietly.
_PROBE_POINTS = 12

#: Face pairs walked after the contact faces miss. The contact
#: query can name only a flush mate and leave a closed sliver
#: unvisited; this is how far the box walk goes after that. A
#: longer list is logged.
_MAX_BOX_PAIRS = 32

#: Outward normals whose dot is at or below this are ranked as a
#: mate or a tangent. A crossing, which can hide a sliver, sorts
#: ahead of them. About 2.6° off anti-parallel.
_OPPOSED_NORMAL_DOT = -0.999

#: Parameter span of an intersection curve treated as a single point.
_CURVE_POINT_SPAN = 1e-12

#: Unit-normal length below which the surface normal is unusable.
_NORMAL_LENGTH_MIN = 1e-12

#: Linear tolerance, millimetres, passed to ``BRepLProp_SLProps``.
_SURFACE_PROP_TOL_MM = 1e-6

#: Decimal places when deduplicating crossing points. 1e-5 mm,
#: five times below the nominal probe offset.
_CURVE_DEDUP_DECIMALS = 5

#: Second sample along the same normal offset, millimetres.
#: The coefficient used to be 1, which steps 1 mm off each face
#: and leaves a 0.2 mm plate. 0.05 mm stays inside that plate and
#: is deep enough that a wedge past 120° — where the first sample's
#: depth is ``offset * (1 + cos φ)`` — still clears the depth gate
#: out to about 177°. Also clamped to the overlap box.
_OPEN_STEP_MM = 0.05

#: Probe offset is at least this many face-tolerances off the
#: surface. Booleans and imported shapes often carry 1e-5 to 1e-3 mm
#: tolerances; a sample inside that band is not an interior point.
_TOLERANCE_PROBE_FACTOR = 2.0


#: Test-only. When True, extrema and the coarse probe follow main's
#: clash path: the two-shape constructor for the distance query,
#: single-threaded extrema, today's point order, and no overlap-box
#: filter. The thin probe's depth query uses main's
#: constructor-plus-``Perform()``.
_MAIN_CLASH_PATH = False

#: Test-only. When False, :func:`find_clashes` walks every pair
#: (main's loop) so a same-session check can pin that the broad
#: phase does not drop a hit. Production stays True.
_BROAD_PHASE = True

#: In-process extrema multithreading. ``clash_placed_solids`` writes
#: this for the duration of one pair so ``_boundary_extrema`` can keep
#: the ``(solid_a, solid_b)`` call shape the existing tests patch.
#: Concurrent in-process callers can interleave this global; MT==ST
#: so that race only affects speed, not the clash result. Not redesigned.
_EXTREMA_MULTITHREAD = False

#: Labels the record-only outcome hook may append. One per return
#: from :func:`clash_placed_solids`.
OUTCOME_AABB = 'aabb'
OUTCOME_PROVEN = 'proven'
OUTCOME_GAP = 'gap'
OUTCOME_SHELL = 'shell'
OUTCOME_CONTACT = 'contact'
OUTCOME_CLASH = 'clash'

#: A void or non-finite local box. Always a SAP candidate; never a
#: point and never ``None`` (``None`` means "no solid").
_UNBOUNDED_BOX = (
    -math.inf, -math.inf, -math.inf, math.inf, math.inf, math.inf,
)

#: Deterministic clash work for one process. Test-only counters:
#: module-global and unlocked. ``exact_pairs`` is how many pairs
#: entered :func:`clash_placed_solids` (the exact-interference path).
#: A sweep-and-prune broad phase keeps that well below C(n, 2).
#: ``extrema`` is ``BRepExtrema_DistShapeShape`` queries.
#: ``*_s`` keys are ``perf_counter`` phase spans, not cProfile.
_COUNT_KEYS = ('exact_pairs', 'extrema', 'broad_pairs')
_PHASE_KEYS = (
    'precheck_s',
    'extrema_s',
    'grid_s',
    'vertex_s',
    'probe_s',
    'shell_contained_s',
    'placement_s',
)
_WORK: dict[str, int | float] = {
    'exact_pairs': 0,
    'extrema': 0,
    'broad_pairs': 0,
    'pool_fallbacks': 0,
    'precheck_s': 0.0,
    'extrema_s': 0.0,
    'grid_s': 0.0,
    'vertex_s': 0.0,
    'probe_s': 0.0,
    'shell_contained_s': 0.0,
    'placement_s': 0.0,
}

#: Survivor pairs below this stay in-process. A spawn pool re-imports
#: OCC in each worker; serial is cheaper on the shipped assemblies
#: and the N=40 distinct pin (see the PR body B3 table). pythonocc
#: holds the GIL, so threads do not help — workers are processes.
_POOL_MIN_PAIRS = 500

#: ``True`` after the pool-unavailable fallback has logged once.
_POOL_FALLBACK_LOGGED = False

#: Non-empty instance count at which ``find_clashes`` automatically
#: routes AABB pre-filtering through O(N) ``spatial_hash_broadphase``.
_SPATIAL_HASH_THRESHOLD = 16

#: Name of the broadphase backend used by the most recent ``find_clashes`` call.
_LAST_BROADPHASE_METHOD: str = 'sap'

#: Deduplicated Part evaluation cache telemetry from the most recent ``find_clashes`` call.
_LAST_EVAL_CACHE_STATS = None


def last_broadphase_method() -> str:
    """Return the broadphase backend used by the most recent ``find_clashes`` call."""
    return _LAST_BROADPHASE_METHOD


def last_eval_cache_stats():
    """Return ``EvalCacheStats`` from the most recent ``find_clashes`` call, or ``None``."""
    return _LAST_EVAL_CACHE_STATS


def last_clash_work() -> dict[str, int | float]:
    """A copy of the clash work counters since the last reset.

    Counts: ``exact_pairs``, ``extrema`` (one ``BRepExtrema`` per
    exact-path pair that reached the distance query), ``broad_pairs``,
    ``pool_fallbacks`` (how many times this process dropped to the
    serial exact path). Phase spans, seconds of ``time.perf_counter``:
    ``precheck_s``, ``extrema_s``, ``grid_s``, ``vertex_s``,
    ``probe_s``, ``shell_contained_s``, ``placement_s``. Under the
    spawn pool those ``*_s`` values are summed worker CPU time and
    may overlap on the wall clock (the sum can exceed the parent
    elapsed). A fallback snapshots ``_WORK``, restores it with
    ``clear`` then ``update``, then recounts serially so a partial
    pool merge is not added twice. At large N the leftover cost is
    those exact-path survivors, not the pair walk.
    """
    return dict(_WORK)


def reset_clash_work() -> None:
    """Zero the clash work counters. Tests call this first."""
    for key in _COUNT_KEYS:
        _WORK[key] = 0
    _WORK['pool_fallbacks'] = 0
    for key in _PHASE_KEYS:
        _WORK[key] = 0.0


def _merge_work(other: dict) -> None:
    """Add a worker's :func:`last_clash_work` copy into this process."""
    for key in _COUNT_KEYS:
        _WORK[key] = int(_WORK[key]) + int(other.get(key, 0))
    for key in _PHASE_KEYS:
        _WORK[key] = float(_WORK[key]) + float(other.get(key, 0.0))


@contextmanager
def _span(key: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        _WORK[key] = float(_WORK[key]) + (time.perf_counter() - started)


@contextmanager
def main_clash_path():
    """Restore main's clash-path constructors for a same-session check.

    Test-only. The two-shape constructor for the distance query,
    single-threaded extrema, the pre-change point order, and no
    overlap-box filter. Also restores main's constructor-plus-
    ``Perform()`` depth query. The oracle is **this checkout's**
    exact path over every pair, not a byte replay of a historical
    main tree.
    """
    global _MAIN_CLASH_PATH
    previous = _MAIN_CLASH_PATH
    _MAIN_CLASH_PATH = True
    try:
        yield
    finally:
        _MAIN_CLASH_PATH = previous


@contextmanager
def all_pairs_clash_path():
    """Walk every instance pair. Test-only, same-session identity.

    The oracle is this checkout's exact path over all pairs (no
    broad-phase cull), not a byte replay of a historical main tree.
    Pair hits and outcome labels compare against that walk.
    """
    global _BROAD_PHASE
    previous = _BROAD_PHASE
    _BROAD_PHASE = False
    try:
        yield
    finally:
        _BROAD_PHASE = previous


class ClashUnavailableError(RuntimeError):
    """Raised when pythonocc-core is not installed."""


class NoBoundaryDistance(RuntimeError):
    """``BRepExtrema`` returned no distance. That is not a clearance."""


@dataclass(frozen=True)
class Clash:
    """Two instances that occupy overlapping volume.

    ``a`` and ``b`` are instance names, sorted, so the same pair is
    spelled the same way from either call order. ``distance_si`` is
    0 for every reported volume hit. That includes one solid whose
    material contains the other without the boundaries meeting. A
    positive boundary gap is not itself a clash: a tube around a
    shaft stays clear.
    """

    a: str
    b: str
    distance_si: float

    def __repr__(self) -> str:
        return (
            f'Clash({self.a!r}, {self.b!r}, '
            f'distance_si={self.distance_si:.6g})'
        )


def clash(a: 'PartInstance', b: 'PartInstance', *,
          precheck: bool = True, thin: bool = True) -> Optional[Clash]:
    """Volume interference between two placed instances, or ``None``.

    See the module docstring for what counts and what does not.
    ``a is b`` is a ``ValueError``. An instance with no ``Part`` is
    a ``ValueError`` — there is no solid to classify. Missing OCC
    is :class:`ClashUnavailableError`.

    ``precheck=False`` skips the face-box bound and always runs
    ``BRepExtrema`` on the whole solids. The reported pair does not
    change.     ``KENFORMA_CLASH_PRECHECK=0`` forces that distance query
    here as well as in :func:`find_clashes` and
    :func:`clash_placed_solids`. ``Assembly.clashes()`` and
    ``report_clashes`` come through :func:`find_clashes`.

    A missing boundary distance raises :class:`NoBoundaryDistance`.
    ``Assembly.clashes()`` calls :func:`find_clashes`, so that call
    can raise it too.

    ``thin=False`` skips the face-crossing probe. ``report_clashes``
    leaves the probe on unless the caller passes ``thin=False``.
    The viewport does not call ``report_clashes``. The pool worker
    calls :func:`clash_placed_solids` with the probe left on.
    """
    if a is b:
        raise ValueError(
            'clash(a, b) compares two instances; '
            f'{a.name!r} was passed as both.'
        )
    _require_part(a)
    _require_part(b)
    if not _occ_available():
        raise ClashUnavailableError(
            'pythonocc-core is required for assembly clash.\n'
            'Install with: conda install -c conda-forge pythonocc-core'
        )
    return _clash_pair(a, b, local_solids={}, precheck=precheck, thin=thin)


def find_clashes(assembly: 'Assembly', *,
                 precheck: bool = True, thin: bool = True,
                 multithread: bool = True,
                 outcomes=None,
                 broadphase: str = 'auto') -> list[Clash]:
    """Every interfering pair among instances that have a ``Part``.

    Instances whose part failed to resolve are skipped, the same way
    an assembly drawing skips them: the runner already recorded that
    failure, and refusing the whole query because one of N parts is
    missing tells you less than the pairs that can be classified.

    Fewer than two classifiable instances is an empty list and does
    not require OCC. Past that, missing OCC raises
    :class:`ClashUnavailableError`.

    ``KENFORMA_CLASH_PRECHECK=0`` forces ``precheck=False`` for this
    call. ``Assembly.clashes()`` and ``report_clashes`` both come
    through here, so the switch turns the bound off for them too.

    An instance with no ``Part`` is skipped. The pool does not do
    that: a document that inserted a part and got no ``Part`` ends
    unavailable, because an empty pair list would read as "no volume
    overlap". This function still skips, because the caller already
    has the runner's load error.

    A pair whose boundary distance is missing raises
    :class:`NoBoundaryDistance`. ``Assembly.clashes()`` calls this
    function, so that call can raise it too.

    ``thin=False`` skips the face-crossing probe. ``report_clashes``
    comes through here and leaves the probe on unless the caller
    passes ``thin=False``. A direct ``find_clashes`` call leaves it
    on. The pool worker does not come through here: it calls
    :func:`clash_placed_solids` with the probe on.

    ``multithread`` defaults True. In-process extrema may then call
    ``SetMultiThread(True)``. :func:`clash_placed_solids` defaults
    the same keyword off, so a pool worker stays single-threaded.
    :meth:`Assembly.clashes` passes this keyword through.

    ``outcomes`` defaults off (``None``). Pass a list to record one
    ``(name_a, name_b, label)`` per pair return from
    :func:`clash_placed_solids`. Labels are aabb / proven / gap /
    shell / contact / clash. ``aabb`` is the existing exact-path
    box-miss label (it predates the broad phase); a sweep-and-prune
    cull reuses it. Pairs the sweep-and-prune rejects are recorded
    as aabb without entering the exact path. The hook does not
    change the result.

    A cached per-instance AABB plus sweep-and-prune skips pairs
    whose boxes miss. The eight-corner box is conservative: it
    never drops a pair whose solids can share volume. Outcome
    labels can shift (``gap`` → ``aabb``) when a pair is culled
    before the exact path; the hit list does not.

    Production (``outcomes is None``) routes enough survivor pairs
    through a spawn process pool. pythonocc holds the GIL, so
    threads do not help — workers are processes. Result order is
    the same ``(a, b)`` sort as the serial walk. The record-only
    hook, :func:`all_pairs_clash_path`, and :func:`main_clash_path`
    stay in-process so label order, the restored main constructors,
    and monkeypatches keep one process.     ``ProcessPoolExecutor``
    spawns lazily, so ``BrokenProcessPool`` and ``OSError`` can
    come from ``pool.map`` as well as construction; a BRep write
    failure is the same path. A worker ``OSError`` (or
    ``BrokenProcessPool``) is retried on the serial exact path.
    A pair ``RuntimeError`` from clash maths is not. Each
    fallback logs once, restores ``_WORK``, increments
    ``pool_fallbacks``, and disables the pool for the rest of
    the process so later calls skip the BRep scratch write.
    A script with no ``if __name__ == "__main__"`` guard re-runs
    its top level in every spawn worker and is the usual
    ``BrokenProcessPool``. Uncontrolled scratch is
    ``~/.kenforma/clash-jobs`` (or ``KENFORMA_CLASH_WORK_ROOT``),
    never the system temp dir; a controlled document with no
    cache root stays serial.
    """
    from kenforma.assembly.subassembly import iter_world_leaves

    instances = [
        inst for inst in iter_world_leaves(assembly, include_suppressed=False)
        if inst.part is not None
        and not bool(getattr(inst, 'suppressed', False))
    ]
    if len(instances) < 2:
        return []
    if not _occ_available():
        raise ClashUnavailableError(
            'pythonocc-core is required for assembly clash.\n'
            'Install with: conda install -c conda-forge pythonocc-core'
        )

    precheck = _precheck_requested(precheck)
    from kenforma.assembly._part_eval_cache import PartEvalCache
    local_solids = PartEvalCache()
    # One query cache. ``main_clash_path`` still owns the exact-path
    # constructor / point order, not the pair walk.
    cache = _PrecheckCache()
    found: list[Clash] = []
    if _BROAD_PHASE:
        boxes = [
            cache.instance_aabb(inst, local_solids) for inst in instances
        ]
        candidates = _broadphase_candidate_pairs(boxes, method=broadphase)
        _WORK['broad_pairs'] += len(candidates)
        if outcomes is None:
            found.extend(_run_survivor_pairs(
                instances, candidates, local_solids, cache,
                precheck=precheck, thin=thin, multithread=multithread,
                classification=lambda: getattr(
                    assembly, 'classification_level', None),
            ))
        else:
            # Interleave in i<j order so the record-only hook matches
            # the all-pairs sequence. A pair with a None box (no
            # solid) is skipped, same as main: no aabb row.
            surviving = set(candidates)
            n = len(instances)
            for i in range(n):
                for j in range(i + 1, n):
                    if boxes[i] is None or boxes[j] is None:
                        continue
                    if (i, j) not in surviving:
                        _record_outcome(
                            outcomes, instances[i].name, instances[j].name,
                            OUTCOME_AABB,
                        )
                        continue
                    hit = _clash_pair(
                        instances[i], instances[j], local_solids,
                        precheck=precheck, cache=cache, thin=thin,
                        multithread=multithread, outcomes=outcomes,
                    )
                    if hit is not None:
                        found.append(hit)
    else:
        for i, inst_a in enumerate(instances):
            for inst_b in instances[i + 1:]:
                hit = _clash_pair(
                    inst_a, inst_b, local_solids,
                    precheck=precheck, cache=cache, thin=thin,
                    multithread=multithread, outcomes=outcomes,
                )
                if hit is not None:
                    found.append(hit)
    global _LAST_EVAL_CACHE_STATS
    _LAST_EVAL_CACHE_STATS = local_solids.stats()
    found.sort(key=lambda c: (c.a, c.b))
    return found


def _precheck_requested(requested: bool) -> bool:
    """False when ``KENFORMA_CLASH_PRECHECK`` is ``0``."""
    if os.environ.get('KENFORMA_CLASH_PRECHECK') == '0':
        return False
    return bool(requested)


# ── Internals ────────────────────────────────────────────────────────────────


def _occ_available() -> bool:
    try:
        import OCC.Core.TopoDS  # noqa: F401
        return True
    except ImportError:
        return False


def _require_part(inst: 'PartInstance') -> None:
    if inst.part is None:
        raise ValueError(
            f"clash() needs a Part on each instance; "
            f"{inst.name!r} has none."
        )


# Stable pre-check keys. The worker binds a B-rep path. ``id(shape)``
# is not one: freeing the wrapper lets CPython reuse the address, and
# a later solid would then read the freed solid's face boxes.
_BOUND_PRECHECK_KEYS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_BOUND_PRECHECK_HELD: list[tuple[object, object]] = []


def bind_precheck_key(shape, key) -> None:
    """Key this shape's pre-check entries by ``key``, not ``id(shape)``.

    ``key`` is the B-rep path in the worker. A shape that cannot take
    a weak reference is held until :func:`clear_precheck_bindings`, and
    the lookup still matches the object itself.
    """
    try:
        _BOUND_PRECHECK_KEYS[shape] = key
    except TypeError:
        _BOUND_PRECHECK_HELD.append((shape, key))


def clear_precheck_bindings() -> None:
    """Drop path bindings. Called when the worker clears its shape cache."""
    _BOUND_PRECHECK_KEYS.clear()
    _BOUND_PRECHECK_HELD.clear()


def _precheck_key(shape):
    """The pre-check cache key for ``shape``.

    A bound path wins. Otherwise the key is ``id(shape)``, which is
    only safe while that wrapper stays alive for the whole query.
    """
    try:
        bound = _BOUND_PRECHECK_KEYS.get(shape)
    except TypeError:
        bound = None
    if bound is None:
        for held, key in reversed(_BOUND_PRECHECK_HELD):
            if held is shape:
                bound = key
                break
    if bound is not None:
        return ('key', bound)
    return ('id', id(shape))


class _PrecheckCache:
    """Placed solids, face boxes, and classifiers for one query.

    Shape entries use :func:`_precheck_key`. A bound path stays valid
    when the Python wrapper is freed. An unbound ``id(shape)`` does not.
    """

    def __init__(self):
        self.placed: dict[int, object] = {}
        self.faces: dict = {}
        self.boxes: dict = {}
        self.classifiers: dict = {}
        self.boundary: dict = {}
        self.axes: dict = {}
        self.shells: dict = {}
        self.centroids: dict = {}
        self.local_aabb: dict = {}
        self.world_aabb: dict[int, object] = {}
        self.solid_aabb: dict = {}
        self.samples: dict = {}
        self.incident: dict = {}

    def world_solid(self, inst, local_solids):
        key = id(inst)
        if key not in self.placed:
            self.placed[key] = _placed_solid(inst, local_solids)
        return self.placed[key]

    def instance_aabb(self, inst, local_solids):
        """World AABB of ``inst`` from the cached local box + pose.

        The eight-corner image uses the same ``gp_Trsf`` as
        :func:`_placed_solid`. It is conservative under rotation
        (it may be larger than the OCC box of the placed solid)
        and never drops a pair whose solids can share volume. A
        miss skips the exact path; the exact path runs only when
        the boxes meet. A void or non-finite local box is
        unbounded, not a point and not ``None``.
        """
        key = id(inst)
        if key not in self.world_aabb:
            local = _local_solid(inst, local_solids)
            if local is None:
                self.world_aabb[key] = None
            else:
                lkey = _precheck_key(local)
                if lkey not in self.local_aabb:
                    self.local_aabb[lkey] = _local_aabb_box(local)
                self.world_aabb[key] = _aabb_transform(
                    self.local_aabb[lkey], _transform_mm(inst.transform),
                )
        return self.world_aabb[key]

    def unclipped_samples(self, shape):
        """Edge and face mid-points of ``shape``, computed once.

        Clip and the ON-vertex incident filter are applied by the
        caller. The points are unclipped so one solid can serve every
        pair it appears in.
        """
        key = _precheck_key(shape)
        if key not in self.samples:
            self.samples[key] = tuple(_edge_face_samples_mm(shape))
        return self.samples[key]

    def ancestor_maps(self, shape):
        """VERTEX→EDGE, VERTEX→FACE, EDGE→FACE maps, once per solid."""
        key = _precheck_key(shape)
        if key not in self.incident:
            from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
            from OCC.Core.TopExp import topexp
            from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

            v2e = TopTools_IndexedDataMapOfShapeListOfShape()
            v2f = TopTools_IndexedDataMapOfShapeListOfShape()
            e2f = TopTools_IndexedDataMapOfShapeListOfShape()
            topexp.MapShapesAndAncestors(
                shape, TopAbs_VERTEX, TopAbs_EDGE, v2e)
            topexp.MapShapesAndAncestors(
                shape, TopAbs_VERTEX, TopAbs_FACE, v2f)
            topexp.MapShapesAndAncestors(
                shape, TopAbs_EDGE, TopAbs_FACE, e2f)
            self.incident[key] = (v2e, v2f, e2f)
        return self.incident[key]

    def solid_box(self, shape):
        """Cached ``_bnd(shape)`` for a solid already in place."""
        key = _precheck_key(shape)
        if key not in self.solid_aabb:
            self.solid_aabb[key] = _bnd(shape)
        return self.solid_aabb[key]

    def face_boxes(self, shape):
        key = _precheck_key(shape)
        if key not in self.faces:
            self.faces[key] = _faces(shape)
            self.boxes[key] = [_bnd(face) for face in self.faces[key]]
        return self.boxes[key]

    def classifier(self, shape):
        """One classifier per solid in ``shape``.

        A compound is not classified as its first solid only. An
        empty entry means that solid would not build a classifier,
        which the caller treats as ``UNKNOWN``.
        """
        key = _precheck_key(shape)
        if key not in self.classifiers:
            self.classifiers[key] = _classifiers(shape)
        return self.classifiers[key]

    def shell_points(self, shape):
        """One sample point from each shell of each solid.

        ``None`` when the shape has no shell, or when any shell has
        neither a vertex nor a face that yields a point. A missing
        sample is not proof that the shell lies outside.
        """
        key = _precheck_key(shape)
        if key not in self.boundary:
            self.boundary[key] = _shell_points(shape)
        return self.boundary[key]

    def face_list(self, shape):
        self.face_boxes(shape)
        return self.faces[_precheck_key(shape)]

    def part_axes(self, shape):
        key = _precheck_key(shape)
        if key not in self.axes:
            self.axes[key] = _part_axes(self.face_list(shape))
        return self.axes[key]

    def shells_for(self, shape, axis, axis_key):
        key = (_precheck_key(shape), axis_key)
        if key not in self.shells:
            from kenforma.assembly.clash_bounds import face_shell
            self.shells[key] = [
                face_shell(face, axis) for face in self.face_list(shape)
            ]
        return self.shells[key]

    def centroid(self, shape):
        """Mass centroid, keyed by :func:`_precheck_key`.

        ``id(shape)`` is not the key. A worker that frees a wrapper
        and builds another at the same address must not read the
        previous centroid.
        """
        key = _precheck_key(shape)
        if key not in self.centroids:
            self.centroids[key] = _centroid_mm(shape)
        return self.centroids[key]


def _proven_clear(solid_a, solid_b, cache) -> bool:
    """True only when this pair cannot share volume.

    The boundary gap is a lower bound. It counts only when every
    shell of each solid is ``OUT`` of the other. That is the same
    rule :func:`_shell_contained` applies once the real distance is
    past the contact band: ``IN``, ``ON``, and ``UNKNOWN`` are not
    clear. The mass centroid is not consulted. The distance itself
    always comes from ``BRepExtrema`` when this returns false.
    """
    if cache is None:
        cache = _PrecheckCache()
    gap = _face_box_gap(cache, solid_a, solid_b)
    if gap <= _DEGENERATE_MM:
        gap = _shared_axis_gap(cache, solid_a, solid_b)
    if gap <= _DEGENERATE_MM:
        return False
    return _boundaries_out(cache, solid_a, solid_b)


def _face_box_gap(cache, solid_a, solid_b) -> float:
    boxes_a = cache.face_boxes(solid_a)
    boxes_b = cache.face_boxes(solid_b)
    if not boxes_a or not boxes_b:
        return 0.0
    best = float('inf')
    for box_a in boxes_a:
        for box_b in boxes_b:
            gap = _box_gap(box_a, box_b)
            if gap < best:
                best = gap
                if best <= _DEGENERATE_MM:
                    return best
    return best


def _box_gap(a, b) -> float:
    """Euclidean gap between two axis-aligned boxes. 0 if they meet."""
    import math
    dx = max(0.0, a[0] - b[3], b[0] - a[3])
    dy = max(0.0, a[1] - b[4], b[1] - a[4])
    dz = max(0.0, a[2] - b[5], b[2] - a[5])
    return math.hypot(dx, dy, dz)


def _shared_axis_gap(cache, solid_a, solid_b) -> float:
    """Best proven (r, z) gap about an axis both solids use.

    Zero when they share no axis, or when some face pair is not
    separated. A positive result is a lower bound on the boundary
    distance, not the distance itself.
    """
    from kenforma.assembly.clash_bounds import shell_gap

    by_a = {
        key: (axis, score)
        for axis, key, score in cache.part_axes(solid_a)
    }
    by_b = {
        key: (axis, score)
        for axis, key, score in cache.part_axes(solid_b)
    }
    shared = []
    for key, (axis, score_a) in by_a.items():
        other = by_b.get(key)
        if other is None:
            continue
        shared.append((min(score_a, other[1]), axis, key))
    shared.sort(key=lambda item: item[0], reverse=True)
    best = 0.0
    boxes_a = cache.face_boxes(solid_a)
    boxes_b = cache.face_boxes(solid_b)
    for _rank, axis, key in shared:
        shells_a = cache.shells_for(solid_a, axis, key)
        shells_b = cache.shells_for(solid_b, axis, key)
        gap = float('inf')
        for i, shell_a in enumerate(shells_a):
            for j, shell_b in enumerate(shells_b):
                pair = max(
                    shell_gap(shell_a, shell_b),
                    _box_gap(boxes_a[i], boxes_b[j]),
                )
                if pair < gap:
                    gap = pair
                    if gap <= _DEGENERATE_MM:
                        break
            if gap <= _DEGENERATE_MM:
                break
        if gap > best:
            best = gap
            if best > _DEGENERATE_MM:
                return best
    return best


def _part_axes(face_list):
    """Distinct cylinder and cone axes, largest surface first.

    Each entry is ``(axis, key, score)``. The score is the radius
    times the axial span of the face that contributed it, so a main
    bore outranks a cross-hole. The score stored is that face's
    score, not a later loop value.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder

    from kenforma.assembly.clash_bounds import canonical_axis

    scored = []
    for face in face_list:
        surf = BRepAdaptor_Surface(face)
        kind = surf.GetType()
        if kind == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            _u0, _u1, v0, v1 = breptools.UVBounds(face)
            score = float(cyl.Radius()) * abs(v1 - v0)
            origin = (
                cyl.Location().X(), cyl.Location().Y(), cyl.Location().Z(),
            )
            direction = (
                cyl.Axis().Direction().X(),
                cyl.Axis().Direction().Y(),
                cyl.Axis().Direction().Z(),
            )
        elif kind == GeomAbs_Cone:
            cone = surf.Cone()
            _u0, _u1, v0, v1 = breptools.UVBounds(face)
            score = max(float(cone.RefRadius()), 1.0) * abs(v1 - v0)
            origin = (
                cone.Location().X(), cone.Location().Y(),
                cone.Location().Z(),
            )
            direction = (
                cone.Axis().Direction().X(),
                cone.Axis().Direction().Y(),
                cone.Axis().Direction().Z(),
            )
        else:
            continue
        scored.append((score, origin, direction))
    scored.sort(reverse=True)
    out = []
    seen = set()
    for score, origin, direction in scored:
        axis, key = canonical_axis(origin, direction)
        if key in seen:
            continue
        seen.add(key)
        out.append((axis, key, score))
    return out


def _boundaries_out(cache, solid_a, solid_b) -> bool:
    """True when every shell of each solid is ``OUT`` of the other.

    One sample per shell, the same helper :func:`_shell_contained`
    uses. A void shell listed first is still classified. ``IN``,
    ``ON``, and ``UNKNOWN`` are not a proof of clearance. A shell
    that cannot be sampled is not a proof either.
    """
    from OCC.Core.TopAbs import TopAbs_OUT

    points_a = cache.shell_points(solid_a)
    points_b = cache.shell_points(solid_b)
    if not points_a or not points_b:
        return False
    for point in points_a:
        if _classify_state(cache, solid_b, point, _DEGENERATE_MM) != TopAbs_OUT:
            return False
    for point in points_b:
        if _classify_state(cache, solid_a, point, _DEGENERATE_MM) != TopAbs_OUT:
            return False
    return True


def _classify_state(cache, shape, point, tol=_CLASSIFIER_TOL_MM):
    """The most-inside state of ``point`` against every solid in ``shape``.

    ``IN`` beats ``ON`` beats ``UNKNOWN`` beats ``OUT``. A compound
    is not answered by its first solid alone. ``_classifiers`` drops
    a solid that will not build a classifier. An empty list is
    ``UNKNOWN``.
    """
    from OCC.Core.TopAbs import (
        TopAbs_IN, TopAbs_ON, TopAbs_OUT, TopAbs_UNKNOWN,
    )
    from OCC.Core.gp import gp_Pnt

    clfs = cache.classifier(shape)
    if not clfs:
        return TopAbs_UNKNOWN
    rank = {
        TopAbs_OUT: 0,
        TopAbs_UNKNOWN: 1,
        TopAbs_ON: 2,
        TopAbs_IN: 3,
    }
    best = TopAbs_OUT
    pnt = gp_Pnt(float(point[0]), float(point[1]), float(point[2]))
    for clf in clfs:
        clf.Perform(pnt, float(tol))
        state = clf.State()
        if rank.get(state, 1) >= rank.get(best, 0):
            best = state
        if best == TopAbs_IN:
            return TopAbs_IN
    return best


def _faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    out = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        out.append(topods.Face(walk.Current()))
        walk.Next()
    return out


def _clash_worker_count() -> int:
    """``KENFORMA_CLASH_WORKERS``, else ``min(4, cpu_count - 2)``.

    Under pytest-xdist (``PYTEST_XDIST_WORKER`` set) the default is
    one worker so ``-n 8`` does not also spawn a 4-way clash pool.
    An explicit ``KENFORMA_CLASH_WORKERS`` still wins (tests force
    the pool that way).
    """
    raw = os.environ.get('KENFORMA_CLASH_WORKERS')
    if raw is not None and str(raw).strip() != '':
        try:
            return max(1, int(raw))
        except (TypeError, ValueError):
            pass
    if os.environ.get('PYTEST_XDIST_WORKER'):
        return 1
    n = os.cpu_count() or 1
    return max(1, min(4, int(n) - 2))


class _PoolStartError(Exception):
    """Run-dir creation or process-pool start failed. Serial fallback."""


def _resolve_classification(classification):
    if callable(classification):
        return classification()
    return classification


def _log_pool_fallback_once(reason: str = '') -> None:
    """One warning when the pool cannot start; then the serial exact path."""
    global _POOL_FALLBACK_LOGGED
    _WORK['pool_fallbacks'] = int(_WORK.get('pool_fallbacks', 0)) + 1
    if _POOL_FALLBACK_LOGGED:
        return
    _POOL_FALLBACK_LOGGED = True
    extra = f' ({reason})' if reason else ''
    _LOG.warning(
        'Clash process pool unavailable%s; using the serial exact path. '
        'ProcessPoolExecutor spawns lazily, so BrokenProcessPool and '
        'OSError can come from pool.map, not only construction. A '
        'worker OSError is retried serially. A script without '
        'if __name__ == "__main__" re-runs its top level in every '
        'spawn worker. Scratch-dir OSError, a world-accessible run '
        'dir, a BRep write failure, and BrokenProcessPool at start '
        'or map all land here once; later calls skip the scratch write.'
        % extra
    )


def _can_use_survivor_pool(n_candidates, classification) -> bool:
    """Whether production survivors go through the spawn pool."""
    if _MAIN_CLASH_PATH or _POOL_FALLBACK_LOGGED:
        return False
    if _clash_worker_count() < 2:
        return False
    if n_candidates < _POOL_MIN_PAIRS:
        return False
    try:
        from kenforma.tools.clash_subprocess import work_base
        work_base(_resolve_classification(classification))
    except Exception as exc:
        from kenforma.tools.clash_subprocess import ControlledRootError
        if isinstance(exc, ControlledRootError):
            return False
        raise
    return True


def _run_survivor_pairs(
    instances, candidates, local_solids, cache, *,
    precheck, thin, multithread, classification=None,
) -> list[Clash]:
    """Exact-path survivors: serial, or a spawn pool when it pays.

    :func:`main_clash_path` is always serial (workers start with
    that flag off). Run-dir ``OSError`` / world-accessible mode
    (Linux only; Windows NTFS 0o777 readback is skipped) / a BRep write failure /
    ``BrokenProcessPool`` or ``OSError`` at construction or
    ``pool.map`` log once, restore ``_WORK`` from the pre-pool
    snapshot (``clear`` then ``update``), increment
    ``pool_fallbacks``, and return the identical serial answer.
    A worker ``OSError`` is retried serially; a pair
    ``RuntimeError`` from clash maths is not. After the first
    fallback the pool is disabled for the process, so later
    calls skip the BRep scratch write. A user script without
    ``if __name__ == "__main__"`` re-runs its top level in every
    spawn worker before ``BrokenProcessPool``; this fallback is
    the recovery, not a substitute for the guard.
    """
    args = (instances, candidates, local_solids, cache)
    kwargs = dict(precheck=precheck, thin=thin, multithread=multithread)
    if not _can_use_survivor_pool(len(candidates), classification):
        return _serial_survivor_pairs(*args, **kwargs)
    snap = dict(_WORK)
    try:
        return _pool_survivor_pairs(
            *args, precheck=precheck, thin=thin,
            workers=_clash_worker_count(),
            classification=_resolve_classification(classification),
        )
    except (_PoolStartError, BrokenProcessPool, OSError) as exc:
        _WORK.clear()
        _WORK.update(snap)
        _log_pool_fallback_once(str(exc))
        return _serial_survivor_pairs(*args, **kwargs)


def _serial_survivor_pairs(
    instances, candidates, local_solids, cache, *,
    precheck, thin, multithread,
) -> list[Clash]:
    found = []
    for i, j in candidates:
        hit = _clash_pair(
            instances[i], instances[j], local_solids,
            precheck=precheck, cache=cache, thin=thin,
            multithread=multithread,
        )
        if hit is not None:
            found.append(hit)
    return found


def _write_shape(shape, path: str) -> None:
    from OCC.Core.BRepTools import breptools

    if not breptools.Write(shape, path):
        raise RuntimeError(f'BRep write failed: {path}')


def _read_shape(path: str):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopoDS import TopoDS_Shape

    shape = TopoDS_Shape()
    if not breptools.Read(shape, path, BRep_Builder()) or shape.IsNull():
        raise RuntimeError(f'BRep read failed: {path}')
    return shape


_WORKER_SHAPES: dict[str, object] = {}


def _cached_worker_shape(path: str):
    shape = _WORKER_SHAPES.get(path)
    if shape is None:
        shape = _read_shape(path)
        _WORKER_SHAPES[path] = shape
    return shape


_WORKER_CACHE: _PrecheckCache | None = None


def _worker_precheck_cache() -> _PrecheckCache:
    """One ``_PrecheckCache`` per spawn worker (not per pair)."""
    global _WORKER_CACHE
    if _WORKER_CACHE is None:
        _WORKER_CACHE = _PrecheckCache()
    return _WORKER_CACHE


def _survivor_job(job: tuple) -> dict:
    """One pair in a spawn worker. Clash payload plus that worker's work."""
    die = os.environ.get('_KENFORMA_CLASH_WORKER_EXIT')
    if die:
        os._exit(int(die))
    path_a, path_b, name_a, name_b, precheck, thin = job
    reset_clash_work()
    hit = clash_placed_solids(
        _cached_worker_shape(path_a), _cached_worker_shape(path_b),
        name_a, name_b,
        precheck=precheck, honor_env=False, thin=thin,
        multithread=False,
        cache=_worker_precheck_cache(),
    )
    payload = None
    if hit is not None:
        payload = {'a': hit.a, 'b': hit.b, 'distance_si': hit.distance_si}
    return {'clash': payload, 'work': last_clash_work()}


def _pool_survivor_pairs(
    instances, candidates, local_solids, cache, *,
    precheck, thin, workers, classification=None,
) -> list[Clash]:
    """Write placed solids once; run survivors in a spawn process pool.

    Pool workers stay single-threaded (same as the GUI clash pool).
    ``ProcessPoolExecutor.map`` returns in job order, then
    :func:`find_clashes` sorts by ``(a, b)``. Scratch is
    :func:`kenforma.tools.clash_subprocess.make_run_dir` (never the
    system temp dir). Only instances that a candidate pair names
    are placed and written.
    """
    import shutil
    from concurrent.futures import ProcessPoolExecutor
    from kenforma.tools.clash_subprocess import (
        enable_frozen_workers,
        make_run_dir,
    )

    needed: set[int] = set()
    for i, j in candidates:
        needed.add(i)
        needed.add(j)
    solids: dict[int, object] = {}
    for idx in needed:
        with _span('placement_s'):
            solids[idx] = cache.world_solid(instances[idx], local_solids)
    enable_frozen_workers()
    try:
        workdir = str(make_run_dir(classification))
    except (OSError, RuntimeError, ValueError) as exc:
        raise _PoolStartError(exc) from exc
    try:
        paths: dict[int, str] = {}
        try:
            for idx in sorted(needed):
                if solids[idx] is None:
                    continue
                path = os.path.join(workdir, f'{idx}.brep')
                _write_shape(solids[idx], path)
                paths[idx] = path
        except (OSError, RuntimeError) as exc:
            raise _PoolStartError(exc) from exc
        jobs = []
        for i, j in candidates:
            if i not in paths or j not in paths:
                continue
            jobs.append((
                paths[i], paths[j],
                instances[i].name, instances[j].name,
                bool(precheck), bool(thin),
            ))
        if not jobs:
            return []
        n = min(int(workers), len(jobs))
        import multiprocessing
        ctx = multiprocessing.get_context('spawn')
        chunk = max(1, len(jobs) // (n * 8))
        found: list[Clash] = []
        try:
            pool = ProcessPoolExecutor(max_workers=n, mp_context=ctx)
        except (OSError, BrokenProcessPool) as exc:
            raise _PoolStartError(exc) from exc
        try:
            with pool:
                for rec in pool.map(_survivor_job, jobs, chunksize=chunk):
                    _merge_work(rec['work'])
                    payload = rec['clash']
                    if payload is not None:
                        found.append(Clash(
                            a=payload['a'], b=payload['b'],
                            distance_si=payload['distance_si'],
                        ))
        except (BrokenProcessPool, OSError) as exc:
            raise _PoolStartError(exc) from exc
        return found
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _clash_pair(
    inst_a: 'PartInstance',
    inst_b: 'PartInstance',
    local_solids: dict,
    *,
    precheck: bool = True,
    cache: Optional['_PrecheckCache'] = None,
    thin: bool = True,
    multithread: bool = True,
    outcomes=None,
) -> Optional[Clash]:
    if cache is None:
        cache = _PrecheckCache()
        with _span('placement_s'):
            solid_a = _placed_solid(inst_a, local_solids)
            solid_b = _placed_solid(inst_b, local_solids)
    else:
        with _span('placement_s'):
            solid_a = cache.world_solid(inst_a, local_solids)
            solid_b = cache.world_solid(inst_b, local_solids)
    if solid_a is None or solid_b is None:
        return None
    return clash_placed_solids(
        solid_a, solid_b, inst_a.name, inst_b.name,
        precheck=precheck, cache=cache, thin=thin,
        multithread=multithread, outcomes=outcomes,
    )


def clash_placed_solids(
    solid_a, solid_b, name_a: str, name_b: str, *,
    precheck: bool = True,
    cache: Optional['_PrecheckCache'] = None,
    honor_env: bool = True,
    thin: bool = True,
    multithread: bool = False,
    outcomes=None,
) -> Optional[Clash]:
    """Volume interference of two solids that are already in place.

    :func:`_clash_pair` calls this after it moves each instance.
    The subprocess worker calls this on the solids it read back, so
    the pre-check, the shell rule, and the thin probe do not have a
    second copy. The worker leaves ``thin`` on. Pair messages do not
    carry the flag. The probe then runs under the worker's per-pair
    time cap. ``report_clashes`` leaves the probe on as well, unless
    the caller passes ``thin=False``. The boundary-vertex pass in
    :func:`_coarse_overlap` runs on this path: the worker calls this
    function with the probe left on.

    ``KENFORMA_CLASH_PRECHECK=0`` forces the distance query even
    when ``precheck`` is true. The worker passes ``honor_env=False``
    and the parent's already-resolved ``precheck``: a warm worker
    must not re-read the environment it inherited at spawn.

    ``multithread`` defaults False. The worker stays single-threaded.
    The in-process path passes True from :func:`find_clashes`
    (default True) via :meth:`Assembly.clashes`.

    ``outcomes`` defaults off. Pass a list to append
    ``(name_a, name_b, label)`` for this return. The names are the
    pair as given. Labels are aabb / proven / gap / shell / contact
    / clash. Recording does not change the result.

    A missing boundary distance raises :class:`NoBoundaryDistance`.
    The in-process query lets that propagate. The worker reports the
    pair unchecked. It is not a clearance.
    """
    global _EXTREMA_MULTITHREAD

    if honor_env:
        precheck = _precheck_requested(precheck)
    if cache is None:
        cache = _PrecheckCache()

    previous_mt = _EXTREMA_MULTITHREAD
    _EXTREMA_MULTITHREAD = bool(multithread) and not _MAIN_CLASH_PATH
    _WORK['exact_pairs'] += 1
    try:
        with _span('precheck_s'):
            box_a = cache.solid_box(solid_a)
            box_b = cache.solid_box(solid_b)
            overlap = _overlap(box_a, box_b)
            proven = (
                overlap is not None
                and precheck
                and _proven_clear(solid_a, solid_b, cache)
            )
        if overlap is None:
            _record_outcome(outcomes, name_a, name_b, OUTCOME_AABB)
            return None

        if proven:
            _record_outcome(outcomes, name_a, name_b, OUTCOME_PROVEN)
            return None

        with _span('extrema_s'):
            distance_mm, extrema = _boundary_extrema(solid_a, solid_b)
        # A sliver above zero is still "boundaries meet or cross" —
        # DistShapeShape on interpenetrating boxes is not always exactly 0.
        # Only a gap bigger than the contact band is the shell test.
        # Narrower than that keeps the IN/IN sample, which separates
        # flush contact from a real crossing.
        if distance_mm > _DEGENERATE_MM:
            with _span('shell_contained_s'):
                contained = _shell_contained(
                    solid_a, solid_b, cache, name_a=name_a, name_b=name_b,
                )
            if contained:
                _record_outcome(outcomes, name_a, name_b, OUTCOME_SHELL)
                return _named_clash(name_a, name_b, 0.0)
            _record_outcome(outcomes, name_a, name_b, OUTCOME_GAP)
            return None

        if _volume_overlap(
            solid_a, solid_b, overlap, extrema, thin=thin, cache=cache,
        ):
            _record_outcome(outcomes, name_a, name_b, OUTCOME_CLASH)
            return _named_clash(name_a, name_b, 0.0)
        _record_outcome(outcomes, name_a, name_b, OUTCOME_CONTACT)
        return None
    finally:
        _EXTREMA_MULTITHREAD = previous_mt


def _record_outcome(outcomes, name_a, name_b, label) -> None:
    """Append ``(name_a, name_b, label)`` when the hook is on."""
    if outcomes is None:
        return
    outcomes.append((str(name_a), str(name_b), label))


def _named_clash(name_a: str, name_b: str, distance_mm: float) -> Clash:
    names = sorted((str(name_a), str(name_b)))
    return Clash(a=names[0], b=names[1], distance_si=distance_mm / 1000.0)


def _result(inst_a: 'PartInstance', inst_b: 'PartInstance',
            distance_mm: float) -> Clash:
    return _named_clash(inst_a.name, inst_b.name, distance_mm)


def _local_solid(inst: 'PartInstance', local_solids):
    """The instance's evaluated solid in the part-local frame, or None.

    Same reuse key as :func:`_placed_solid`. The transform is not
    applied; callers that need a world solid copy it themselves.
    """
    from kenforma.assembly._part_eval_cache import PartEvalCache

    if isinstance(local_solids, PartEvalCache):
        return local_solids.get_local_solid(inst)

    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.brep_cache import brep_reuse_key, install, memo_enabled
    from kenforma.part.active import has_active_solid

    install()
    part = inst.part
    key = None
    if memo_enabled():
        hashed = brep_reuse_key(part)
        if hashed is not None:
            key = ('hash', hashed)
    if key is None:
        key = ('id', id(part))
    if key not in local_solids:
        if not has_active_solid(part):
            local_solids[key] = None
        else:
            _compound, shapes = FeatureEvaluator(part).evaluate()
            if not shapes:
                raise ValueError(
                    f"instance {inst.name!r} evaluated to no solid "
                    f"(part {getattr(part, 'name', '?')!r}); "
                    f"there is nothing to clash-check."
                )
            local_solids[key] = shapes[0]
    return local_solids[key]


def _placed_solid(inst: 'PartInstance', local_solids: dict):
    """The instance's evaluated solid, moved to its world pose (mm).

    A part with no active solid (the bar is on a sketch, or every
    solid-producing feature is suppressed) is ``None``. The caller
    treats that pair as no clash. A part that should have had a
    solid and evaluated to nothing still raises.

    The local solid is reused by ``brep_reuse_key``, not by ``id(part)``.
    That key is the geometry hash plus the rollback index and the
    sorted suppressed-feature names, so two
    inserts share a TopoDS shape only when those agree. Reuse is the
    wrapper ``install`` puts in front of ``FeatureEvaluator.evaluate``;
    this call site does not edit that method or its feature loop. The
    transform is applied to a copy (``BRepBuilderAPI_Transform``
    copy=True); the shared solid stays in the part's local frame. A
    part with no hash is evaluated on its own, as before.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

    solid = _local_solid(inst, local_solids)
    if solid is None:
        return None

    xform = BRepBuilderAPI_Transform(
        solid, _gp_trsf(_transform_mm(inst.transform)), True,
    )
    return xform.Shape()


def _transform_mm(transform) -> list:
    """Instance 4×4 with its translation converted to millimetres.

    Rotation is dimensionless and passes through. FeatureEvaluator
    solids are millimetres; ``PartInstance.transform`` is SI metres.
    The same scale as ``drawing.view.assembly.transform_in_mm``.
    """
    return [
        [float(transform[r][0]), float(transform[r][1]),
         float(transform[r][2]),
         float(transform[r][3]) * 1000.0 if r < 3 else float(transform[r][3])]
        for r in range(4)
    ]


def _gp_trsf(transform_mm):
    from OCC.Core.gp import gp_Trsf

    trsf = gp_Trsf()
    m = transform_mm
    trsf.SetValues(
        m[0][0], m[0][1], m[0][2], m[0][3],
        m[1][0], m[1][1], m[1][2], m[1][3],
        m[2][0], m[2][1], m[2][2], m[2][3],
    )
    return trsf


def _bnd(shape) -> tuple[float, float, float, float, float, float]:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    if box.IsVoid():
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return box.Get()


def _box_is_finite(box) -> bool:
    return box is not None and all(math.isfinite(v) for v in box)


def _local_aabb_box(shape):
    """OCC box of a part-local solid. Void / non-finite → unbounded.

    ``useTriangulation=False`` so the eight-corner image is not a
    mesh-fat box that could disagree with the placed solid.
    """
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box, False)
    if box.IsVoid():
        return _UNBOUNDED_BOX
    vals = box.Get()
    if not _box_is_finite(vals):
        return _UNBOUNDED_BOX
    return vals


def _aabb_transform(box, transform_mm):
    """World AABB of a local ``(xmin…zmax)`` under the placed ``gp_Trsf``.

    Eight corners, then min/max, using the same ``gp_Trsf`` as
    :func:`_placed_solid` (``SetValues`` may uniform-scale or
    orthogonalize). Never ``None``: a void or non-finite box is
    unbounded so the pair stays a candidate. Conservative when the
    linear block rotates: a miss never drops a pair whose solids
    can share volume. A reflected or scaled pose still uses
    ``gp_Trsf.SetValues``, so the box contains the placed corners.
    The containment pin is the ``occ``-marked transform test, not
    a pure-Python walk.
    """
    if not _box_is_finite(box):
        return _UNBOUNDED_BOX
    t = _gp_trsf(transform_mm)
    x0, y0, z0, x1, y1, z1 = box
    wx, wy, wz = [], [], []
    for x in (x0, x1):
        for y in (y0, y1):
            for z in (z0, z1):
                wx.append(
                    t.Value(1, 1) * x + t.Value(1, 2) * y
                    + t.Value(1, 3) * z + t.Value(1, 4)
                )
                wy.append(
                    t.Value(2, 1) * x + t.Value(2, 2) * y
                    + t.Value(2, 3) * z + t.Value(2, 4)
                )
                wz.append(
                    t.Value(3, 1) * x + t.Value(3, 2) * y
                    + t.Value(3, 3) * z + t.Value(3, 4)
                )
    result = (min(wx), min(wy), min(wz), max(wx), max(wy), max(wz))
    if not _box_is_finite(result):
        return _UNBOUNDED_BOX
    return result


def _broadphase_candidate_pairs(
    boxes,
    *,
    method: str = 'auto',
) -> list[tuple[int, int]]:
    """Select and run AABB broadphase pre-filtering (O(N) spatial hash or SAP).

    Routes to :func:`kenforma.assembly.spatial_hash_broadphase.spatial_hash_broadphase`
    when ``method == 'spatial_hash'`` or when ``method == 'auto'`` and the number
    of bounded instances reaches :data:`_SPATIAL_HASH_THRESHOLD`. If any bounding
    box spans more than 64 grid cells (pathological giant enclosure), falls back
    to :func:`sweep_and_prune_broadphase` so zero overlapping pairs are dropped.
    """
    global _LAST_BROADPHASE_METHOD
    mode = str(method).strip().lower()
    if mode not in ('auto', 'spatial_hash', 'sap', 'gpu_aabb'):
        raise ValueError(
            f"Unknown broadphase method {method!r}; expected 'auto', 'spatial_hash', 'sap', or 'gpu_aabb'"
        )
    valid_items = [(i, box) for i, box in enumerate(boxes) if box is not None]
    if len(valid_items) < 2:
        _LAST_BROADPHASE_METHOD = 'gpu_aabb' if mode == 'gpu_aabb' else 'sap'
        return []

    if mode == 'gpu_aabb':
        from kenforma.assembly._part_eval_cache import gpu_aabb_overlap_pairs

        pairs, _backend = gpu_aabb_overlap_pairs(boxes, tolerance_mm=0.0, use_gpu=True)
        _LAST_BROADPHASE_METHOD = 'gpu_aabb'
        return pairs

    use_spatial = (mode == 'spatial_hash') or (
        mode == 'auto' and len(valid_items) >= _SPATIAL_HASH_THRESHOLD
    )
    if not use_spatial:
        _LAST_BROADPHASE_METHOD = 'sap'
        return _sweep_and_prune_pairs(boxes)

    import numpy as np
    from kenforma.assembly.spatial_hash_broadphase import (
        spatial_hash_broadphase,
        sweep_and_prune_broadphase,
    )

    idx_map = [i for i, _ in valid_items]
    aabb_min = np.array(
        [[b[0], b[1], b[2]] for _, b in valid_items], dtype=np.float32
    )
    aabb_max = np.array(
        [[b[3], b[4], b[5]] for _, b in valid_items], dtype=np.float32
    )
    extents = np.maximum(aabb_max - aabb_min, 1e-6)
    med = float(np.median(np.max(extents, axis=1)))
    cs = max(med * 2.0, 1e-3)
    c_min = np.floor(aabb_min / cs).astype(np.int64)
    c_max = np.floor(aabb_max / cs).astype(np.int64)
    spans = c_max - c_min + 1
    has_giant = bool(np.any(np.prod(spans, axis=1) > 64))

    if has_giant:
        if len(valid_items) <= 2048:
            from kenforma.assembly._part_eval_cache import gpu_aabb_overlap_pairs

            pairs, _backend = gpu_aabb_overlap_pairs(boxes, tolerance_mm=0.0, use_gpu=True)
            _LAST_BROADPHASE_METHOD = 'gpu_aabb'
            return pairs
        bp_res = sweep_and_prune_broadphase(aabb_min, aabb_max, tolerance_mm=0.0)
        _LAST_BROADPHASE_METHOD = 'sweep_and_prune'
    else:
        bp_res = spatial_hash_broadphase(
            aabb_min, aabb_max, cell_size=cs, tolerance_mm=0.0
        )
        _LAST_BROADPHASE_METHOD = 'spatial_hash'

    pairs = sorted(
        (idx_map[int(row[0])], idx_map[int(row[1])])
        if idx_map[int(row[0])] < idx_map[int(row[1])]
        else (idx_map[int(row[1])], idx_map[int(row[0])])
        for row in bp_res.pairs
    )
    return pairs


def _sweep_and_prune_pairs(boxes):
    """``(i, j)`` index pairs, ``i < j``, whose AABBs overlap.

    Sort on xmin, then sweep. A pair whose boxes miss on X is never
    tested; Y/Z still go through :func:`_overlap` so flush contact
    (a degenerate overlap box) stays a candidate, same as the
    all-pairs walk. ``None`` boxes (no solid) are skipped.
    """
    items = [(i, box) for i, box in enumerate(boxes) if box is not None]
    items.sort(key=lambda item: item[1][0])
    pairs = []
    active: list[tuple[int, tuple]] = []
    for i, box in items:
        xmin = box[0]
        active = [(j, other) for j, other in active if other[3] >= xmin]
        for j, other in active:
            if _overlap(box, other) is not None:
                lo, hi = (i, j) if i < j else (j, i)
                pairs.append((lo, hi))
        active.append((i, box))
    pairs.sort()
    return pairs


def _overlap(a, b):
    """Axis-aligned overlap of two ``(xmin, ymin, zmin, xmax, ymax, zmax)``.

    ``None`` when they miss. A flush contact produces a box with at
    least one axis at or below :data:`_DEGENERATE_MM`. The caller
    still receives that box: a nested solid whose boundaries meet
    the band is sampled for a shared interior point, and a flat box
    produces no grid point. The mass centroid is not a rule.
    """
    lo = (max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]))
    hi = (min(a[3], b[3]), min(a[4], b[4]), min(a[5], b[5]))
    if lo[0] > hi[0] or lo[1] > hi[1] or lo[2] > hi[2]:
        return None
    return lo + hi


def _boundary_distance_mm(solid_a, solid_b) -> float:
    """Minimum boundary distance, millimetres.

    The extrema object is what :func:`_thin_overlap` reads for
    support faces. Callers that need both use :func:`_boundary_extrema`
    so the query is not run twice. A missing solution raises
    :class:`NoBoundaryDistance`. This never returns infinity.
    """
    distance_mm, _extrema = _boundary_extrema(solid_a, solid_b)
    return distance_mm


def _distance_mm_from_extrema(extrema) -> float:
    """The boundary distance, or :class:`NoBoundaryDistance`.

    No solution is not a clearance. Two solids can cross and still
    leave every sampled shell outside the other, so a missing
    distance must not take the shell test. The worker reports that
    pair unchecked. The in-process query raises.
    """
    if not extrema.IsDone() or extrema.NbSolution() == 0:
        raise NoBoundaryDistance(
            'BRepExtrema produced no boundary distance'
        )
    return max(0.0, float(extrema.Value()))


def _boundary_extrema(solid_a, solid_b):
    """``(distance_mm, extrema)``.

    A missing solution raises :class:`NoBoundaryDistance` through
    :func:`_distance_mm_from_extrema`. Returning infinity would send
    the pair to the shell test, which can call a crossing clear.

    The head path is the empty constructor, ``SetMultiThread``,
    ``LoadS1`` / ``LoadS2``, then one ``Perform()``. ``SetMultiThread``
    after the computing constructor does nothing. The test-only
    :func:`main_clash_path` switch restores main's two-shape
    constructor (which already calls ``Perform``), single-threaded.
    """
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    if _MAIN_CLASH_PATH:
        # Main's path: the two-shape constructor already calls Perform.
        # A second call computes the same distance again.
        extrema = BRepExtrema_DistShapeShape(solid_a, solid_b)
    else:
        extrema = BRepExtrema_DistShapeShape()
        extrema.SetMultiThread(bool(_EXTREMA_MULTITHREAD))
        extrema.LoadS1(solid_a)
        extrema.LoadS2(solid_b)
        extrema.Perform()
    _WORK['extrema'] += 1
    return _distance_mm_from_extrema(extrema), extrema


def _shell_contained(solid_a, solid_b, cache=None, *,
                     name_a: str = 'A', name_b: str = 'B') -> bool:
    """True when any shell of either solid lies in the other's material.

    The minimum boundary distance is already past the contact band,
    so each shell is entirely in or entirely out. ``ON`` and
    ``UNKNOWN`` count as in. A shell that cannot be sampled counts
    as in too: a missing point is not a clearance. The mass centroid
    is not used. Every ``IN`` shell is logged so a reviewer can tell
    a real containment from a nesting that only looked buried.
    """
    if cache is None:
        cache = _PrecheckCache()
    points_a = cache.shell_points(solid_a)
    points_b = cache.shell_points(solid_b)
    if not points_a or not points_b:
        _log_shell(name_a, name_b, 'A', 0, 'UNKNOWN')
        return True
    contained = False
    for index, point in enumerate(points_a):
        state = _state_name(
            _classify_state(cache, solid_b, point, _DEGENERATE_MM))
        _log_shell(name_a, name_b, 'A', index, state)
        if state != 'OUT':
            contained = True
    for index, point in enumerate(points_b):
        state = _state_name(
            _classify_state(cache, solid_a, point, _DEGENERATE_MM))
        _log_shell(name_a, name_b, 'B', index, state)
        if state != 'OUT':
            contained = True
    return contained


def _log_shell(name_a, name_b, side, index, state) -> None:
    line = (
        f'clash_shell pair={name_a} x {name_b} '
        f'side={side} index={index} state={state}'
    )
    _LOG.info(line)
    if state != 'OUT':
        _LOG.info('clash_shell_in %s', line)


def _state_name(state) -> str:
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_OUT

    if state == TopAbs_IN:
        return 'IN'
    if state == TopAbs_ON:
        return 'ON'
    if state == TopAbs_OUT:
        return 'OUT'
    return 'UNKNOWN'


def _centroid_mm(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    try:
        brepgprop.VolumeProperties(solid, props)
    except Exception:                       # noqa: BLE001 — OCC raise variety
        return None
    if props.Mass() <= 0.0:
        return None
    c = props.CentreOfMass()
    return (c.X(), c.Y(), c.Z())


def _volume_overlap(solid_a, solid_b, overlap, extrema=None, *,
                    thin: bool = True, cache=None) -> bool:
    """A point strictly inside both solids, or False.

    Contact produces no such point. The overlap box's interior grid
    catches the common crossing. A vertex is ``ON`` its own solid, so
    the grid never counts it, and the short-circuiting ``and`` never
    counts a lone solid's vertex as interior to both. A vertex of one
    compound member can sit IN another member of the same compound,
    and that sample is still classified. When the grid misses, a
    vertex that is ``IN`` or ``ON`` the other solid is a candidate,
    and it is a hit only when its depth there is past the contact
    band. Vertices catch a corner buried in the other solid that way.
    The two centroids catch a complete containment that also happens
    to touch (distance already 0). When none of those land in the
    overlap, face-face crossings are probed. Every solid in a
    compound is classified, not only the first. ``extrema`` is the
    distance query already run for this pair.
    """
    # Shell compounds are rebuilt per pair. Each entry holds the
    # solid, so a freed shape's id cannot answer with the previous
    # boundary. Clearing still drops those references at the next pair.
    _shell_compound.cache.clear()
    if cache is not None and not _MAIN_CLASH_PATH:
        clf_a = cache.classifier(solid_a)
        clf_b = cache.classifier(solid_b)
    else:
        clf_a = _classifiers(solid_a)
        clf_b = _classifiers(solid_b)
    if not clf_a or not clf_b:
        return False
    if _coarse_overlap(solid_a, solid_b, overlap, clf_a, clf_b, cache):
        return True
    if not thin:
        return False
    with _span('probe_s'):
        return _thin_overlap(
            solid_a, solid_b, clf_a, clf_b, overlap, extrema, cache=cache,
        )


def _coarse_overlap(solid_a, solid_b, overlap, clf_a, clf_b, cache=None) -> bool:
    """Grid, vertices, and centroids only.

    This is the pass a thin plate between the grid planes misses.
    The crossing probe runs only after it returns False, so a mate
    the grid already understood does not pay for face intersections.
    Vertices catch a corner buried in the other solid: a vertex is
    ``ON`` its own solid, and it counts only when its depth in the
    other solid is past the contact band. A vertex on that other
    face has depth 0 and is not a hit. Centroids come from the
    pre-check cache when there is one, keyed by :func:`_precheck_key`,
    not ``id(shape)``.

    The head path keeps the same sample set. It skips points
    outside the overlap AABB, classifies a vertex of A against B
    first, and classifies grid points against the solid with fewer
    faces first. A lone solid's vertex is ON itself, so that
    sample is still not IN/IN. A vertex of one compound member
    can sit IN another member of the same compound; the head path
    keeps that IN/IN check (other solid first). Both paths then run
    :func:`_boundary_vertex_overlap`. :func:`main_clash_path`
    restores main's order and the unfiltered list.
    """
    if cache is None:
        ca = _centroid_mm(solid_a)
        cb = _centroid_mm(solid_b)
    else:
        ca = cache.centroid(solid_a)
        cb = cache.centroid(solid_b)
    if _MAIN_CLASH_PATH:
        return _coarse_overlap_main(
            solid_a, solid_b, overlap, clf_a, clf_b, ca, cb, cache,
        )
    return _coarse_overlap_head(
        solid_a, solid_b, overlap, clf_a, clf_b, ca, cb, cache,
    )


def _coarse_overlap_main(solid_a, solid_b, overlap, clf_a, clf_b, ca, cb,
                         cache=None) -> bool:
    """Main's point order: grid, then vertices, then centroids."""
    grid = list(_overlap_grid(overlap))
    rest = list(_vertices_mm(solid_a))
    rest.extend(_vertices_mm(solid_b))
    if ca is not None:
        rest.append(ca)
    if cb is not None:
        rest.append(cb)
    seen: set[tuple] = set()

    def consider(point) -> bool:
        key = (round(point[0], 7), round(point[1], 7), round(point[2], 7))
        if key in seen:
            return False
        seen.add(key)
        return bool(_inside(clf_a, point) and _inside(clf_b, point))

    with _span('grid_s'):
        if any(consider(point) for point in grid):
            return True
    with _span('vertex_s'):
        if any(consider(point) for point in rest):
            return True
        return _boundary_vertex_overlap(
            solid_a, solid_b, overlap, clf_a, clf_b, cache=cache,
        ) or _eccentric_cylinder_overlap(
            solid_a, solid_b, overlap, clf_a, clf_b, cache=cache,
        )


def _boundary_vertex_overlap(solid_a, solid_b, overlap, clf_a, clf_b,
                             cache=None) -> bool:
    """A boundary point of one solid, buried past the contact band in the other.

    Boundary points are the vertices, then each edge's mid-parameter
    point and each face's mid-UV point (when it lies on the face; see
    :func:`_edge_face_samples_mm`). The edge and face samples catch a
    buried edge or face whose vertices are ON the other solid at
    depth 0, so ``thin=False`` still reports it.

    The grid loop has already missed. A vertex is ``ON`` its own solid
    by construction, and that ``ON`` counts as inside it. ``IN`` or
    ``ON`` against every classifier of the other solid, at
    :data:`_CLASSIFIER_TOL_MM`, is only a candidate. The candidate is
    a hit when :func:`_boundary_depth_mm` in that solid is past
    :data:`_MIN_INTERFERENCE_MM`. ``ON`` is depth 0, so it never
    confirms, and an unconfirmed candidate is not a hit. Vertices
    outside the overlap box, widened by :data:`_DEGENERATE_MM`, are
    skipped. That skip does not change a hit the box already contains.

    Edge and face samples run only after vertices found nothing, and
    only on edges incident to a vertex that classified ``IN`` or
    ``ON`` the other solid, plus the faces adjacent to those edges
    or vertices (buried corner, slab, pressed pin). An ``IN`` vertex
    shallower than the contact band is not a hit, but it still seeds
    those samples. A buried edge whose vertices are all OUT of the
    other solid is left to the grid and the probe.
    A pair whose solids' bounding boxes miss is skipped. Each sample
    is tested against the other solid's bbox before any IN/OUT
    classification. One classifier sequence is reused per solid.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.gp import gp_Pnt

    pad = _DEGENERATE_MM
    x0, y0, z0, x1, y1, z1 = overlap
    lo = (x0 - pad, y0 - pad, z0 - pad)
    hi = (x1 + pad, y1 + pad, z1 + pad)

    def _in_box(point) -> bool:
        return all(lo[axis] <= point[axis] <= hi[axis] for axis in range(3))

    def _strictly_inside_box(point, box) -> bool:
        # A flush contact sample sits on the other AABB face. It is
        # ON, depth 0, so classifying it cannot confirm. A buried
        # sample is inside by more than the contact band.
        return (
            box[0] + pad < point[0] < box[3] - pad
            and box[1] + pad < point[1] < box[4] - pad
            and box[2] + pad < point[2] < box[5] - pad
        )

    # (X, Y): vertices of X, classifiers and depth of Y.
    pairs = (
        (solid_a, solid_b, clf_b),
        (solid_b, solid_a, clf_a),
    )
    # Vertices first. A vertex can lie in the other solid's cap
    # plane (ON, depth 0) or just inside it (IN, shallower than
    # the contact band) while the edge or face it bounds is
    # buried, e.g. a box edge sunk into a turned block.
    on_vertices = []
    for solid_x, solid_y, clf_y in pairs:
        classifiers = _classifier_seq(clf_y)
        visited: set[tuple] = set()
        on_here = []
        walk = TopExp_Explorer(solid_x, TopAbs_VERTEX)
        while walk.More():
            current = walk.Current()
            walk.Next()
            pnt = BRep_Tool.Pnt(current)
            point = (pnt.X(), pnt.Y(), pnt.Z())
            key = (
                round(point[0], 7),
                round(point[1], 7),
                round(point[2], 7),
            )
            if key in visited:
                continue
            visited.add(key)
            if not _in_box(point):
                continue
            found = False
            for clf in classifiers:
                clf.Perform(
                    gp_Pnt(float(point[0]), float(point[1]), float(point[2])),
                    _CLASSIFIER_TOL_MM,
                )
                state = clf.State()
                if state == TopAbs_ON or state == TopAbs_IN:
                    found = True
                    break
            if not found:
                continue
            depth = _boundary_depth_mm(solid_y, point, clf_y)
            if depth > _MIN_INTERFERENCE_MM:
                return True
            on_here.append(current)
        on_vertices.append(on_here)

    if not any(on_vertices):
        return False
    if cache is not None:
        box_a = cache.solid_box(solid_a)
        box_b = cache.solid_box(solid_b)
    else:
        box_a = _bnd(solid_a)
        box_b = _bnd(solid_b)
    if _overlap(box_a, box_b) is None:
        return False

    # A sample ON the other solid (a flush contact face) has depth
    # 0, so samples need a strict IN before the depth query runs.
    sample_pairs = (
        (solid_a, solid_b, clf_b, box_b, on_vertices[0]),
        (solid_b, solid_a, clf_a, box_a, on_vertices[1]),
    )
    for solid_x, solid_y, clf_y, box_y, verts in sample_pairs:
        if not verts:
            continue
        classifiers = _classifier_seq(clf_y)
        visited = set()

        def _inside_by_margin(samples):
            """Strictly-inside samples, deepest in ``box_y`` first.

            Flush sidewall centres and a buried edge both sit in the
            other AABB. Trying them in descending margin order still
            prefers the buried point, and a concave solid cannot hide
            a shallower IN sample behind a deeper OUT one.
            """
            ranked = []
            for point in samples:
                key = (
                    round(point[0], 7),
                    round(point[1], 7),
                    round(point[2], 7),
                )
                if key in visited:
                    continue
                visited.add(key)
                if not _in_box(point):
                    continue
                if not _strictly_inside_box(point, box_y):
                    continue
                margin = min(
                    point[0] - box_y[0], box_y[3] - point[0],
                    point[1] - box_y[1], box_y[4] - point[1],
                    point[2] - box_y[2], box_y[5] - point[2],
                )
                ranked.append((margin, point))
            ranked.sort(key=lambda item: item[0], reverse=True)
            return [point for _margin, point in ranked]

        def _confirm(point) -> bool:
            if not any(_in(clf, point) for clf in classifiers):
                return False
            return _boundary_depth_mm(solid_y, point, clf_y) > _MIN_INTERFERENCE_MM

        edges = _edge_face_samples_mm(
            solid_x, clip=box_y, on_vertices=verts, faces=False,
            cache=cache,
        )
        edge_pts = _inside_by_margin(edges)
        # Descending margin, not only the deepest: a concave solid
        # can hide an IN sample behind a deeper OUT one. A many-edge
        # flush mate has a dozen OUT seams; three is past the hide
        # and inside the turbojet budget.
        if any(_confirm(point) for point in edge_pts[:3]):
            return True
        # Sidewall centres of a flush mate sit inside the other AABB
        # and are OUT of the solid. Skip them when an incident edge
        # already entered that box. A slab whose edges sit on the
        # AABB face still samples the buried face.
        if edge_pts:
            continue
        faces = _edge_face_samples_mm(
            solid_x, clip=box_y, on_vertices=verts, edges=False,
            cache=cache,
        )
        if any(_confirm(point) for point in _inside_by_margin(faces)[:3]):
            return True
    return False


def _cylinder_faces(solid, overlap, cache=None):
    """``(box, origin, unit axis, radius)`` per cylindrical face in ``overlap``.

    Faces whose boxes miss the overlap box by more than
    :data:`_DEGENERATE_MM` are left out.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder

    if cache is not None:
        faces = cache.face_list(solid)
        boxes = cache.face_boxes(solid)
    else:
        faces = _faces(solid)
        boxes = [_bnd(face) for face in faces]
    out = []
    for face, box in zip(faces, boxes):
        if _box_gap(box, overlap) > _DEGENERATE_MM:
            continue
        try:
            surface = BRepAdaptor_Surface(face)
            if surface.GetType() != GeomAbs_Cylinder:
                continue
            cylinder = surface.Cylinder()
            axis = cylinder.Axis()
            origin = axis.Location().Coord()
            direction = axis.Direction().Coord()
            radius = float(cylinder.Radius())
        except Exception:                   # noqa: BLE001 — OCC raise variety
            continue
        out.append((box, origin, direction, radius))
    return out


def _eccentric_cylinder_overlap(solid_a, solid_b, overlap, clf_a, clf_b,
                                cache=None) -> bool:
    """An off-centre pressed pin: the wall point deepest across the other axis.

    The vertex, edge and face samples of :func:`_boundary_vertex_overlap`
    sit on a revolved solid's seam (u = 0) and at u = pi. A pin pushed
    off the bore axis in any other direction crosses the bore wall
    where none of them lie, and no vertex is ``IN`` the other solid to
    seed them. For each pair of near-parallel cylindrical faces whose
    walls cross (``|r_x - r_y| < e < r_x + r_y`` for the axis offset
    ``e``), this tries the wall points of X on the line through both
    axes, at three heights in the shared box. A candidate counts only
    when it is ``ON`` or ``IN`` its own solid and ``IN`` the other,
    deeper than :data:`_MIN_INTERFERENCE_MM`, the same rule as the
    other boundary samples. Concentric pairs (``e`` within the contact
    band) and tangent walls are left to the existing passes.
    """
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
    from OCC.Core.gp import gp_Pnt

    cyl_a = _cylinder_faces(solid_a, overlap, cache)
    if not cyl_a:
        return False
    cyl_b = _cylinder_faces(solid_b, overlap, cache)
    if not cyl_b:
        return False
    pad = _DEGENERATE_MM
    sides = (
        (cyl_a, cyl_b, clf_a, solid_b, clf_b),
        (cyl_b, cyl_a, clf_b, solid_a, clf_a),
    )
    for faces_x, faces_y, clf_x, solid_y, clf_y in sides:
        own = _classifier_seq(clf_x)
        other = _classifier_seq(clf_y)
        for box_x, origin_x, dir_x, r_x in faces_x:
            for box_y, origin_y, dir_y, r_y in faces_y:
                if _box_gap(box_x, box_y) > pad:
                    continue
                if abs(sum(p * q for p, q in zip(dir_x, dir_y))) < _COAXIAL_DOT:
                    continue
                shared = _overlap(box_x, box_y)
                if shared is None:
                    continue
                shared = _overlap(shared, overlap) or shared
                corners = [
                    (x, y, z)
                    for x in (shared[0], shared[3])
                    for y in (shared[1], shared[4])
                    for z in (shared[2], shared[5])
                ]
                ts = [
                    sum((c[i] - origin_x[i]) * dir_x[i] for i in range(3))
                    for c in corners
                ]
                t0, t1 = min(ts), max(ts)
                for fraction in _ECCENTRIC_HEIGHTS:
                    t = t0 + fraction * (t1 - t0)
                    centre = [origin_x[i] + t * dir_x[i] for i in range(3)]
                    s = sum(
                        (centre[i] - origin_y[i]) * dir_y[i] for i in range(3))
                    foot = [origin_y[i] + s * dir_y[i] for i in range(3)]
                    offset = [centre[i] - foot[i] for i in range(3)]
                    e = math.sqrt(sum(v * v for v in offset))
                    if e <= pad:
                        continue
                    if not abs(r_x - r_y) + pad < e < r_x + r_y - pad:
                        continue
                    unit = [v / e for v in offset]
                    for sign in (1.0, -1.0):
                        point = tuple(
                            centre[i] + sign * r_x * unit[i] for i in range(3))
                        on_own = False
                        for clf in own:
                            clf.Perform(gp_Pnt(*point), pad)
                            if clf.State() in (TopAbs_IN, TopAbs_ON):
                                on_own = True
                                break
                        if not on_own:
                            continue
                        if not any(_in(clf, point) for clf in other):
                            continue
                        if (_boundary_depth_mm(solid_y, point, clf_y)
                                > _MIN_INTERFERENCE_MM):
                            return True
    return False


def _coarse_overlap_head(solid_a, solid_b, overlap, clf_a, clf_b,
                         ca, cb, cache) -> bool:
    """Same points, cheaper-first, overlap-box filter.

    A vertex of one compound member can sit IN another member of
    the same compound. Main still treats that as an IN/IN sample;
    this path keeps the equivalent check (other solid first).
    """
    a_first = _face_count(solid_a, cache) <= _face_count(solid_b, cache)
    seen: set[tuple] = set()

    def consider(point, *, prefer_a: bool) -> bool:
        if not _point_in_overlap(point, overlap):
            return False
        key = (round(point[0], 7), round(point[1], 7), round(point[2], 7))
        if key in seen:
            return False
        seen.add(key)
        if prefer_a:
            return _inside(clf_a, point) and _inside(clf_b, point)
        return _inside(clf_b, point) and _inside(clf_a, point)

    with _span('grid_s'):
        for point in _overlap_grid(overlap):
            if consider(point, prefer_a=a_first):
                return True
    with _span('vertex_s'):
        # Same vertices as main, AABB-clipped. A lone solid's vertex is
        # ON itself, so IN/IN still fails. A vertex of one member that
        # sits IN another member of the same compound can fire.
        for point in _vertices_mm(solid_a):
            if consider(point, prefer_a=False):
                return True
        for point in _vertices_mm(solid_b):
            if consider(point, prefer_a=True):
                return True
        if ca is not None and consider(ca, prefer_a=a_first):
            return True
        if cb is not None and consider(cb, prefer_a=a_first):
            return True
        return _boundary_vertex_overlap(
            solid_a, solid_b, overlap, clf_a, clf_b, cache=cache,
        ) or _eccentric_cylinder_overlap(
            solid_a, solid_b, overlap, clf_a, clf_b, cache=cache,
        )


def _point_in_overlap(point, overlap) -> bool:
    return (
        overlap[0] <= point[0] <= overlap[3]
        and overlap[1] <= point[1] <= overlap[4]
        and overlap[2] <= point[2] <= overlap[5]
    )


def _face_count(solid, cache=None) -> int:
    if cache is not None:
        return len(cache.face_list(solid))
    return len(_faces(solid))


def _thin_overlap(solid_a, solid_b, clf_a, clf_b, overlap, extrema, *,
                  cache=None) -> bool:
    """True when a face-face crossing has material on both sides.

    ``extrema`` is the distance query :func:`_clash_pair` already ran.
    On a thin interference its solutions are vertices, not a point
    inside the sliver, so the crossing itself is taken from
    ``IntTools_FaceFace``. Offsets along the two normals, on both
    sides, are what separate that sliver from a flush mate.

    Contact faces are first. A flush mate can be the only solution
    while a closed sliver sits on other faces, so a miss there still
    walks face pairs whose boxes meet, up to :data:`_MAX_BOX_PAIRS`.
    """
    contact = _contact_face_pairs(extrema, solid_a, solid_b)
    if _probe_crossings(
        solid_a, solid_b, clf_a, clf_b, overlap, contact,
    ):
        return True
    extra = [
        pair for pair in _boxed_face_pairs(solid_a, solid_b, cache)
        if not _pair_seen(contact, pair[0], pair[1])
    ]
    _note_truncation('box walk', len(extra), _MAX_BOX_PAIRS)
    return _probe_crossings(
        solid_a, solid_b, clf_a, clf_b, overlap, extra[:_MAX_BOX_PAIRS],
    )


def _probe_crossings(solid_a, solid_b, clf_a, clf_b, overlap, face_pairs):
    """Classify up to :data:`_PROBE_POINTS` crossings. Log the rest."""
    candidates = _crossing_candidates(face_pairs, overlap)
    _note_truncation('crossings', len(candidates), _PROBE_POINTS)
    for item in candidates[:_PROBE_POINTS]:
        _rank, point, normal_a, normal_b, scale, open_step, min_depth = item
        if _offset_in_both(
            solid_a, solid_b, clf_a, clf_b, point, normal_a, normal_b,
            scale, open_step, min_depth,
        ):
            return True
    return False


def _crossing_candidates(face_pairs, overlap):
    """Ranked ``(rank, point, normal_a, normal_b, scale, open, depth)``."""
    from OCC.Core.IntTools import IntTools_FaceFace
    from OCC.Core.gp import gp_Pnt

    candidates = []
    seen: set[tuple] = set()
    for face_a, face_b in face_pairs:
        try:
            tool = IntTools_FaceFace()
            tool.Perform(face_a, face_b)
        except Exception:               # noqa: BLE001 — OCC raise variety
            continue
        if not tool.IsDone():
            continue
        scale, open_step, min_depth = _sample_scales(face_a, face_b, overlap)
        lines = tool.Lines()
        for index in range(1, lines.Length() + 1):
            for point in _curve_samples(lines.Value(index), gp_Pnt):
                key = tuple(
                    round(coord, _CURVE_DEDUP_DECIMALS) for coord in point
                )
                if key in seen:
                    continue
                seen.add(key)
                normal_a = _face_normal(face_a, point)
                normal_b = _face_normal(face_b, point)
                if normal_a is None or normal_b is None:
                    continue
                dot = (
                    normal_a[0] * normal_b[0]
                    + normal_a[1] * normal_b[1]
                    + normal_a[2] * normal_b[2]
                )
                rank = 1 if dot <= _OPPOSED_NORMAL_DOT else 0
                candidates.append((
                    rank, point, normal_a, normal_b,
                    scale, open_step, min_depth,
                ))
    candidates.sort(key=lambda item: item[0])
    return candidates


def _note_truncation(kind: str, total: int, kept: int) -> None:
    """Say so when a cap drops crossings or face pairs."""
    if total <= kept:
        return
    _LOG.info(
        'clash thin %s truncated: kept %d of %d', kind, kept, total,
    )


def _face_tolerance_mm(face) -> float:
    """The face's tolerance, or a looser edge or vertex on it.

    Sewn and imported shapes often carry the loose tolerance on
    the edges and vertices a crossing sits next to, not on the
    face. The probe offset has to clear that too.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    tolerance = float(BRep_Tool.Tolerance(face))
    edges = TopExp_Explorer(face, TopAbs_EDGE)
    while edges.More():
        tolerance = max(
            tolerance,
            float(BRep_Tool.Tolerance(topods.Edge(edges.Current()))),
        )
        edges.Next()
    vertices = TopExp_Explorer(face, TopAbs_VERTEX)
    while vertices.More():
        tolerance = max(
            tolerance,
            float(BRep_Tool.Tolerance(topods.Vertex(vertices.Current()))),
        )
        vertices.Next()
    return tolerance


def _sample_scales(face_a, face_b, overlap):
    """``(offset, open_step, min_depth)`` in millimetres.

    The offset rises with face, edge, and vertex tolerance. The
    open step is the nominal shallow-wedge step, clamped to the
    overlap box, and never shorter than the offset itself.
    """
    tolerance = max(
        _face_tolerance_mm(face_a),
        _face_tolerance_mm(face_b),
    )
    scale = max(_PROBE_OFFSET_MM, _TOLERANCE_PROBE_FACTOR * tolerance)
    room = _overlap_room_mm(overlap)
    open_step = min(_OPEN_STEP_MM, room) if room > 0.0 else scale
    if open_step < scale:
        open_step = scale
    # ``_MIN_DEPTH_MM`` equals ``0.5 * _PROBE_OFFSET_MM``. ``scale``
    # is at least that offset, so the named constant never binds:
    # the floor is half the offset actually used.
    return scale, open_step, 0.5 * scale


def _overlap_room_mm(overlap) -> float:
    """Shortest positive axis of the overlap box, else 0."""
    spans = (
        overlap[3] - overlap[0],
        overlap[4] - overlap[1],
        overlap[5] - overlap[2],
    )
    positive = [span for span in spans if span > 0.0]
    if not positive:
        return 0.0
    return min(positive)


def _pair_seen(pairs, face_a, face_b) -> bool:
    return any(
        face_a.IsSame(other_a) and face_b.IsSame(other_b)
        for other_a, other_b in pairs
    )


def _boxed_face_pairs(solid_a, solid_b, cache=None):
    """Face pairs whose boxes meet within the contact band.

    ``cache`` is the pre-check's face boxes when the pair already
    built them. Without it the faces and boxes are read here.
    """
    if cache is None:
        faces_a = _faces(solid_a)
        faces_b = _faces(solid_b)
        boxes_a = [_bnd(face) for face in faces_a]
        boxes_b = [_bnd(face) for face in faces_b]
    else:
        faces_a = cache.face_list(solid_a)
        faces_b = cache.face_list(solid_b)
        boxes_a = cache.face_boxes(solid_a)
        boxes_b = cache.face_boxes(solid_b)
    pairs = []
    for face_a, box_a in zip(faces_a, boxes_a):
        for face_b, box_b in zip(faces_b, boxes_b):
            if _box_gap(box_a, box_b) > _DEGENERATE_MM:
                continue
            pairs.append((face_a, face_b))
    return pairs


def _contact_face_pairs(extrema, solid_a, solid_b):
    """Faces of each minimum-distance solution, paired with each other.

    ``extrema`` is the query already run for the pair; this does not
    run another. A thin fit often returns a rim vertex, not a point
    in the sliver. Every face that vertex bounds is taken, so the
    cylinder is included with the cap. A support that is not a face
    of that solid (``InnerSolution`` reports the other shape's
    vertex) contributes no pair. An empty list is not the end of
    the probe: the caller still walks boxes.
    """
    if extrema is None or extrema.NbSolution() == 0:
        return []
    pairs = []
    # Keep every solution's faces until the cap. Stopping here is
    # what keeps a many-face mate from intersecting every face; the
    # box walk still visits pairs this list did not name.
    limit = _MAX_BOX_PAIRS
    stopped = False
    last = 0
    for index in range(1, extrema.NbSolution() + 1):
        if len(pairs) >= limit:
            stopped = True
            break
        last = index
        faces_a = _support_faces(
            solid_a,
            extrema.SupportOnShape1(index),
            extrema.SupportTypeShape1(index),
        )
        faces_b = _support_faces(
            solid_b,
            extrema.SupportOnShape2(index),
            extrema.SupportTypeShape2(index),
        )
        if not faces_a or not faces_b:
            continue
        for face_a in faces_a:
            for face_b in faces_b:
                if _pair_seen(pairs, face_a, face_b):
                    continue
                pairs.append((face_a, face_b))
    if stopped:
        _note_truncation(
            'contact faces', extrema.NbSolution(), last,
        )
    return pairs


def _support_faces(solid, shape, kind):
    """The face itself, or every face a vertex or edge bounds."""
    from OCC.Core.BRepExtrema import (
        BRepExtrema_IsInFace, BRepExtrema_IsOnEdge, BRepExtrema_IsVertex,
    )
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopoDS import topods

    kind_i = int(kind)
    if kind_i == int(BRepExtrema_IsInFace):
        return [topods.Face(shape)]
    if kind_i == int(BRepExtrema_IsOnEdge):
        return _faces_incident(solid, shape, TopAbs_EDGE)
    if kind_i == int(BRepExtrema_IsVertex):
        return _faces_incident(solid, shape, TopAbs_VERTEX)
    return []


def _faces_incident(solid, subshape, kind):
    """Faces of ``solid`` that use ``subshape``."""
    from OCC.Core.TopExp import TopExp_Explorer

    found = []
    for face in _faces(solid):
        walk = TopExp_Explorer(face, kind)
        while walk.More():
            if walk.Current().IsSame(subshape):
                found.append(face)
                break
            walk.Next()
    return found


def _curve_samples(curve, gp_pnt):
    """The middle of a bounded intersection curve.

    Endpoints sit on the face boundary, where an offset can leave
    the solid sideways.
    """
    if not curve.HasBounds():
        return
    first = gp_pnt()
    last = gp_pnt()
    bounded, u1, u2 = curve.Bounds(first, last)
    if not bounded:
        return
    span = float(u2) - float(u1)
    if abs(span) <= _CURVE_POINT_SPAN:
        yield (first.X(), first.Y(), first.Z())
        return
    point = gp_pnt()
    if curve.D0(float(u1) + 0.5 * span, point):
        yield (point.X(), point.Y(), point.Z())


def _face_normal(face, point):
    """Outward unit normal of ``face`` at ``point``, or None."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import gp_Pnt

    try:
        surface = BRep_Tool.Surface(face)
        projected = GeomAPI_ProjectPointOnSurf(gp_Pnt(*point), surface)
        if projected.NbPoints() < 1:
            return None
        u, v = projected.LowerDistanceParameters()
        props = BRepLProp_SLProps(
            BRepAdaptor_Surface(face, True), u, v, 1, _SURFACE_PROP_TOL_MM,
        )
        if not props.IsNormalDefined():
            return None
        normal = props.Normal()
        if face.Orientation() == TopAbs_REVERSED:
            normal.Reverse()
    except Exception:                       # noqa: BLE001 — OCC raise variety
        return None
    length = (normal.X() ** 2 + normal.Y() ** 2 + normal.Z() ** 2) ** 0.5
    if length < _NORMAL_LENGTH_MIN:
        return None
    return (normal.X() / length, normal.Y() / length, normal.Z() / length)


def _offset_in_both(solid_a, solid_b, clf_a, clf_b, point,
                    normal_a, normal_b, scale, open_step, min_depth) -> bool:
    """True when a normal offset is inside both, and not a graze.

    ``BRepClass3d`` will call a point a millionth of a millimetre
    inside a flush mate. That depth does not grow as the point
    moves along the faces. A real wedge does, so a shallow sample
    is checked again :data:`_OPEN_STEP_MM` further along the same
    offset, clamped to the overlap. ``clf_*`` may be one classifier
    or a list, one per solid in a compound.
    """
    px, py, pz = point
    ax, ay, az = normal_a
    bx, by, bz = normal_b
    for sign_a in (-scale, scale):
        for sign_b in (-scale, scale):
            sample = (
                px + sign_a * ax + sign_b * bx,
                py + sign_a * ay + sign_b * by,
                pz + sign_a * az + sign_b * bz,
            )
            if not (_inside(clf_a, sample) and _inside(clf_b, sample)):
                continue
            if _thick_enough(
                solid_a, solid_b, sample, min_depth, clf_a, clf_b,
            ):
                return True
            along_a = sign_a / scale * open_step
            along_b = sign_b / scale * open_step
            opened = (
                px + along_a * ax + along_b * bx,
                py + along_a * ay + along_b * by,
                pz + along_a * az + along_b * bz,
            )
            if (_inside(clf_a, opened) and _inside(clf_b, opened)
                    and _thick_enough(
                        solid_a, solid_b, opened, min_depth, clf_a, clf_b,
                    )):
                return True
    return False


def _thick_enough(solid_a, solid_b, point, min_depth, clf_a=None, clf_b=None) -> bool:
    """True when ``point`` is at least ``min_depth`` mm inside both.

    A hit is logged with the witness and the shallower depth, in
    millimetres, so a background worker's shell log can name it.
    """
    depth_a = _boundary_depth_mm(solid_a, point, clf_a)
    depth_b = _boundary_depth_mm(solid_b, point, clf_b)
    if depth_a < min_depth or depth_b < min_depth:
        return False
    _LOG.info(
        'clash thin hit witness=(%.6g, %.6g, %.6g) depth=%.6g',
        point[0], point[1], point[2], min(depth_a, depth_b),
    )
    return True


def _shell_cache_key(solid) -> int:
    """Key for one solid's shell compound.

    ``id`` is unique while the object lives. The cache entry also
    holds the solid, and a key that comes back for a different
    shape — a reused id — is not that entry.
    """
    return id(solid)


def _shell_compound(solid):
    """Every shell of ``solid``, or its faces when it has no shell.

    One compound, one distance query. A query against the solid
    itself reports an interior point as distance 0, including a
    point a few thousandths of a millimetre inside a cylinder.
    The compound is cached for the solids of the pair in progress.
    The entry keeps the solid. A bare compound left under that
    key, or a key whose solid is not this one, is ignored.
    """
    cache = _shell_compound.cache
    key = _shell_cache_key(solid)
    found = cache.get(key)
    if isinstance(found, tuple) and found[0] is solid:
        return found[1]
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    shells = TopoDS_Compound()
    builder.MakeCompound(shells)
    walk = TopExp_Explorer(solid, TopAbs_SHELL)
    any_shell = False
    while walk.More():
        builder.Add(shells, walk.Current())
        any_shell = True
        walk.Next()
    if not any_shell:
        faces = TopExp_Explorer(solid, TopAbs_FACE)
        while faces.More():
            builder.Add(shells, faces.Current())
            faces.Next()
    cache[key] = (solid, shells)
    return shells


_shell_compound.cache = {}


def _boundary_depth_mm(solid, point, classifiers=None) -> float:
    """Interior distance from ``point`` to the nearest shell, millimetres.

    A point outside the solid is depth 0. Distance to the shell is
    the same on both sides of a face, so an offset that leaves one
    solid and enters the other is not a thickness. The inside test
    goes through :func:`_in`, not :func:`_inside`, so a stand-in for
    the probe's classifier does not turn that exterior offset into
    a depth.

    The distance itself is one ``DistShapeShape`` against the
    compound of shells from :func:`_shell_compound`.
    """
    clfs = (
        _classifier_seq(classifiers) if classifiers is not None
        else tuple(_classifiers(solid))
    )
    if not any(_in(clf, point) for clf in clfs):
        return 0.0
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    vertex = BRepBuilderAPI_MakeVertex(
        gp_Pnt(float(point[0]), float(point[1]), float(point[2])),
    ).Vertex()
    shells = _shell_compound(solid)
    if _MAIN_CLASH_PATH:
        extrema = BRepExtrema_DistShapeShape(vertex, shells)
        extrema.Perform()
    else:
        extrema = BRepExtrema_DistShapeShape()
        extrema.LoadS1(vertex)
        extrema.LoadS2(shells)
        extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() == 0:
        return 0.0
    if extrema.InnerSolution():
        return 0.0
    return max(0.0, float(extrema.Value()))

def _classifier_seq(classifiers):
    """A single classifier or a list of them, as a tuple."""
    if classifiers is None:
        return ()
    if isinstance(classifiers, (list, tuple)):
        return tuple(classifiers)
    return (classifiers,)


def _inside(classifiers, point) -> bool:
    """True when any solid's classifier says ``point`` is inside."""
    return any(_in(clf, point) for clf in _classifier_seq(classifiers))

def _overlap_grid(overlap):
    """Interior samples of the overlapping AABB, or nothing if flat."""
    x0, y0, z0, x1, y1, z1 = overlap
    spans = (x1 - x0, y1 - y0, z1 - z0)
    if any(s < _DEGENERATE_MM for s in spans):
        return
    n = _GRID
    for i in range(n):
        for j in range(n):
            for k in range(n):
                yield (
                    x0 + (i + 0.5) * spans[0] / n,
                    y0 + (j + 0.5) * spans[1] / n,
                    z0 + (k + 0.5) * spans[2] / n,
                )


def _solids_of(shape):
    """Every solid in ``shape``, the shape itself when it is one solid."""
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    found = []
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        found.append(topods.Solid(walk.Current()))
        walk.Next()
    if found:
        return found
    try:
        if shape.ShapeType() == TopAbs_SOLID:
            return [topods.Solid(shape)]
    except Exception:                       # noqa: BLE001 — wrapper variety
        pass
    return [shape]


def _shell_points(shape):
    """One sample point from each shell of each solid.

    The first vertex of the shell, or, when the shell has none (a
    sphere or a torus), a point on a face at the UV mid-parameter.
    A compound is walked solid by solid so a void shell is not
    dropped because another solid was listed first.

    ``None`` when there is no shell, or when any shell yields no
    point. A missing sample is not proof the shell is outside.
    """
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer

    points = []
    saw_shell = False
    for solid in _solids_of(shape):
        shells = TopExp_Explorer(solid, TopAbs_SHELL)
        while shells.More():
            saw_shell = True
            point = _point_on_shell(shells.Current())
            if point is None:
                return None
            points.append(point)
            shells.Next()
    if not saw_shell:
        return None
    return points


def _point_on_shell(shell):
    """A vertex of ``shell``, or a face point at the UV mid-parameter."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    verts = TopExp_Explorer(shell, TopAbs_VERTEX)
    if verts.More():
        try:
            pnt = BRep_Tool.Pnt(topods.Vertex(verts.Current()))
        except Exception:                   # noqa: BLE001
            pnt = BRep_Tool.Pnt(verts.Current())
        return (pnt.X(), pnt.Y(), pnt.Z())
    faces = TopExp_Explorer(shell, TopAbs_FACE)
    while faces.More():
        point = _face_mid_uv(topods.Face(faces.Current()))
        if point is not None:
            return point
        faces.Next()
    return None


def _face_mid_uv(face):
    """A point on ``face`` at the middle of its UV bounds."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools

    try:
        u0, u1, v0, v1 = breptools.UVBounds(face)
        u = (float(u0) + float(u1)) * 0.5
        v = (float(v0) + float(v1)) * 0.5
        pnt = BRepAdaptor_Surface(face).Value(u, v)
    except Exception:                       # noqa: BLE001 — OCC raise variety
        return None
    return (pnt.X(), pnt.Y(), pnt.Z())


def _vertices_mm(solid):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    out = []
    walk = TopExp_Explorer(solid, TopAbs_VERTEX)
    while walk.More():
        pnt = BRep_Tool.Pnt(walk.Current())
        out.append((pnt.X(), pnt.Y(), pnt.Z()))
        walk.Next()
    return out


def _incident_edges_and_faces(solid, vertices, *, want_faces=True, cache=None):
    """Edges incident to ``vertices``, and faces adjacent to those.

    Faces are those of the incident edges and of the vertices
    themselves. Empty ``vertices`` yields empty lists. ``want_faces=False``
    skips the face maps.
    """
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import (
        TopTools_IndexedDataMapOfShapeListOfShape,
        TopTools_IndexedMapOfShape,
    )
    from OCC.Core.TopoDS import topods

    if not vertices:
        return [], []
    if cache is not None:
        edge_of_vertex, face_of_vertex, face_of_edge = cache.ancestor_maps(solid)
    else:
        edge_of_vertex = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            solid, TopAbs_VERTEX, TopAbs_EDGE, edge_of_vertex)
        face_of_vertex = None
        face_of_edge = None

    edges = TopTools_IndexedMapOfShape()
    face_map = TopTools_IndexedMapOfShape()

    def _add_from(mmap, key, dest) -> None:
        listing = None
        if mmap.Contains(key):
            listing = mmap.FindFromKey(key)
        else:
            for index in range(1, mmap.Size() + 1):
                if mmap.FindKey(index).IsSame(key):
                    listing = mmap.FindFromIndex(index)
                    break
        if listing is None:
            return
        for item in listing:
            dest.Add(item)

    for vertex in vertices:
        _add_from(edge_of_vertex, vertex, edges)
    if want_faces:
        if face_of_vertex is None:
            face_of_vertex = TopTools_IndexedDataMapOfShapeListOfShape()
            face_of_edge = TopTools_IndexedDataMapOfShapeListOfShape()
            topexp.MapShapesAndAncestors(
                solid, TopAbs_VERTEX, TopAbs_FACE, face_of_vertex)
            topexp.MapShapesAndAncestors(
                solid, TopAbs_EDGE, TopAbs_FACE, face_of_edge)
        for vertex in vertices:
            _add_from(face_of_vertex, vertex, face_map)
        for index in range(1, edges.Size() + 1):
            _add_from(face_of_edge, edges.FindKey(index), face_map)
    return (
        [topods.Edge(edges.FindKey(i)) for i in range(1, edges.Size() + 1)],
        [topods.Face(face_map.FindKey(i)) for i in range(1, face_map.Size() + 1)],
    )


def _edge_face_samples_mm(solid, clip=None, on_vertices=None, *,
                         edges=True, faces=True, cache=None):
    """One point per edge (mid-parameter) and per face (mid-UV).

    A face's mid-UV point is kept only when it is ``IN`` the face, so a
    holed or L-shaped face does not give a point off its material.
    Every sample lies on ``solid``'s boundary, so it is ``ON`` that
    solid, like a vertex. Degenerate edges are skipped. Shared edges
    are sampled once.

    ``clip`` is an AABB ``(xmin…zmax)``. Edges and faces whose boxes
    miss it (gap above :data:`_DEGENERATE_MM`) are not sampled, and a
    mid-point outside it is dropped. ``None`` keeps every sample.

    ``on_vertices`` restricts the walk to edges incident to those
    vertices (``IN`` or ``ON`` the other solid) and to faces adjacent
    to those edges or vertices. ``None`` keeps every edge and face
    (the unit test that lists a block's 12 edges and 6 faces).
    ``cache`` reuses unclipped samples and ancestor maps on
    :class:`_PrecheckCache`.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN
    from OCC.Core.TopExp import TopExp_Explorer, topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt2d

    pad = _DEGENERATE_MM

    def _meets_clip(shape) -> bool:
        if clip is None:
            return True
        box = _bnd(shape)
        if box == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0):
            return True
        return _box_gap(box, clip) <= pad

    def _point_in_clip(point) -> bool:
        if clip is None:
            return True
        return (
            clip[0] - pad <= point[0] <= clip[3] + pad
            and clip[1] - pad <= point[1] <= clip[4] + pad
            and clip[2] - pad <= point[2] <= clip[5] + pad
        )

    if on_vertices is None and cache is not None and clip is None and edges and faces:
        return list(cache.unclipped_samples(solid))
    if on_vertices is not None:
        edge_list, face_list = _incident_edges_and_faces(
            solid, on_vertices, want_faces=faces, cache=cache,
        )
    else:
        mapped = TopTools_IndexedMapOfShape()
        topexp.MapShapes(solid, TopAbs_EDGE, mapped)
        edge_list = [
            topods.Edge(mapped.FindKey(i))
            for i in range(1, mapped.Size() + 1)
        ]
        face_list = []
        walk = TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            face_list.append(topods.Face(walk.Current()))
            walk.Next()

    out = []
    if not edges:
        edge_list = []
    for edge in edge_list:
        if BRep_Tool.Degenerated(edge):
            continue
        if not _meets_clip(edge):
            continue
        try:
            curve = BRepAdaptor_Curve(edge)
            pnt = curve.Value(
                0.5 * (curve.FirstParameter() + curve.LastParameter()))
        except Exception:                   # noqa: BLE001 — OCC raise variety
            continue
        sample = (pnt.X(), pnt.Y(), pnt.Z())
        if not _point_in_clip(sample):
            continue
        out.append(sample)
    if not faces:
        return out
    for face in face_list:
        if not _meets_clip(face):
            continue
        try:
            u0, u1, v0, v1 = breptools.UVBounds(face)
            u, v = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
            where = BRepClass_FaceClassifier(
                face, gp_Pnt2d(u, v), _CLASSIFIER_TOL_MM)
            if where.State() != TopAbs_IN:
                continue
            pnt = BRepAdaptor_Surface(face).Value(u, v)
        except Exception:                   # noqa: BLE001 — OCC raise variety
            continue
        sample = (pnt.X(), pnt.Y(), pnt.Z())
        if not _point_in_clip(sample):
            continue
        out.append(sample)
    return out


def _classifier(solid):
    """One classifier on the first solid in ``solid``, or None."""
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    walk = TopExp_Explorer(solid, TopAbs_SOLID)
    if not walk.More():
        # A lone TopoDS_Solid is itself the solid; the explorer can
        # still be empty depending on the wrapper. Try the shape.
        try:
            return BRepClass3d_SolidClassifier(solid)
        except Exception:                   # noqa: BLE001
            return None
    return BRepClass3d_SolidClassifier(walk.Current())


def _classifiers(shape):
    """One classifier per solid in ``shape``.

    The pre-check cache and the volume probe share this helper.
    A compound is not classified as its first solid only. A solid
    that will not build a classifier is left out; the caller treats
    an empty list as no interior point.
    """
    return [
        clf for clf in (
            _classifier(solid) for solid in _solids_of(shape)
        )
        if clf is not None
    ]


def _in(classifier, point) -> bool:
    from OCC.Core.TopAbs import TopAbs_IN
    from OCC.Core.gp import gp_Pnt

    classifier.Perform(gp_Pnt(float(point[0]), float(point[1]),
                              float(point[2])), _CLASSIFIER_TOL_MM)
    return classifier.State() == TopAbs_IN
