"""SDF notices for angled planes and wrapped lofts. Plain tier: no Qt."""

from __future__ import annotations

from kenforma.part import Part
from kenforma.ui.gl.compiler import (
    ANGLED_PLANE_SDF,
    WRAPPED_SECTION_LOFT_SDF,
    GlslSdfCompiler,
)
from kenforma.units import UnitSystem, degree, mm


HOUSE = [
    (-5 * mm, 0 * mm),
    (5 * mm, 0 * mm),
    (5 * mm, 15 * mm),
    (0 * mm, 20 * mm),
    (-5 * mm, 15 * mm),
]

SQUARE = [
    (0 * mm, 0 * mm),
    (10 * mm, 0 * mm),
    (10 * mm, 10 * mm),
    (0 * mm, 10 * mm),
]


def _part():
    return Part(units=UnitSystem(length=mm, angle=degree))


def _polyline(part, plane, name, points):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline(points, name='profile')
        return sk
    return profile()


def test_angled_extrude_is_oriented_not_a_principal_axis_prism():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    sketch = _polyline(part, plane, 'Square', SQUARE)
    part.extrude(sketch, depth=20 * mm, direction='-Y', name='Block')
    assert ANGLED_PLANE_SDF == (
        "the viewport can't draw features on an angled datum plane yet; "
        "Export STEP builds the solid"
    )
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn == []
    assert 'float d1 = 1e9;' not in glsl
    assert 'sdf_box(p - vec3' not in glsl
    assert 'dot(p -' in glsl
    assert 'sdf_box(' in glsl


def test_wrapped_loft_and_mixed_loft_are_named():
    part = _part()
    inner = _polyline(part, part.XY_plane, 'Inner', SQUARE)
    outer = _polyline(part, part.XY_plane, 'Outer', SQUARE)
    wrap_inner = part.wrap_section(inner, radius=40 * mm, name='InnerWrap')
    wrap_outer = part.wrap_section(outer, radius=80 * mm, name='OuterWrap')
    part.loft(wrap_inner, wrap_outer, name='Blade')

    side = part.offset_plane(part.YZ_plane, 40 * mm, name='X40')
    planar = _polyline(part, side, 'Planar', HOUSE)
    house = _polyline(part, part.XY_plane, 'House', HOUSE)
    far = _polyline(part, part.XY_plane, 'Far', HOUSE)
    mixed = part.loft(
        planar,
        part.wrap_section(house, radius=60 * mm, name='Mid'),
        part.wrap_section(far, radius=80 * mm, name='Tip'),
        name='Mixed',
    )
    assert WRAPPED_SECTION_LOFT_SDF == (
        "the viewport can't draw a loft of wrapped sections yet; "
        "Export STEP builds the solid"
    )
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn == [
        (
            'Blade', 'loft',
            "the viewport can't draw a loft of wrapped sections yet; "
            "Export STEP builds the solid",
        ),
        (
            mixed.name, 'loft',
            "the viewport can't draw a loft of wrapped sections yet; "
            "Export STEP builds the solid",
        ),
    ]
    assert 'sdf_box2d(' not in glsl
    assert 'float d1 = 1e9;' in glsl
