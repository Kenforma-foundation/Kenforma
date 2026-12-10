"""Assembly.clearances: pairs closer than a floor (pipe-routing M2).

Two 2 in cubes a known gap apart along X: the boundary distance is the
gap, the closest points sit on the facing faces, and the pair is
listed only when the floor is above the gap. Contact (gap 0) and
interference are listed at distance 0. A live mate between the pair
skips it unless ``ignore_mated=False``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.assembly.clearances import (
    ClearanceViolation, _FLOOR_TOL_MM, find_clearances,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm, degree

from .test_assembly_clash import _assembly, _at_origin, _box, _instance

pytestmark = pytest.mark.occ

GAP_IN = 0.25
GAP_MM = GAP_IN * 25.4
CUBE_MM = 2 * 25.4


@pytest.fixture(autouse=True)
def _occ():
    pytest.importorskip('OCC.Core', reason='needs pythonocc-core')


def _pair(gap_in=GAP_IN):
    a = _instance('A', _box('a'))
    b = _instance('B', _box('b'), tx=2.0 + gap_in)
    return _assembly(b, a), a, b


def test_a_pair_below_the_floor_is_listed_with_the_gap():
    asm, _a, _b = _pair()
    hits = asm.clearances(min_clearance=10 * mm)
    assert len(hits) == 1
    hit = hits[0]
    assert isinstance(hit, ClearanceViolation)
    assert (hit.a, hit.b) == ('A', 'B')
    assert hit.distance_mm == pytest.approx(GAP_MM, abs=1e-6)
    assert hit.min_clearance_mm == pytest.approx(10.0)
    assert hit.shortfall_mm == pytest.approx(10.0 - GAP_MM, abs=1e-6)
    assert hit.point_a[0] == pytest.approx(CUBE_MM, abs=1e-6)
    assert hit.point_b[0] == pytest.approx(CUBE_MM + GAP_MM, abs=1e-6)


def test_a_pair_at_or_above_the_floor_is_not_listed():
    asm, _a, _b = _pair()
    assert asm.clearances(min_clearance=GAP_MM * mm) == []
    assert asm.clearances(min_clearance=6 * mm) == []
    assert len(asm.clearances(min_clearance=(GAP_MM + 0.01) * mm)) == 1


def test_far_pair_is_culled_and_never_queried(monkeypatch):
    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    calls = []
    real = _clash._boundary_extrema
    monkeypatch.setattr(_clash, '_boundary_extrema',
                        lambda a, b: calls.append(1) or real(a, b))
    asm, _a, _b = _pair(gap_in=4.0)          # 101.6 mm apart
    assert asm.clearances(min_clearance=100 * mm) == []
    assert calls == []
    assert len(asm.clearances(min_clearance=102 * mm)) == 1
    assert calls == [1]


def test_contact_and_interference_sit_at_zero():
    flush, _a, _b = _pair(gap_in=0.0)
    hits = flush.clearances(min_clearance=1 * mm)
    assert [(h.a, h.b) for h in hits] == [('A', 'B')]
    assert hits[0].distance_mm == pytest.approx(0.0, abs=1e-9)
    overlap, _a, _b = _pair(gap_in=-0.5)
    hits = overlap.clearances(min_clearance=1 * mm)
    assert hits[0].distance_mm == 0.0
    assert overlap.clashes()


def test_mated_pair_is_skipped_unless_asked():
    asm, a, b = _pair()
    asm._mates.append(SimpleNamespace(
        suppressed=False,
        entity_a=SimpleNamespace(instance=b),
        entity_b=SimpleNamespace(instance=a)))
    assert asm.clearances(min_clearance=10 * mm) == []
    assert len(asm.clearances(min_clearance=10 * mm,
                              ignore_mated=False)) == 1
    asm._mates[0].suppressed = True
    assert len(asm.clearances(min_clearance=10 * mm)) == 1


def test_a_mate_with_a_third_instance_skips_only_its_own_pairs():
    asm, a, b = _pair()
    c = _instance('C', _box('c'), ty=2.0 + GAP_IN)
    asm._instances.append(c)
    asm._mates.append(SimpleNamespace(
        suppressed=False,
        entity_a=SimpleNamespace(instance=a),
        entity_b=SimpleNamespace(instance=c)))
    pairs = [(h.a, h.b) for h in asm.clearances(min_clearance=10 * mm)]
    assert ('A', 'C') not in pairs
    assert ('A', 'B') in pairs


def test_suppressed_instance_is_skipped():
    asm, _a, b = _pair()
    b.suppressed = True
    assert asm.clearances(min_clearance=10 * mm) == []


@pytest.mark.parametrize('bad, exc', [
    (10, TypeError), (10 * degree, TypeError), (0 * mm, ValueError),
    (-1 * mm, ValueError), (float('nan') * mm, ValueError),
])
def test_the_floor_must_be_a_positive_length(bad, exc):
    asm, _a, _b = _pair()
    with pytest.raises(exc):
        asm.clearances(min_clearance=bad)


def test_floor_in_inches_is_the_same_floor():
    asm, _a, _b = _pair()
    a = asm.clearances(min_clearance=0.5 * inch)
    b = find_clearances(asm, min_clearance=12.7 * mm)
    assert a == b and len(a) == 1


def test_a_real_mate_skips_its_pair():
    asm, a, b = _pair()
    asm.mate_coincident(a.face('+X'), b.face('-X'))
    assert asm.mates
    assert asm.clearances(min_clearance=10 * mm) == []
    assert len(asm.clearances(min_clearance=10 * mm,
                              ignore_mated=False)) == 1


def test_a_pair_exactly_at_the_floor_is_clear():
    asm, _a, _b = _pair()
    measured = asm.clearances(min_clearance=10 * mm)[0].distance_mm
    assert asm.clearances(min_clearance=measured * mm) == []


def test_a_hair_under_the_floor_is_still_clear(monkeypatch):
    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    real = _clash._boundary_extrema

    def _hair(solid_a, solid_b):
        _distance, extrema = real(solid_a, solid_b)
        return 10.0 - 0.1 * _FLOOR_TOL_MM, extrema

    monkeypatch.setattr(_clash, '_boundary_extrema', _hair)
    asm, _a, _b = _pair()
    assert asm.clearances(min_clearance=10 * mm) == []


def test_a_mated_overlap_is_skipped_and_still_a_clash():
    asm, a, b = _pair(gap_in=-0.5)
    asm._mates.append(SimpleNamespace(
        suppressed=False,
        entity_a=SimpleNamespace(instance=a),
        entity_b=SimpleNamespace(instance=b)))
    assert asm.clearances(min_clearance=10 * mm) == []
    assert asm.clashes()
    hits = asm.clearances(min_clearance=10 * mm, ignore_mated=False)
    assert len(hits) == 1 and hits[0].distance_mm == 0.0


def test_a_mate_with_a2_b2_and_plane_skips_those_pairs():
    asm, a, b = _pair()
    c = _instance('C', _box('c'), ty=2.0 + GAP_IN)
    d = _instance('D', _box('d'), tz=2.0 + GAP_IN)
    asm._instances.extend([c, d])
    asm._mates.append(SimpleNamespace(
        suppressed=False,
        entity_a=SimpleNamespace(instance=a),
        entity_b=SimpleNamespace(instance=b),
        entity_a2=SimpleNamespace(instance=c),
        entity_b2=SimpleNamespace(instance=b),
        entity_plane=SimpleNamespace(instance=d)))
    pairs = [(h.a, h.b) for h in asm.clearances(min_clearance=10 * mm)]
    for skipped in (
        ('A', 'B'), ('A', 'C'), ('A', 'D'),
        ('B', 'C'), ('B', 'D'), ('C', 'D'),
    ):
        assert skipped not in pairs


def _mm_cube_part(name: str, size_mm: float) -> Part:
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )
    s = size_mm * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([(zero, zero), (s, zero), (s, s), (zero, s)])
        return sk

    part.extrude(outline, depth=s, name=name.title())
    return part


def _nested_boxes():
    outer = _instance('outer', _box('outer', size=3.0))
    inner = _instance('inner', _box('inner', size=1.0), tx=1.0, ty=1.0, tz=1.0)
    return _assembly(outer, inner)


def _hollow_with_cube_in_the_wall(*, inner_first=False):
    """60 mm cube, 10 mm walls, 2 mm cube sitting in the wall."""
    outer = _mm_cube_part('outer', 60.0)
    lo, hi = 10.0 * mm, 50.0 * mm

    @outer.sketch(outer.plane_from_face('Outer.top'), name='cavity_sk')
    def cavity(sk):
        sk.polyline([(lo, lo), (hi, lo), (hi, hi), (lo, hi)])
        return sk

    outer.cut_extrude(cavity, depth=60.0 * mm, name='Cavity')
    inner = _mm_cube_part('inner', 2.0)
    outer_i = _at_origin('outer', outer)
    inner_i = _at_origin('inner', inner)
    inner_i.translate(2.0 * mm, 30.0 * mm, 30.0 * mm)
    if inner_first:
        return _assembly(inner_i, outer_i)
    return _assembly(outer_i, inner_i)


def _assert_point_inside_both(hit, asm):
    from OCC.Core.TopAbs import TopAbs_OUT
    import importlib
    assert hit.point_a == hit.point_b
    _clash = importlib.import_module('kenforma.assembly.clash')
    cache = _clash._PrecheckCache()
    local = {}
    solids = {
        inst.name: cache.world_solid(inst, local)
        for inst in asm.instances
    }
    for name in ('outer', 'inner'):
        assert _clash._classify_state(
            cache, solids[name], hit.point_a, _clash._DEGENERATE_MM,
        ) != TopAbs_OUT


@pytest.mark.parametrize('floor_mm', [10.0, 30.0])
def test_a_box_inside_another_is_listed_at_zero(floor_mm, monkeypatch):
    asm = _nested_boxes()
    hits = asm.clearances(min_clearance=floor_mm * mm)
    assert [(h.a, h.b) for h in hits] == [('inner', 'outer')]
    assert hits[0].distance_mm == 0.0
    assert asm.clashes()

    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    real = _clash._boundary_extrema

    def _gap(solid_a, solid_b):
        _distance, extrema = real(solid_a, solid_b)
        return 20.0, extrema

    monkeypatch.setattr(_clash, '_boundary_extrema', _gap)
    monkeypatch.setattr(_clash, '_shell_contained', lambda *a, **k: False)
    without = asm.clearances(min_clearance=floor_mm * mm)
    assert not without or without[0].distance_mm != 0.0


@pytest.mark.parametrize('floor_mm', [1.0, 10.0])
def test_a_cube_in_a_cut_wall_is_listed_at_zero(floor_mm, monkeypatch):
    asm = _hollow_with_cube_in_the_wall()
    hits = asm.clearances(min_clearance=floor_mm * mm)
    assert [(h.a, h.b) for h in hits] == [('inner', 'outer')]
    assert hits[0].distance_mm == 0.0
    assert asm.clashes()

    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    monkeypatch.setattr(_clash, '_shell_contained', lambda *a, **k: False)
    without = asm.clearances(min_clearance=floor_mm * mm)
    assert not without or without[0].distance_mm != 0.0


def test_rotated_exact_floor_gap_is_not_listed():
    """Two 10 mm cubes, one rotated 30° about Z, geometric 5 mm gap.

    Regression pin that an exact 5 mm floor is clear. OCC 8.0.1.2
    measures this pair at 5.0 mm, so the 1e-7 vs 1e-9 band is
    pinned by test_tolerance_mutant_gap_around_the_floor.
    """
    import importlib
    a = _at_origin('A', _mm_cube_part('a', 10.0))
    b = _at_origin('B', _mm_cube_part('b', 10.0))
    b.rotate_z(30.0 * degree)
    b.translate(20.0 * mm, 0.0 * mm, 0.0 * mm)
    asm = _assembly(a, b)
    _clash = importlib.import_module('kenforma.assembly.clash')
    cache = _clash._PrecheckCache()
    local = {}
    measured, _extrema = _clash._boundary_extrema(
        cache.world_solid(a, local), cache.world_solid(b, local),
    )
    assert measured == pytest.approx(5.0, abs=1e-6)
    assert asm.clearances(min_clearance=5 * mm) == []


def test_a_negative_extrema_distance_is_clamped_to_zero(monkeypatch):
    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    real = _clash._boundary_extrema

    def _neg(solid_a, solid_b):
        _distance, extrema = real(solid_a, solid_b)
        return -1e-6, extrema

    monkeypatch.setattr(_clash, '_boundary_extrema', _neg)
    asm, _a, _b = _pair()
    hits = asm.clearances(min_clearance=10 * mm)
    assert len(hits) == 1
    assert hits[0].distance_mm == 0.0
    assert hits[0].shortfall_mm == pytest.approx(hits[0].min_clearance_mm)


def test_a_contained_pair_reports_one_point_inside_both():
    """Nested boxes: BRepExtrema is already 0, so this is not the
    ``_contained_point_mm`` path. The hollow-wall cases below are.
    """
    asm = _nested_boxes()
    hits = asm.clearances(min_clearance=10 * mm)
    assert len(hits) == 1
    _assert_point_inside_both(hits[0], asm)


@pytest.mark.parametrize('inner_first', [False, True])
def test_a_cube_in_a_cut_wall_reports_one_point_inside_both(inner_first):
    asm = _hollow_with_cube_in_the_wall(inner_first=inner_first)
    hits = asm.clearances(min_clearance=10 * mm)
    assert len(hits) == 1
    _assert_point_inside_both(hits[0], asm)


def test_unsampleable_inner_listed_first_still_reports_a_point_inside_both(
        monkeypatch):
    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    monkeypatch.setattr(
        _clash._PrecheckCache, 'shell_points', lambda self, shape: None)
    asm = _hollow_with_cube_in_the_wall(inner_first=True)
    hits = asm.clearances(min_clearance=10 * mm)
    assert len(hits) == 1
    _assert_point_inside_both(hits[0], asm)


def test_tolerance_mutant_gap_around_the_floor(monkeypatch):
    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')
    real = _clash._boundary_extrema

    def _at(gap):
        def _fake(solid_a, solid_b):
            _distance, extrema = real(solid_a, solid_b)
            return gap, extrema
        return _fake

    asm, _a, _b = _pair()
    monkeypatch.setattr(_clash, '_boundary_extrema', _at(10.0 - 5e-8))
    assert asm.clearances(min_clearance=10 * mm) == []
    monkeypatch.setattr(_clash, '_boundary_extrema', _at(10.0 - 2e-7))
    hits = asm.clearances(min_clearance=10 * mm)
    assert len(hits) == 1
    assert hits[0].distance_mm == pytest.approx(10.0 - 2e-7)
