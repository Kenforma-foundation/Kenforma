"""
tests/test_gl_compiler_sweep_spine.py
=====================================
``GlslSdfCompiler._emit_sweep_spine`` must follow a line, an open
line chain, and a polyline, not only a circular arc.

#1491: a circular-arc spine on XY / XZ / YZ became a clipped torus.
A line or polyline spine returned ``current_var`` unchanged and the
empty tree fell through to the 100 mm placeholder box
(``sdf_box(p, vec3(0.05, 0.05, 0.05))``). Oriented ``sdf_frustum``
segments are the seed the STEP pipe already builds.

Arc spines keep the historical torus sector so elbow GLSL does
not move.

This is a compiler unit test, not a 1M pad.
1M laptop fps: UNCHANGED vs Lead MEASURED **64.242 ms / 15.6 fps**
(2026-09-17). DualBrep / CADFS parked.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import (
    GlslSdfCompiler,
    open_line_chain,
    _radii_along_path,
    _spine_xy_to_world,
)
from kenforma.units import UnitSystem, degree, mm


PLACEHOLDER = 'sdf_box(p, vec3(0.05, 0.05, 0.05))'


def _part(name='sweep_spine_probe'):
    return Part(name=name,
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())


def _compile(part):
    return GlslSdfCompiler().compile(part)


def _field(part):
    return compile_field(_compile(part))


def _line_tube(*, plane='XZ', a=(0.0, 0.0), b=(0.0, 40.0), r=5.0):
    """Constant-section pipe along one line. Sketch units are mm."""
    part = _part('line_tube')
    pl = {'XY': part.XY_plane, 'XZ': part.XZ_plane, 'YZ': part.YZ_plane}[plane]

    @part.sketch(pl, name='path')
    def path(sk):
        p0 = sk.point(a[0] * mm, a[1] * mm, name='a')
        p1 = sk.point(b[0] * mm, b[1] * mm, name='b')
        sk.line(p0, p1, name='spine')
        return sk

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=r * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Tube')
    return part


def _polyline_elbow():
    """L-bend: (0,0)→(40,0)→(40,40) mm on XY, 5 mm tube."""
    part = _part('polyline_elbow')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        sk.polyline([(0 * mm, 0 * mm),
                     (40 * mm, 0 * mm),
                     (40 * mm, 40 * mm)], name='spine')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Bend')
    return part


def _line_chain_elbow():
    """Same L as ``_polyline_elbow``, two ``sk.line`` segments."""
    part = _part('chain_elbow')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(40 * mm, 0 * mm, name='b')
        c = sk.point(40 * mm, 40 * mm, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Bend')
    return part


def _tapered_line():
    """+Z line, 8 mm → 4 mm over 40 mm."""
    part = _part('tapered_line')

    @part.sketch(part.XZ_plane, name='path')
    def path(sk):
        p0 = sk.point(0 * mm, 0 * mm, name='a')
        p1 = sk.point(0 * mm, 40 * mm, name='b')
        sk.line(p0, p1, name='spine')
        return sk

    @part.sketch(part.XY_plane, name='start')
    def start(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=8 * mm, name='pipe')
        return sk

    @part.sketch(part.XY_plane, name='end')
    def end(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=4 * mm, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='Taper')
    return part


def _arc_elbow():
    """90° pipe: 5 mm tube along a 20 mm XY arc. Historical torus seed."""
    part = _part('arc_elbow')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * mm, 0 * mm, name='C')
        sk.arc(o, radius=20 * mm, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        o = sk.point(20 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Elbow')
    return part


class TestALineSpineIsAPipeNotThePlaceholder:
    """XZ (0,0)→(0,40) mm is world +Z. r = 5 mm."""

    def test_the_shader_is_a_frustum_not_the_100mm_box(self):
        glsl = _compile(_line_tube())
        assert 'sdf_frustum' in glsl
        assert 'sdf_torus' not in glsl
        assert PLACEHOLDER not in glsl

    def test_the_axis_is_solid_and_a_box_interior_point_is_empty(self):
        field = _field(_line_tube())
        # On the spine, mid-length — inside the pipe.
        # 15 mm off the axis: outside the 5 mm tube, *inside* the
        # 50 mm half-extent placeholder. That is the defect.
        pts = np.array([
            [0.0, 0.0, 0.020],
            [0.015, 0.0, 0.020],
            [0.20, 0.20, 0.20],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0
        assert d[2] > 0.0

    def test_a_yz_line_follows_world_x(self):
        # YZ sketch (x,y) → world (off, x, y). (0,0)→(40,0) is +Y.
        part = _line_tube(plane='YZ', a=(0.0, 0.0), b=(40.0, 0.0))
        glsl = _compile(part)
        assert PLACEHOLDER not in glsl
        field = compile_field(glsl)
        pts = np.array([
            [0.0, 0.020, 0.0],
            [0.015, 0.020, 0.0],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0


class TestAPolylineSpineFollowsBothLegs:
    def test_both_stations_emit_a_frustum(self):
        glsl = _compile(_polyline_elbow())
        assert glsl.count('sdf_frustum(') == 2
        assert PLACEHOLDER not in glsl
        assert 'sdf_torus' not in glsl

    def test_each_leg_is_solid(self):
        field = _field(_polyline_elbow())
        pts = np.array([
            [0.020, 0.0, 0.0],      # mid first leg
            [0.040, 0.020, 0.0],    # mid second leg
            [0.020, 0.020, 0.0],    # inside the placeholder, off the L
            [0.20, 0.20, 0.20],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] < 0.0
        assert d[2] > 0.0
        assert d[3] > 0.0


class TestALineChainIsTheSamePipe:
    def test_two_lines_are_two_frustums(self):
        glsl = _compile(_line_chain_elbow())
        assert glsl.count('sdf_frustum(') == 2
        assert PLACEHOLDER not in glsl

    def test_the_field_matches_the_polyline_spelling(self):
        poly = _field(_polyline_elbow())
        chain = _field(_line_chain_elbow())
        pts = np.array([
            [0.020, 0.0, 0.0],
            [0.040, 0.020, 0.0],
            [0.020, 0.020, 0.0],
        ])
        assert np.allclose(poly(pts), chain(pts), atol=1e-9)


class TestATaperInterpolatesByPathLength:
    def test_the_wide_end_fits_and_the_narrow_end_does_not(self):
        glsl = _compile(_tapered_line())
        assert PLACEHOLDER not in glsl
        assert '0.008000' in glsl
        assert '0.004000' in glsl
        field = compile_field(glsl)
        # 6 mm off axis: inside the 8 mm start, outside the 4 mm end.
        pts = np.array([
            [0.006, 0.0, 0.002],
            [0.006, 0.0, 0.038],
            [0.0, 0.0, 0.020],
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] > 0.0
        assert d[2] < 0.0


class TestAnArcSpineStaysATorus:
    def test_the_historical_sector_does_not_become_a_frustum(self):
        glsl = _compile(_arc_elbow())
        assert 'sdf_torus' in glsl
        assert 'sdf_frustum' not in glsl
        assert PLACEHOLDER not in glsl


class TestAHollowLineSweepSubtracts:
    def test_the_bore_is_empty_on_the_spine(self):
        part = _part('hollow_line')

        @part.sketch(part.XY_plane, name='block')
        def block(sk):
            sk.polyline([(-20 * mm, -20 * mm), (20 * mm, -20 * mm),
                         (20 * mm, 20 * mm), (-20 * mm, 20 * mm)])
            return sk

        part.extrude(block, depth=40 * mm, name='Block')

        @part.sketch(part.XZ_plane, name='path')
        def path(sk):
            p0 = sk.point(0 * mm, 0 * mm, name='a')
            p1 = sk.point(0 * mm, 40 * mm, name='b')
            sk.line(p0, p1, name='spine')
            return sk

        @part.sketch(part.XY_plane, name='bore_start')
        def bore_start(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='pipe')
            return sk

        @part.sketch(part.XY_plane, name='bore_end')
        def bore_end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='pipe')
            return sk

        part.cut_sweep(bore_start, bore_end, length=40 * mm,
                       spine=path, name='Bore')
        glsl = _compile(part)
        assert 'sdf_subtract' in glsl
        assert PLACEHOLDER not in glsl
        field = compile_field(glsl)
        pts = np.array([
            [0.0, 0.0, 0.020],      # on the bore axis
            [0.015, 0.0, 0.020],    # block material beside the bore
        ])
        d = field(pts)
        assert d[0] > 0.0
        assert d[1] < 0.0


class TestTheDocstringNamesTheNewSeeds:
    def test_line_and_polyline_are_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'polyline' in emit
        assert 'line' in emit
        assert '1491' in emit


class TestAMixedLineArcSpineUnionsLegsAndElbow:

    def test_the_shader_keeps_both_seeds(self):
        from kenforma.units import degree as deg
        part = _part('mixed_loop')

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            p0 = sk.point(0 * mm, 0 * mm, name='p0')
            p1 = sk.point(20 * mm, 0 * mm, name='p1')
            p2 = sk.point(40 * mm, 20 * mm, name='p2')
            p3 = sk.point(40 * mm, 40 * mm, name='p3')
            c = sk.point(20 * mm, 20 * mm, name='C')
            sk.line(p0, p1, name='inlet')
            sk.arc(c, radius=20 * mm, start_angle=-90 * deg,
                   sweep_angle=90 * deg, name='elbow')
            sk.line(p2, p3, name='outbound')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Loop')
        glsl = _compile(part)
        assert 'sdf_torus' in glsl
        assert glsl.count('sdf_frustum(') == 2
        assert PLACEHOLDER not in glsl

    def test_both_legs_and_the_elbow_are_solid(self):
        from kenforma.units import degree as deg
        part = _part('mixed_field')

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            p0 = sk.point(0 * mm, 0 * mm, name='p0')
            p1 = sk.point(20 * mm, 0 * mm, name='p1')
            p2 = sk.point(40 * mm, 20 * mm, name='p2')
            p3 = sk.point(40 * mm, 40 * mm, name='p3')
            c = sk.point(20 * mm, 20 * mm, name='C')
            sk.line(p0, p1, name='inlet')
            sk.arc(c, radius=20 * mm, start_angle=-90 * deg,
                   sweep_angle=90 * deg, name='elbow')
            sk.line(p2, p3, name='outbound')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Loop')
        field = _field(part)
        pts = np.array([
            [0.010, 0.0, 0.0],      # mid inlet
            [0.040, 0.030, 0.0],    # mid outbound
            [0.020 + 0.020 * math.cos(-math.pi / 4),
             0.020 + 0.020 * math.sin(-math.pi / 4),
             0.0],                  # mid elbow
            [0.0, 0.040, 0.0],      # off the path
        ])
        d = field(pts)
        assert d[0] < 0.0
        assert d[1] < 0.0
        assert d[2] < 0.0
        assert d[3] > 0.0


class TestOpenPathHelpers:
    def test_a_single_line_is_two_stations(self):
        part = _line_tube()
        sk = next(f.params['sketch'] for f in part.features
                  if f.kind == 'sketch' and f.name == 'path')
        pts, why = open_line_chain(sk)
        assert why is None
        assert len(pts) == 2
        assert pts[0] == pytest.approx((0.0, 0.0))
        assert pts[1] == pytest.approx((0.0, 0.040))

    def test_a_closed_loop_is_refused(self):
        part = _part('closed')

        @part.sketch(part.XY_plane, name='sq')
        def sq(sk):
            a = sk.point(0 * mm, 0 * mm, name='a')
            b = sk.point(10 * mm, 0 * mm, name='b')
            c = sk.point(10 * mm, 10 * mm, name='c')
            d = sk.point(0 * mm, 10 * mm, name='d')
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            return sk

        sq()
        sk = next(f.params['sketch'] for f in part.features
                  if f.kind == 'sketch' and f.name == 'sq')
        pts, why = open_line_chain(sk)
        assert pts is None
        assert 'closed' in why

    def test_radii_track_path_length(self):
        stations = [(0.0, 0.0, 0.0), (0.02, 0.0, 0.0), (0.02, 0.02, 0.0)]
        radii = _radii_along_path(stations, 0.008, 0.004)
        assert radii[0] == pytest.approx(0.008)
        assert radii[1] == pytest.approx(0.006)
        assert radii[2] == pytest.approx(0.004)

    def test_xz_maps_sketch_y_to_world_z(self):
        assert _spine_xy_to_world('XZ', 0.0, 0.01, 0.04) == (0.01, 0.0, 0.04)
        assert _spine_xy_to_world('YZ', 0.0, 0.01, 0.04) == (0.0, 0.01, 0.04)
        assert _spine_xy_to_world('XY', 0.002, 0.01, 0.04) == (0.01, 0.04, 0.002)
