"""#3174: a construction line in a loft section is not a profile edge.

Before the fix the loft fast paths (``GlslSdfCompiler._loft_xy_profile``
and ``loft_sdf`` section analysis) read the raw ``sk._lines`` dict, so a
construction diameter or centerline made the whole loft "Not drawn".
Plain tier: compiled shader and ``compile_part_field`` only, no OCC.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm

SHAPES = ('circle', 'rectangle', 'line_loop')
PLANES = ('XY', 'YZ')


def _section(sk, shape, construction):
    if shape == 'circle':
        c = sk.point(0 * mm, 0 * mm, name='c')
        sk.circle(c, 10 * mm, name='k')
    elif shape == 'rectangle':
        sk.polyline([(-10 * mm, -5 * mm), (10 * mm, -5 * mm),
                     (10 * mm, 5 * mm), (-10 * mm, 5 * mm)])
    else:
        pts = [(-8 * mm, -6 * mm), (8 * mm, -6 * mm),
               (8 * mm, 6 * mm), (-8 * mm, 6 * mm)]
        nodes = [sk.point(x, y, name=f'p{i}') for i, (x, y) in enumerate(pts)]
        for i, start in enumerate(nodes):
            sk.line(start, nodes[(i + 1) % 4], name=f'e{i}')
    if construction:
        ln = sk.line(sk.point(-10 * mm, 0 * mm), sk.point(10 * mm, 0 * mm),
                     name='axis')
        sk.construction(ln, name='CL')
    return sk


def _loft_part(shape, plane, construction):
    part = Part(name='loft_cl', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())
    base = part.XY_plane if plane == 'XY' else part.YZ_plane
    sketches = []
    for i, pl in enumerate((base, part.offset_plane(base, offset=30 * mm))):
        @part.sketch(pl, name=f's{i}')
        def s(sk):
            return _section(sk, shape, construction)
        sketches.append(s())
    part.loft(*sketches, name='Loft')
    return part


def _mid(plane):
    return (0.0, 0.0, 0.015) if plane == 'XY' else (0.015, 0.0, 0.0)


def _grid(plane):
    axis = np.linspace(-0.012, 0.012, 7)
    depth = np.linspace(-0.002, 0.032, 6)
    pts = []
    for a in axis:
        for b in axis:
            for d in depth:
                pts.append((a, b, d) if plane == 'XY' else (d, a, b))
    return np.array(pts, dtype=np.float64)


@pytest.mark.parametrize('plane', PLANES)
@pytest.mark.parametrize('shape', SHAPES)
def test_construction_line_keeps_the_loft_drawn(shape, plane):
    compiler = GlslSdfCompiler()
    compiler.compile(_loft_part(shape, plane, construction=True))
    assert compiler.last_undrawn == []


@pytest.mark.parametrize('plane', PLANES)
@pytest.mark.parametrize('shape', SHAPES)
def test_construction_line_field_equals_the_plain_twin(shape, plane):
    with_cl = compile_part_field(_loft_part(shape, plane, construction=True))
    plain = compile_part_field(_loft_part(shape, plane, construction=False))
    assert with_cl.last_undrawn == [] and plain.last_undrawn == []
    assert float(with_cl(np.array([_mid(plane)]))[0]) < 0.0
    grid = _grid(plane)
    assert np.array_equal(with_cl(grid), plain(grid))


@pytest.mark.parametrize('plane', PLANES)
@pytest.mark.parametrize('shape', SHAPES)
def test_construction_line_shader_equals_the_plain_twin(shape, plane):
    a = GlslSdfCompiler().compile(_loft_part(shape, plane, construction=True))
    b = GlslSdfCompiler().compile(_loft_part(shape, plane, construction=False))
    assert a == b


def test_construction_only_section_lofted_to_circle_names_no_lines():
    """A construction-only section is not 'arcs or curves' (#3174)."""
    part = Part(name='loft_cl', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='s0')
    def axis_only(sk):
        ln = sk.line(sk.point(-10 * mm, 0 * mm), sk.point(10 * mm, 0 * mm),
                     name='axis')
        sk.construction(ln, name='CL')
        return sk

    @part.sketch(part.offset_plane(part.XY_plane, offset=30 * mm), name='s1')
    def circle_section(sk):
        c = sk.point(0 * mm, 0 * mm, name='c')
        sk.circle(c, 10 * mm, name='k')
        return sk

    part.loft(axis_only(), circle_section(), name='Loft')
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == [
        ('Loft', 'loft', 'the sketch has no lines')]
