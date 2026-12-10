"""B4: Part.sweep / cut_sweep guides= and thin= (plain tier)."""

from __future__ import annotations

import copy

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.geometry.sweep_path import GUIDE_EMPTY, sweep_notice
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch, mm

from tests.test_sweep_general import LEGACY_STRAIGHT_KEYS, STRAIGHT_SWEEP_HASH


def _part(name='guides_thin'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _circle_and_path(part, *, radius=10.0, length=50.0, guide_end=None):
    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=radius * mm, name='outer')
        return sk

    @part.sketch(part.XZ_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(0 * mm, length * mm, name='b')
        sk.line(a, b, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='G1')
    def guide(sk):
        end_x = radius if guide_end is None else guide_end
        a = sk.point(radius * mm, 0 * mm, name='g0')
        b = sk.point(end_x * mm, length * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    guide()
    return profile, path, guide


def _feature_names(part):
    return [node.name for node in part.features]


def _legacy_straight():
    part = Part(
        units=UnitSystem(length=inch, angle=degree),
        name='straight',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        origin = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(origin, radius=1 * inch, name='outer')
        return sk

    @part.sketch(part.XY_plane, name='small')
    def small(sk):
        origin = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(origin, radius=0.5 * inch, name='outer')
        return sk

    return part, large, small


def test_sweep_guides_stored_in_params():
    part = _part()
    profile, path, guide = _circle_and_path(part, guide_end=20.0)
    node = part.sweep(
        profile, spine=path, guides='G1', name='Sweep1')
    assert node.params['guides'] == ['G1']
    again = part.sweep(
        profile, spine=path, guides=['G1'], name='Sweep2')
    assert again.params['guides'] == ['G1']
    named = part.sweep(
        profile, spine=path, guides=guide, name='Sweep3')
    assert named.params['guides'] == ['G1']


def test_sweep_no_guides_params_unchanged():
    part, large, small = _legacy_straight()
    node = part.sweep(large, small, length=2 * inch, name='Stub')
    assert tuple(sorted(node.params)) == LEGACY_STRAIGHT_KEYS
    assert 'guides' not in node.params
    assert 'thin_si' not in node.params
    assert 'thin_dir' not in node.params
    assert part_geometry_hash(part) == STRAIGHT_SWEEP_HASH
    snapshot = copy.deepcopy(dict(node.params))
    other, large2, small2 = _legacy_straight()
    again = other.sweep(large2, small2, length=2 * inch, name='Stub')
    assert again.params == snapshot


def test_sweep_guide_not_touching_refuses():
    part = _part()
    profile, path, _guide = _circle_and_path(part, guide_end=20.0)

    @part.sketch(part.XZ_plane, name='miss')
    def miss(sk):
        a = sk.point(30 * mm, 0 * mm, name='m0')
        b = sk.point(40 * mm, 50 * mm, name='m1')
        sk.line(a, b, name='away')
        return sk

    miss()
    profile()
    path()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, spine=path, guides='miss', name='Sweep1')
    assert str(caught.value) == 'sweep guide miss does not touch the profile.'
    assert _feature_names(part) == before
    assert 'Sweep1' not in before


def test_sweep_guide_off_plane_refuses():
    part = _part()
    profile, path, _guide = _circle_and_path(part)
    radius = 10.0

    @part.sketch(part.XZ_plane, name='off')
    def off(sk):
        a = sk.point(0 * mm, radius * mm, name='g0')
        b = sk.point(0 * mm, (radius + 50.0) * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    off()
    profile()
    path()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, spine=path, guides='off', name='Sweep1')
    assert str(caught.value) == 'sweep guide off does not touch the profile.'
    assert _feature_names(part) == before


def test_sweep_guide_wrong_end_refuses():
    part = _part()
    radius = 10.0
    length = 50.0
    profile, path, _guide = _circle_and_path(part, radius=radius, length=length)

    @part.sketch(part.XZ_plane, name='wrong')
    def wrong(sk):
        a = sk.point(radius * mm, length * mm, name='g0')
        b = sk.point(radius * mm, 0 * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    wrong()
    profile()
    path()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, spine=path, guides='wrong', name='Sweep1')
    assert str(caught.value) == (
        'sweep guide wrong does not touch the profile.')
    assert _feature_names(part) == before


def test_sweep_guide_empty_refuses():
    part = _part()
    profile, path, _guide = _circle_and_path(part)

    @part.sketch(part.XZ_plane, name='empty')
    def empty(sk):
        return sk

    empty()
    profile()
    path()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, spine=path, guides='empty', name='Sweep1')
    assert str(caught.value) == (
        "Part.sweep(guides=...) got sketch 'empty', which "
        "has no path: 0 point(s) and no line, polyline "
        "or arc. An empty guide or spine is refused."
    )
    assert _feature_names(part) == before

    @part.sketch(part.XZ_plane, name='zero')
    def zero(sk):
        a = sk.point(10 * mm, 0 * mm, name='g0')
        b = sk.point(10 * mm, 0 * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    zero()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, spine=path, guides='zero', name='Sweep1')
    assert str(caught.value) == GUIDE_EMPTY.format(g='zero')
    assert _feature_names(part) == before


def test_sweep_guide_multi_edge_path_refuses():
    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        return sk

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(40 * mm, 0 * mm, name='b')
        c = sk.point(40 * mm, 30 * mm, name='c')
        sk.line(a, b, name='l0')
        sk.line(b, c, name='l1')
        return sk

    @part.sketch(part.XY_plane, name='G1')
    def guide(sk):
        a = sk.point(10 * mm, 0 * mm, name='g0')
        b = sk.point(50 * mm, 30 * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    guide()
    profile()
    path()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, spine=path, guides='G1', name='Sweep1')
    assert str(caught.value) == (
        'sweep Sweep1: a guide curve needs a one-edge path on this build.'
    )
    assert _feature_names(part) == before


def test_sweep_thin_zero_refuses():
    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        return sk

    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(profile, length=20 * mm, thin=0 * mm, name='Sweep1')
    assert str(caught.value) == (
        'sweep thin needs a wall thickness > 0, got 0 mm.'
    )
    assert _feature_names(part) == before


def test_sweep_thin_too_thick_refuses():
    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=4 * mm, name='outer')
        return sk

    profile()
    before = _feature_names(part)
    with pytest.raises(ValueError) as caught:
        part.sweep(
            profile, length=20 * mm, thin=5 * mm,
            thin_dir='inside', name='Sweep1')
    assert str(caught.value) == (
        'sweep Sweep1: thin wall 5 mm is thicker than the profile allows.'
    )
    assert _feature_names(part) == before


def test_cut_sweep_thin_passes_through():
    part = _part()

    @part.sketch(part.XY_plane, name='start')
    def start(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        return sk

    @part.sketch(part.XY_plane, name='end')
    def end(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        return sk

    node = part.cut_sweep(
        start, end, length=20 * mm, thin=1 * mm, name='Bore')
    assert node.kind == 'sweep'
    assert node.params['hollow'] is True
    assert node.params['thin_si'] == pytest.approx(0.001)
    assert node.params['thin_dir'] == 'both'
    assert 'guides' not in node.params

    @part.sketch(part.XZ_plane, name='G1')
    def guide(sk):
        a = sk.point(10 * mm, 0 * mm, name='g0')
        b = sk.point(10 * mm, 20 * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    guide()
    guided = part.cut_sweep(
        start, end, length=20 * mm, guides='G1', thin=1 * mm, name='GuidedBore')
    assert guided.params['guides'] == ['G1']
    assert guided.params['thin_si'] == pytest.approx(0.001)
    assert guided.params['hollow'] is True


def test_sweep_guides_viewport_not_plain():
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    plain, large, small = _legacy_straight()
    plain.sweep(large, small, length=2 * inch, name='Stub')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(plain)
    assert 'sdf_frustum' in glsl

    guided = _part('guided_view')
    profile, path, _guide = _circle_and_path(guided, guide_end=20.0)
    guided.sweep(profile, spine=path, guides='G1', name='Sweep1')
    other = GlslSdfCompiler()
    guided_glsl = other.compile(guided)
    assert 'sdf_frustum' not in guided_glsl
    assert other.last_undrawn == [
        ('Sweep1', 'sweep', sweep_notice('Sweep1')),
    ]

    thin_part = _part('thin_view')

    @thin_part.sketch(thin_part.XY_plane, name='profile')
    def profile2(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        return sk

    thin_part.sweep(
        profile2, length=20 * mm, thin=1 * mm, thin_dir='inside',
        name='Thin1')
    thin_compiler = GlslSdfCompiler()
    thin_glsl = thin_compiler.compile(thin_part)
    assert 'sdf_frustum' not in thin_glsl
    assert thin_compiler.last_undrawn == [
        ('Thin1', 'sweep', sweep_notice('Thin1')),
    ]


def test_old_build_message_sweep_guides(tmp_path, monkeypatch):
    def sweep(
            self, sketch_start, sketch_end=None, length=None, name=None,
            start_offset=None, spine=None, path_feature=None,
            orientation=None, twist_rad=None, twist_law=None,
            scale=None, binormal=None):
        raise AssertionError('old sweep should refuse guides= at bind time')

    sweep.__qualname__ = 'Part.sweep'
    sweep.__name__ = 'sweep'
    monkeypatch.setattr(Part, 'sweep', sweep)
    source = tmp_path / 'old_guides.kenforma'
    source.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='old', units=UnitSystem('mm', 'degree'),"
        " material=Material.aluminum())\n"
        "@part.sketch(part.XY_plane, name='profile')\n"
        "def profile(sk):\n"
        "    o = sk.point(0 * mm, 0 * mm, name='O')\n"
        "    sk.circle(o, radius=10 * mm, name='outer')\n"
        "    return sk\n"
        "@part.sketch(part.XZ_plane, name='path')\n"
        "def path(sk):\n"
        "    a = sk.point(0 * mm, 0 * mm, name='a')\n"
        "    b = sk.point(0 * mm, 20 * mm, name='b')\n"
        "    sk.line(a, b, name='spine')\n"
        "    return sk\n"
        "@part.sketch(part.XZ_plane, name='G1')\n"
        "def guide(sk):\n"
        "    a = sk.point(10 * mm, 0 * mm, name='g0')\n"
        "    b = sk.point(10 * mm, 20 * mm, name='g1')\n"
        "    sk.line(a, b, name='rail')\n"
        "    return sk\n"
        "part.sweep(profile, spine=path, guides='G1', name='Sweep1')\n",
        encoding='utf-8',
    )
    result = KenformaRunner().run(str(source))
    assert result.errors == [
        "Execution error: Part.sweep() got an unexpected keyword argument 'guides'"
    ]
