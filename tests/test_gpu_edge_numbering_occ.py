"""Why route 2 of #397 — a CPU-only edge predictor — does not work.

`docs/gpu-edge-pick-route2-2026-09-09.md` is the write-up. These are the
measurements behind it, pinned so that a change in any of the three says
so instead of quietly invalidating the conclusion.

All three need a real OpenCASCADE, because all three are statements
about what OCC actually produces for the shipped parts. They are
characterisations of the tree as it is, not assertions that the tree is
right: two of them describe things worth fixing, and the numbers are
written as bands rather than exact counts so that adding an example
moves them without breaking the file.

The four tests still assert those bands on the **whole** shipped set.
What changed is how the set is built. pr-tier junit on gpu2
(run 36856199010, pythonocc-core 8.0.1) spent 286 s / 197 s / 98 s /
0.44 s on the four tests: ``--dist loadgroup`` put three of them on
different workers, and each worker paid ``KenformaRunner`` +
``NamedFace.edges`` for every example. The first cut of this file
(run 36880196547 on gate-4, 8 vCPU) packed by file size and still
spent 171 s on shard0: ``castle_dice_tower`` is 879 names against
1272 OCC faces, and ``NamedFace.edges`` calls ``assign_matches_multi``
once per name. File-size greedy also parked nine other stems on that
bin. This file now:

* isolates ``castle_dice_tower`` in its own ``xdist_group`` and packs
  every other ``examples/*.kenforma`` into the remaining bins
  (file-size greedy). Every stem is still placed exactly once;
* measures every characterisation in **one** pass over ``named_faces``
  (``face.edges`` is the expensive walk);
* builds the stems of a bin in a small process pool (OCC shapes stay
  in the child; only a pickleable stats dict comes back);
* on a dense part, evaluates the solid and ``occ_face_attrs`` **once**,
  then fans the independent single-name ``assign_matches_multi`` calls
  across spawn workers (attr dicts only — no TopoDS). Each name is
  bound the same way ``NamedFace._matched_occ_faces`` binds it. The
  per-face cache is stamped so ``face.edges`` only walks TopExp;
* publishes each bin's stats under a session lock and fires the
  original eleven asserts on the combined totals once the last bin
  lands.

The asserts are unchanged. A bin that is not the last to publish
returns after writing; it does not skip, loosen, or replace a check.
"""

from __future__ import annotations

import collections
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from multiprocessing import get_context
from pathlib import Path

import pytest

# POSIX flock. The gate boxes are Linux; a Windows collection skips
# rather than failing at import (N2).
fcntl = pytest.importorskip('fcntl')
pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing.binding._frame import (
    extrude_axis,
    lift_point,
    sketch_frame,
)
from kenforma.drawing.binding.expected import (
    _decompose_identifier,
    _profile_points_mm,
)

from tests.gpu_edge_numbering_support import (
    N_SHARDS,
    NESTED_ENV,
    stats_dir,
)

pytestmark = pytest.mark.occ

#: ``NamedFace.edges`` rounds a point to three decimals of a millimetre.
_R = 3

#: The long pole. 879 named faces, 177 geometry-changing features.
#: File-size greedy used to bury it under nine other stems; it now
#: owns a bin so the other workers are not waiting on it and so the
#: match pool can spend this worker's CPUs on its names.
_HEAVY_STEM = 'castle_dice_tower'

#: Parallel single-name matching only pays off past this many names.
#: Smaller parts stay on the product path (one ``assign_matches_multi``
#: per ``NamedFace.edges``).
_PARALLEL_MATCH_MIN_FACES = 80

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'

_SHARD_PARAMS = [
    pytest.param(
        i,
        id=f'shard{i}',
        marks=pytest.mark.xdist_group(f'gpu_edge_shard_{i}'),
    )
    for i in range(N_SHARDS)
]


def _example_paths():
    return tuple(sorted(EXAMPLES.glob('*.kenforma')))


@lru_cache(maxsize=1)
def _packed_shards() -> tuple[tuple[str, ...], ...]:
    """Isolate the dense part; greedy-pack every other stem by file size.

    File size is only a packing key for the light stems. Every stem is
    placed exactly once; a dropped example would be a quieter form of
    skipping a check. ``castle_dice_tower`` is its own bin: its named-
    face walk is the file wall, and sharing that bin with other stems
    only added serial work on the same worker.
    """
    paths = sorted(_example_paths(), key=lambda p: (-p.stat().st_size, p.name))
    bins: list[list[str]] = [[] for _ in range(N_SHARDS)]
    sizes = [0] * N_SHARDS
    heavy = [p for p in paths if p.stem == _HEAVY_STEM]
    rest = [p for p in paths if p.stem != _HEAVY_STEM]
    if heavy:
        bins[0].append(heavy[0].stem)
        sizes[0] = 1 << 60
    for path in rest:
        index = min(range(N_SHARDS), key=sizes.__getitem__)
        bins[index].append(path.stem)
        sizes[index] += path.stat().st_size
    packed = [stem for bin_stems in bins for stem in bin_stems]
    expected = [path.stem for path in _example_paths()]
    if sorted(packed) != expected:
        raise RuntimeError(
            'gpu-edge shard packing dropped or duplicated an example: '
            f'packed={sorted(packed)!r} expected={expected!r}'
        )
    if heavy and bins[0] != [heavy[0].stem]:
        raise RuntimeError(
            'gpu-edge shard packing did not isolate '
            f'{_HEAVY_STEM}: {bins[0]!r}'
        )
    return tuple(tuple(bin_stems) for bin_stems in bins)


def _shard_stems(shard_id: int) -> tuple[str, ...]:
    return _packed_shards()[shard_id]


def _pool_workers(n_jobs: int) -> int:
    """Inner pool size. Under xdist this worker is already 1 of ``-n``."""
    if n_jobs <= 1:
        return 1
    cpus = os.cpu_count() or 2
    if os.environ.get('PYTEST_XDIST_WORKER'):
        cap = max(1, cpus // 4)
    else:
        cap = min(4, cpus)
    return max(1, min(cap, n_jobs))


def _match_pool_workers(n_jobs: int) -> int:
    """Workers for the single-name matcher. They hold no OCC solid.

    A stem-pool child (C3) returns 1: it already inherited
    ``PYTEST_XDIST_WORKER`` and must not open another pool of
    ``cpus//2`` matchers. The castle bin runs in-process on its xdist
    worker, so it still gets the match pool.
    """
    if n_jobs <= 1:
        return 1
    if os.environ.get(NESTED_ENV):
        return 1
    cpus = os.cpu_count() or 2
    if os.environ.get('PYTEST_XDIST_WORKER'):
        # The castle bin owns this xdist worker. Other bins finish in
        # a few seconds, so half the box is available for matching.
        cap = max(2, cpus // 2)
    else:
        cap = cpus
    return max(1, min(cap, n_jobs, 8))


def _mark_nested_measure_child() -> None:
    """Stem-pool initializer: no nested match pool in this child (C3)."""
    os.environ[NESTED_ENV] = '1'


def _stats_dir() -> Path:
    return stats_dir()


def _empty_stats() -> dict:
    return {
        'n_parts': 0,
        'faces_with_edges': 0,
        'faces_tied_start': 0,
        'faces_tied_triple': 0,
        'ties_between_different_curves': 0,
        'answered': 0,
        'exact': 0,
        'wrong': 0,
        'offenders': [],
        'agree': 0,
        'disagree': 0,
    }


def _combine_stats(payloads) -> dict:
    combined = _empty_stats()
    offenders: list[str] = []
    for payload in payloads:
        for key in (
            'n_parts',
            'faces_with_edges',
            'faces_tied_start',
            'faces_tied_triple',
            'ties_between_different_curves',
            'answered',
            'exact',
            'wrong',
            'agree',
            'disagree',
        ):
            combined[key] += int(payload.get(key, 0))
        offenders.extend(payload.get('offenders') or [])
    combined['offenders'] = offenders[:5]
    return combined


def _publish_shard(kind: str, shard_id: int, payload: dict) -> dict | None:
    """Write this bin. Return the combined totals once every bin is in."""
    path = _stats_dir() / f'{kind}.json'
    lock_path = path.with_suffix('.lock')
    with open(lock_path, 'a+', encoding='utf-8') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        data = {}
        if path.exists():
            data = json.loads(path.read_text(encoding='utf-8'))
        data[str(shard_id)] = payload
        path.write_text(json.dumps(data), encoding='utf-8')
        if len(data) < N_SHARDS:
            return None
        return _combine_stats(data[str(i)] for i in range(N_SHARDS))


def _point_key(curve, u):
    p = curve.Value(u)
    return (round(p.X(), _R), round(p.Y(), _R), round(p.Z(), _R))


def _start_key(occ_edge):
    """``NamedFace.edges``' own sort key, recomputed here."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    curve = BRepAdaptor_Curve(occ_edge)
    return _point_key(curve, curve.FirstParameter())


def _endpoint_key(occ_edge):
    """A direction-free key: kind, plus what pins the curve in space.

    A segment is its unordered endpoint pair; a circle is its centre and
    radius. Direction is a property of how the solid was built, not of
    the face's boundary, so a comparison that respects it would be
    measuring the wrong thing.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    curve = BRepAdaptor_Curve(occ_edge)
    kind = curve.GetType()
    if kind == GeomAbs_Line:
        a = _point_key(curve, curve.FirstParameter())
        b = _point_key(curve, curve.LastParameter())
        return ('segment',) + tuple(sorted((a, b)))
    if kind == GeomAbs_Circle:
        circle = curve.Circle()
        loc = circle.Location()
        return ('circle',
                (round(loc.X(), _R), round(loc.Y(), _R), round(loc.Z(), _R)),
                round(circle.Radius(), _R))
    return ('other', int(kind))


def _predicted_side_edges(part, face):
    """The four segments an extrude's ``side_N`` would have, from the tree.

    This is route 2's derivation, written out for the one face kind it
    is largest on: two segments along profile edge N, one at each end of
    the extrusion, and two along the extrusion at that edge's vertices.
    Deliberately the whole of it — the point of the test is that the
    derivation is *right about the profile* and still wrong about the
    solid, so it must not be weakened first.

    Returns ``None`` where the tree cannot answer at all.
    """
    _, src_feature, suffix = _decompose_identifier(face.identifier)
    if src_feature is None or not suffix.startswith('side_'):
        return None
    node = part._feature_index.get(src_feature)
    if node is None or node.kind != 'extrude':
        return None
    depth_si = node.params.get('depth_si')
    if depth_si is None:
        return None
    frame = sketch_frame(node.params.get('sketch'), part)
    if frame is None:
        return None
    polygon = _profile_points_mm(node.params.get('sketch'), part)
    n = len(polygon)
    if n < 3:
        return None
    try:
        index = int(suffix[len('side_'):])
    except ValueError:
        return None
    if not (0 <= index < n):
        return None

    axis = extrude_axis(frame, node.params.get('direction', '+Z'))
    depth_mm = float(depth_si) * 1000.0

    def lift(x, y, along):
        base = lift_point(frame, x, y, 0.0)
        return tuple(b + d * along for b, d in zip(base, axis))

    (x0, y0), (x1, y1) = polygon[index], polygon[(index + 1) % n]
    a0, b0 = lift(x0, y0, 0.0), lift(x1, y1, 0.0)
    a1, b1 = lift(x0, y0, depth_mm), lift(x1, y1, depth_mm)

    def key(p, q):
        pa = tuple(round(c, _R) for c in p)
        qa = tuple(round(c, _R) for c in q)
        return ('segment',) + tuple(sorted((pa, qa)))

    return collections.Counter(
        [key(a0, b0), key(a1, b1), key(a0, a1), key(b0, b1)])


class _IdxFace:
    """Pickleable stand-in for a TopoDS face. Matching scores attrs only."""

    __slots__ = ('index',)

    def __init__(self, index: int):
        self.index = index


class _NamedFaceStandin:
    """Pickleable NamedFace: identifier + status, no registry or OCC."""

    def __init__(self, identifier: str, status_value):
        self.identifier = identifier
        if status_value is None:
            self.status = None
        else:
            from kenforma.geometry.face import FaceStatus
            try:
                self.status = FaceStatus(status_value)
            except ValueError:
                self.status = status_value


def _assign_name_slice(payload: dict) -> dict:
    """Child: one-name-at-a-time ``assign_matches_multi``, index results.

    Same calling shape as ``NamedFace._matched_occ_faces``: one name,
    a fresh attr-dict list, optional same-side extra groups. The child
    never sees a TopoDS handle; it returns winning indices into the
    parent's OCC face list.
    """
    from kenforma.drawing.binding import assign_matches_multi

    attrs = payload['attrs']
    groups = payload['groups']
    occ_list = [(_IdxFace(i), dict(row)) for i, row in enumerate(attrs)]
    out = {}
    for ident, expected, extra_groups, status_value in payload['jobs']:
        named = _NamedFaceStandin(ident, status_value)
        match_groups = list(groups) + list(extra_groups)
        assigned = assign_matches_multi(
            [(named, expected)],
            occ_list,
            groups=match_groups or None)
        winners = assigned.get(named) or ()
        out[ident] = [getattr(face, 'index', -1) for face in winners]
    return out


def _ensure_match_bundle(part):
    """Evaluate once and cache the OCC attr bundle on the registry.

    Mirrors ``NamedFace._matched_occ_faces`` so a later ``face.edges``
    reuses the same compound and the same ``occ_face_attrs`` walk.
    """
    faces = list(part.named_faces())
    if not faces:
        return None, None, None, None
    registry = getattr(faces[0], '_registry', None)
    if registry is None:
        return None, None, None, None

    from kenforma.export.step import FeatureEvaluator
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )
    from kenforma.geometry.face import _OCC_COMPOUND_FAILED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods

    compound = getattr(registry, '_cached_compound', None)
    if compound is None:
        try:
            compound, _ = FeatureEvaluator(part, posed=False).evaluate()
        except Exception:
            registry._cached_compound = _OCC_COMPOUND_FAILED
            return registry, None, None, None
        registry._cached_compound = compound
    if compound is _OCC_COMPOUND_FAILED:
        return registry, None, None, None

    bundle = getattr(registry, '_cached_match_bundle', None)
    if bundle is None or bundle[0] is not compound:
        occ_faces = []
        explorer = TopExp_Explorer(compound, TopAbs_FACE)
        while explorer.More():
            occ_faces.append(topods.Face(explorer.Current()))
            explorer.Next()
        if not occ_faces:
            registry._cached_match_bundle = (compound, (), None)
            return registry, compound, (), None
        try:
            groups = seam_split_groups(occ_faces)
        except Exception:
            groups = None
        occ_with_attrs = tuple((f, occ_face_attrs(f)) for f in occ_faces)
        bundle = (compound, occ_with_attrs, groups)
        registry._cached_match_bundle = bundle
    _, occ_with_attrs, groups = bundle
    return registry, compound, occ_with_attrs, groups


def _warm_named_face_matches(part) -> str:
    """Bind every native named face the product way, then stamp the cache.

    ``NamedFace.edges`` is still what the characterisations read. This
    only front-loads the per-name ``assign_matches_multi`` (independent
    once the attr bundle exists) so a dense part does not pay it
    serially on one core.

    Returns ``parallel``, ``sequential``, ``fallback``, or ``empty``.
    """
    from kenforma.drawing.binding import expected_attrs
    from kenforma.drawing.binding.match import score_match
    from kenforma.geometry.face import _union_same_side_operands
    from kenforma.geometry.step_import import node_is_import_step

    faces = list(part.named_faces())
    if not faces:
        return 'empty'
    _registry, compound, occ_with_attrs, groups = _ensure_match_bundle(part)
    if compound is None or not occ_with_attrs:
        return 'empty'

    pending = []
    for face in faces:
        remembered = getattr(face, '_cached_matched_occ_faces', None)
        if remembered is not None and remembered[0] is compound:
            continue
        if face.created_by and node_is_import_step(part, face.created_by):
            continue
        pending.append(face)
    if not pending:
        return 'empty'

    workers = _match_pool_workers(len(pending))
    if workers == 1 or len(pending) < _PARALLEL_MATCH_MIN_FACES:
        for face in pending:
            face._matched_occ_faces()
        return 'sequential'

    jobs = []
    for face in pending:
        expected = expected_attrs(face, part)
        extra_groups = []
        partner_id = expected.get('same_side_partner')
        if partner_id:
            plane = [
                index
                for index, (_face, attrs) in enumerate(occ_with_attrs)
                if score_match(expected, attrs) <= 1e-9
            ]
            if (len(plane) == 2
                    and _union_same_side_operands(
                        part, face.identifier, partner_id)):
                extra_groups.append(plane)
        status = getattr(face, 'status', None)
        status_value = getattr(status, 'value', None)
        jobs.append((face.identifier, expected, extra_groups, status_value))

    attr_dicts = [dict(attrs) for _face, attrs in occ_with_attrs]
    base_groups = [list(group) for group in (groups or ())]
    slices = [jobs[i::workers] for i in range(workers)]
    payloads = [
        {'attrs': attr_dicts, 'groups': base_groups, 'jobs': slice_jobs}
        for slice_jobs in slices
        if slice_jobs
    ]
    try:
        with ProcessPoolExecutor(
            max_workers=len(payloads),
            mp_context=get_context('spawn'),
        ) as pool:
            rows = list(pool.map(_assign_name_slice, payloads))
    except Exception:
        for face in pending:
            face._matched_occ_faces()
        return 'fallback'

    by_id = {}
    for row in rows:
        by_id.update(row)
    if set(by_id) != {face.identifier for face in pending}:
        # A dropped name would silently shrink the characterisation.
        for face in pending:
            face._matched_occ_faces()
        return 'fallback'

    occ_faces = [occ_face for occ_face, _attrs in occ_with_attrs]
    n_occ = len(occ_faces)
    for face in pending:
        indices = by_id[face.identifier]
        found = tuple(
            occ_faces[index] for index in indices
            if isinstance(index, int) and 0 <= index < n_occ)
        face._cached_matched_occ_faces = (compound, found)
    return 'parallel'


def _measure_part(name, part) -> dict:
    """One walk of ``named_faces``: all four characterisations."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Circle
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    stats = _empty_stats()
    stats['n_parts'] = 1
    for face in part.named_faces():
        edges = face.edges
        if not edges:
            continue
        stats['faces_with_edges'] += 1
        keys = [_start_key(e._occ_edge) for e in edges]
        if len(set(keys)) != len(keys):
            stats['faces_tied_start'] += 1

        triples = []
        for edge in edges:
            curve = BRepAdaptor_Curve(edge._occ_edge)
            u0, u1 = curve.FirstParameter(), curve.LastParameter()
            triples.append((_point_key(curve, u0),
                            _point_key(curve, (u0 + u1) / 2.0),
                            _point_key(curve, u1)))
        counts = collections.Counter(triples)
        if any(v > 1 for v in counts.values()):
            stats['faces_tied_triple'] += 1
            endpoint_keys = [_endpoint_key(e._occ_edge) for e in edges]
            by_triple = collections.defaultdict(set)
            for triple, key in zip(triples, endpoint_keys):
                by_triple[triple].add(key)
            stats['ties_between_different_curves'] += sum(
                1 for triple, keyset in by_triple.items()
                if counts[triple] > 1 and len(keyset) > 1)

        predicted = _predicted_side_edges(part, face)
        if predicted is not None:
            stats['answered'] += 1
            actual = collections.Counter(
                _endpoint_key(e._occ_edge) for e in edges)
            if not (predicted - actual):
                stats['exact'] += 1
            elif len(stats['offenders']) < 5:
                stats['wrong'] += 1
                stats['offenders'].append(f'{name}:{face.identifier}')
            else:
                stats['wrong'] += 1

        for edge in edges:
            curve = BRepAdaptor_Curve(edge._occ_edge)
            if curve.GetType() != GeomAbs_Circle:
                continue
            span = abs(curve.LastParameter() - curve.FirstParameter())
            if abs(span - 2.0 * math.pi) > 1e-5:
                continue
            circle = curve.Circle()
            loc = circle.Location()
            axis = circle.Axis().Direction()
            radius = circle.Radius()
            start = curve.Value(curve.FirstParameter())
            x_dir = gp_Ax2(gp_Pnt(loc.X(), loc.Y(), loc.Z()),
                           gp_Dir(axis.X(), axis.Y(), axis.Z())
                           ).XDirection()
            predicted_pt = (loc.X() + radius * x_dir.X(),
                            loc.Y() + radius * x_dir.Y(),
                            loc.Z() + radius * x_dir.Z())
            if math.dist((start.X(), start.Y(), start.Z()),
                         predicted_pt) < 1e-6:
                stats['agree'] += 1
            else:
                stats['disagree'] += 1
    return stats


def _measure_stem(stem: str) -> dict:
    """Child-process entry: build one example, measure, drop the solid."""
    from kenforma.runner import KenformaRunner

    started = time.perf_counter()
    result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
    part = getattr(result, 'part', None)
    if part is None:
        return _empty_stats()
    _warm_named_face_matches(part)
    stats = _measure_part(stem, part)
    elapsed = time.perf_counter() - started
    stats['elapsed_s'] = elapsed
    print(
        f'gpu-edge measure {stem}: {elapsed:.3f}s '
        f'faces_with_edges={stats["faces_with_edges"]}',
        flush=True,
    )
    return stats


@pytest.fixture(scope='module', params=_SHARD_PARAMS)
def shard_measurements(request):
    """One packed bin of ``examples/``, measured once for this worker."""
    shard_id = request.param
    # Record the selected bin before OCC may skip. Otherwise ``-k shard0``
    # publishes nothing, the controller sees an empty dir, and the run
    # passes with zero asserts (C2).
    _publish_shard('selected', shard_id, {})
    pytest.importorskip('OCC.Core', reason='needs the built solids')
    stems = _shard_stems(shard_id)
    workers = _pool_workers(len(stems))
    if workers == 1:
        rows = [_measure_stem(stem) for stem in stems]
    else:
        # Spawn, not fork: OCC's C++ state is not fork-safe. The same
        # pattern as tests/test_step_foreign_roundtrip.py. Children
        # return pickleable dicts; the TopoDS handles stay in the child.
        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=get_context('spawn'),
            initializer=_mark_nested_measure_child,
        ) as pool:
            rows = list(pool.map(_measure_stem, stems))
    stats = _combine_stats(rows)
    stats['shard_id'] = shard_id
    return stats


# ── 1. the identifier is not determined by the geometry ──────────────────────

def test_the_edge_sort_key_ties_on_most_shipped_faces(shard_measurements):
    """``edge_<N>``'s index comes from OCC traversal order, not geometry.

    ``NamedFace.edges`` sorts by *3D start point rounded to 1 µm*, and
    every edge meeting another at a vertex shares that key with it —
    which is most of them. Python's sort is stable, so the tie falls
    through to ``TopExp_Explorer`` order, and nothing outside OCC can
    reproduce that.

    **This is the measurement that rules out route 2 of #397 producing
    identifiers**, and it is a defect in its own right: the docstring
    promises an order "stable across part edits", and on 4 faces in 5
    that stability rests on the explorer rather than on the rule the
    docstring names. The proposed fix is in the doc: sort on the full
    ``(start, mid, end)`` triple the same file already computes for
    de-duplication, made direction-free. Nothing in ``examples/`` or
    ``drawings/`` names an ``edge_<N>``, so the renumbering costs
    nothing outside the tests that pin indices.
    """
    combined = _publish_shard(
        'start_key', shard_measurements['shard_id'], shard_measurements)
    if combined is None:
        return

    assert combined['n_parts'] >= 20, combined['n_parts']
    assert combined['faces_with_edges'] > 500, combined['faces_with_edges']
    fraction = combined['faces_tied_start'] / combined['faces_with_edges']
    assert fraction > 0.6, (
        f"only {combined['faces_tied_start']} of "
        f"{combined['faces_with_edges']} faces ({fraction:.1%}) have "
        f'a tied start key. If this has fallen sharply the sort rule has '
        f'changed — re-read docs/gpu-edge-pick-route2-2026-09-09.md, which '
        f'measured 621 of 788 (78.8%) on 2026-09-09.'
    )


def test_the_full_triple_key_ties_only_where_the_curves_are_identical(
        shard_measurements):
    """The proposed fix leaves ties only where they cannot matter.

    Sorting on ``(start, mid, end)`` still ties on the seam of every
    cylinder and cone, because a cylinder's wire really does traverse
    its seam twice and ``NamedFace.edges`` keeps both deliberately. Those
    two edges are *the same curve*, so which of them takes index N is
    not a choice anything can observe — which is what makes the triple
    key a usable rule where the start point alone is not.

    Pinned as an upper bound: if a future sort ties *more* than the
    identical-curve floor, it has stopped being determined by geometry
    again.
    """
    combined = _publish_shard(
        'triple_key', shard_measurements['shard_id'], shard_measurements)
    if combined is None:
        return

    assert combined['faces_with_edges'] > 500
    assert combined['ties_between_different_curves'] == 0, (
        f"{combined['ties_between_different_curves']} faces have two "
        f'*different* curves agreeing at start, midpoint and end. The '
        f'triple key would not be a geometric order for those, and the '
        f'fix in docs/gpu-edge-pick-route2-2026-09-09.md needs re-deriving.'
    )
    assert combined['faces_tied_triple'] < combined['faces_with_edges'], (
        'the triple key should separate strictly more faces than the start '
        'point alone'
    )


# ── 2. the geometry itself does not survive the booleans ─────────────────────

def test_a_tree_only_edge_derivation_is_wrong_on_most_shipped_side_faces(
        shard_measurements):
    """Route 2's own arithmetic, measured against the solid.

    #397 priced the edge pick from the *face* histogram — 87 % of shipped
    named faces are planes, cones or cylinders, all of which
    ``expected_attrs`` predicts analytically. The step that does not
    follow is that a face's **boundary** is predictable too. A surface
    survives a boolean; its boundary does not. ``coffee_mug``'s handle is
    welded into the mug's barrel, so every one of its four side faces is
    trimmed short of the profile the sketch draws; ``gusset_weldment``
    is two plates welded at a tee, and the same happens on both.

    So the derivation above is right about the profile and wrong about
    the solid, and there is no test in the feature tree that separates
    the two — which for a pick is the worst available failure: a
    confident name for an edge that is not under the cursor.
    """
    combined = _publish_shard(
        'side_faces', shard_measurements['shard_id'], shard_measurements)
    if combined is None:
        return

    assert combined['answered'] > 100, combined['answered']
    assert combined['wrong'] > combined['exact'], (
        f'the tree-only derivation now matches the solid on '
        f"{combined['exact']} of {combined['answered']} side faces and "
        f"misses on {combined['wrong']}. If it has become "
        f'mostly right, route 2 is back on the table and '
        f'docs/gpu-edge-pick-route2-2026-09-09.md should be revisited '
        f'rather than this assertion relaxed. Sample misses: '
        f"{', '.join(combined['offenders'])}"
    )


# ── 3. a full circle's parameterisation origin is OCC's, not the tree's ──────

def test_a_full_circles_start_point_is_not_the_default_ax2_rule_everywhere(
        shard_measurements):
    """Where a full circle begins is not derivable from the feature tree.

    An unsplit cylinder's seam sits at its surface's parameterisation
    origin, so an edge predictor that wanted to place the seam would have
    to know where OCC starts the circle. The obvious guess — the X
    direction ``gp_Ax2(centre, axis)`` computes for itself — is right for
    most full circles and wrong for the ones on revolved surfaces, whose
    origin follows the revolve's start profile instead.

    The sample is full closed circles only (parameter span ``2π``).
    Trimmed arcs start at the trim point, and 1117 of the disagreements
    in the old mixed count were those arcs. OCC measured 797 agree and
    180 disagree on the full circles (review 5315731598). Mostly right
    is what makes the guess tempting, and not always right is what
    makes it unusable.
    """
    combined = _publish_shard(
        'circles', shard_measurements['shard_id'], shard_measurements)
    if combined is None:
        return

    total = combined['agree'] + combined['disagree']
    assert total > 500, total
    assert combined['agree'] > combined['disagree'], (
        f"the default gp_Ax2 X direction predicts only {combined['agree']} "
        f'of {total} full-circle starts'
    )
    assert combined['disagree'] > 0, (
        'every full circle now starts where gp_Ax2 would put it. If that '
        'is really true the seam becomes predictable and '
        'docs/gpu-edge-pick-route2-2026-09-09.md item 3 is obsolete — check '
        'before deleting this, because the 404 exceptions of 2026-09-09 were '
        'all on revolved surfaces and examples/ may simply have lost them.'
    )


def test_match_pool_is_serial_inside_a_shard_child(monkeypatch):
    """C3: a stem-pool child must not open its own match pool."""
    monkeypatch.setenv(NESTED_ENV, '1')
    assert _match_pool_workers(100) == 1


def test_parallel_bind_matches_product_named_face_binding(monkeypatch):
    """C1: stamped winners equal a fresh product ``_matched_occ_faces``.

    Forces the parallel path on a small example (threshold 1, two
    match workers) so the pin does not rebuild ``castle_dice_tower``.
    """
    pytest.importorskip('OCC.Core', reason='IsSame on the product faces')
    from kenforma.geometry.step_import import node_is_import_step
    from kenforma.runner import KenformaRunner

    monkeypatch.setattr(
        sys.modules[__name__], '_PARALLEL_MATCH_MIN_FACES', 1)
    monkeypatch.setattr(
        sys.modules[__name__], '_match_pool_workers', lambda _n: 2)

    result = KenformaRunner().run(str(EXAMPLES / 'open_box.kenforma'))
    part = getattr(result, 'part', None)
    assert part is not None

    product = {}
    for face in part.named_faces():
        product[face.identifier] = face._matched_occ_faces()
        face._cached_matched_occ_faces = None

    mode = _warm_named_face_matches(part)
    assert mode == 'parallel', mode

    compared = 0
    for face in part.named_faces():
        if face.created_by and node_is_import_step(part, face.created_by):
            continue
        stamped = getattr(face, '_cached_matched_occ_faces', None)
        assert stamped is not None, face.identifier
        _compound, found = stamped
        prod = product[face.identifier]
        assert len(found) == len(prod), (
            f'{face.identifier}: parallel {len(found)} product {len(prod)}')
        for left, right in zip(found, prod):
            assert left.IsSame(right), face.identifier
        compared += 1
    assert compared > 0
