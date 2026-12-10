"""
Identical-result and work-count pins for clash/report on the open.

#3252 chunk 4 / #2906 item 3. The 10k distinct open's leftover seconds
are clash/report. A cached per-instance AABB plus sweep-and-prune
keeps exact-interference calls well below C(n, 2). Hits and the
chrome report stay identical to the all-pairs walk.

Wall-clock is not an assertion. These pins fail on revert of the
broad phase, and they fail if a shipped or bench pair set moves.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import math
import os
import random
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import gen_scale_assembly as gen  # noqa: E402

from kenforma.assembly.clash import (
    _UNBOUNDED_BOX,
    _aabb_transform,
    _overlap,
    _sweep_and_prune_pairs,
    all_pairs_clash_path,
    last_clash_work,
    reset_clash_work,
)
from kenforma.runner import KenformaRunner
from kenforma.ui.interference import clash_rows, report_clashes


N_DISTINCT = 40
SEED = 0
#: C(40, 2) = 780. Upper bound on AABB survivors (main 77e1aaf2,
#: seed 0, scipy finite-diff poses). The exact count depends on the
#: solved poses (JAX autodiff vs scipy). kenforma-801 gave 104 vs
#: 115 on the VM, both on OCC 8.0.1. A revert of the sweep walks
#: all 780 and fails the ``<=``. Identity against all-pairs is the
#: env-robust invariant.
MAX_EXACT_PAIRS_N40 = 115

SHIPPED = (
    'starfighter.kenforma',
    'bolt_stack.kenforma',
    'engine_mount.kenforma',
    'angle_bracket.kenforma',
)


def _brute_pairs(boxes):
    pairs = []
    for i, a in enumerate(boxes):
        if a is None:
            continue
        for j, b in enumerate(boxes[i + 1:], start=i + 1):
            if b is None:
                continue
            if _overlap(a, b) is not None:
                pairs.append((i, j))
    return pairs


def _hit_tuples(hits):
    return [(hit.a, hit.b, round(float(hit.distance_si), 12)) for hit in hits]


def _report_payload(report):
    return {
        'pairs': _hit_tuples(report.clashes),
        'rows': clash_rows(report),
        'unavailable': report.unavailable,
    }


def _open_distinct(tmp_path, n=N_DISTINCT):
    manifest = gen.generate(
        'distinct', n, tmp_path, seed=SEED, mates_per_instance=2,
    )
    result = KenformaRunner().run(manifest['forms']['explicit']['path'])
    assert result.success, result.errors
    assert result.assembly is not None
    return result.assembly


def test_sweep_and_prune_emits_only_overlapping_index_pairs():
    """Pure-Python pin: the broad phase matches ``_overlap``."""
    boxes = [
        (0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
        (2.0, 0.0, 0.0, 3.0, 1.0, 1.0),
        (0.5, 0.5, 0.5, 1.5, 1.5, 1.5),
        None,
        (1.0, 0.0, 0.0, 1.0, 1.0, 1.0),
    ]
    got = _sweep_and_prune_pairs(boxes)
    brute = _brute_pairs(boxes)
    assert got == brute
    assert (0, 2) in got
    assert (0, 4) in got
    assert (0, 1) not in got

    # Equal-xmin ties stay stable (sort is xmin then insertion).
    tied = [
        (0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
        (0.0, 2.0, 0.0, 1.0, 3.0, 1.0),
        (0.0, 0.5, 0.0, 0.5, 1.5, 1.0),
    ]
    assert _sweep_and_prune_pairs(tied) == _brute_pairs(tied)
    assert (0, 2) in _sweep_and_prune_pairs(tied)

    # Active-list expiry: A is gone before C is considered; B overlaps both.
    chain = [
        (0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
        (0.5, 0.0, 0.0, 2.5, 1.0, 1.0),
        (2.0, 0.0, 0.0, 3.0, 1.0, 1.0),
    ]
    chained = _sweep_and_prune_pairs(chain)
    assert chained == _brute_pairs(chain)
    assert (0, 1) in chained and (1, 2) in chained
    assert (0, 2) not in chained

    # An unbounded box itself stays a candidate against every finite box.
    unbounded = [
        (0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
        _UNBOUNDED_BOX,
        (3.0, 0.0, 0.0, 4.0, 1.0, 1.0),
    ]
    got_unbounded = _sweep_and_prune_pairs(unbounded)
    assert got_unbounded == _brute_pairs(unbounded)
    assert (0, 1) in got_unbounded and (1, 2) in got_unbounded
    assert (0, 2) not in got_unbounded


_PHASE_KEYS = (
    'precheck_s', 'extrema_s', 'grid_s', 'vertex_s', 'probe_s',
    'shell_contained_s', 'placement_s',
)


def test_work_counters_start_at_zero():
    """QA2 N1/N2: reset after a non-zero seed equals the zero dict."""
    clash_mod = importlib.import_module('kenforma.assembly.clash')
    for key in ('exact_pairs', 'extrema', 'broad_pairs', 'pool_fallbacks'):
        clash_mod._WORK[key] = 9
    for key in _PHASE_KEYS:
        clash_mod._WORK[key] = 1.5
    reset_clash_work()
    expected = {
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
    assert last_clash_work() == expected
    for key in _PHASE_KEYS:
        assert key in expected
        assert isinstance(expected[key], float)


def test_clash_worker_count_env_and_xdist(monkeypatch):
    """QA2 N3: env wins; '', 'abc' fall through; xdist default 1."""
    from kenforma.assembly.clash import _clash_worker_count

    monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '0')
    monkeypatch.delenv('PYTEST_XDIST_WORKER', raising=False)
    assert _clash_worker_count() == 1

    monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '')
    monkeypatch.setenv('PYTEST_XDIST_WORKER', 'gw0')
    assert _clash_worker_count() == 1

    monkeypatch.setenv('KENFORMA_CLASH_WORKERS', 'abc')
    assert _clash_worker_count() == 1

    monkeypatch.delenv('KENFORMA_CLASH_WORKERS')
    assert _clash_worker_count() == 1

    monkeypatch.delenv('PYTEST_XDIST_WORKER')
    monkeypatch.setattr(os, 'cpu_count', lambda: None)
    assert _clash_worker_count() == 1

    monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '4')
    monkeypatch.setenv('PYTEST_XDIST_WORKER', 'gw1')
    assert _clash_worker_count() == 4


@pytest.mark.occ
class TestClashReportSpeed:

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')
        reset_clash_work()

    def test_shipped_assemblies_keep_pairs_and_report(self):
        """Correctness pin vs the all-pairs walk. Fails if a hit moves."""
        from kenforma.assembly.clash import find_clashes

        examples = ROOT / 'examples'
        for name in SHIPPED:
            result = KenformaRunner().run(str(examples / name))
            assert result.success, (name, result.errors)
            assembly = result.assembly
            assert assembly is not None
            reset_clash_work()
            with all_pairs_clash_path():
                base_hits = find_clashes(assembly)
                base_report = _report_payload(report_clashes(assembly))
            reset_clash_work()
            head_hits = find_clashes(assembly)
            head_report = _report_payload(report_clashes(assembly))
            assert _hit_tuples(head_hits) == _hit_tuples(base_hits), name
            assert head_report == base_report, name

    def test_distinct_bench_pairs_and_report_match_all_pairs(self, tmp_path):
        """1k-family identity at N=40 (same generator, seed 0)."""
        from kenforma.assembly.clash import find_clashes

        assembly = _open_distinct(tmp_path)
        assert assembly.n_instances == N_DISTINCT
        reset_clash_work()
        with all_pairs_clash_path():
            base_hits = find_clashes(assembly)
            base_report = _report_payload(report_clashes(assembly))
        reset_clash_work()
        head_hits = find_clashes(assembly)
        head_report = _report_payload(report_clashes(assembly))
        assert _hit_tuples(head_hits) == _hit_tuples(base_hits)
        assert head_report == base_report

    def test_distinct_open_exact_pairs_stay_at_the_aabb_survivors(
            self, tmp_path):
        """Work-count pin. Fails if the broad phase is reverted.

        Survivors stay well below C(40, 2)=780. The exact count
        depends on the solved poses (JAX autodiff vs scipy
        finite-difference backend). kenforma-801 gave 104 vs 115
        on the VM, both on OCC 8.0.1. Identity against all-pairs
        is the env-robust invariant. ``MAX_EXACT_PAIRS_N40`` (115,
        recorded on main 77e1aaf2) is the upper bound.
        """
        from kenforma.assembly.clash import find_clashes

        assembly = _open_distinct(tmp_path)
        assert assembly.n_instances == N_DISTINCT
        n_pairs = N_DISTINCT * (N_DISTINCT - 1) // 2
        assert n_pairs == 780

        # Hits, outcome rows, and the chrome report match the
        # unculled walk on this same assembly.
        _assert_matches_all_pairs(assembly)
        reset_clash_work()
        with all_pairs_clash_path():
            base_report = _report_payload(report_clashes(assembly))
        reset_clash_work()
        assert _report_payload(report_clashes(assembly)) == base_report

        # Clean walk: ``exact_pairs`` is the SAP-survivor count.
        reset_clash_work()
        hits = find_clashes(assembly)
        work = last_clash_work()
        assert 0 < work['exact_pairs'] <= MAX_EXACT_PAIRS_N40
        assert 0 < work['broad_pairs'] <= MAX_EXACT_PAIRS_N40
        assert work['exact_pairs'] < n_pairs
        assert work['extrema'] <= MAX_EXACT_PAIRS_N40
        assert len(hits) <= work['exact_pairs']

    def test_turbojet_pairs_stay_empty(self):
        from kenforma.assembly.clash import find_clashes
        from tests.clash_pins import TURBOJET_CLASHES
        from tests.turbojet_fixture import load_turbojet

        result = load_turbojet()
        reset_clash_work()
        with all_pairs_clash_path():
            base = _hit_tuples(find_clashes(result.assembly))
        reset_clash_work()
        head = _hit_tuples(find_clashes(result.assembly))
        assert head == base
        assert {frozenset((a, b)) for a, b, _d in head} == TURBOJET_CLASHES
        report = report_clashes(result.assembly)
        assert report.unavailable is None
        assert clash_rows(report) == []


def _identity():
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


@pytest.mark.occ
def test_aabb_transform_contains_rotated_reflected_and_scaled_boxes():
    """Eight-corner box contains the gp_Trsf image of every corner.

    Needs OCC (``gp_Trsf``). Not a pure-Python pin; the unmarked
    sweep-and-prune tests above are the pure-Python broad-phase pins.
    """
    pytest.importorskip('OCC.Core', reason='gp_Trsf is the placed map')
    from kenforma.assembly.clash import _gp_trsf

    box = (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    nan_box = (float('nan'), 0.0, 0.0, 1.0, 1.0, 1.0)
    assert _aabb_transform(nan_box, _identity()) == _UNBOUNDED_BOX
    assert _overlap(_UNBOUNDED_BOX, box) is not None
    assert _aabb_transform(_UNBOUNDED_BOX, _identity()) == _UNBOUNDED_BOX

    angle = math.pi / 2.0
    c, s = math.cos(angle), math.sin(angle)
    rotated = [
        [c, -s, 0.0, 0.0],
        [s, c, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    reflected = [
        [-1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    scaled = [
        [2.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    for matrix in (_identity(), rotated, reflected, scaled):
        world = _aabb_transform(box, matrix)
        assert world is not None
        assert _box_is_finite_or_unbounded(world)
        t = _gp_trsf(matrix)
        for x in (0.0, 1.0):
            for y in (0.0, 1.0):
                for z in (0.0, 1.0):
                    wx = (t.Value(1, 1) * x + t.Value(1, 2) * y
                          + t.Value(1, 3) * z + t.Value(1, 4))
                    wy = (t.Value(2, 1) * x + t.Value(2, 2) * y
                          + t.Value(2, 3) * z + t.Value(2, 4))
                    wz = (t.Value(3, 1) * x + t.Value(3, 2) * y
                          + t.Value(3, 3) * z + t.Value(3, 4))
                    assert world[0] - 1e-12 <= wx <= world[3] + 1e-12
                    assert world[1] - 1e-12 <= wy <= world[4] + 1e-12
                    assert world[2] - 1e-12 <= wz <= world[5] + 1e-12
    # Raw diag(2,1,1) would be [0,2]×[0,1]×[0,1]; gp_Trsf is ~1.26³.
    scaled_world = _aabb_transform(box, scaled)
    assert scaled_world[3] < 1.5


def _box_is_finite_or_unbounded(box):
    if box == _UNBOUNDED_BOX:
        return True
    return all(math.isfinite(v) for v in box)


def test_sweep_and_prune_matches_brute_force_randomized():
    """Seeded SAP equals brute ``_overlap``. Under 1 s, no OCC."""
    rng = random.Random(0)
    for _ in range(200):
        n = rng.randint(2, 60)
        boxes = []
        for _i in range(n):
            if rng.random() < 0.05:
                boxes.append(None)
                continue
            if rng.random() < 0.15:
                # Integer-grid, including zero-extent (flush) and xmin ties.
                x0 = float(rng.randint(-4, 4))
                y0 = float(rng.randint(-4, 4))
                z0 = float(rng.randint(-4, 4))
                x1 = x0 + float(rng.randint(0, 3))
                y1 = y0 + float(rng.randint(0, 3))
                z1 = z0 + float(rng.randint(0, 3))
                boxes.append((x0, y0, z0, x1, y1, z1))
            else:
                x0 = rng.uniform(-5.0, 5.0)
                y0 = rng.uniform(-5.0, 5.0)
                z0 = rng.uniform(-5.0, 5.0)
                boxes.append((
                    x0, y0, z0,
                    x0 + rng.uniform(0.0, 3.0),
                    y0 + rng.uniform(0.0, 3.0),
                    z0 + rng.uniform(0.0, 3.0),
                ))
        # A third "rotated" conservative box (fat AABB of a diamond).
        if n >= 3 and boxes[2] is not None:
            x0, y0, z0, x1, y1, z1 = boxes[2]
            cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            hx, hy = 0.5 * (x1 - x0), 0.5 * (y1 - y0)
            fat = math.hypot(hx, hy)
            boxes[2] = (cx - fat, cy - fat, z0, cx + fat, cy + fat, z1)
        assert _sweep_and_prune_pairs(boxes) == _brute_pairs(boxes)


def _mm_units():
    from kenforma.units import UnitSystem, degree, mm
    return UnitSystem(length=mm, angle=degree)


def _mm_cube(name, size=10.0):
    from kenforma.part import Material, Part
    from kenforma.units import mm
    part = Part(units=_mm_units(), name=name, material=Material.aluminum())
    s = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (s, 0 * mm), (s, s), (0 * mm, s)])
        return sk

    part.extrude(outline, depth=s, name=name)
    from kenforma.assembly import PartInstance
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=part, units=_mm_units(),
    )


def _mm_l(name):
    from kenforma.assembly import PartInstance
    from kenforma.part import Material, Part
    from kenforma.units import mm
    part = Part(units=_mm_units(), name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 6 * mm),
            (6 * mm, 6 * mm), (6 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=6 * mm, name=name)
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=part, units=_mm_units(),
    )


def _asm(*instances):
    from kenforma.assembly import Assembly
    asm = Assembly(name='broad_id', units=_mm_units())
    asm._instances.extend(instances)
    return asm


def _assert_matches_all_pairs(assembly, *, expect_hit=None, expect_labels=None):
    from kenforma.assembly.clash import find_clashes
    base_rows = []
    with all_pairs_clash_path():
        base = find_clashes(assembly, outcomes=base_rows)
    head_rows = []
    head = find_clashes(assembly, outcomes=head_rows)
    assert _hit_tuples(head) == _hit_tuples(base)
    assert head_rows == base_rows
    if expect_hit is True:
        assert head
    elif expect_hit is False:
        assert head == []
    if expect_labels is not None:
        assert {row[2] for row in head_rows} == set(expect_labels)
    return head, head_rows


def _assert_production_matches_all_pairs(assembly):
    """outcomes=None (production walk) vs the unculled walk."""
    from kenforma.assembly.clash import find_clashes
    with all_pairs_clash_path():
        base = find_clashes(assembly)
        base_report = _report_payload(report_clashes(assembly))
    head = find_clashes(assembly)
    head_report = _report_payload(report_clashes(assembly))
    assert _hit_tuples(head) == _hit_tuples(base)
    assert head_report == base_report
    return head


def _mm_cyl(name, radius=5.0, height=10.0):
    from kenforma.assembly import PartInstance
    from kenforma.part import Material, Part
    from kenforma.units import mm
    part = Part(units=_mm_units(), name=name, material=Material.aluminum())
    r = radius * mm
    h = height * mm

    @part.sketch(part.XZ_plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (r, 0 * mm), (r, h), (0 * mm, h),
        ])
        return sk

    part.revolve(profile, name=name)
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=part, units=_mm_units(),
    )


def _diagonal_gap_cube(name, radius, gap, size=2.0):
    """Cube on the +X/+Y diagonal, ``gap`` mm outside a Z-cylinder."""
    from kenforma.units import mm
    inset = (radius + gap) / math.sqrt(2.0)
    cube = _mm_cube(name, size=size)
    cube.translate(inset * mm, inset * mm, 0 * mm)
    return cube


@pytest.mark.occ
class TestFindClashesBroadPhaseIdentity:
    """Pairs, hits, and outcomes equal the unculled walk."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')
        reset_clash_work()

    def test_non_uniform_scale_instance_matches_all_pairs(self):
        """A1: diag(2,1,1) unit cube vs a cube at y=1.1. Must keep the hit."""
        a = _mm_cube('scaled', size=1.0)
        t = np.eye(4)
        t[0, 0] = 2.0
        a.set_transform(t)
        b = _mm_cube('neighbour', size=1.0)
        from kenforma.units import mm
        b.translate(0 * mm, 1.1 * mm, 0 * mm)
        head, rows = _assert_matches_all_pairs(
            _asm(a, b), expect_hit=True,
        )
        assert {frozenset((h.a, h.b)) for h in head} == {
            frozenset({'scaled', 'neighbour'}),
        }
        assert any(row[2] == 'clash' for row in rows)

    def test_rotated_off_axis_edge_is_a_hit(self):
        a = _mm_cube('A', size=10.0)
        b = _mm_cube('B', size=10.0)
        angle = math.radians(45.0)
        c, s = math.cos(angle), math.sin(angle)
        turn = np.eye(4)
        turn[0, 0], turn[0, 1] = c, -s
        turn[1, 0], turn[1, 1] = s, c
        to_origin = np.eye(4)
        to_origin[:3, 3] = (-0.005, -0.005, -0.005)
        cx = (10.0 + 5.0 * math.sqrt(2.0) - 0.5) / 1000.0
        to_center = np.eye(4)
        to_center[:3, 3] = (cx, 0.005, 0.005)
        b.set_transform(to_center @ turn @ to_origin)
        _assert_matches_all_pairs(_asm(a, b), expect_hit=True)

    def test_rotated_off_axis_clear_is_not_aabb(self):
        """Rotated cylinder; conservative AABBs overlap, solids stay clear.

        The cube sits ~0.94 mm outside an unrotated r=5 cylinder
        (4.2√2 − 5). A 25°/20° tilt keeps the boxes overlapping
        while the solids miss.
        """
        from kenforma.units import degree, mm
        a = _mm_cyl('cyl', radius=5.0, height=10.0)
        a.rotate_x(25 * degree)
        a.rotate_y(20 * degree)
        corner = _mm_cube('corner', size=2.0)
        corner.translate(4.2 * mm, 4.2 * mm, 0 * mm)
        head, rows = _assert_matches_all_pairs(
            _asm(a, corner), expect_hit=False,
        )
        assert head == []
        assert rows
        assert {row[2] for row in rows} <= {'proven', 'gap', 'contact'}
        assert 'aabb' not in {row[2] for row in rows}

    def test_mirrored_l_reaches_only_the_negative_neighbour(self):
        ell = _mm_l('ell')
        t = np.eye(4)
        t[0, 0] = -1.0
        ell.set_transform(t)
        nbr = _mm_cube('nbr', size=8.0)
        from kenforma.units import mm
        nbr.translate(-16 * mm, 0 * mm, 0 * mm)
        far = _mm_cube('far', size=8.0)
        far.translate(20 * mm, 0 * mm, 0 * mm)
        head, _rows = _assert_matches_all_pairs(_asm(ell, nbr, far))
        names = {frozenset((h.a, h.b)) for h in head}
        assert frozenset({'ell', 'nbr'}) in names
        assert frozenset({'ell', 'far'}) not in names

    def test_contained_box_is_a_hit(self):
        outer = _mm_cube('outer', size=50.0)
        inner = _mm_cube('inner', size=10.0)
        from kenforma.units import mm
        inner.translate(20 * mm, 20 * mm, 20 * mm)
        head, rows = _assert_matches_all_pairs(
            _asm(outer, inner), expect_hit=True,
        )
        assert {row[2] for row in rows} <= {'shell', 'clash'}

    def test_flush_face_contact_is_never_aabb(self):
        a = _mm_cube('left', size=10.0)
        b = _mm_cube('right', size=10.0)
        from kenforma.units import mm
        b.translate(10 * mm, 0 * mm, 0 * mm)
        _assert_matches_all_pairs(
            _asm(a, b), expect_hit=False, expect_labels={'contact'},
        )

    def test_overlap_2e4_is_a_clash(self):
        a = _mm_cube('a', size=10.0)
        b = _mm_cube('b', size=10.0)
        from kenforma.units import mm
        b.translate((10.0 - 2e-4) * mm, 0 * mm, 0 * mm)
        _assert_matches_all_pairs(
            _asm(a, b), expect_hit=True, expect_labels={'clash'},
        )

    def test_gap_5e5_matches_all_pairs(self):
        """Band-edge gap 5e-5 mm. Boxes miss, so both paths say aabb."""
        a = _mm_cube('a', size=10.0)
        b = _mm_cube('b', size=10.0)
        from kenforma.units import mm
        b.translate((10.0 + 5e-5) * mm, 0 * mm, 0 * mm)
        _head, rows = _assert_matches_all_pairs(
            _asm(a, b), expect_hit=False,
        )
        assert {row[2] for row in rows} == {'aabb'}

    def test_gap_2e4_matches_all_pairs(self):
        """Band-edge gap 2e-4 mm. Boxes miss, so both paths say aabb."""
        a = _mm_cube('a', size=10.0)
        b = _mm_cube('b', size=10.0)
        from kenforma.units import mm
        b.translate((10.0 + 2e-4) * mm, 0 * mm, 0 * mm)
        _head, rows = _assert_matches_all_pairs(
            _asm(a, b), expect_hit=False,
        )
        assert {row[2] for row in rows} == {'aabb'}

    def test_band_gap_5e5_overlapping_aabbs_match_all_pairs(self):
        """Gap 5e-5 mm on the cylinder diagonal; AABBs overlap, so both paths probe."""
        a = _mm_cyl('cyl', radius=5.0, height=10.0)
        b = _diagonal_gap_cube('corner', radius=5.0, gap=5e-5)
        _head, rows = _assert_matches_all_pairs(
            _asm(a, b), expect_hit=False,
        )
        labels = {row[2] for row in rows}
        assert labels
        assert 'aabb' not in labels
        assert labels <= {'proven', 'gap', 'contact'}

    def test_band_gap_2e4_overlapping_aabbs_match_all_pairs(self):
        """Gap 2e-4 mm on the cylinder diagonal; AABBs overlap, so both paths probe."""
        a = _mm_cyl('cyl', radius=5.0, height=10.0)
        b = _diagonal_gap_cube('corner', radius=5.0, gap=2e-4)
        _head, rows = _assert_matches_all_pairs(
            _asm(a, b), expect_hit=False,
        )
        labels = {row[2] for row in rows}
        assert labels
        assert 'aabb' not in labels
        assert labels <= {'proven', 'gap', 'contact'}

    def test_skew_cylinder_matches_all_pairs(self):
        from kenforma.units import degree, mm
        a = _mm_cyl('cyl', radius=4.0, height=12.0)
        a.rotate_x(25 * degree)
        a.rotate_y(20 * degree)
        b = _mm_cube('block', size=10.0)
        b.translate(6 * mm, -2 * mm, 2 * mm)
        head, rows = _assert_matches_all_pairs(_asm(a, b), expect_hit=True)
        assert head
        assert {row[2] for row in rows} & {'shell', 'clash'}

    def test_production_path_hits_and_rows_match_all_pairs(self):
        """outcomes=None walk equals the unculled walk (QA2 M7)."""
        from kenforma.units import mm
        left = _mm_cube('left', size=10.0)
        flush = _mm_cube('flush', size=10.0)
        flush.translate(10 * mm, 0 * mm, 0 * mm)
        inner = _mm_cube('inner', size=4.0)
        inner.translate(3 * mm, 3 * mm, 3 * mm)
        hit = _mm_cube('hit', size=10.0)
        hit.translate(8 * mm, 0 * mm, 0 * mm)
        assembly = _asm(left, flush, inner, hit)
        _assert_production_matches_all_pairs(assembly)
        _assert_matches_all_pairs(assembly)

    def test_seeded_rotated_plates_and_cylinders_match_all_pairs(self):
        """36 plates and cylinders, seeded poses, vs all_pairs.

        Poses are flat (``set_transform`` only; no mate solve).
        QA2 A3: the set must contain a real overlap and a
        shell / contact-band row, not only clear pairs.
        """
        from kenforma.units import mm

        rng = random.Random(3268)
        n = 36
        instances = []
        for i in range(n):
            if i % 3 == 0:
                inst = _mm_cyl(f'c{i}', radius=4.0, height=8.0)
            else:
                inst = _mm_cube(f'p{i}', size=8.0)
            angle = rng.uniform(-0.4, 0.4)
            c, s = math.cos(angle), math.sin(angle)
            turn = np.eye(4)
            turn[0, 0], turn[0, 1] = c, -s
            turn[1, 0], turn[1, 1] = s, c
            col, row = i % 6, i // 6
            # 10 mm pitch (was 30): rotated neighbours can share an AABB.
            turn[0, 3] = (col * 10.0 + rng.uniform(-3.0, 3.0)) / 1000.0
            turn[1, 3] = (row * 10.0 + rng.uniform(-3.0, 3.0)) / 1000.0
            turn[2, 3] = rng.uniform(-1.0, 1.0) / 1000.0
            inst.set_transform(turn)
            instances.append(inst)
        outer = _mm_cube('seed_outer', size=40.0)
        inner = _mm_cube('seed_inner', size=6.0)
        inner.translate(12 * mm, 12 * mm, 12 * mm)
        flush_a = _mm_cube('seed_flush_a', size=10.0)
        flush_b = _mm_cube('seed_flush_b', size=10.0)
        flush_a.translate(0 * mm, 80 * mm, 0 * mm)
        flush_b.translate(10 * mm, 80 * mm, 0 * mm)
        instances.extend([outer, inner, flush_a, flush_b])
        assembly = _asm(*instances)
        head, rows = _assert_matches_all_pairs(assembly)
        _assert_production_matches_all_pairs(assembly)
        assert head
        labels = {row[2] for row in rows}
        assert labels & {'shell', 'contact'}


def _clash_mod():
    return importlib.import_module('kenforma.assembly.clash')


def _force_pool(monkeypatch):
    monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '2')
    monkeypatch.setattr(_clash_mod(), '_POOL_MIN_PAIRS', 1)


def _force_serial(monkeypatch):
    monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '1')


def _spy_pool(monkeypatch):
    """Record only after the real pool returns (A7: entry is not enough)."""
    clash_mod = _clash_mod()
    called = []
    real = clash_mod._pool_survivor_pairs

    def wrapper(*args, **kwargs):
        result = real(*args, **kwargs)
        called.append(True)
        return result

    monkeypatch.setattr(clash_mod, '_pool_survivor_pairs', wrapper)
    return called


def _assert_pool_completed(called):
    clash_mod = _clash_mod()
    assert called
    assert clash_mod._POOL_FALLBACK_LOGGED is False
    assert last_clash_work()['pool_fallbacks'] == 0


def _case_flush():
    from kenforma.units import mm
    a = _mm_cube('left', size=10.0)
    b = _mm_cube('right', size=10.0)
    b.translate(10 * mm, 0 * mm, 0 * mm)
    return _asm(a, b)


def _case_inner():
    from kenforma.units import mm
    outer = _mm_cube('outer', size=50.0)
    inner = _mm_cube('inner', size=10.0)
    inner.translate(20 * mm, 20 * mm, 20 * mm)
    return _asm(outer, inner)


def _case_hit():
    from kenforma.units import mm
    a = _mm_cube('a', size=10.0)
    b = _mm_cube('b', size=10.0)
    b.translate(8 * mm, 0 * mm, 0 * mm)
    return _asm(a, b)


def _case_band_5e5():
    return _asm(
        _mm_cyl('cyl', radius=5.0, height=10.0),
        _diagonal_gap_cube('corner', radius=5.0, gap=5e-5),
    )


def _case_band_2e4():
    return _asm(
        _mm_cyl('cyl', radius=5.0, height=10.0),
        _diagonal_gap_cube('corner', radius=5.0, gap=2e-4),
    )


def _case_mixed_phases():
    """Flush + overlapping-AABB gap: every last_clash_work phase runs.

    A nested cube is a ``clash`` here (extrema ≤ the contact band, then
    the grid), so the gap pair is what enters ``shell_contained_s``.
    """
    from kenforma.units import mm
    left = _mm_cube('left', size=10.0)
    flush = _mm_cube('flush', size=10.0)
    flush.translate(10 * mm, 0 * mm, 0 * mm)
    inner = _mm_cube('inner', size=4.0)
    inner.translate(3 * mm, 3 * mm, 3 * mm)
    gap_cyl = _mm_cyl('gap_cyl', radius=5.0, height=10.0)
    gap_cyl.translate(0 * mm, 40 * mm, 0 * mm)
    gap_cube = _diagonal_gap_cube('gap_corner', radius=5.0, gap=2e-4)
    gap_cube.translate(0 * mm, 40 * mm, 0 * mm)
    return _asm(left, flush, inner, gap_cyl, gap_cube)


_POOL_CASES = (
    ('flush', _case_flush),
    ('inner', _case_inner),
    ('hit', _case_hit),
    ('band_5e5', _case_band_5e5),
    ('band_2e4', _case_band_2e4),
)


@pytest.mark.occ
class TestSurvivorPoolRouting:
    """Round-2 pins: main_clash_path serial, forced pool, fallback."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')
        reset_clash_work()
        _clash_mod()._POOL_FALLBACK_LOGGED = False

    @pytest.mark.parametrize('name,factory', _POOL_CASES)
    @pytest.mark.parametrize('use_pool', [True, False], ids=['pool', 'serial'])
    def test_forced_pool_and_serial_match_all_pairs(
            self, monkeypatch, name, factory, use_pool):
        """B2 / A2: forced pool and serial twin == all_pairs."""
        if use_pool:
            _force_pool(monkeypatch)
            called = _spy_pool(monkeypatch)
        else:
            _force_serial(monkeypatch)
            called = _spy_pool(monkeypatch)
        _assert_production_matches_all_pairs(factory())
        if use_pool:
            _assert_pool_completed(called)
        else:
            assert called == []

    def test_main_clash_path_does_not_use_the_pool(self, monkeypatch):
        """B1 / A1. Fails on c42b407b: pool ran under main_clash_path."""
        from kenforma.assembly.clash import find_clashes, main_clash_path

        _force_pool(monkeypatch)
        called = _spy_pool(monkeypatch)
        assembly = _case_mixed_phases()
        with main_clash_path():
            under_main = find_clashes(assembly)
        with all_pairs_clash_path():
            with main_clash_path():
                oracle = find_clashes(assembly)
        assert called == []
        assert _hit_tuples(under_main) == _hit_tuples(oracle)

    def test_broken_process_pool_falls_back_to_serial(self, monkeypatch):
        """A6: injected BrokenProcessPool returns the serial answer."""
        from concurrent.futures.process import BrokenProcessPool
        from kenforma.assembly.clash import find_clashes

        clash_mod = _clash_mod()
        _force_serial(monkeypatch)
        serial = find_clashes(_case_mixed_phases())
        _force_pool(monkeypatch)

        def boom(*_args, **_kwargs):
            raise clash_mod._PoolStartError(BrokenProcessPool('injected'))

        monkeypatch.setattr(clash_mod, '_pool_survivor_pairs', boom)
        reset_clash_work()
        got = find_clashes(_case_mixed_phases())
        assert _hit_tuples(got) == _hit_tuples(serial)

    @pytest.mark.parametrize('use_pool', [True, False], ids=['pool', 'serial'])
    def test_every_phase_span_is_positive(self, monkeypatch, use_pool):
        """A4: every last_clash_work phase is > 0 on both paths."""
        from kenforma.assembly.clash import find_clashes

        if use_pool:
            _force_pool(monkeypatch)
            called = _spy_pool(monkeypatch)
        else:
            _force_serial(monkeypatch)
            called = _spy_pool(monkeypatch)
        reset_clash_work()
        find_clashes(_case_mixed_phases())
        work = last_clash_work()
        for key in _PHASE_KEYS:
            assert work[key] > 0.0, key
        if use_pool:
            _assert_pool_completed(called)
        else:
            assert called == []

    def test_pool_scratch_lands_under_controlled_cache(
            self, monkeypatch):
        """KR-A B1: scratch is under the controlled root, then gone."""
        from kenforma.runner import Classification

        # Home, not tempfile.gettempdir() (pytest's tmp_path is under /tmp).
        # /workspace is not writable on the pr-tier gate runner.
        controlled = Path.home() / f'.kf-r2-controlled-cache-{uuid.uuid4().hex}'
        if controlled.exists():
            import shutil
            shutil.rmtree(controlled)
        controlled.mkdir(parents=True)
        os.chmod(controlled, 0o700)
        monkeypatch.setenv('KENFORMA_CONTROLLED_CACHE_DIR', str(controlled))
        monkeypatch.delenv('KENFORMA_CLASH_WORK_ROOT', raising=False)
        _force_pool(monkeypatch)
        written = []
        clash_mod = _clash_mod()
        real = clash_mod._write_shape

        def spy(shape, path):
            written.append(path)
            return real(shape, path)

        monkeypatch.setattr(clash_mod, '_write_shape', spy)
        try:
            assembly = _case_mixed_phases()
            assembly._file_classification = Classification.ITAR
            _assert_production_matches_all_pairs(assembly)
            assert written
            tmp = Path(tempfile.gettempdir()).resolve()
            root = controlled.resolve()
            for path in written:
                resolved = Path(path).resolve()
                assert root in resolved.parents
                assert tmp not in resolved.parents
                assert not resolved.exists()
        finally:
            import shutil
            shutil.rmtree(controlled, ignore_errors=True)

    def test_work_base_refuse_stays_serial(self, monkeypatch):
        """KR-A B1: controlled, no root → serial, identical hits."""
        from kenforma.runner import Classification

        monkeypatch.delenv('KENFORMA_CONTROLLED_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_CLASH_WORK_ROOT', raising=False)
        _force_pool(monkeypatch)
        called = _spy_pool(monkeypatch)
        assembly = _case_mixed_phases()
        assembly._file_classification = Classification.ITAR
        _assert_production_matches_all_pairs(assembly)
        assert called == []


def _hits_sha256(hits):
    payload = sorted(
        (str(h.a), str(h.b), round(float(h.distance_si), 12)) for h in hits
    )
    blob = json.dumps(payload, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()


def _case_five_hundred_pairs():
    """33 shared-part cubes; C(33, 2) = 528 AABB pairs (≥ the 500 floor)."""
    from kenforma.assembly import PartInstance
    from kenforma.units import mm

    proto = _mm_cube('proto', size=10.0)
    units = _mm_units()
    insts = []
    n = 0
    for x in range(4):
        for y in range(3):
            for z in range(3):
                if n >= 33:
                    break
                inst = PartInstance(
                    name=f'b{n}', source_path=Path(f'b{n}.kenforma'),
                    part=proto.part, units=units,
                )
                inst.translate((x * 2) * mm, (y * 2) * mm, (z * 2) * mm)
                insts.append(inst)
                n += 1
    return _asm(*insts)


def _serial_hits(assembly, monkeypatch):
    from kenforma.assembly.clash import find_clashes

    _force_serial(monkeypatch)
    reset_clash_work()
    return find_clashes(assembly)


@pytest.mark.occ
class TestPoolStartFallback:
    """KR-A B3 / QA2 A8: unwritable or world-accessible run dir → serial."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')
        reset_clash_work()
        _clash_mod()._POOL_FALLBACK_LOGGED = False

    @pytest.mark.skipif(
        sys.platform == 'win32',
        reason='NTFS chmod 0o500 does not make HOME unwritable',
    )
    @pytest.mark.skipif(
        hasattr(os, 'geteuid') and os.geteuid() == 0,
        reason='root can write through a 0o500 HOME',
    )
    def test_unwritable_work_root_matches_serial(
            self, monkeypatch, tmp_path, caplog):
        """HOME under tmp_path is 0o500; ≥500 pairs, 2 workers."""
        from kenforma.assembly.clash import find_clashes

        assembly = _case_five_hundred_pairs()
        serial = _serial_hits(assembly, monkeypatch)
        home = tmp_path / 'home'
        home.mkdir()
        os.chmod(home, 0o500)
        monkeypatch.setenv('HOME', str(home))
        monkeypatch.delenv('KENFORMA_CLASH_WORK_ROOT', raising=False)
        monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '2')
        with caplog.at_level(logging.WARNING, logger='kenforma.assembly.clash'):
            reset_clash_work()
            first = find_clashes(assembly)
            reset_clash_work()
            second = find_clashes(assembly)
        assert _hits_sha256(first) == _hits_sha256(serial)
        assert _hits_sha256(second) == _hits_sha256(serial)
        assert len(first) == len(serial)
        warned = [
            rec for rec in caplog.records
            if 'using the serial exact path' in rec.getMessage()
        ]
        assert len(warned) == 1

    @pytest.mark.skipif(
        sys.platform == 'win32',
        reason='NTFS reports writable dirs as 0o777; the mode check is skipped',
    )
    def test_world_accessible_mode_matches_serial(
            self, monkeypatch, tmp_path, caplog):
        """S_IMODE 0o777 + HOME=tmp_path: warning, serial fallback, same hits."""
        import kenforma.tools.clash_subprocess as csub
        from kenforma.assembly.clash import find_clashes

        assembly = _case_five_hundred_pairs()
        serial = _serial_hits(assembly, monkeypatch)
        home = tmp_path / 'home'
        home.mkdir()
        monkeypatch.setenv('HOME', str(home))
        monkeypatch.delenv('KENFORMA_CLASH_WORK_ROOT', raising=False)
        monkeypatch.setattr(csub.stat, 'S_IMODE', lambda _mode: 0o777)
        monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '2')
        with caplog.at_level(logging.WARNING, logger='kenforma.assembly.clash'):
            reset_clash_work()
            got = find_clashes(assembly)
        assert _hit_tuples(got) == _hit_tuples(serial)
        assert _hits_sha256(got) == _hits_sha256(serial)
        warned = [
            rec for rec in caplog.records
            if 'using the serial exact path' in rec.getMessage()
        ]
        assert len(warned) == 1

    @pytest.mark.parametrize('exc_type', [OSError, RuntimeError])
    def test_write_shape_failure_falls_back_to_serial(
            self, monkeypatch, caplog, exc_type):
        """QA2-2: _write_shape OSError or RuntimeError → serial hits."""
        from kenforma.assembly.clash import find_clashes

        assembly = _case_five_hundred_pairs()
        serial = _serial_hits(assembly, monkeypatch)
        clash_mod = _clash_mod()
        monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '2')

        def boom(_shape, _path):
            raise exc_type('injected BRep write failure')

        monkeypatch.setattr(clash_mod, '_write_shape', boom)
        with caplog.at_level(logging.WARNING, logger='kenforma.assembly.clash'):
            reset_clash_work()
            got = find_clashes(assembly)
            work_fallback = last_clash_work()
        assert _hit_tuples(got) == _hit_tuples(serial)
        warned = [
            rec for rec in caplog.records
            if 'using the serial exact path' in rec.getMessage()
        ]
        assert len(warned) == 1
        reset_clash_work()
        _force_serial(monkeypatch)
        find_clashes(assembly)
        assert work_fallback['exact_pairs'] == last_clash_work()['exact_pairs']

    def test_unguarded_script_broken_process_pool_falls_back(
            self, monkeypatch, tmp_path):
        """A6: unguarded script forces the pool; digest + warn-once.

        Lead 6052691196 / 6053655132. No ``if __name__ == '__main__'``.
        HOME and KENFORMA_CLASH_WORK_ROOT point at tmp_path (KR-A N1).
        """
        serial = _serial_hits(_case_hit(), monkeypatch)
        expected = _hits_sha256(serial)
        home = tmp_path / 'home'
        home.mkdir()
        work = tmp_path / 'clash-work'
        work.mkdir()
        script = tmp_path / 'unguarded_clash.py'
        script.write_text(
            "import os, sys\n"
            "os.environ['KENFORMA_CLASH_WORKERS'] = '2'\n"
            "os.environ.pop('PYTEST_XDIST_WORKER', None)\n"
            "import importlib\n"
            "sys.path.insert(0, os.environ['KENFORMA_ROOT'])\n"
            "sys.path.insert(0, os.path.join(os.environ['KENFORMA_ROOT'], 'scripts'))\n"
            "clash = importlib.import_module('kenforma.assembly.clash')\n"
            "clash._POOL_MIN_PAIRS = 1\n"
            "from tests.test_clash_report_speed import _case_hit, _hits_sha256\n"
            "print(_hits_sha256(clash.find_clashes(_case_hit())))\n",
            encoding='utf-8',
        )
        env = os.environ.copy()
        env['KENFORMA_CLASH_WORKERS'] = '2'
        env['KENFORMA_ROOT'] = str(ROOT)
        env['PYTHONPATH'] = str(ROOT)
        env['HOME'] = str(home)
        env['KENFORMA_CLASH_WORK_ROOT'] = str(work)
        env.pop('PYTEST_XDIST_WORKER', None)
        proc = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True, text=True, env=env, timeout=120,
            cwd=str(ROOT),
        )
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines()[-1] == expected
        assert 'using the serial exact path' in proc.stderr
        assert proc.stderr.count('using the serial exact path') == 1

    def test_work_restore_drops_partial_pool_merge(
            self, monkeypatch):
        """KR-A N3: clear+update drops merged worker work before serial.

        Fails on c232898f if ``_WORK.update(snap)`` is dropped (594 vs
        528) or if restore skips ``clear`` (an injected key survives).
        """
        from concurrent.futures.process import BrokenProcessPool
        from kenforma.assembly.clash import find_clashes

        assembly = _case_five_hundred_pairs()
        serial = _serial_hits(assembly, monkeypatch)
        clash_mod = _clash_mod()
        clash_mod._POOL_FALLBACK_LOGGED = False
        monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '2')

        def partial(*_args, **_kwargs):
            clash_mod._merge_work({
                'exact_pairs': 66, 'extrema': 66, 'broad_pairs': 0,
            })
            clash_mod._WORK['injected'] = 1
            raise BrokenProcessPool('after partial merge')

        monkeypatch.setattr(clash_mod, '_pool_survivor_pairs', partial)
        reset_clash_work()
        got = find_clashes(assembly)
        work = last_clash_work()
        assert _hit_tuples(got) == _hit_tuples(serial)
        reset_clash_work()
        _force_serial(monkeypatch)
        find_clashes(assembly)
        assert work['exact_pairs'] == last_clash_work()['exact_pairs']
        assert 'injected' not in work
        assert work['pool_fallbacks'] == 1

    def test_sticky_fallback_skips_scratch_write(
            self, monkeypatch, caplog):
        """KR-A N4: after the first fallback, later calls skip BRep write."""
        from kenforma.assembly.clash import find_clashes

        assembly = _case_five_hundred_pairs()
        serial = _serial_hits(assembly, monkeypatch)
        clash_mod = _clash_mod()
        clash_mod._POOL_FALLBACK_LOGGED = False
        monkeypatch.setenv('KENFORMA_CLASH_WORKERS', '2')
        writes = []

        def boom(_shape, _path):
            writes.append(1)
            raise RuntimeError('injected BRep write failure')

        monkeypatch.setattr(clash_mod, '_write_shape', boom)
        with caplog.at_level(logging.WARNING, logger='kenforma.assembly.clash'):
            reset_clash_work()
            first = find_clashes(assembly)
            n_first = len(writes)
            reset_clash_work()
            second = find_clashes(assembly)
        assert n_first >= 1
        assert len(writes) == n_first
        assert _hit_tuples(first) == _hit_tuples(serial)
        assert _hit_tuples(second) == _hit_tuples(serial)
        warned = [
            rec for rec in caplog.records
            if 'using the serial exact path' in rec.getMessage()
        ]
        assert len(warned) == 1

    def test_worker_os_exit_is_observable(self, monkeypatch):
        """A7: every worker ``os._exit(3)`` increments pool_fallbacks.

        The spy records only after the pool returns, so ``called``
        stays empty. Fails on c232898f: no ``pool_fallbacks`` key.
        """
        from kenforma.assembly.clash import find_clashes

        clash_mod = _clash_mod()
        clash_mod._POOL_FALLBACK_LOGGED = False
        _force_pool(monkeypatch)
        monkeypatch.setenv('_KENFORMA_CLASH_WORKER_EXIT', '3')
        called = _spy_pool(monkeypatch)
        reset_clash_work()
        got = find_clashes(_case_hit())
        assert last_clash_work()['pool_fallbacks'] == 1
        assert called == []
        assert clash_mod._POOL_FALLBACK_LOGGED is True
        clash_mod._POOL_FALLBACK_LOGGED = False
        _force_serial(monkeypatch)
        monkeypatch.delenv('_KENFORMA_CLASH_WORKER_EXIT', raising=False)
        serial = find_clashes(_case_hit())
        assert _hit_tuples(got) == _hit_tuples(serial)
