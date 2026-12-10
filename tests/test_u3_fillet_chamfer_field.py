"""
tests/test_u3_fillet_chamfer_field.py
=====================================
Plain-tier samples of the chamfer plane and the per-edge fillet.

The box is the 2 in × 2 in × 1 in extrude. Straight-edge exactness
assumes the 90° dihedral of an extrude. No OCC.
"""

from __future__ import annotations

import math

import pytest

from kenforma.geometry.rounding_select import (
    edge_index_to_side, lateral_cap_edge,
)
from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


DEPTH = 0.0254
SPAN = 0.0508


def _box():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='field', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 2 * inch),
            (0 * inch, 2 * inch),
        ])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    return part


def _top_edge(part, side):
    for index in range(4):
        if edge_index_to_side(part, 'Box.top', index) == side:
            return f'Box.top.edge_{index}'
    raise AssertionError(f'no top edge for side {side}')


def _sample(field, point):
    import numpy as np
    return float(field(np.array([point], dtype=float))[0])


def _side_frame(side):
    """Midpoint of a top edge and the outward XY normal of that side."""
    corners = ((0.0, 0.0), (SPAN, 0.0), (SPAN, SPAN), (0.0, SPAN))
    ax, ay = corners[side]
    bx, by = corners[(side + 1) % 4]
    mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
    ex, ey = bx - ax, by - ay
    length = math.hypot(ex, ey)
    # CCW square: outward is (ey, -ex).
    nx, ny = ey / length, -ex / length
    return (mx, my), (nx, ny)


def test_f1_distance_distance_zeros():
    part = _box()
    part.chamfer(_top_edge(part, 0), distance=2 * mm, distance2=4 * mm,
                 name='Lead')
    field = compile_part_field(part)
    (mx, my), (nx, ny) = _side_frame(0)
    on_named = (mx - nx * 0.002, my - ny * 0.002, DEPTH)
    on_other = (mx, my, DEPTH - 0.004)
    assert _sample(field, on_named) == pytest.approx(0.0, abs=1e-6)
    assert _sample(field, on_other) == pytest.approx(0.0, abs=1e-6)


def test_f2_distance_angle_normal_is_thirty_degrees():
    part = _box()
    part.chamfer(_top_edge(part, 0), distance=2 * mm, angle=30 * degree,
                 name='Lead')
    field = compile_part_field(part)
    d1 = 0.002
    d2 = d1 * math.tan(math.radians(30.0))
    (mx, my), (nx, ny) = _side_frame(0)
    on_named = (mx - nx * d1, my - ny * d1, DEPTH)
    on_other = (mx, my, DEPTH - d2)
    assert _sample(field, on_named) == pytest.approx(0.0, abs=1e-6)
    assert _sample(field, on_other) == pytest.approx(0.0, abs=1e-6)
    mid = (mx - nx * (d1 / 2.0), my - ny * (d1 / 2.0), DEPTH - d2 / 2.0)
    step = 1e-5
    gz = _sample(field, (mid[0], mid[1], mid[2] + step)) - _sample(field, mid)
    gl = _sample(field, (mid[0] + nx * step, mid[1] + ny * step, mid[2]))
    gl -= _sample(field, mid)
    angle = math.atan2(abs(gl), abs(gz))
    assert angle == pytest.approx(math.radians(30.0), abs=1e-6)


def test_f3_flip_swaps_the_insets_and_the_angle_face():
    part = _box()
    part.chamfer(_top_edge(part, 0), distance=2 * mm, distance2=4 * mm,
                 flip=True, name='Lead')
    field = compile_part_field(part)
    (mx, my), (nx, ny) = _side_frame(0)
    # flip swaps the insets: 2 mm now lies on the side, 4 mm on the top.
    on_other = (mx, my, DEPTH - 0.002)
    on_named = (mx - nx * 0.004, my - ny * 0.004, DEPTH)
    assert _sample(field, on_named) == pytest.approx(0.0, abs=1e-6)
    assert _sample(field, on_other) == pytest.approx(0.0, abs=1e-6)

    angled = _box()
    angled.chamfer(_top_edge(angled, 0), distance=2 * mm, angle=30 * degree,
                   flip=True, name='Lead')
    angled_field = compile_part_field(angled)
    d1 = 0.002
    d2 = d1 * math.tan(math.radians(30.0))
    mid = (mx - nx * (d2 / 2.0), my - ny * (d2 / 2.0), DEPTH - d1 / 2.0)
    step = 1e-5
    gz = (_sample(angled_field, (mid[0], mid[1], mid[2] + step))
          - _sample(angled_field, mid))
    gl = _sample(angled_field, (mid[0] + nx * step, mid[1] + ny * step, mid[2]))
    gl -= _sample(angled_field, mid)
    angle = math.atan2(abs(gz), abs(gl))
    assert angle == pytest.approx(math.radians(30.0), abs=1e-6)


def test_f4_whole_face_distance_distance_on_every_edge():
    part = _box()
    part.chamfer('Box.top', distance=2 * mm, distance2=4 * mm, name='Lead')
    field = compile_part_field(part)
    for side in range(4):
        (mx, my), (nx, ny) = _side_frame(side)
        on_named = (mx - nx * 0.002, my - ny * 0.002, DEPTH)
        on_other = (mx, my, DEPTH - 0.004)
        assert _sample(field, on_named) == pytest.approx(0.0, abs=1e-6)
        assert _sample(field, on_other) == pytest.approx(0.0, abs=1e-6)


def test_f5_each_edge_uses_its_own_radius():
    part = _box()
    part.fillet(sets=[
        (2 * mm, [_top_edge(part, 0)]),
        (4 * mm, [_top_edge(part, 2)]),
    ], name='Breaks')
    field = compile_part_field(part)
    assert field.last_undrawn == []
    for side, radius in ((0, 0.002), (2, 0.004)):
        (mx, my), (nx, ny) = _side_frame(side)
        inset = radius * (1.0 / math.sqrt(2.0) - 1.0)
        point = (mx + nx * inset, my + ny * inset, DEPTH + inset)
        assert _sample(field, point) == pytest.approx(0.0, abs=1e-6)


def test_f6_a_lateral_face_fillet_is_omitted():
    bare = _box()
    part = _box()
    part.fillet('Box.side_0', radius=2 * mm, name='Side')
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    glsl = GlslSdfCompiler().compile(part)
    field = compile_part_field(part)
    assert any(
        item[0] == 'Side' and item[2] == 'lateral_face'
        for item in field.last_undrawn)
    assert 'sdf_box(' not in glsl
    bare_field = compile_part_field(bare)
    # Midpoint of the side face, on the face.
    point = (SPAN / 2.0, 0.0, DEPTH / 2.0)
    assert _sample(field, point) == pytest.approx(
        _sample(bare_field, point), abs=1e-9)


def test_c1_a_lateral_face_chamfer_is_omitted():
    """C1: Box.side_0 chamfer used to raise AttributeError in the compiler."""
    bare = _box()
    part = _box()
    part.chamfer('Box.side_0', distance=2 * mm, name='Side')
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    glsl = GlslSdfCompiler().compile(part)
    field = compile_part_field(part)
    assert any(
        item[0] == 'Side' and item[2] == 'lateral_face'
        for item in field.last_undrawn)
    assert 'sdf_box(' not in glsl
    bare_field = compile_part_field(bare)
    point = (SPAN / 2.0, 0.0, DEPTH / 2.0)
    assert _sample(field, point) == pytest.approx(
        _sample(bare_field, point), abs=1e-9)


def test_undrawn_notice_text_pins_the_omitted_fillet():
    """The notice line names the omitted fillet and its reason code."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.viewport import _undrawn_notice_text

    part = _box()
    part.fillet('Box.side_0', radius=2 * mm, name='Side')
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert _undrawn_notice_text(compiler.last_undrawn) == 'Not drawn: Side (fillet): lateral_face'


def test_a_side_cap_edge_probe_runs_before_compile():
    """A fresh compiler can place a Box.side_N cap edge.

    ``_roundings_by_host`` is a probe. It must not need ``compile``
    to have created ``_named_face_is_lateral``.
    """
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    part = _box()
    edge = None
    for index in range(8):
        role = lateral_cap_edge(part, 'Box.side_0', index)
        if role is not None and role[0] in ('top', 'bottom'):
            edge = f'Box.side_0.edge_{index}'
            break
    assert edge is not None
    part.fillet(edge, radius=2 * mm, name='Rim')
    compiler = GlslSdfCompiler()
    sketch_map, _features = compiler._build_maps(part)
    got = compiler._roundings_by_host(
        part, list(part.active_features), sketch_map)
    assert 'Box' in got
    assert 'Rim' in compiler._named_face_is_lateral


def test_c1_a_side_cap_chamfer_probe_runs_before_compile():
    """C1 chamfer: same probe as the fillet, without a compile first."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    part = _box()
    edge = None
    for index in range(8):
        role = lateral_cap_edge(part, 'Box.side_0', index)
        if role is not None and role[0] in ('top', 'bottom'):
            edge = f'Box.side_0.edge_{index}'
            break
    assert edge is not None
    part.chamfer(edge, distance=2 * mm, name='Lead')
    compiler = GlslSdfCompiler()
    sketch_map, _features = compiler._build_maps(part)
    got = compiler._roundings_by_host(
        part, list(part.active_features), sketch_map)
    assert 'Box' in got
    assert 'Lead' in compiler._named_face_is_lateral


def test_f7_a_named_lateral_edge_puts_d1_on_that_face():
    part = _box()
    edge = None
    for index in range(8):
        role = lateral_cap_edge(part, 'Box.side_0', index)
        if role == ('top', 0):
            edge = f'Box.side_0.edge_{index}'
            break
    assert edge is not None
    part.chamfer(edge, distance=2 * mm, distance2=4 * mm, name='Lead')
    field = compile_part_field(part)
    # Named face is the side (y = 0). Other face is the top.
    on_named = (SPAN / 2.0, 0.0, DEPTH - 0.002)
    on_other = (SPAN / 2.0, 0.004, DEPTH)
    assert _sample(field, on_named) == pytest.approx(0.0, abs=1e-6)
    assert _sample(field, on_other) == pytest.approx(0.0, abs=1e-6)


def _plate():
    """40×40×3 mm, the plate OCC builds at 4700.0 mm³."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='plate', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(sk_, depth=3.0 * mm, name='Plate')
    return part


def _glsl(part) -> str:
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    return GlslSdfCompiler().compile(part)


def test_b1_a_long_cap_setback_still_builds():
    """5 mm on the top, 1 mm down the side, on a 3 mm plate."""
    from kenforma.export.step import FeatureBuildError
    part = _plate()
    part.chamfer('Plate.top.edge_1', distance=5 * mm, distance2=1 * mm,
                 name='Lead')
    glsl = _glsl(part)
    assert 'OpenCASCADE refuses' not in glsl
    assert 'sdf_chamfer_intersect' in glsl
    assert '5.000000000e-03, 1.000000000e-03' in glsl
    flipped = _plate()
    flipped.chamfer('Plate.top.edge_1', distance=5 * mm, distance2=1 * mm,
                    flip=True, name='Lead')
    with pytest.raises(FeatureBuildError, match='OpenCASCADE refuses'):
        _glsl(flipped)


def test_s1_every_side_keeps_its_own_radius():
    part = _box()
    first = [_top_edge(part, 0), _top_edge(part, 1)]
    second = [_top_edge(part, 2), _top_edge(part, 3)]
    part.fillet(sets=[(2 * mm, first), (4 * mm, second)], name='Breaks')
    glsl = _glsl(part)
    assert glsl.count('0.002000') >= 2
    assert glsl.count('0.004000') >= 2
    assert glsl.count('sdf_round_intersect') >= 4
    swapped = _box()
    swapped.fillet(sets=[(4 * mm, second), (2 * mm, first)], name='Breaks')
    again = _glsl(swapped)
    assert again.count('0.002000') == glsl.count('0.002000')
    assert again.count('0.004000') == glsl.count('0.004000')


def test_s1_a_propagated_side_uses_its_own_sets_radius():
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='kink', material=Material.aluminum())
    bend = math.radians(5.0)
    x2 = 10.0 + 10.0 * math.cos(bend)
    y2 = 10.0 * math.sin(bend)

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (x2 * mm, y2 * mm),
            (x2 * mm, (y2 + 10.0) * mm),
            (0 * mm, (y2 + 10.0) * mm),
        ])
        return sk

    part.extrude(sk_, depth=5 * mm, name='Box')
    part.fillet(sets=[
        (2 * mm, [_top_edge(part, 0)]),
        (4 * mm, [_top_edge(part, 3)]),
    ], name='Breaks')
    glsl = _glsl(part)
    assert glsl.count('sdf_round_intersect') >= 2
    assert glsl.count('0.002000') >= 2
    assert '0.004000' in glsl


def test_s2_a_chamfer_chain_is_drawn():
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='kink', material=Material.aluminum())
    bend = math.radians(5.0)
    x2 = 10.0 + 10.0 * math.cos(bend)
    y2 = 10.0 * math.sin(bend)

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (x2 * mm, y2 * mm),
            (x2 * mm, (y2 + 10.0) * mm),
            (0 * mm, (y2 + 10.0) * mm),
        ])
        return sk

    part.extrude(sk_, depth=5 * mm, name='Box')
    part.chamfer(_top_edge(part, 0), distance=1 * mm, name='Lead')
    glsl = _glsl(part)
    assert glsl.count('sdf_chamfer_intersect') >= 2


def test_m1_a_second_compile_still_draws_the_rounding():
    """A compile failure no longer redraws the host with the rounding stripped.

    There is no force_unrounded backstop. A fillet the viewport can
    draw stays drawn on the next compile.
    """
    part = _box()
    part.fillet('Box.top', radius=2 * mm, name='Rim')
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert 'sdf_round_intersect' in glsl
    assert compiler.last_undrawn == []
    again = compiler.compile(part)
    assert 'sdf_round_intersect' in again
    assert compiler.last_undrawn == []


def test_s3_equal_radii_on_one_contour_are_refused():
    from kenforma.export.step import FeatureBuildError
    part = _box()
    edge = _top_edge(part, 0)
    part.fillet(sets=[(2 * mm, [edge]), (2 * mm, [edge])], name='Rim')
    with pytest.raises(FeatureBuildError) as caught:
        _glsl(part)
    assert str(caught.value) == (
        f"'{caught.value.feature}' puts {edge} (set 0, 2 mm) and "
        f"{edge} (set 1, 2 mm) on one contour."
    )


def _host(sketch, name, *, plane='XY', depth_mm=10.0, radius_mm=1.0,
          fillet=True):
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='host', material=Material.aluminum())
    plane_obj = {'XY': part.XY_plane, 'XZ': part.XZ_plane,
                 'YZ': part.YZ_plane}[plane]

    @part.sketch(plane_obj, name='sk')
    def sk_(sk):
        return sketch(sk)

    part.extrude(sk_, depth=depth_mm * mm, name=name)
    if fillet:
        part.fillet(f'{name}.top', radius=radius_mm * mm, name='Rim')
    return part


def _assert_rounding_omitted(part, primitive, *, bare=None, point=None):
    """The rounding is on ``last_undrawn``, the host is sharp, no box."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert any(item[0] == 'Rim' for item in compiler.last_undrawn)
    assert primitive in glsl
    assert 'sdf_box(' not in glsl
    assert 'sdf_round_intersect' not in glsl
    if bare is not None and point is not None:
        assert _sample(compile_part_field(part), point) == pytest.approx(
            _sample(compile_part_field(bare), point), abs=1e-6)
    nxt = _box()
    nxt.fillet('Box.top', radius=2 * mm, name='Next')
    again = compiler.compile(nxt)
    assert 'sdf_round_intersect' in again
    assert compiler.last_undrawn == []


def test_an_elliptical_host_rounding_is_omitted():
    def sketch(sk):
        center = sk.point(0 * mm, 0 * mm, name='c')
        sk.ellipse(center, 20 * mm, 10 * mm, name='e')
        return sk

    _assert_rounding_omitted(
        _host(sketch, 'Boss'), 'sdf_ellipse_z',
        bare=_host(sketch, 'Boss', fillet=False),
        point=(0.020, 0.0, 0.010))


def test_an_annular_host_rounding_is_omitted():
    def sketch(sk):
        center = sk.point(0 * mm, 0 * mm, name='c')
        sk.circle(center, 20 * mm, name='outer')
        sk.circle(center, 10 * mm, name='inner')
        return sk

    # #3272: the host is the 2-D annulus slab, not sdf_subtract of
    # two finite cylinders. Rounding is still omitted.
    _assert_rounding_omitted(
        _host(sketch, 'Ring'), 'abs(length(p.xy',
        bare=_host(sketch, 'Ring', fillet=False),
        point=(0.020, 0.0, 0.010))


def test_an_off_xy_circle_rounding_is_omitted():
    def sketch(sk):
        center = sk.point(0 * mm, 0 * mm, name='c')
        sk.circle(center, 10 * mm, name='k')
        return sk

    part = _host(sketch, 'Boss', plane='XZ')
    _assert_rounding_omitted(part, 'sdf_cylinder_z')
    # The unfilleted twin is an unreadable host, so main leaves it
    # undrawn. Sample the drawn sharp cylinder itself: the wall is 0
    # and the axis is inside.
    field = compile_part_field(part)
    assert _sample(field, (0.010, 0.0, 0.005)) == pytest.approx(0.0, abs=1e-4)


def test_a_mixed_host_rounding_is_omitted():
    def sketch(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(20 * mm, 0 * mm, name='b')
        c = sk.point(20 * mm, 10 * mm, name='c')
        d = sk.point(0 * mm, 10 * mm, name='d')
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.line(d, a)
        center = sk.point(10 * mm, 5 * mm, name='m')
        sk.circle(center, 2 * mm, name='k')
        return sk

    from kenforma.export.step import FeatureBuildError
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    bare = GlslSdfCompiler()
    glsl = bare.compile(_host(sketch, 'Boss', fillet=False))
    assert bare.last_undrawn
    assert 'sdf_box(' not in glsl
    assert 'sdf_round_intersect' not in glsl
    with pytest.raises(FeatureBuildError, match='bounding box'):
        GlslSdfCompiler().compile(_host(sketch, 'Boss'))


def test_a_fillet_at_least_the_depth_still_raises():
    from kenforma.export.step import FeatureBuildError
    part = _box()
    part.fillet('Box.top', radius=30 * mm, name='Rim')
    with pytest.raises(FeatureBuildError, match='OpenCASCADE refuses'):
        _glsl(part)
