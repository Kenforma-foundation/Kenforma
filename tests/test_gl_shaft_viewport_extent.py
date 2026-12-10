"""Viewport AABB for offset-plane extrudes (#3270, #3279).

``GlslSdfCompiler.compile`` already unions every shaft disk. The
conversion bound used for the assembly BVH leaf and the brick-grid
tessellation cache did not: ``_part_local_extents`` treated each
extrude as ``z ∈ [0, depth]``.

The shaft solid is local z 0..132 mm. The assembly places
ShoulderF on the tunnel seat; that transform is what the world
pin reads. Turbine blades are a different path (Hermite loft).

No public API / file-format change. DualBrep / CADFS parked.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.gl.compiler import GlslSdfCompiler, instance_world_transform
from kenforma.units import UnitSystem, degree, mm


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / 'examples' / 'micro_turbojet'
SHAFT = EXAMPLES / 'micro_turbojet_shaft.kenforma'
ASSEMBLY = EXAMPLES / 'micro_turbojet.kenforma'

_SHAFT_WORLD_Z0_MM = -46.0
_SHAFT_WORLD_Z1_MM = 86.0
_SHAFT_LOCAL_Z1_MM = 132.0
_TOL_MM = 0.5
_TOL_M = _TOL_MM * 1e-3


def _part(name='extent_probe'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
    )


def _extents(part):
    return GlslSdfCompiler()._part_local_extents(part)


def _extents_mm(part):
    xmin, xmax, ymin, ymax, zmin, zmax = _extents(part)
    return (zmin * 1000.0, zmax * 1000.0)


def _pad(plane_name, offset_mm, depth_mm, *, symmetric=False,
         direction='+Z', name='Pad', side_mm=20.0):
    part = _part(name.lower())
    base = {'XZ': part.XZ_plane, 'YZ': part.YZ_plane}.get(
        plane_name, part.XY_plane)
    plane = (base if abs(offset_mm) < 1e-12
             else part.offset_plane(base, offset=offset_mm * mm))
    zero = 0.0 * mm
    side = side_mm * mm

    @part.sketch(plane, name='sk_pad')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(
        profile, depth=depth_mm * mm, name=name,
        symmetric=symmetric, direction=direction)
    return part


def _disk_stack():
    part = _part('offset_stack')
    zero = 0.0 * mm
    radius = 4.0 * mm

    @part.sketch(part.XY_plane, name='sk_nose')
    def nose(sk):
        centre = sk.point(zero, zero, name='c')
        sk.circle(centre, radius=radius, name='od')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(nose, depth=10.0 * mm, name='Nose')
    aft = part.offset_plane(part.XY_plane, offset=20.0 * mm)

    @part.sketch(aft, name='sk_aft')
    def tail(sk):
        centre = sk.point(zero, zero, name='c')
        sk.circle(centre, radius=radius, name='od')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(tail, depth=10.0 * mm, name='Tail')
    return part


def _assert_bound_covers_field(part):
    xmin, xmax, ymin, ymax, zmin, zmax = _extents(part)
    field = compile_part_field(part)
    pad = 0.015
    axes = [
        np.linspace(xmin - pad, xmax + pad, 15),
        np.linspace(ymin - pad, ymax + pad, 15),
        np.linspace(zmin - pad, zmax + pad, 15),
    ]
    pts = np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, 3)
    inside = pts[field(pts) < 0.0]
    assert inside.size, 'field has no interior in the sampled box'
    assert inside[:, 0].min() >= xmin - _TOL_M
    assert inside[:, 0].max() <= xmax + _TOL_M
    assert inside[:, 1].min() >= ymin - _TOL_M
    assert inside[:, 1].max() <= ymax + _TOL_M
    assert inside[:, 2].min() >= zmin - _TOL_M
    assert inside[:, 2].max() <= zmax + _TOL_M


def _load_shaft():
    result = KenformaRunner(verbose=False).run(str(SHAFT))
    assert result.success and result.part is not None, result.errors
    return result.part


def test_offset_stack_extents_include_the_aft_disk():
    """Fails on main: zmax was the first disk's 10 mm, not 30 mm."""
    z0, z1 = _extents_mm(_disk_stack())
    assert z0 == pytest.approx(0.0, abs=_TOL_MM)
    assert z1 == pytest.approx(30.0, abs=_TOL_MM)


def test_symmetric_pad_extents_cover_the_field():
    """Union of the ignored-symmetric field and the mid-plane throw."""
    part = _pad('XY', 0.0, 10.0, symmetric=True)
    xmin, xmax, ymin, ymax, zmin, zmax = _extents(part)
    assert zmin <= -0.005 + _TOL_M
    assert zmax >= 0.010 - _TOL_M
    _assert_bound_covers_field(part)


def test_pattern_circular_offset_xy_reaches_z_30():
    part = _pad('XY', 20.0, 10.0, name='Boss')
    part.pattern_circular(
        part.get_feature('Boss'), axis=part.axis.Z, count=4,
        angle=360 * degree, name='Row')
    z0, z1 = _extents_mm(part)
    # Old corners sat at z=0; the seed span is 20..30 (#3277 N1).
    assert z0 == pytest.approx(20.0, abs=_TOL_MM)
    assert z1 == pytest.approx(30.0, abs=_TOL_MM)


def test_pattern_circular_offset_about_y_rotates_the_seed_span():
    """Y-axis copies of an offset XY pad; old z=0 corners clipped."""
    part = _pad('XY', 20.0, 10.0, name='Boss')
    part.pattern_circular(
        part.get_feature('Boss'), axis=part.axis.Y, count=4,
        angle=360 * degree, name='Row')
    xmin, xmax, ymin, ymax, zmin, zmax = _extents(part)
    assert zmin * 1000.0 == pytest.approx(-30.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(30.0, abs=_TOL_MM)
    assert xmin * 1000.0 == pytest.approx(-30.0, abs=_TOL_MM)
    assert xmax * 1000.0 == pytest.approx(30.0, abs=_TOL_MM)


def _filleted_xz_circle(r_mm=5.0, depth_mm=20.0):
    part = _part('xz_fillet_circle')
    zero = 0.0 * mm
    radius = r_mm * mm

    @part.sketch(part.XZ_plane, name='sk_boss')
    def profile(sk):
        centre = sk.point(zero, zero, name='c')
        sk.circle(centre, radius=radius, name='od')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(profile, depth=depth_mm * mm, name='Boss')
    part.fillet(part.named_face('Boss.top'), radius=1.0 * mm, name='Rim')
    return part


def test_xz_filleted_circle_extents_cover_the_z_emitter_field():
    """Fails at 04d58dd1: box was plane-normal Y, field is sdf_cylinder_z."""
    _assert_bound_covers_field(_filleted_xz_circle())


@pytest.mark.parametrize('plane', ('XZ', 'YZ'))
def test_offset_pad_bound_covers_the_field(plane):
    _assert_bound_covers_field(_pad(plane, 20.0, 10.0))


def test_negative_offset_extrude_span():
    z0, z1 = _extents_mm(_pad('XY', -20.0, 10.0))
    assert z0 == pytest.approx(-20.0, abs=_TOL_MM)
    assert z1 == pytest.approx(-10.0, abs=_TOL_MM)


def test_reversed_minus_z_extrude_span():
    z0, z1 = _extents_mm(_pad('XY', 20.0, 10.0, direction='-Z'))
    assert z0 == pytest.approx(10.0, abs=_TOL_MM)
    assert z1 == pytest.approx(20.0, abs=_TOL_MM)


def test_shaft_viewport_bound_covers_world_z_minus46_to_86():
    """Fails on main: conversion zmax was 38 mm local (−8 mm world)."""
    result = KenformaRunner(verbose=False).run(str(ASSEMBLY))
    assert result.success and result.assembly is not None, result.errors
    shaft = next(
        inst for inst in result.assembly.instances
        if inst.name == 'rotor_shaft')
    compiler = GlslSdfCompiler()
    T = instance_world_transform(shaft)
    xmin, xmax, ymin, ymax, zmin, zmax = compiler._part_local_extents(
        shaft.part)
    R = T[:3, :3]
    t = T[:3, 3]
    zs = []
    for x in (xmin, xmax):
        for y in (ymin, ymax):
            for z in (zmin, zmax):
                world = R @ np.array((x, y, z), dtype=float) + t
                zs.append(float(world[2]))
    assert min(zs) * 1000.0 <= _SHAFT_WORLD_Z0_MM + _TOL_MM
    assert max(zs) * 1000.0 >= _SHAFT_WORLD_Z1_MM - _TOL_MM
    assert zmin * 1000.0 <= _TOL_MM
    assert zmax * 1000.0 >= _SHAFT_LOCAL_Z1_MM - _TOL_MM


def test_shaft_field_is_solid_through_the_aft_span():
    """The compiler already emitted every disk; the AABB was the drop."""
    field = compile_part_field(_load_shaft())
    zs = np.linspace(0.001, 0.131, 67)
    pts = np.column_stack([
        np.full_like(zs, 0.002),
        np.zeros_like(zs),
        zs,
    ])
    inside = field(pts) < 0.0
    assert inside[0] and inside[-1]
    assert inside.all()
