"""
tests/test_gl_compiler_revolve_circle.py
=======================================
``GlslSdfCompiler`` revolve arm must accept a circular section, not
only a polyline.

#1492: a lone ``sk.circle`` on the meridian plane is a torus (or a
sphere when the centre sits on the axis). The walk read
``sk._polylines`` only, so the empty tree fell through to the
100 mm placeholder box (``sdf_box(p, vec3(0.05, 0.05, 0.05))``).
``sdf_torus`` is the seed MakeRevol already builds.

Polyline revolves stay the lathed walk so shipped GLSL does not
move.

This is a compiler unit test, not a 1M pad.
1M laptop fps: UNCHANGED vs Lead MEASURED **64.242 ms / 15.6 fps**
(2026-09-17). DualBrep / CADFS parked.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import (
    GlslSdfCompiler,
    _revolve_circle_field_glsl,
    _revolve_circle_seed,
    _revolve_rz_expr,
)
from kenforma.units import UnitSystem, degree, mm


PLACEHOLDER = 'sdf_box(p, vec3(0.05, 0.05, 0.05))'


def _part(name='revolve_circle_probe'):
    return Part(name=name,
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())


def _compile(part):
    return GlslSdfCompiler().compile(part)


def _field(part):
    return compile_field(_compile(part))


def _torus(*, R=20.0, r=5.0, z0=0.0, axis='Z', angle_deg=360.0):
    """Circle at sketch (R, z0) mm, radius r mm, revolved about axis."""
    part = _part('torus')

    @part.sketch(part.XZ_plane, name='section')
    def section(sk):
        u_mm, v_mm = (z0, R) if axis == 'X' else (R, z0)
        c = sk.point(u_mm * mm, v_mm * mm, name='C')
        sk.circle(c, radius=r * mm, name='tube')
        return sk

    kwargs = {'angle': angle_deg * degree, 'name': 'Ring'}
    if axis == 'X':
        kwargs['axis'] = part.axis.X
    elif axis == 'Y':
        kwargs['axis'] = part.axis.Y
    else:
        kwargs['axis'] = part.axis.Z
    part.revolve(section, **kwargs)
    return part


def _polyline_tube():
    """Historical lathed rectangle — must not grow a torus seed."""
    part = _part('poly_tube')

    @part.sketch(part.XZ_plane, name='section')
    def section(sk):
        sk.polyline([(10 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 30 * mm), (10 * mm, 30 * mm)])
        return sk

    part.revolve(section, axis=part.axis.Z, angle=360 * degree, name='Tube')
    return part


class TestACircularSectionIsATorusNotThePlaceholder:
    """R = 20 mm, r = 5 mm, about Z. Outer Ø50 mm."""

    def test_the_shader_is_a_torus_not_the_100mm_box(self):
        glsl = _compile(_torus())
        assert 'sdf_torus' in glsl
        assert PLACEHOLDER not in glsl
        assert '_sdPolygonEdge' not in glsl
        assert '0.020000' in glsl
        assert '0.005000' in glsl

    def test_the_tube_is_solid_and_a_box_interior_point_is_empty(self):
        field = _field(_torus())
        # On the major circle — inside the tube.
        # 30 mm on +X: outside the 25 mm outer radius, *inside* the
        # 50 mm half-extent placeholder. That is the defect.
        # Origin: the hole of the torus, also inside the placeholder.
        pts = np.array([
            [0.020, 0.0, 0.0],
            [0.030, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [0.20, 0.20, 0.20],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0
        assert d[2] > 0.0
        assert d[3] > 0.0


class TestACircleOnTheAxisIsASphere:
    def test_the_origin_is_solid(self):
        glsl = _compile(_torus(R=0.0, r=10.0))
        assert PLACEHOLDER not in glsl
        assert 'sdf_torus' in glsl
        field = compile_field(glsl)
        pts = np.array([
            [0.0, 0.0, 0.0],
            [0.015, 0.0, 0.0],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0


class TestPrincipalAxesPermuteTheTorusFrame:
    def test_an_x_revolve_is_solid_on_x(self):
        glsl = _compile(_torus(axis='X'))
        assert 'sdf_torus' in glsl
        assert PLACEHOLDER not in glsl
        field = compile_field(glsl)
        pts = np.array([
            [0.0, 0.020, 0.0],
            [0.0, 0.030, 0.0],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0

    def test_a_y_revolve_is_solid_on_y(self):
        glsl = _compile(_torus(axis='Y'))
        assert 'sdf_torus' in glsl
        assert PLACEHOLDER not in glsl
        field = compile_field(glsl)
        pts = np.array([
            [0.020, 0.0, 0.0],
            [0.030, 0.0, 0.0],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0


class TestAHollowCircleSubtracts:
    def test_the_groove_is_empty_on_the_major_circle(self):
        part = _part('hollow_ring')

        @part.sketch(part.XZ_plane, name='body')
        def body(sk):
            sk.polyline([(0 * mm, -15 * mm), (30 * mm, -15 * mm),
                         (30 * mm, 15 * mm), (0 * mm, 15 * mm)])
            return sk

        part.revolve(body, axis=part.axis.Z, angle=360 * degree, name='Disk')

        @part.sketch(part.XZ_plane, name='groove')
        def groove(sk):
            c = sk.point(20 * mm, 0 * mm, name='C')
            sk.circle(c, radius=5 * mm, name='tube')
            return sk

        part.cut_revolve(groove, axis=part.axis.Z, angle=360 * degree,
                         name='Groove')
        glsl = _compile(part)
        assert 'sdf_torus' in glsl
        assert 'sdf_subtract' in glsl
        assert PLACEHOLDER not in glsl
        field = compile_field(glsl)
        pts = np.array([
            [0.020, 0.0, 0.0],      # on the groove centreline
            [0.010, 0.0, 0.0],      # disk material inside the ring
        ])
        d = field(pts)
        assert d[0] > 0.0
        assert d[1] < 0.0


class TestAPolylineRevolveStaysTheLathedWalk:
    def test_the_historical_tube_does_not_become_a_torus(self):
        glsl = _compile(_polyline_tube())
        assert 'sdf_torus' not in glsl
        assert PLACEHOLDER not in glsl
        assert '_sdPolygonEdge' in glsl


class TestTheDocstringNamesTheCircleSeed:
    def test_circle_and_torus_are_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'circle' in emit
        assert 'torus' in emit
        assert '1492' in emit


class TestCircleSeedHelpers:
    def test_a_lone_circle_is_major_minor_and_axial(self):
        part = _torus(R=20.0, r=5.0, z0=8.0)
        sk = next(f.params['sketch'] for f in part.features
                  if f.kind == 'sketch' and f.name == 'section')
        assert _revolve_circle_seed(sk) == pytest.approx((0.020, 0.008, 0.005))

    def test_a_polyline_sketch_is_not_a_circle_section(self):
        part = _polyline_tube()
        sk = next(f.params['sketch'] for f in part.features
                  if f.kind == 'sketch' and f.name == 'section')
        assert _revolve_circle_seed(sk) is None

    def test_z_through_origin_is_the_historical_rz(self):
        assert _revolve_rz_expr('Z', [0.0, 0.0, 0.0], [0.0, 0.0, 1.0]) == (
            'vec2(length(p.xy), p.z)')

    def test_z_emits_sdf_torus_in_the_y_tube_frame(self):
        expr = _revolve_circle_field_glsl(
            0.020, 0.0, 0.005, 'Z', [0.0, 0.0, 0.0], [0.0, 0.0, 1.0])
        assert expr.startswith('sdf_torus(')
        assert '0.020000' in expr
        assert '0.005000' in expr

    def test_a_custom_axis_is_the_lathed_circle(self):
        expr = _revolve_circle_field_glsl(
            0.020, 0.0, 0.005, 'CUSTOM',
            [0.0, 0.0, 0.0], [0.0, 1.0, 1.0])
        assert 'sdf_torus' not in expr
        assert 'length(' in expr
        assert '0.020000' in expr
