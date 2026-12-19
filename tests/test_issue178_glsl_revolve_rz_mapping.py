"""Tests for Issue #178: GLSL SDF revolve (r, z) mapping across sketch planes & axes."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


def _new_part(name: str = 'RevPart') -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _make_xz_axis_x_torus() -> Part:
    """Repro 1: sk.circle at (50 mm, 10 mm), r=1 mm on XZ_plane revolved around X."""
    part = _new_part('ORingX')

    @part.sketch(part.XZ_plane, name='ring_sk')
    def ring_sk(s):
        s.circle(s.point(50.0 * mm, 10.0 * mm), 1.0 * mm, name='c')
        return s

    part.revolve(ring_sk, axis=part.axis.X, angle=360.0 * degree, name='Ring')
    return part


def _make_xz_axis_x_sleeve() -> Part:
    """Repro 2: sk.polyline [(40,8),(60,8),(60,12),(40,12)] mm on XZ_plane revolved around X."""
    part = _new_part('SleeveX')

    @part.sketch(part.XZ_plane, name='sleeve_sk')
    def sleeve_sk(s):
        s.polyline(
            [
                (40.0 * mm, 8.0 * mm),
                (60.0 * mm, 8.0 * mm),
                (60.0 * mm, 12.0 * mm),
                (40.0 * mm, 12.0 * mm),
            ],
            name='prof',
        )
        return s

    part.revolve(sleeve_sk, axis=part.axis.X, angle=360.0 * degree, name='Sleeve')
    return part


def test_revolve_circle_xz_axis_x_emits_correct_torus_and_bbox() -> None:
    """XZ_plane + axis='X' circle at (50, 10) mm -> axial X=0.050, major R=0.010."""
    part = _make_xz_axis_x_torus()
    glsl = GlslSdfCompiler().compile(part)
    assert 'sdf_torus(vec3(p.y, p.x - 0.050000, p.z), 0.010000, 0.001000)' in glsl
    assert 'p.x - 0.010000' not in glsl

    lo, hi = part.bbox_si()
    assert lo == pytest.approx((0.049, -0.011, -0.011), abs=1e-6)
    assert hi == pytest.approx((0.051, 0.011, 0.011), abs=1e-6)


def test_revolve_polyline_xz_axis_x_maps_r_and_z_correctly() -> None:
    """XZ_plane + axis='X' polyline [(40,8)..(60,12)] mm -> r in [0.008,0.012], z in [0.040,0.060]."""
    part = _make_xz_axis_x_sleeve()
    glsl = GlslSdfCompiler().compile(part)
    assert 'vec2(length(p.yz), p.x)' in glsl
    assert 'vec2(0.008000,0.040000)' in glsl
    assert 'vec2(0.012000,0.060000)' in glsl
    assert 'vec2(0.040000,0.008000)' not in glsl

    lo, hi = part.bbox_si()
    assert lo == pytest.approx((0.040, -0.012, -0.012), abs=1e-6)
    assert hi == pytest.approx((0.060, 0.012, 0.012), abs=1e-6)


@pytest.mark.parametrize(
    'plane_attr,axis_attr,u_mm,v_mm,expected_glsl',
    [
        ('XZ_plane', 'Z', 10.0, 50.0, 'sdf_torus(vec3(p.x, p.z - 0.050000, p.y), 0.010000, 0.001000)'),
        ('XY_plane', 'X', 50.0, 10.0, 'sdf_torus(vec3(p.y, p.x - 0.050000, p.z), 0.010000, 0.001000)'),
        ('XY_plane', 'Y', 10.0, 50.0, 'sdf_torus(vec3(p.x, p.y - 0.050000, p.z), 0.010000, 0.001000)'),
        ('YZ_plane', 'Y', 50.0, 10.0, 'sdf_torus(vec3(p.x, p.y - 0.050000, p.z), 0.010000, 0.001000)'),
        ('YZ_plane', 'Z', 10.0, 50.0, 'sdf_torus(vec3(p.x, p.z - 0.050000, p.y), 0.010000, 0.001000)'),
    ],
)
def test_revolve_circle_all_plane_axis_combinations(
    plane_attr: str,
    axis_attr: str,
    u_mm: float,
    v_mm: float,
    expected_glsl: str,
) -> None:
    """All principal plane x axis combinations map axial offset and radial R accurately."""
    part = _new_part(f'Rev_{plane_attr}_{axis_attr}')
    plane = getattr(part, plane_attr)
    axis = getattr(part.axis, axis_attr)

    @part.sketch(plane, name='sk')
    def sk(s):
        s.circle(s.point(u_mm * mm, v_mm * mm), 1.0 * mm, name='c')
        return s

    part.revolve(sk, axis=axis, angle=360.0 * degree, name='Rev')
    glsl = GlslSdfCompiler().compile(part)
    assert expected_glsl in glsl


@pytest.mark.occ
def test_revolve_xz_axis_x_matches_live_occ_extents() -> None:
    """Live OCC parity: torus & sleeve on XZ_plane + axis='X' match OCC tessellation extents."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.export.glb_multimaterial import tessellate_part_occ_mm

    for part, exp_lo, exp_hi in [
        (_make_xz_axis_x_torus(), (0.049, -0.011, -0.011), (0.051, 0.011, 0.011)),
        (_make_xz_axis_x_sleeve(), (0.040, -0.012, -0.012), (0.060, 0.012, 0.012)),
    ]:
        verts_mm, _tris = tessellate_part_occ_mm(part, linear_deflection_mm=0.1)
        v_m = np.asarray(verts_mm, dtype=np.float64) * 1e-3
        assert np.allclose(np.min(v_m, axis=0), exp_lo, atol=5e-4)
        assert np.allclose(np.max(v_m, axis=0), exp_hi, atol=5e-4)
        lo_si, hi_si = part.bbox_si()
        assert np.allclose(lo_si, exp_lo, atol=1e-4)
        assert np.allclose(hi_si, exp_hi, atol=1e-4)
