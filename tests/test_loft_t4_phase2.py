"""TJ-T4 phase 2 kernel proofs: loft options, correspondence hashes, refusals.

Plain tier. OCC twins of the solids live in ``test_loft_t4_phase2_occ.py``.
"""

from __future__ import annotations

import inspect
import math

import pytest

from kenforma.geometry.hashing import (
    GeometryHashError,
    _feature_digest,
    _loft_correspondence_walk,
    _walk_feature_digests,
    part_geometry_hash,
    referenced_feature_names,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.sketch.profile_correspondence import (
    centroid_shift,
    section_winding,
)
from kenforma.units import UnitSystem, degree, inch, mm
from tests.test_loft_builds import duct
from tests.test_profile_correspondence import _tie_section


_DUCT_IDENTITY = (
    'sha256:410a3a97a838c4e29e0c1d62e366867ed267148c82989c51a04df0444897befe'
)
_CYCLED_DUCT_MAIN = (
    'sha256:74e30029b20c8584c88f9d173bd56732f7a6b9ef9e2d1971705df3b67cd70130'
)
_CYCLED_DUCT_RESTART = (
    'sha256:fd88b08f67cb358cea7966e8b9156915e60f3180d21a844e7e0968bf69c9f8b8'
)
# Fixture ``eq`` / feature ``Box``: 10 mm squares from (0,0) to (10,10),
# XZ rail (0,0)→(0,10). Not Kernel p5 ``sqg`` (±5→±3, rail (5,0)→(3,10),
# feature ``Loft``), whose eacc0ca2→fd19116b move was a lateral rename
# only on main 52521a08. ``_GUIDED_EQ_BOX_MAIN`` is ``part_geometry_hash``
# of this fixture on origin/main ``5db6e3b3`` (side_i names, guides not
# a reference), computed by importing that tree. ``_GUIDED_EQ_BOX_HEAD``
# is this head (.lateral + guides as a reference).
_GUIDED_EQ_BOX_MAIN = (
    'sha256:b96e20a1eb0b7a5b59d5050fd2899a6b26a02d9117e1fddf6a650616606bf278'
)
_GUIDED_EQ_BOX_HEAD = (
    'sha256:2a1fe3e407239452cd725140182c17b4de7f9fb69fb26be15db53b7b6b64a96f'
)


def _part(name='t4'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _square_pts(size, inset=0.0):
    s, i = size, inset
    return [
        (i * mm, i * mm),
        ((s - i) * mm, i * mm),
        ((s - i) * mm, (s - i) * mm),
        (i * mm, (s - i) * mm),
    ]


def _loft_squares(part, *, size0, size1, z, name='Loft', cycle=0, twist_deg=0.0,
                  cx=0.0, cy=0.0, guides=None):
    half0 = size0 / 2.0
    pts0 = [(-half0, -half0), (half0, -half0), (half0, half0), (-half0, half0)]

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline([(x * mm, y * mm) for x, y in pts0], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=z * mm)
    rad = math.radians(twist_deg)
    c, s = math.cos(rad), math.sin(rad)
    half1 = size1 / 2.0
    raw = [(-half1, -half1), (half1, -half1), (half1, half1), (-half1, half1)]
    pts1 = []
    for x, y in raw:
        xr, yr = c * x - s * y, s * x + c * y
        pts1.append((cx + xr, cy + yr))
    if cycle:
        pts1 = pts1[cycle:] + pts1[:cycle]

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline([(x * mm, y * mm) for x, y in pts1], name='s')
        return sk

    kwargs = {'name': name}
    if guides is not None:
        kwargs['guides'] = guides
    part.loft(root, tip, **kwargs)
    return part


def _cycled_duct():
    part = Part(
        units=UnitSystem(length=inch, angle=degree),
        name='loft_probe',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='inlet')
    def inlet(sk):
        sk.polyline(
            [(0 * inch, 0 * inch), (2 * inch, 0 * inch),
             (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    top = part.offset_plane(part.XY_plane, offset=1 * inch)

    @part.sketch(top, name='outlet')
    def outlet(sk):
        sk.polyline(
            [(1.75 * inch, 0.25 * inch), (1.75 * inch, 1.75 * inch),
             (0.25 * inch, 1.75 * inch), (0.25 * inch, 0.25 * inch)])
        return sk

    part.loft(inlet, outlet, name='Duct')
    return part


def _te_ellipse(rx, ry, n=32):
    return [
        (rx * math.cos(2.0 * math.pi * k / n),
         ry * math.sin(2.0 * math.pi * k / n))
        for k in range(n)
    ]


def _t1_turbine_part():
    """32-point trailing-edge-start sections at hub, mean, and tip.

    Stations are the original TE ellipses (rx, ry) = (4, 1.2),
    (3.4, 1.05), (2.8, 0.9). Main and head both measure 179.795241 mm³.
    Spec 70.26 was never this fixture.
    """
    part = _part('t1_turbine')
    stations = (
        (0.0, 4.0, 1.2),
        (8.0, 3.4, 1.05),
        (16.0, 2.8, 0.9),
    )
    sketches = []
    for index, (z, rx, ry) in enumerate(stations):
        plane = part.offset_plane(part.XY_plane, offset=z * mm, name=f'st{index}')
        pts = _te_ellipse(rx, ry)

        def _draw(sk, pts=pts):
            sk.polyline([(x * mm, y * mm) for x, y in pts], name='section')
            return sk

        sketches.append(part.sketch(plane, name=f'section_{index}')(_draw))
    part.loft(*sketches, name='Blade')
    return part


def _loft_digest_has_corr(part, name):
    nodes, own, _ = _walk_feature_digests(part)
    loft = next(node for node in nodes if node.name == name)
    digest = own[nodes.index(loft)]
    return digest != _feature_digest(loft, {})


def _two_guide_sketches(part, *, names=('g0', 'g1')):
    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    for index, name in enumerate(names):
        @part.sketch(part.XZ_plane, name=name)
        def rail(sk, x=float(index) * 10.0):
            sk.line(sk.point(x * mm, 0 * mm, name='p0'),
                    sk.point(x * mm, 10 * mm, name='p1'), name='g')
            return sk

        rail()
    return a, b


def test_station_ts_keep_k10_for_end_only_rails():
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._LOFT_MULTI_GUIDE_STATIONS = 9
    ev._LOFT_UNION_RAIL_VERTICES = True
    ev._LOFT_DENSIFY_CURVED_GUIDES = True
    ev._wire_vertex_ts = lambda _wire: {0.0, 1.0}
    ev._densify_curved_wire_ts = lambda _wire: set()
    assert ev._two_guide_station_ts([None, None]) == [
        i / 10.0 for i in range(11)]
    assert ev._loft_stations_truncated is False


def test_station_ts_insert_an_off_station_knee():
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._LOFT_MULTI_GUIDE_STATIONS = 9
    ev._LOFT_UNION_RAIL_VERTICES = True
    ev._LOFT_DENSIFY_CURVED_GUIDES = True
    ev._wire_vertex_ts = lambda _wire: {0.0, 0.4142, 1.0}
    ev._densify_curved_wire_ts = lambda _wire: set()
    ts = ev._two_guide_station_ts([None])
    assert any(abs(t - 0.4142) < 1e-12 for t in ts)
    assert [i / 10.0 for i in range(11)] == [
        t for t in ts if abs(10.0 * t - round(10.0 * t)) < 1e-12]


def test_capped_station_ts_fills_largest_gaps():
    from kenforma.export._loft_guides import apply_station_cap, capped_station_ts

    required = [0.0, 0.5, 1.0]
    extra = {0.1, 0.25, 0.75, 0.9}
    ts = capped_station_ts(required, extra, cap=5)
    assert ts[0] == 0.0 and ts[-1] == 1.0
    assert 0.5 in ts
    assert len(ts) == 5
    assert 0.25 in ts and 0.75 in ts
    _kept, leftover = apply_station_cap(required, extra, cap=5)
    assert leftover == 2
    _all, none = apply_station_cap(required, extra, cap=8)
    assert none == 0


def test_station_ts_cap_keeps_required_and_fills_gaps():
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._LOFT_MULTI_GUIDE_STATIONS = 9
    ev._LOFT_UNION_RAIL_VERTICES = True
    ev._LOFT_DENSIFY_CURVED_GUIDES = True
    ev._LOFT_MAX_STATIONS = 14
    ev._wire_vertex_ts = lambda _wire: {0.0, 1.0}
    ev._densify_curved_wire_ts = lambda _wire: {i / 20.0 for i in range(21)}
    ts = ev._two_guide_station_ts([None])
    assert len(ts) == 14
    assert ts[0] == 0.0 and ts[-1] == 1.0
    assert ev._loft_stations_truncated is True
    for k in range(11):
        assert any(abs(t - k / 10.0) < 1e-12 for t in ts)


def test_station_ts_refuse_when_required_exceeds_cap():
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._LOFT_MULTI_GUIDE_STATIONS = 9
    ev._LOFT_UNION_RAIL_VERTICES = True
    ev._LOFT_DENSIFY_CURVED_GUIDES = False
    ev._LOFT_MAX_STATIONS = 5
    ev._wire_vertex_ts = lambda _wire: {i / 20.0 for i in range(21)}
    with pytest.raises(ValueError, match='at most 5 stations'):
        ev._two_guide_station_ts([None])


def test_guide_sagitta_is_half_the_postcheck_limit():
    from kenforma.export._loft_guides import DEFAULT_MAX_STATIONS
    from kenforma.export.step import FeatureEvaluator

    assert FeatureEvaluator._LOFT_GUIDE_SAGITTA_MM == 5e-4
    assert FeatureEvaluator._LOFT_MULTI_GUIDE_LIMIT_MM == 1e-3
    assert FeatureEvaluator._LOFT_MAX_STATIONS == 384
    assert DEFAULT_MAX_STATIONS == 384


def test_rail_off_solid_message_names_the_station_cap():
    from kenforma.export._loft_guides import rail_off_solid_message

    named = rail_off_solid_message('Blade', 'le', '0.002', 128)
    assert named.startswith(
        "'Blade': guide 'le' is off the solid (max distance 0.002 mm, ")
    assert 'station cap 128' in named
    assert 'truncated the densify' in named
    generic = rail_off_solid_message('Blade', 'le', '0.06', None)
    assert generic == (
        "'Blade': guide 'le' is off the solid (max distance 0.06 mm, "
        "limit 1e-3 mm).")
    assert 'cap' not in generic


def test_sample_wire_at_t_mm_is_the_cached_helper():
    from kenforma.export import _loft_guides
    from kenforma.export.step import FeatureEvaluator

    assert FeatureEvaluator._sample_wire_at_t_mm is (
        _loft_guides.sample_wire_at_t_mm)


def test_sample_wire_cache_rejects_a_recycled_id():
    """QA2 A1: CPython can reuse id(wire); a stale adaptor must miss."""
    from kenforma.export._loft_guides import (
        wire_sample_cache_hit, wire_sample_cache_put,
    )

    class Wire:
        pass

    dead = Wire()
    live = Wire()
    cache = {}
    cache[id(live)] = (dead, 'stale_curve', 99.0, 0.0)
    assert wire_sample_cache_hit(cache, live) is None
    wire_sample_cache_put(cache, live, 'live_curve', 10.0, 1.0)
    assert wire_sample_cache_hit(cache, live) == ('live_curve', 10.0, 1.0)
    assert wire_sample_cache_hit(cache, dead) is None


def test_one_evaluator_two_rails_keep_separate_adaptors():
    """QA2 A1: two different rails on one evaluator do not share a curve."""
    from kenforma.export._loft_guides import resolve_wire_sample
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._loft_wire_sample_cache = {}
    builds = []

    class Rail:
        def __init__(self, name, length):
            self.name = name
            self.length = length

    def build(wire):
        builds.append(wire.name)
        return (f'curve-{wire.name}', wire.length, 0.0)

    le, te = Rail('le', 30.0), Rail('te', 40.0)
    assert resolve_wire_sample(ev, le, build) == ('curve-le', 30.0, 0.0)
    assert resolve_wire_sample(ev, te, build) == ('curve-te', 40.0, 0.0)
    assert resolve_wire_sample(ev, le, build) == ('curve-le', 30.0, 0.0)
    assert builds == ['le', 'te']


def test_z12_knee_arc_length_is_off_k10():
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    pts = [(0.0, 0.0, 0.0), (6.0, 0.0, 12.0), (0.0, 0.0, 30.0)]
    ts = ev._polyline_arc_length_ts(pts)
    knee = math.hypot(6.0, 12.0) / (
        math.hypot(6.0, 12.0) + math.hypot(6.0, 18.0))
    assert min(abs(t - knee) for t in ts) < 1e-12
    nearest = round(knee * 10.0) / 10.0
    gap_mm = abs(knee - nearest) * (
        math.hypot(6.0, 12.0) + math.hypot(6.0, 18.0))
    assert gap_mm > 1e-4


def test_two_guides_are_stored():
    part = _part('two_guides')
    a, b = _two_guide_sketches(part)
    node = part.loft(a, b, guides=['g0', 'g1'], name='Duct')
    assert node.params['guides'] == ['g0', 'g1']
    assert set(node.params) == {'sketches', 'guides'}
    assert 'Duct' in {feat.name for feat in part._features}


def test_nested_guides_flatten_to_two():
    part = _part('nested_guides')
    a, b = _two_guide_sketches(part)
    node = part.loft(a, b, guides=[['g0', 'g1']], name='Duct')
    assert node.params['guides'] == ['g0', 'g1']


def test_register_accepts_a_smuggled_second_guide():
    part = _part('smuggle_reg')
    _two_guide_sketches(part)
    node = FeatureNode(
        name='Box',
        kind='loft',
        params={'sketches': ['a', 'b'], 'guides': ['g0', 'g1']},
    )
    got = part._register_feature(node)
    assert got.params['guides'] == ['g0', 'g1']
    assert 'Box' in {feat.name for feat in part._features}


def test_register_accepts_nested_smuggled_guides():
    part = _part('smuggle_nest')
    _two_guide_sketches(part)
    node = FeatureNode(
        name='Box',
        kind='loft',
        params={'sketches': ['a', 'b'], 'guides': [['g0'], ['g1']]},
    )
    got = part._register_feature(node)
    assert Part._flatten_loft_guides(got.params['guides']) == ['g0', 'g1']


def test_runner_accepts_a_smuggled_second_guide():
    from kenforma.units import execute_kenforma_source

    source = """
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    units=UnitSystem(length=mm, angle=degree),
    name='run_smuggle',
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='a')
def a(sk):
    sk.polyline(
        [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
         (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
        name='s')
    return sk

top = part.offset_plane(part.XY_plane, offset=10 * mm)

@part.sketch(top, name='b')
def b(sk):
    sk.polyline(
        [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
         (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
        name='s')
    return sk

@part.sketch(part.XZ_plane, name='g0')
def g0(sk):
    sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
            sk.point(0 * mm, 10 * mm, name='p1'), name='l')
    return sk

@part.sketch(part.XZ_plane, name='g1')
def g1(sk):
    sk.line(sk.point(10 * mm, 0 * mm, name='p0'),
            sk.point(10 * mm, 10 * mm, name='p1'), name='l')
    return sk

g0()
g1()
part._register_feature(FeatureNode(
    name='Box',
    kind='loft',
    params={'sketches': ['a', 'b'], 'guides': ['g0', 'g1']},
))
"""
    ns = execute_kenforma_source(source, filename='smuggle.kenforma')
    assert ns['part']._feature_index['Box'].params['guides'] == ['g0', 'g1']


def test_non_string_guide_names_the_value():
    part = _part('ns_guide')
    a, b = _two_guide_sketches(part)
    with pytest.raises((TypeError, ValueError)) as caught:
        part.loft(a, b, guides=[1, 2], name='Box')
    assert 'guides[0]' in str(caught.value)
    assert 'Box' not in {node.name for node in part._features}


def test_duplicate_guide_is_refused():
    part = _part('dup_guides')
    a, b = _two_guide_sketches(part, names=('le', 'te'))
    with pytest.raises(ValueError) as caught:
        part.loft(a, b, guides=['le', 'le'], name='Blade')
    assert str(caught.value) == (
        "'Blade': guide 'le' is listed more than once."
    )
    assert 'Blade' not in {node.name for node in part._features}


def test_closed_guide_is_refused():
    part = _part('closed_guide')
    a, b = _two_guide_sketches(part, names=('le', 'te'))

    @part.sketch(part.XY_plane, name='loop')
    def loop(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm), (0 * mm, 0 * mm)],
            name='closed')
        return sk

    loop()
    with pytest.raises(ValueError) as caught:
        part.loft(a, b, guides=['loop', 'te'], name='Blade')
    assert str(caught.value) == (
        "'Blade': guide 'loop' is a closed curve."
    )
    assert 'Blade' not in {node.name for node in part._features}


def test_three_guides_are_refused():
    part = _part('three_guides')
    a, b = _two_guide_sketches(part, names=('le', 'te'))

    @part.sketch(part.XZ_plane, name='mid')
    def mid(sk):
        sk.line(sk.point(5 * mm, 0 * mm, name='p0'),
                sk.point(5 * mm, 10 * mm, name='p1'), name='g')
        return sk

    mid()
    with pytest.raises(ValueError) as caught:
        part.loft(a, b, guides=['le', 'te', 'mid'], name='Blade')
    assert str(caught.value) == (
        "'Blade': Part.loft(...) takes at most two guide curves; "
        "'Blade' was given 3."
    )
    assert 'Blade' not in {node.name for node in part._features}


def test_guide_that_misses_a_section_is_refused():
    part = _part('miss_guide')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.line(sk.point(1 * mm, 0 * mm, name='p0'),
                sk.point(1 * mm, 10 * mm, name='p1'), name='g')
        return sk

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        sk.line(sk.point(10 * mm, 0 * mm, name='p0'),
                sk.point(10 * mm, 10 * mm, name='p1'), name='g')
        return sk

    le()
    te()
    with pytest.raises(ValueError) as caught:
        part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    assert str(caught.value) == (
        "'Blade': guide 'le' does not meet section 'hub'."
    )
    assert 'Blade' not in {node.name for node in part._features}


def _xz_poly(part, name, pts):
    @part.sketch(part.XZ_plane, name=name)
    def rail(sk, pts=pts):
        if len(pts) == 2:
            sk.line(sk.point(pts[0][0] * mm, pts[0][1] * mm, name='p0'),
                    sk.point(pts[1][0] * mm, pts[1][1] * mm, name='p1'),
                    name='g')
        else:
            sk.polyline([(x * mm, z * mm) for x, z in pts], name='g')
        return sk
    rail()


def _assert_loft_refused(part, sketches, guides, name, msg, **kwargs):
    with pytest.raises(ValueError) as caught:
        part.loft(*sketches, guides=guides, name=name, **kwargs)
    assert str(caught.value) == msg
    assert name not in {node.name for node in part._features}


def test_register_refuses_three_guides():
    part = _part('reg3')
    _two_guide_sketches(part, names=('g0', 'g1'))
    _xz_poly(part, 'g2', [(5, 0), (5, 10)])
    with pytest.raises(ValueError) as caught:
        part._register_feature(FeatureNode(
            name='Box', kind='loft',
            params={'sketches': ['a', 'b'], 'guides': ['g0', 'g1', 'g2']}))
    assert str(caught.value) == (
        "'Box': Part.loft(...) takes at most two guide "
        "curves; 'Box' was given 3."
    )
    assert 'Box' not in {feat.name for feat in part._features}


def test_runner_refuses_three_guides():
    from kenforma.units import execute_kenforma_source
    with pytest.raises(ValueError) as caught:
        execute_kenforma_source(
            "from kenforma.part import FeatureNode, Part\n"
            "from tests.test_loft_t4_phase2 import _part, _two_guide_sketches, _xz_poly\n"
            "part = _part('run3')\n"
            "_two_guide_sketches(part, names=('g0', 'g1'))\n"
            "_xz_poly(part, 'g2', [(5, 0), (5, 10)])\n"
            "part._register_feature(FeatureNode(name='Box', kind='loft',"
            " params={'sketches': ['a', 'b'], 'guides': ['g0', 'g1', 'g2']}))\n",
            filename='smuggle3.kenforma')
    assert str(caught.value) == (
        "'Box': Part.loft(...) takes at most two guide "
        "curves; 'Box' was given 3."
    )


def test_two_guides_need_exactly_two_sections():
    part = _part('three_sec')
    sketches = []
    for i, z in enumerate((0.0, 10.0, 20.0)):
        plane = part.offset_plane(part.XY_plane, offset=z * mm, name=f'p{i}')

        def _draw(sk):
            sk.polyline(_square_pts(10), name='s')
            return sk

        sketches.append(part.sketch(plane, name=f's{i}')(_draw))
    _xz_poly(part, 'le', [(0, 0), (0, 20)])
    _xz_poly(part, 'te', [(10, 0), (10, 20)])
    _assert_loft_refused(
        part, sketches, ['le', 'te'], 'Blade',
        "'Blade': a loft with 2 guides needs two sections, got 3.")


def _three_point_le_arc_angles():
    """Centre (-15.75, 15), r=21.75 through (0,0), (6,15), (0,30)."""
    start = math.degrees(math.atan2(-15.0, 15.75))
    sweep = math.degrees(2.0 * math.atan2(15.0, 15.75))
    return start, sweep


def test_off_station_knee_is_accepted():
    part = _part('off_knee')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(_square_pts(40), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(_square_pts(40), name='s')
        return sk

    _xz_poly(part, 'le', [(0, 0), (6, 12), (0, 30)])
    _xz_poly(part, 'te', [(40, 0), (40, 30)])
    node = part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    assert node.params['guides'] == ['le', 'te']
    assert 'Blade' in {feat.name for feat in part._features}


def test_line_plus_arc_guide_names_unsupported_chain():
    part = _part('mix_chain')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(_square_pts(40), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(_square_pts(40), name='s')
        return sk

    start, sweep = _three_point_le_arc_angles()

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, 15 * mm, name='p1'), name='g0')
        sk.arc(sk.point(-15.75 * mm, 15 * mm, name='c'), radius=21.75 * mm,
               start_angle=start * degree, sweep_angle=sweep * degree,
               name='g1')
        return sk

    le()
    _xz_poly(part, 'te', [(40, 0), (40, 30)])
    _assert_loft_refused(
        part, (hub, shroud), ['le', 'te'], 'Blade',
        "'Blade': guide 'le' is a line+arc chain; a two-guide "
        "loft does not support mixed chains (issue #3332).")


def test_arc_guide_is_accepted():
    part = _part('arc_le')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(_square_pts(40), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(_square_pts(40), name='s')
        return sk

    start, sweep = _three_point_le_arc_angles()

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.arc(sk.point(-15.75 * mm, 15 * mm, name='c'), radius=21.75 * mm,
               start_angle=start * degree, sweep_angle=sweep * degree, name='g')
        return sk
    le()
    _xz_poly(part, 'te', [(40, 0), (40, 30)])
    node = part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    assert node.params['guides'] == ['le', 'te']
    assert 'Blade' in {feat.name for feat in part._features}


def test_spline_and_circle_sections_are_refused():
    import numpy as np
    part = _part('spline2')
    pts = np.array([(0, 0), (10, 0), (10, 10), (0, 10)]) * mm

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.curve_points(pts, closed=True, name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.curve_points(pts, closed=True, name='s')
        return sk
    _xz_poly(part, 'le', [(0, 0), (0, 10)])
    _xz_poly(part, 'te', [(10, 0), (10, 10)])
    _assert_loft_refused(
        part, (hub, shroud), ['le', 'te'], 'Blade',
        "'Blade': a loft with 2 guides needs polygon sections; "
        "section 'hub' is a spline (issue #3332).")
    part = _part('circ2')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk
    _xz_poly(part, 'le', [(5, 0), (5, 10)])
    _xz_poly(part, 'te', [(-5, 0), (-5, 10)])
    _assert_loft_refused(
        part, (hub, shroud), ['le', 'te'], 'Blade',
        "'Blade': a loft with 2 guides needs polygon sections; "
        "section 'hub' is a circle (issue #3332).")


@pytest.mark.parametrize('kwargs', [
    {'smooth': True},
    {'continuity': 'C2'},
    {'max_degree': 6},
    {'parametrisation': 'iso'},
    {'parametrisation': 'chord'},
])
def test_two_guide_options_are_refused(kwargs):
    part = _part('opts')
    a, b = _two_guide_sketches(part)
    _assert_loft_refused(
        part, (a, b), ['g0', 'g1'], 'Duct',
        "'Duct': a loft with 2 guides is ruled and C0; unset smooth, "
        "continuity, max_degree, and parametrisation (issue #3332).",
        **kwargs)


def test_four_line_section_needs_a_single_polyline():
    part = _part('four_line')

    def _box(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(10 * mm, 0 * mm, name='b')
        c = sk.point(10 * mm, 10 * mm, name='c')
        d = sk.point(0 * mm, 10 * mm, name='d')
        sk.line(a, b, name='l0')
        sk.line(b, c, name='l1')
        sk.line(c, d, name='l2')
        sk.line(d, a, name='l3')
        return sk

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return _box(sk)

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        return _box(sk)

    _xz_poly(part, 'le', [(0, 0), (0, 10)])
    _xz_poly(part, 'te', [(10, 0), (10, 10)])
    _assert_loft_refused(
        part, (hub, shroud), ['le', 'te'], 'Blade',
        "'Blade': a loft with 2 guides needs single-polyline "
        "sections; 'hub' is not one (issue #3332).")


def test_reversed_rail_names_the_direction():
    part = _part('rev')
    a, b = _two_guide_sketches(part)
    _xz_poly(part, 'back', [(0, 10), (0, 0)])
    _assert_loft_refused(
        part, (a, b), ['back', 'g1'], 'Duct',
        "'Duct': guide 'back' runs from 'b' toward 'a'; draw it "
        "from the first section to the last.")


def test_vertex_count_mismatch_is_refused():
    part = _part('verts')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm), (10 * mm, 5 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='s')
        return sk
    _xz_poly(part, 'le', [(0, 0), (0, 10)])
    _xz_poly(part, 'te', [(10, 0), (10, 10)])
    _assert_loft_refused(
        part, (hub, shroud), ['le', 'te'], 'Blade',
        "'Blade': loft guides need matching vertex counts on "
        "'hub' and 'shroud'.")


def test_chord_frame_refuses_a_span_parallel_chord():
    from kenforma.export.step import FeatureBuildError, FeatureEvaluator
    class _N:
        name = 'Blade'
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    with pytest.raises(FeatureBuildError) as caught:
        ev._chord_frame((0.0, 0.0, 0.0), (0.0, 0.0, 10.0), (0.0, 0.0, 1.0),
                        node=_N(), a='le', b='te', k=3)
    assert str(caught.value) == (
        "'Blade': the chord between guides 'le' and 'te' is "
        "parallel to the span at station 3.")


def test_chord_frame_requires_the_node():
    from kenforma.export.step import FeatureEvaluator
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    with pytest.raises(TypeError):
        ev._chord_frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))


def test_smooth_with_parametrisation_refused():
    part = duct(lofted=False)
    with pytest.raises(ValueError, match='parametrisation'):
        part.loft(
            part._feature_index['inlet'].params['sketch'],
            part._feature_index['outlet'].params['sketch'],
            name='Duct',
            smooth=True,
            parametrisation='centripetal',
        )


@pytest.mark.parametrize(
    'kwargs, fragment',
    [
        ({'continuity': 'C3'}, 'continuity'),
        ({'max_degree': 0}, 'max_degree'),
        ({'parametrisation': 'arc'}, 'parametrisation'),
        ({'smooth': 'yes'}, 'smooth'),
    ],
)
def test_bad_loft_arguments_name_the_argument(kwargs, fragment):
    part = duct(lofted=False)
    with pytest.raises(ValueError, match=fragment):
        part.loft(
            part._feature_index['inlet'].params['sketch'],
            part._feature_index['outlet'].params['sketch'],
            name='Duct',
            **kwargs,
        )


def test_option_keys_are_stored_only_when_set():
    part = duct(lofted=False)
    node = part.loft(
        part._feature_index['inlet'].params['sketch'],
        part._feature_index['outlet'].params['sketch'],
        name='Plain',
    )
    assert 'smooth' not in node.params
    assert 'continuity' not in node.params
    assert 'max_degree' not in node.params
    assert 'parametrisation' not in node.params

    optioned = part.loft(
        part._feature_index['inlet'].params['sketch'],
        part._feature_index['outlet'].params['sketch'],
        name='Optioned',
        smooth=True,
        continuity='C1',
        max_degree=6,
    )
    assert optioned.params['smooth'] is True
    assert optioned.params['continuity'] == 'C1'
    assert optioned.params['max_degree'] == 6
    assert 'parametrisation' not in optioned.params

    chord = part.loft(
        part._feature_index['inlet'].params['sketch'],
        part._feature_index['outlet'].params['sketch'],
        name='Chord',
        parametrisation='chord',
    )
    assert 'parametrisation' not in chord.params

    iso = part.loft(
        part._feature_index['inlet'].params['sketch'],
        part._feature_index['outlet'].params['sketch'],
        name='Iso',
        parametrisation='iso',
    )
    assert iso.params['parametrisation'] == 'iso'


def test_duct_identity_hash():
    assert part_geometry_hash(duct(lofted=True)) == _DUCT_IDENTITY
    assert not _loft_digest_has_corr(duct(lofted=True), 'Duct')


def test_cycled_duct_hash_restarts():
    part = _cycled_duct()
    digest = part_geometry_hash(part)
    assert digest != _CYCLED_DUCT_MAIN
    assert digest != _DUCT_IDENTITY
    assert _loft_digest_has_corr(part, 'Duct')
    assert digest == _CYCLED_DUCT_RESTART


def test_twist_keeps_main_hash():
    for angle in (46.0, 60.0):
        part = _loft_squares(
            _part(f'twist{angle}'), size0=10, size1=8, z=12,
            name='Twist', twist_deg=angle)
        nodes, own, _ = _walk_feature_digests(part)
        loft = next(node for node in nodes if node.name == 'Twist')
        assert own[nodes.index(loft)] == _feature_digest(loft, {})
        assert not _loft_digest_has_corr(part, 'Twist')


def test_eccentric_squares_stay_identity():
    part = _loft_squares(
        _part('ecc'), size0=10, size1=2, z=12, name='Off', cx=8.0, cy=-8.0)
    assert not _loft_digest_has_corr(part, 'Off')


def _guided_equal_square():
    """Part ``eq``, feature ``Box``: 10 mm squares from (0, 0), XZ rail."""
    part = _part('eq')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, 10 * mm, name='p1'), name='g')
        return sk

    rail()
    part.loft(a, b, guides='rail', name='Box')
    return part


def _main_loft_n_sides(node, part):
    """Main's ``_loft_n_sides``: guides do not collapse equal polygons."""
    from kenforma.geometry._propagation import _resolve_sketch_n_sides

    names = (getattr(node, 'params', None) or {}).get('sketches') or []
    if len(names) < 2:
        return None
    counts = []
    for sketch_name in names:
        fake = type('_LoftSection', (), {'params': {'sketch': sketch_name}})()
        n = _resolve_sketch_n_sides(fake, part)
        if n is None:
            return None
        counts.append(n)
    if len(set(counts)) != 1:
        return None
    return counts[0]


def test_guided_equal_square_lateral_hash(monkeypatch):
    """``eq`` / ``Box`` on this head: .lateral + guides as a reference.

    Face names under a monkeypatched main ``_loft_n_sides`` stay
    ``side_i``. That monkeypatch is not main's hasher; the main pin
    is ``_GUIDED_EQ_BOX_MAIN``, computed by running origin/main.
    """
    part = _guided_equal_square()
    names = sorted(face.identifier for face in part._face_registry.all_faces())
    assert names == ['Box.end', 'Box.lateral', 'Box.start']
    assert part_geometry_hash(part) == _GUIDED_EQ_BOX_HEAD
    assert referenced_feature_names(part._feature_index['Box']) == ('rail',)

    from kenforma.geometry import _propagation, hashing
    monkeypatch.setattr(_propagation, '_loft_n_sides', _main_loft_n_sides)
    monkeypatch.setattr(
        hashing,
        '_REFERENCE_KEYS',
        frozenset(key for key in hashing._REFERENCE_KEYS if key != 'guides'),
    )
    part._rebuild_face_registry()
    names_main = sorted(
        face.identifier for face in part._face_registry.all_faces())
    assert names_main == [
        'Box.end', 'Box.side_0', 'Box.side_1', 'Box.side_2',
        'Box.side_3', 'Box.start',
    ]
    # Main names and main's hasher (guides not a reference) recover
    # the pin computed on origin/main ``5db6e3b3``.
    assert part_geometry_hash(part) == _GUIDED_EQ_BOX_MAIN
    assert _GUIDED_EQ_BOX_MAIN != _GUIDED_EQ_BOX_HEAD


def test_t1_turbine_sections_are_identity():
    part = _t1_turbine_part()
    assert not _loft_digest_has_corr(part, 'Blade')
    nodes = [n for n in part._features if n.kind == 'sketch']
    from kenforma.geometry.hashing import _sketch_correspondence_profile, _sketches_on_part
    sketches = _sketches_on_part(part)
    profiles = [
        _sketch_correspondence_profile(*sketches[n.params['sketch'].name])
        for n in nodes
    ]
    reference = list(profiles[0])
    for profile in profiles[1:]:
        aligned, did_reverse = section_winding(profile, reference)
        assert did_reverse is False
        assert centroid_shift(aligned, reference) is None
        reference = list(aligned)


def test_part_geometry_hash_keeps_the_line_after_correspondence_error():
    tie = _part('tie_loft')

    @tie.sketch(tie.XY_plane, name='root')
    def root(sk):
        sk.polyline(
            [(1.0 * mm, 0.0 * mm), (0.0 * mm, 1.0 * mm),
             (-1.0 * mm, 0.0 * mm), (0.0 * mm, -1.0 * mm)],
            name='s')
        return sk

    top = tie.offset_plane(tie.XY_plane, offset=10 * mm)

    @tie.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(_square_pts(2), name='s')
        return sk

    tie.loft(root, tip, name='Tie')
    tie._feature_index['root'].params['sketch']._polylines[
        next(iter(tie._feature_index['root'].params['sketch']._polylines))
    ]._points_si = [(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)]
    # T3's 80° / 5° / −5° / 180° tie, in SI metres.
    tie._feature_index['tip'].params['sketch']._polylines[
        next(iter(tie._feature_index['tip'].params['sketch']._polylines))
    ]._points_si = _tie_section()

    digest = part_geometry_hash(tie)
    assert digest.startswith('sha256:')
    nodes, own, _ = _walk_feature_digests(tie)
    loft = next(node for node in nodes if node.name == 'Tie')
    line = f'feature|{loft.name}|{own[nodes.index(loft)]}'
    assert line.startswith('feature|Tie|')
    assert own[nodes.index(loft)] == _feature_digest(loft, {})
    assert not _loft_digest_has_corr(tie, 'Tie')


def test_reversed_squares_append_token():
    part = _part('rev')

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(list(reversed(_square_pts(10))), name='s')
        return sk

    part.loft(root, tip, name='Rev')
    assert _loft_digest_has_corr(part, 'Rev')


def test_triangle_quad_appends_token():
    part = _part('mixn')

    @part.sketch(part.XY_plane, name='tri')
    def tri(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm), (5 * mm, 8 * mm)], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=15 * mm)

    @part.sketch(top, name='quad')
    def quad(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    part.loft(tri, quad, name='Mix')
    assert _loft_digest_has_corr(part, 'Mix')


def test_circle_square_appends_token():
    part = _part('circsq')

    @part.sketch(part.XY_plane, name='circ')
    def circ(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=8 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(top, name='sq')
    def sq(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    part.loft(circ, sq, name='Mix')
    assert _loft_digest_has_corr(part, 'Mix')


def test_rejected_airfoil_roll_omits_token():
    from tests.bladerow_benchmark import (
        AXIAL_CHORD_MM,
        TURBINE_ANGLE_STATIONS,
        airfoil_points,
        turbine_section_radii,
        turbine_tc,
    )
    from kenforma.sketch.profile_correspondence import centroid_shift

    profiles = []
    for radius in turbine_section_radii():
        pts = airfoil_points(
            radius, TURBINE_ANGLE_STATIONS, turbine_tc(radius),
            AXIAL_CHORD_MM)
        profiles.append(
            [(radius / 1000.0, u / 1000.0, v / 1000.0) for u, v in pts])
    aligned, _did_reverse = section_winding(profiles[2], profiles[1])
    assert centroid_shift(aligned, profiles[1]) == 4
    # The walk finishes (no CorrespondenceError). The TE roll is
    # proposed and rejected, so no token.
    assert _loft_correspondence_walk(profiles) is False


def test_rejected_airfoil_roll_walk_does_not_take_the_error_branch():
    from tests.bladerow_benchmark import (
        AXIAL_CHORD_MM,
        TURBINE_ANGLE_STATIONS,
        airfoil_points,
        turbine_section_radii,
        turbine_tc,
    )
    from kenforma.sketch.profile_correspondence import CorrespondenceError

    profiles = []
    for radius in turbine_section_radii():
        pts = airfoil_points(
            radius, TURBINE_ANGLE_STATIONS, turbine_tc(radius),
            AXIAL_CHORD_MM)
        profiles.append(
            [(radius / 1000.0, u / 1000.0, v / 1000.0) for u, v in pts])
    try:
        applied = _loft_correspondence_walk(profiles)
    except CorrespondenceError:
        raise AssertionError(
            'rejected-roll walk entered the CorrespondenceError branch')
    assert applied is False


def test_feature_geometry_hash_without_part_omits_the_token():
    from kenforma.geometry.hashing import feature_geometry_hash

    part = _cycled_duct()
    loft = part._feature_index['Duct']
    assert _loft_digest_has_corr(part, 'Duct')
    assert feature_geometry_hash(loft) == _feature_digest(loft, {})
    assert feature_geometry_hash(loft, resolved={}) == _feature_digest(loft, {})


def test_changing_a_guide_changes_the_part_hash():
    """A 1 µm rail move changes the loft digest (guides is a reference)."""
    part = _guided_equal_square()
    loft = part._feature_index['Box']
    nodes, own, resolved = _walk_feature_digests(part)
    before_part = part_geometry_hash(part)
    before_loft = own[nodes.index(loft)]
    line = next(iter(
        part._feature_index['rail'].params['sketch']._lines.values()))
    line.end._x_si += 1e-6  # 1 µm; _x_si is metres
    after_part = part_geometry_hash(part)
    nodes_after, own_after, _ = _walk_feature_digests(part)
    after_loft = own_after[nodes_after.index(loft)]
    assert after_part != before_part
    assert after_loft != before_loft
    assert after_part.startswith('sha256:')


def test_make_pipe_shell_requires_with_correction():
    from kenforma.export.step import _make_pipe_shell

    param = inspect.signature(_make_pipe_shell).parameters['with_correction']
    assert param.default is inspect.Parameter.empty


def test_mixed_spline_polygon_t4_refusal_is_gone_on_both_paths():
    """The old mixed refusal sat before ``if guides:`` and is gone.

    Spline-only unequal node counts keep the other half of that
    refusal, with its own pinned sentence.
    """
    from kenforma.export.step import FeatureEvaluator

    loft_src = inspect.getsource(FeatureEvaluator._loft)
    guided_src = inspect.getsource(FeatureEvaluator._guided_loft_solid)
    assert 'if guides:' in loft_src
    for source in (loft_src, guided_src):
        assert 'mixed spline/polygon lofts need' not in source
    assert 'T4 vertex correspondence' not in guided_src
    assert 'spline lofts with unequal node' in loft_src
    assert 'counts need T4 vertex correspondence.' in loft_src
    assert 'self._require_loft_result_valid' not in loft_src
    from kenforma.features.loft import eval_loft
    eval_loft_src = inspect.getsource(eval_loft)
    assert '._loft_positive_orientation' in eval_loft_src
    assert '._require_loft_result_valid' in eval_loft_src
    piece_src = inspect.getsource(
        FeatureEvaluator._piecewise_closed_bspline_wire)
    assert 'BRepBuilderAPI_MakeEdge(geom)' not in piece_src
    geom_src = inspect.getsource(
        FeatureEvaluator._bspline_geom_from_bezier_span)
    assert 'except TypeError' not in geom_src


def test_points_si_later_3_tuple_is_refused_by_the_hash():
    """Every point is checked, not only raw[0]."""
    part = _part('p3_tail')

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(_square_pts(8), name='s')
        return sk

    part.loft(root, tip, name='Box')
    poly = next(iter(
        part._feature_index['tip'].params['sketch']._polylines.values()))
    poly._points_si = [
        (0.0, 0.0), (0.008, 0.0),
        (0.008, 0.008), (0.0, 0.008, 0.0),
    ]
    with pytest.raises(GeometryHashError) as caught:
        part_geometry_hash(part)
    assert str(caught.value).endswith(
        '_points_si must be 2-D sketch coordinates, not a 3-tuple.')


def test_hash_and_solid_roll_use_the_same_mod_len():
    from kenforma.export.step import FeatureEvaluator

    step_src = inspect.getsource(FeatureEvaluator._correspond_loft_sections)
    hash_src = inspect.getsource(_loft_correspondence_walk)
    assert 'int(shift) % len(' in step_src
    assert 'int(shift) % len(' in hash_src


def test_points_si_3_tuple_is_refused_by_the_hash():
    part = _part('p3')

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(_square_pts(10), name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(_square_pts(8), name='s')
        return sk

    part.loft(root, tip, name='Box')
    poly = next(iter(
        part._feature_index['tip'].params['sketch']._polylines.values()))
    poly._points_si = [
        (0.0, 0.0, 0.0), (0.008, 0.0, 0.0),
        (0.008, 0.008, 0.0), (0.0, 0.008, 0.0),
    ]
    with pytest.raises(GeometryHashError) as caught:
        part_geometry_hash(part)
    assert str(caught.value).endswith(
        '_points_si must be 2-D sketch coordinates, not a 3-tuple.')


def _airfoil_sides(chord=20.0, thick=3.0, n=6):
    u, l = [], []
    for i in range(n):
        t = i / (n - 1)
        y = 0.0 if t in (0.0, 1.0) else thick * 4.0 * t * (1.0 - t)
        u.append((chord * t, y))
        l.append((chord * t, -y))
    return u, l


def _two_open_spline_section(sk, upper, lower):
    import numpy as np
    sk.curve_points(np.asarray(upper) * mm, closed=False, name='suction')
    sk.curve_points(np.asarray(lower) * mm, closed=False, name='pressure')
    return sk


def _two_spline_part(name, hub_sides, shroud_sides, le_x=0.0, te_x=20.0,
                     le=None, te=None):
    part = _part(name)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return _two_open_spline_section(sk, *hub_sides)

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        return _two_open_spline_section(sk, *shroud_sides)

    _xz_poly(part, 'le', le or [(le_x, 0), (le_x, 10)])
    _xz_poly(part, 'te', te or [(te_x, 0), (te_x, 10)])
    return part, hub, shroud


def _refuse_two_spline(name, hub_sides, shroud_sides, msg, **rail):
    part, hub, shroud = _two_spline_part(name, hub_sides, shroud_sides, **rail)
    _assert_loft_refused(part, (hub, shroud), ['le', 'te'], 'Blade', msg)


_LE_TE = ("'Blade': a two-guide spline loft needs the rails at "
          "the LE and TE vertices of 'hub' (issue #3332).")


def test_two_open_spline_sections_are_accepted():
    sides = _airfoil_sides()
    part, hub, shroud = _two_spline_part('spl_ok', sides, sides)
    node = part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    assert node.params['guides'] == ['le', 'te']


def test_two_spline_mismatched_counts_are_refused():
    _refuse_two_spline(
        'spl_n', _airfoil_sides(n=6), _airfoil_sides(n=7),
        "'Blade': loft guides need matching vertex counts on "
        "'hub' and 'shroud'.")


def test_two_spline_rails_not_at_le_te_are_refused():
    sides = _airfoil_sides()
    _refuse_two_spline('spl_le', sides, sides, _LE_TE, le_x=4.0)


def test_mixed_spline_and_polygon_two_guide_is_refused():
    part = _part('mix')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return _two_open_spline_section(sk, *_airfoil_sides())

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(_square_pts(20), name='s')
        return sk

    _xz_poly(part, 'le', [(0, 0), (0, 10)])
    _xz_poly(part, 'te', [(20, 0), (20, 10)])
    _assert_loft_refused(
        part, (hub, shroud), ['le', 'te'], 'Blade',
        "'Blade': a loft with 2 guides needs polygon sections; "
        "section 'hub' is a spline (issue #3332).")


def test_interior_vertex_nearer_the_rail_is_refused():
    knee = 8e-5 + 1.1180339887
    sides = ([(0.0, 0.0), (knee, 0.0), (10.0, 1.0), (20.0, 0.0)],
             [(0.0, 0.0), (10.0, -1.0), (20.0, 0.0)])
    _refuse_two_spline(
        'spl_int', sides, sides, _LE_TE,
        le=[(8e-5, 0), (knee, 0), (8e-5, 10)])


def test_two_spline_off_station_knee_is_accepted():
    sides = _airfoil_sides()
    part, hub, shroud = _two_spline_part(
        'spl_knee', sides, sides, le=[(0, 0), (6, 4), (0, 10)])
    node = part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    assert node.params['guides'] == ['le', 'te']
    assert 'Blade' in {feat.name for feat in part._features}
