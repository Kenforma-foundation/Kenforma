"""Regression tests for Issue #222: native YZ and XZ circle extrude & cut_extrude."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm


def _sample(field, pt: tuple[float, float, float]) -> float:
    return float(field(np.asarray([pt], dtype=np.float64))[0])


def _new_part(name: str) -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def test_yz_circle_extrude_and_offset_plane_compile_cleanly():
    """YZ circle extrude draws along +X with 0 undrawn notices and exact SDF signs."""
    part = _new_part('yz_cylinder')
    plane = part.offset_plane(part.YZ_plane, offset=10.0 * mm)

    @part.sketch(plane, name='yz_circle')
    def yz_circle(sk):
        c = sk.point(5.0 * mm, 2.0 * mm, name='c')
        sk.circle(c, 8.0 * mm, name='k')
        return sk

    part.extrude(yz_circle, depth=20.0 * mm, name='Pin')

    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == []

    field = compile_part_field(part)
    # Center of cylinder: x in [10, 30] mm, y = 5 mm, z = 2 mm, r = 8 mm.
    assert _sample(field, (0.020, 0.005, 0.002)) < -0.005
    # On lateral surface (y = 5 + 8 = 13 mm, x = 20 mm, z = 2 mm).
    assert _sample(field, (0.020, 0.013, 0.002)) == pytest.approx(0.0, abs=1e-4)
    # Outside along X (x = 5 mm < 10 mm and x = 35 mm > 30 mm).
    assert _sample(field, (0.005, 0.005, 0.002)) > 0.004
    assert _sample(field, (0.035, 0.005, 0.002)) > 0.004


def test_xz_circle_extrude_and_offset_plane_compile_cleanly():
    """XZ circle extrude draws along +Y with 0 undrawn notices and exact SDF signs."""
    part = _new_part('xz_cylinder')
    plane = part.offset_plane(part.XZ_plane, offset=12.0 * mm)

    @part.sketch(plane, name='xz_circle')
    def xz_circle(sk):
        c = sk.point(4.0 * mm, 6.0 * mm, name='c')
        sk.circle(c, 5.0 * mm, name='k')
        return sk

    part.extrude(xz_circle, depth=16.0 * mm, name='Boss')

    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == []

    field = compile_part_field(part)
    # Center of cylinder: y in [12, 28] mm, x = 4 mm, z = 6 mm, r = 5 mm.
    assert _sample(field, (0.004, 0.020, 0.006)) < -0.004
    # On lateral surface (x = 9 mm, y = 20 mm, z = 6 mm).
    assert _sample(field, (0.009, 0.020, 0.006)) == pytest.approx(0.0, abs=1e-4)
    # Outside along Y.
    assert _sample(field, (0.004, 0.005, 0.006)) > 0.006
    assert _sample(field, (0.004, 0.035, 0.006)) > 0.006


@pytest.mark.parametrize('plane_attr,inside_bore,solid_pt', [
    ('YZ_plane', (0.005, 0.010, 0.010), (0.016, 0.010, 0.010)),
    ('XZ_plane', (0.010, 0.005, 0.010), (0.010, 0.016, 0.010)),
])
def test_yz_and_xz_circle_cut_extrude_compile_with_zero_undrawn(
    plane_attr, inside_bore, solid_pt,
):
    """YZ and XZ circle cut_extrude compile cleanly and carve along X / Y."""
    part = _new_part(f'block_cut_{plane_attr}')
    z0 = 0.0 * mm
    s = 20.0 * mm

    @part.sketch(part.XY_plane, name='base')
    def base(sk):
        sk.polyline([(z0, z0), (s, z0), (s, s), (z0, s)], name='rect')
        return sk

    part.extrude(base, depth=s, name='Block')
    cut_plane = getattr(part, plane_attr)

    @part.sketch(cut_plane, name='bore')
    def bore(sk):
        c = sk.point(10.0 * mm, 10.0 * mm, name='c')
        sk.circle(c, 4.0 * mm, name='k')
        return sk

    part.cut_extrude(bore, depth=10.0 * mm, direction='+Z', name='SideBore')

    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == []

    field = compile_part_field(part)
    # Inside blind bore (depth 0..10 mm): strictly outside solid (d > 0).
    assert _sample(field, inside_bore) > 0.001
    # Beyond blind bore floor (at 16 mm inside 20 mm block): strictly solid (d < 0).
    assert _sample(field, solid_pt) < -0.002
