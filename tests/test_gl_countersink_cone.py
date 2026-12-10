"""
tests/test_gl_countersink_cone.py
=================================
A ``Part.hole(kind='countersink')`` is a real cone in the viewport.

#645 stamped 82°/90° metadata and cut a shallow larger cylinder. The
compiler now emits ``sdf_frustum`` from those stamps so the tracer
matches the chart cone, not the placeholder. The author path is still
``part.hole`` / Place hole; the feature kind is still ``cut_extrude``.

Pure Python — compiles GLSL and evaluates it on the CPU. No Qt, no OCC.

Run with:
    pytest tests/test_gl_countersink_cone.py -v
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.hole import countersink_cone, hole_spec
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import (
    GlslSdfCompiler, countersink_frustum_placement,
)
from kenforma.units import UnitSystem, mm


def _plate(thickness_mm: float = 10.0) -> Part:
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


def _top(part: Part, thickness_mm: float = 10.0):
    return part.offset_plane(part.XY_plane, offset=thickness_mm * mm)


def _glsl(part: Part) -> str:
    return GlslSdfCompiler().compile(part)


class TestTheCompilerEmitsTheChartCone:

    def test_countersink_emits_sdf_frustum_not_a_cylinder(self):
        part = _plate()
        part.hole(plane=_top(part), kind='countersink', size='M8',
                  through=True)
        glsl = _glsl(part)
        assert 'sdf_frustum(' in glsl
        # Large-end radius 8 mm, bore radius 4.5 mm, depth 3.5 mm.
        assert '0.008000' in glsl or '0.0085' in glsl  # entry + outward eps
        assert '0.004500' in glsl
        csk = [f for f in part._features
               if f.params.get('hole_role') == 'countersink']
        assert len(csk) == 1
        # The countersink cut itself must not also be a cylinder.
        # The through bore still is.
        assert glsl.count('sdf_frustum(') == 1
        assert 'sdf_cylinder_z(' in glsl

    def test_a_simple_hole_stays_a_cylinder(self):
        part = _plate()
        part.hole(plane=_top(part), kind='simple', size='M8', through=True)
        glsl = _glsl(part)
        assert 'sdf_frustum(' not in glsl
        assert 'sdf_cylinder_z(' in glsl

    def test_placement_matches_the_truncated_cone(self):
        depth, r_large, r_small = countersink_cone(0.016, 0.009, 90.0)
        placed = countersink_frustum_placement(
            plane_offset=0.010, depth=depth, sign=-1.0,
            r_large=r_large, r_small=r_small,
            angle_deg=90.0, entry_eps=0.0,
        )
        assert placed is not None
        z_off, r1, r2, h = placed
        assert z_off == pytest.approx(0.010 - depth)
        assert r1 == pytest.approx(r_small)
        assert r2 == pytest.approx(r_large)
        assert h == pytest.approx(depth)


class TestTheFieldIsTheConeNotTheCylinder:

    def test_a_corner_the_placeholder_would_cut_stays_solid(self):
        """Halfway down an M8 90° sink the cone is Ø12.5; Ø14 is solid.

        The #645 cylinder was Ø16 for the whole 3.5 mm, so this point
        used to be empty. That was the viewport lie.
        """
        from kenforma.gpu.glsl_eval import compile_part_field

        part = _plate()
        part.hole(plane=_top(part), kind='countersink', size='M8',
                  through=True)
        field = compile_part_field(part)

        # Mid-cone: z = 10 mm − 1.75 mm = 8.25 mm. Cone radius 6.25 mm.
        mid_z = 0.00825
        inside_cone = field(np.array([[0.005, 0.0, mid_z]]))   # r = 5 mm
        outside_cone = field(np.array([[0.007, 0.0, mid_z]]))  # r = 7 mm
        in_plate = field(np.array([[0.020, 0.0, 0.005]]))
        in_bore = field(np.array([[0.0, 0.0, 0.003]]))

        assert inside_cone[0] > 0.0, 'inside the cone must be empty'
        assert outside_cone[0] < 0.0, 'outside the cone must stay solid'
        assert in_plate[0] < 0.0
        assert in_bore[0] > 0.0

    def test_un_82_degree_uses_the_shallower_taper(self):
        from kenforma.gpu.glsl_eval import compile_part_field

        part = _plate(thickness_mm=12.0)
        part.hole(plane=_top(part, 12.0), kind='countersink',
                  size='#10-24', through=True)
        glsl = _glsl(part)
        assert 'sdf_frustum(' in glsl
        row = hole_spec('#10-24', kind='countersink')
        assert row.countersink_angle_deg == 82.0
        assert row.bore_dia == pytest.approx(0.221, abs=1e-6)
        bore = [f for f in part._features
                if f.params.get('hole_role') == 'bore']
        assert bore[0].params['hole_diameter_si'] == pytest.approx(
            0.221 * 0.0254, abs=1e-6)
        field = compile_part_field(part)
        # Entry plane is solid far from the hole.
        far = field(np.array([[0.025, 0.0, 0.006]]))
        assert far[0] < 0.0
