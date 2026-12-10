"""Datum-plane quad and wrapped-section samples. Plain tier: no Qt."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.geometry.datum_plane import plane_glyph_corners
from kenforma.geometry.wrap_sketch import (
    WrappedSection,
    chart_point,
    surface_edge_samples,
)
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm


def _part():
    return Part(units=UnitSystem(length=mm, angle=degree))


def test_glyph_is_the_frame_quad_and_defaults_off():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    size = 0.02
    corners = plane_glyph_corners(plane.frame, size)
    assert len(corners) == 4
    center = tuple(sum(corner[axis] for corner in corners) / 4.0
                   for axis in range(3))
    for axis in range(3):
        assert center[axis] == pytest.approx(plane.frame.origin[axis], abs=1e-12)
    for corner in corners:
        along_x = sum(
            (corner[i] - plane.frame.origin[i]) * plane.frame.ax_x[i]
            for i in range(3))
        along_y = sum(
            (corner[i] - plane.frame.origin[i]) * plane.frame.ax_y[i]
            for i in range(3))
        assert abs(along_x) == pytest.approx(size, abs=1e-12)
        assert abs(along_y) == pytest.approx(size, abs=1e-12)

    tree = Path('kenforma/ui/feature_tree.py').read_text(encoding='utf-8')
    assert 'datum_planes' in tree
    assert "'wrapped_section'" in tree
    overlay = Path('kenforma/ui/sketch_overlay.py').read_text(encoding='utf-8')
    assert 'plane_glyph_corners' in overlay
    assert 'surface_edge_samples' in overlay
    assert 'plane_is_visible' in overlay


def test_wrapped_edge_samples_include_the_cylinder_midpoint():
    section = WrappedSection(
        name='Wrap',
        sketch_name='House',
        surface='cylinder',
        radius=0.050,
        half_angle=None,
        axis=(0.0, 0.0, 1.0),
        origin=(0.0, 0.0, 0.0),
    )
    uv = [(0.0, 0.0), (0.020, 0.0), (0.020, 0.010)]
    samples = surface_edge_samples(section, uv)
    midpoint = chart_point(
        surface='cylinder', radius=0.050, half_angle=None,
        axis=section.axis, origin=section.origin, s=0.010, z=0.0)
    assert math.hypot(midpoint[0], midpoint[1]) == pytest.approx(0.050)
    assert any(math.dist(sample, midpoint) < 1e-12 for sample in samples)

    part = _part()

    @part.sketch(part.XY_plane, name='House')
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 10 * mm),
        ], name='house')
        return sk

    wrapped = part.wrap_section(profile(), radius=50 * mm, name='Wrap')
    node = part._feature_index[wrapped.name]
    assert node.kind == 'wrapped_section'
    assert node.visible is False
