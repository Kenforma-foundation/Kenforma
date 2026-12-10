"""B5 loft connectors and centerline — authoring, params, refusals.

OCC solids live in ``tests/test_loft_connectors_centerline_occ.py``.
"""

from __future__ import annotations

import pickle

import pytest

from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler
from tests.test_loft_builds import duct
from tests.test_loft_t4_phase2 import _DUCT_IDENTITY


def _part(name='b5'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _two_squares(part, *, height=20.0, name0='s0', name1='s1', cycle=0):
    """10 mm squares on XY and z=height. ``cycle`` rolls the top vertices."""
    top = part.offset_plane(part.XY_plane, offset=height * mm)
    pts = [
        (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0),
    ]
    pts = pts[cycle:] + pts[:cycle]

    @part.sketch(part.XY_plane, name=name0)
    def s0(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    @part.sketch(top, name=name1)
    def s1(sk):
        sk.polyline([(x * mm, y * mm) for x, y in pts])
        return sk

    return s0, s1


def _rail(part, *, height=20.0, name='rail'):
    @part.sketch(part.XZ_plane, name=name)
    def rail(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(0 * mm, height * mm, name='b')
        sk.line(a, b, name='g')
        return sk

    rail()
    return name


def test_loft_connectors_stored_in_params():
    part = _part('stored')
    s0, s1 = _two_squares(part)
    node = part.loft(
        s0, s1,
        connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))],
        name='Loft1',
    )
    assert node.params['connectors'] == [[[0.0, 0.0], [0.0, 0.0]]]
    assert node.params['sketches'] == ['s0', 's1']


def test_loft_no_connectors_params_unchanged():
    part = duct(lofted=True)
    node = part._feature_index['Duct']
    expected = {'sketches': ['inlet', 'outlet']}
    payload = {key: list(value) if isinstance(value, list) else value
               for key, value in dict(node.params).items()}
    assert payload == expected
    assert 'connectors' not in payload
    assert 'centerline' not in payload
    assert pickle.dumps(payload) == pickle.dumps(expected)
    from kenforma.geometry.hashing import part_geometry_hash
    assert part_geometry_hash(part) == _DUCT_IDENTITY


def test_loft_connector_off_profile_refuses():
    part = _part('off')
    s0, s1 = _two_squares(part)
    with pytest.raises(ValueError) as caught:
        part.loft(
            s0, s1,
            connectors=[((0 * mm, 0 * mm), (5 * mm, 5 * mm))],
            name='Loft1',
        )
    assert str(caught.value) == 'loft connector point is not on profile 2.'


def test_loft_connector_wrong_arity_refuses():
    part = _part('arity')
    s0, s1 = _two_squares(part)
    with pytest.raises(ValueError) as caught:
        part.loft(
            s0, s1,
            connectors=[((0 * mm, 0 * mm),)],
            name='Loft1',
        )
    assert str(caught.value) == (
        'loft connector needs one point per profile (1 given, 2 profiles).'
    )


def test_loft_connectors_with_guides_refuses():
    part = _part('conn_guides')
    s0, s1 = _two_squares(part)
    _rail(part)
    with pytest.raises(ValueError) as caught:
        part.loft(
            s0, s1,
            guides='rail',
            connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))],
            name='Loft1',
        )
    assert str(caught.value) == (
        'loft Loft1: connectors and guides together are not supported yet.'
    )


def test_loft_centerline_misses_profile_refuses():
    part = _part('miss')
    s0, s1 = _two_squares(part, height=20.0)

    @part.sketch(part.XZ_plane, name='C1')
    def c1(sk):
        a = sk.point(5 * mm, 0 * mm, name='a')
        b = sk.point(50 * mm, 20 * mm, name='b')
        sk.line(a, b, name='cl')
        return sk

    c1()
    with pytest.raises(ValueError) as caught:
        part.loft(s0, s1, centerline='C1', name='Loft1')
    assert str(caught.value) == (
        'loft centerline C1 does not pass through profile 2.'
    )


def test_loft_centerline_with_guides_refuses():
    part = _part('cl_guides')
    s0, s1 = _two_squares(part)
    _rail(part)

    @part.sketch(part.XZ_plane, name='C1')
    def c1(sk):
        a = sk.point(5 * mm, 0 * mm, name='a')
        b = sk.point(5 * mm, 20 * mm, name='b')
        sk.line(a, b, name='cl')
        return sk

    c1()
    with pytest.raises(ValueError) as caught:
        part.loft(s0, s1, guides='rail', centerline='C1', name='Loft1')
    assert str(caught.value) == (
        'loft Loft1: centerline and guides together are not supported yet.'
    )


def test_cut_loft_connectors_pass_through():
    part = _part('cut')

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (50 * mm, 0 * mm),
            (50 * mm, 50 * mm), (0 * mm, 50 * mm),
        ])
        return sk

    part.extrude(block, depth=50 * mm, name='Cube')
    s0, s1 = _two_squares(part, height=50.0, name0='sq', name1='top')
    node = part.cut_loft(
        s0, s1,
        connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))],
        name='Bore',
    )
    assert node.kind == 'loft'
    assert node.params['hollow'] is True
    assert node.params['connectors'] == [[[0.0, 0.0], [0.0, 0.0]]]
    assert node.params['sketches'] == ['sq', 'top']


@pytest.mark.xfail(
    strict=True,
    reason=(
        'GPU follow-up: ui/gl/compiler.py loft ignores connectors/'
        'centerline (#3611 holds the file)'
    ),
)
def test_loft_connectors_viewport_not_plain():
    plain_part = _part('vp_plain')
    s0, s1 = _two_squares(plain_part)
    plain_part.loft(s0, s1, name='Duct')
    twist_part = _part('vp_twist')
    t0, t1 = _two_squares(twist_part)
    twist_part.loft(
        t0, t1,
        connectors=[((0 * mm, 0 * mm), (10 * mm, 0 * mm))],
        name='Duct',
    )
    compiler = GlslSdfCompiler()
    plain = compiler.compile(plain_part)
    twisted = compiler.compile(twist_part)
    assert 'sdf_box2d' in plain
    assert 'sdf_box2d' not in twisted
    assert twisted != plain


_OLD_BUILD_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='old_build',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='s0')
def s0(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=20 * mm)

@part.sketch(top, name='s1')
def s1(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.loft(s0, s1, connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))],
          name='Loft1')
"""


def test_old_build_message_loft_connectors(tmp_path, monkeypatch):
    def loft(
        self, *sketches, name=None, guides=None, smooth=None,
        continuity=None, max_degree=None, parametrisation=None,
    ):
        raise AssertionError('old loft body should not run')

    loft.__qualname__ = 'Part.loft'
    loft.__name__ = 'loft'
    monkeypatch.setattr(Part, 'loft', loft)
    path = tmp_path / 'new_api.kenforma'
    path.write_text(_OLD_BUILD_SOURCE, encoding='utf-8')
    result = KenformaRunner().run(str(path))
    assert result.errors == [
        "Execution error: Part.loft() got an unexpected keyword argument 'connectors'"
    ]
