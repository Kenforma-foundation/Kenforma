"""A closed loop of split arcs is a profile the builders read.

Marked ``occ`` because the square control measures a real solid.
The acceptance tests do not need a shape; they still live here so the
fixture stays in one file.
"""

import math

import pytest

from kenforma.part import Part
from kenforma.units import mm, radian

pytestmark = pytest.mark.occ


def _square(part, name):
    def draw(sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(40 * mm, 0 * mm, name='B')
        c = sk.point(40 * mm, 40 * mm, name='Cpt')
        d = sk.point(0 * mm, 40 * mm, name='D')
        sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        sk.line(c, d, name='L3')
        sk.line(d, a, name='L4')
        return sk
    return part.sketch(part.XY_plane, name=name)(draw)()


def _square_and_circle(part):
    def draw(sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(40 * mm, 0 * mm, name='B')
        c = sk.point(40 * mm, 40 * mm, name='Cpt')
        d = sk.point(0 * mm, 40 * mm, name='D')
        sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        sk.line(c, d, name='L3')
        sk.line(d, a, name='L4')
        centre = sk.point(20 * mm, 20 * mm, name='O')
        sk.circle(centre, 5 * mm, name='C')
        return sk
    return part.sketch(part.XY_plane, name='plate')(draw)()


def _volume_mm3(part) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.export.step import FeatureEvaluator

    _shape, solids = FeatureEvaluator(part).evaluate()[:2]
    assert solids, 'expected a solid'
    props = GProp_GProps()
    brepgprop.VolumeProperties(solids[0], props)
    return props.Mass()


def _split_circle(sketch):
    circle = sketch._circles['C']
    return sketch.split(
        circle,
        (25 * mm, 20 * mm),
        (20 * mm, 25 * mm),
    )


def test_construction_semicircles_beside_a_square_extrude_the_square():
    part = Part(name='plate')

    def draw(sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(40 * mm, 0 * mm, name='B')
        c = sk.point(40 * mm, 40 * mm, name='Cpt')
        d = sk.point(0 * mm, 40 * mm, name='D')
        sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        sk.line(c, d, name='L3')
        sk.line(d, a, name='L4')
        centre = sk.point(60 * mm, 20 * mm, name='O')
        first = sk.arc(
            centre, 10 * mm, 0 * radian, math.pi * radian, name='K1')
        second = sk.arc(
            centre, 10 * mm, math.pi * radian, math.pi * radian, name='K2')
        sk.construction(first, name='CK1')
        sk.construction(second, name='CK2')
        return sk

    sketch = part.sketch(part.XY_plane, name='plate')(draw)()
    part.extrude(sketch, depth=10 * mm, name='Boss')
    pytest.importorskip('OCC.Core.BRepGProp')
    assert _volume_mm3(part) == pytest.approx(16000.0, abs=1e-6)


def test_square_control_extrudes_16000():
    part = Part(name='plate')
    sketch = _square(part, 'plate')
    part.extrude(sketch, depth=10 * mm, name='Boss')
    pytest.importorskip('OCC.Core.BRepGProp')
    assert _volume_mm3(part) == pytest.approx(16000.0, abs=1e-6)


def test_square_plus_split_arcs_extrudes():
    part = Part(name='plate')
    sketch = _square_and_circle(part)
    _split_circle(sketch)
    assert part.extrude(sketch, depth=10 * mm, name='Boss') is not None


def test_arcs_only_extrudes():
    part = Part(name='plate')

    def draw(sk):
        centre = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(centre, 5 * mm, name='C')
        return sk

    sketch = part.sketch(part.XY_plane, name='plate')(draw)()
    sketch.split(
        sketch._circles['C'],
        (5 * mm, 0 * mm),
        (0 * mm, 5 * mm),
    )
    assert part.extrude(sketch, depth=10 * mm) is not None


def test_an_arc_loop_is_accepted_by_each_profile_caller():
    def prepare():
        part = Part(name='plate')
        sketch = _square_and_circle(part)
        _split_circle(sketch)
        other = _square(part, 'other')
        return part, other

    part, _other = prepare()
    sketch = part._features[0].params['sketch']
    assert part.extrude(sketch, depth=10 * mm) is not None

    part, _other = prepare()
    sketch = part._features[0].params['sketch']
    assert part.cut_extrude(sketch, depth=10 * mm) is not None

    part, _other = prepare()
    sketch = part._features[0].params['sketch']
    assert part.revolve(sketch) is not None

    part, other = prepare()
    sketch = part._features[0].params['sketch']
    assert part.loft(sketch, other) is not None
