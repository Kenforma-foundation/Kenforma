"""Tests for Wave 18: PartEvalCache deduplication & GPU/vectorized broad-phase clash wiring."""

from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys
import time

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly._part_eval_cache import (
    PartEvalCache,
    gpu_aabb_overlap_pairs,
    part_content_key,
)
from kenforma.assembly.clash import (
    all_pairs_clash_path,
    find_clashes,
    last_broadphase_method,
    last_clash_work,
    last_eval_cache_stats,
    reset_clash_work,
)
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

_BRACKET = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='bracket',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
@part.sketch(part.XY_plane, name='prof')
def prof(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm), (20.0 * mm, 20.0 * mm), (0.0 * mm, 20.0 * mm)])
    return sk
part.extrude(prof, depth=10.0 * mm, name='Pad')
"""

_PIN = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pin',
    units=UnitSystem('mm', 'degree'),
    material=Material.steel(),
    registry=ColorRegistry(),
)
@part.sketch(part.XY_plane, name='pin_prof')
def pin_prof(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (8.0 * mm, 0.0 * mm), (8.0 * mm, 8.0 * mm), (0.0 * mm, 8.0 * mm)])
    return sk
part.extrude(pin_prof, depth=15.0 * mm, name='Pin')
"""

_MODULE_SUB = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, degree, mm

assembly = Assembly(name='module', units=UnitSystem(length=mm, angle=degree))
b1 = assembly.insert('bracket.kenforma', name='b1')
b2 = assembly.insert('bracket.kenforma', name='b2')
p1 = assembly.insert('pin.kenforma', name='p1')
p2 = assembly.insert('pin.kenforma', name='p2')
b2.translate(40.0 * mm, 0.0 * mm, 0.0 * mm)
p1.translate(80.0 * mm, 0.0 * mm, 0.0 * mm)
p2.translate(120.0 * mm, 0.0 * mm, 0.0 * mm)
"""


def _make_box_part(size_mm: float, name: str = 'box') -> Part:
    p = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XY_plane, name='sk')
    def sk_fn(sk):
        sk.polyline([(0 * mm, 0 * mm), (size_mm * mm, 0 * mm), (size_mm * mm, size_mm * mm), (0 * mm, size_mm * mm)])
        return sk

    p.extrude(sk_fn, depth=10.0 * mm, name='Pad')
    return p


def test_part_content_key_deduplicates_identical_parts_and_distinguishes_edits():
    p1 = _make_box_part(20.0, 'block')
    p2 = _make_box_part(20.0, 'block')
    p3 = _make_box_part(30.0, 'block')
    assert part_content_key(p1) == part_content_key(p2)
    assert part_content_key(p1) != part_content_key(p3)


def test_gpu_aabb_overlap_pairs_exact_and_conservative():
    boxes = [
        (0.0, 0.0, 0.0, 10.0, 10.0, 10.0),      # 0: overlaps 1, touches 2
        (5.0, 5.0, 5.0, 15.0, 15.0, 15.0),      # 1: overlaps 0
        (10.0, 0.0, 0.0, 20.0, 10.0, 10.0),     # 2: touches 0, overlaps 1
        None,                                   # 3: no solid (skipped)
        (100.0, 0.0, 0.0, 110.0, 10.0, 10.0),   # 4: isolated
        (-math.inf, -math.inf, -math.inf, math.inf, math.inf, math.inf),  # 5: unbounded
    ]
    pairs, backend = gpu_aabb_overlap_pairs(boxes, tolerance_mm=0.0, use_gpu=False)
    assert backend == 'numpy-cpu'
    assert (0, 1) in pairs
    assert (0, 2) in pairs
    assert (1, 2) in pairs
    # Unbounded box 5 conservatively pairs with every non-None box (0, 1, 2, 4)
    for k in (0, 1, 2, 4):
        assert (k, 5) in pairs
    # Isolated box 4 must not pair with 0, 1, or 2; None box 3 never pairs
    assert (0, 4) not in pairs
    assert (1, 4) not in pairs
    assert (2, 4) not in pairs
    assert all(3 not in p for p in pairs)


def test_zero_occ_import_hygiene_part_eval_cache():
    code = (
        'import sys, kenforma.assembly._part_eval_cache; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_24_part_nested_subassembly_dedup_and_gpu_broadphase_parity(tmp_path: Path):
    """24-part nested assembly from 2 unique parts: verifies deduplication & exact clash parity."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    (tmp_path / 'bracket.kenforma').write_text(_BRACKET, encoding='utf-8')
    (tmp_path / 'pin.kenforma').write_text(_PIN, encoding='utf-8')
    (tmp_path / 'module.kenforma').write_text(_MODULE_SUB, encoding='utf-8')

    asm = Assembly(name='scale_24', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    # 6 nested subassemblies x 4 parts = 24 leaf instances (only 2 unique Part files!)
    subs = []
    for k in range(6):
        sub = asm.insert_assembly('module.kenforma', name=f'mod_{k}', flexible=(k % 2 == 1))
        sub.translate(0.0 * mm, float(k * 60.0) * mm, 0.0 * mm)
        subs.append(sub)

    # Create 2 deliberate clashes:
    # 1) mod_1.b1 overlaps mod_0.b1 (shift mod_1.b1 onto mod_0.b1)
    subs[1].instance('b1').translate(5.0 * mm, -55.0 * mm, 2.0 * mm)
    # 2) mod_3.p1 overlaps mod_2.p1
    subs[3].instance('p1').translate(2.0 * mm, -58.0 * mm, 2.0 * mm)

    # Verify PartEvalCache.evaluate_assembly_leaves deduplicates 24 -> 2 unique evaluations
    cache = PartEvalCache()
    leaves = cache.evaluate_assembly_leaves(asm)
    assert len(leaves) == 24
    cstats = cache.stats()
    assert cstats.unique_evaluations == 2
    assert cstats.cache_hits == 22
    assert cstats.placed_transforms == 24

    # 1. Exact oracle (all-pairs walk, 276 pairs)
    reset_clash_work()
    t0 = time.perf_counter()
    with all_pairs_clash_path():
        ref_clashes = find_clashes(asm)
    t_all_ms = (time.perf_counter() - t0) * 1000.0
    ref_pairs = [(c.a, c.b) for c in ref_clashes]
    assert len(ref_pairs) == 2

    # 2. Vectorized/GPU broadphase + PartEvalCache
    reset_clash_work()
    t1 = time.perf_counter()
    gpu_clashes = find_clashes(asm, broadphase='gpu_aabb')
    t_gpu_ms = (time.perf_counter() - t1) * 1000.0
    gpu_pairs = [(c.a, c.b) for c in gpu_clashes]
    work = last_clash_work()
    stats = last_eval_cache_stats()

    assert last_broadphase_method() == 'gpu_aabb'
    assert gpu_pairs == ref_pairs
    # Broadphase culls > 95% of the 276 pairs
    assert work['broad_pairs'] <= 10
    assert work['exact_pairs'] <= 10
    assert stats is not None
    assert stats.unique_evaluations == 2
    assert stats.cache_hits >= 22
    print(f'24-part clash: all_pairs={t_all_ms:.1f} ms vs gpu_aabb={t_gpu_ms:.1f} ms (broad_pairs={work["broad_pairs"]}/276)')


@pytest.mark.occ
def test_occ_giant_enclosure_auto_routes_to_gpu_aabb_broadphase(tmp_path: Path):
    """Large enclosure + 18 small pins triggers has_giant -> routes broadphase='auto' to gpu_aabb."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    enclosure_src = _BRACKET.replace('20.0 * mm', '500.0 * mm')
    (tmp_path / 'enclosure.kenforma').write_text(enclosure_src, encoding='utf-8')
    (tmp_path / 'pin.kenforma').write_text(_PIN, encoding='utf-8')

    asm = Assembly(name='giant_enclosure', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    enc = asm.insert('enclosure.kenforma', name='Enclosure')
    enc.translate(0.0 * mm, 0.0 * mm, 0.0 * mm)
    for i in range(18):
        p = asm.insert('pin.kenforma', name=f'pin_{i:02d}')
        # Place pin_00 inside Enclosure (deliberate clash), rest outside
        if i == 0:
            p.translate(50.0 * mm, 50.0 * mm, 2.0 * mm)
        else:
            p.translate(600.0 * mm + float(i * 25.0) * mm, 0.0 * mm, 0.0 * mm)

    with all_pairs_clash_path():
        ref = [(c.a, c.b) for c in find_clashes(asm)]
    got = [(c.a, c.b) for c in find_clashes(asm, broadphase='auto')]
    assert last_broadphase_method() == 'gpu_aabb'
    assert got == ref == [('Enclosure', 'pin_00')]
