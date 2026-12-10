"""GPU emitter and extents for two-sided ``depth_1`` / ``depth_2``.

The field is ``compile_part_field`` (headless). Extents are
``GlslSdfCompiler._part_local_extents``. A placed-sketch case uses the
oriented prism / cylinder path (#3286).
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


_TOL_MM = 0.5
_TOL_M = _TOL_MM * 1e-3


def _part(name='two_sided_gpu'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _extents(part):
    return GlslSdfCompiler()._part_local_extents(part)


def _square_pad(*, d1_mm, d2_mm, direction='+Z', name='Pad', side_mm=20.0):
    part = _part(name.lower())
    zero = 0.0 * mm
    side = side_mm * mm

    @part.sketch(part.XY_plane, name='sk_pad')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(
        profile, depth_1=d1_mm * mm, depth_2=d2_mm * mm,
        direction=direction, name=name)
    return part


def _disk(*, d1_mm, d2_mm, direction='+Z', name='Boss', r_mm=4.0):
    part = _part(name.lower())
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='sk_disc')
    def profile(sk):
        centre = sk.point(zero, zero, name='c')
        sk.circle(centre, radius=r_mm * mm, name='od')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(
        profile, depth_1=d1_mm * mm, depth_2=d2_mm * mm,
        direction=direction, name=name)
    return part


def _assert_bound_covers_field(part, sample_m=None, n=15):
    xmin, xmax, ymin, ymax, zmin, zmax = _extents(part)
    field = compile_part_field(part)
    if sample_m is None:
        pad = 0.015
        axes = [
            np.linspace(xmin - pad, xmax + pad, n),
            np.linspace(ymin - pad, ymax + pad, n),
            np.linspace(zmin - pad, zmax + pad, n),
        ]
    else:
        lo, hi = sample_m
        axes = [np.linspace(lo, hi, n)] * 3
    pts = np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, 3)
    inside = pts[field(pts) < 0.0]
    assert inside.size, 'field has no interior in the sampled box'
    assert inside[:, 0].min() >= xmin - _TOL_M
    assert inside[:, 0].max() <= xmax + _TOL_M
    assert inside[:, 1].min() >= ymin - _TOL_M
    assert inside[:, 1].max() <= ymax + _TOL_M
    assert inside[:, 2].min() >= zmin - _TOL_M
    assert inside[:, 2].max() <= zmax + _TOL_M


def test_two_sided_box_extents_are_minus_d2_to_plus_d1():
    part = _square_pad(d1_mm=10.0, d2_mm=5.0)
    xmin, xmax, ymin, ymax, zmin, zmax = _extents(part)
    assert zmin * 1000.0 == pytest.approx(-5.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(10.0, abs=_TOL_MM)
    assert xmin * 1000.0 == pytest.approx(0.0, abs=_TOL_MM)
    assert xmax * 1000.0 == pytest.approx(20.0, abs=_TOL_MM)
    _assert_bound_covers_field(part)


def test_two_sided_minus_z_extents_flip_the_throws():
    part = _square_pad(d1_mm=10.0, d2_mm=5.0, direction='-Z')
    _xmin, _xmax, _ymin, _ymax, zmin, zmax = _extents(part)
    assert zmin * 1000.0 == pytest.approx(-10.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(5.0, abs=_TOL_MM)
    _assert_bound_covers_field(part)


def test_two_sided_cylinder_extents_cover_the_field():
    part = _disk(d1_mm=10.0, d2_mm=5.0)
    _xmin, _xmax, _ymin, _ymax, zmin, zmax = _extents(part)
    assert zmin * 1000.0 == pytest.approx(-5.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(10.0, abs=_TOL_MM)
    _assert_bound_covers_field(part)


def test_two_sided_box_glsl_centres_the_slab():
    """d1=10 mm, d2=5 mm → cz = 2.5 mm, half = 7.5 mm."""
    part = _square_pad(d1_mm=10.0, d2_mm=5.0)
    glsl = GlslSdfCompiler().compile(part)
    assert '0.002500' in glsl
    assert '0.007500' in glsl


def test_one_sided_glsl_is_still_half_depth():
    """A 20 mm pad stays cz = 10 mm. Two-sided must not move this."""
    part = _part('one_sided')
    zero = 0.0 * mm
    side = 20.0 * mm

    @part.sketch(part.XY_plane, name='sk_pad')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(profile, depth=20.0 * mm, name='Pad')
    glsl = GlslSdfCompiler().compile(part)
    assert '0.010000' in glsl
    assert '0.002500' not in glsl


def _tilted_pad(*, d1_mm=10.0, d2_mm=5.0, circle=False):
    part = _part('tilted')
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    h = 5.0 * mm

    @part.sketch(plane, name='sk_tilt')
    def profile(sk):
        if circle:
            centre = sk.point(0.0 * mm, 0.0 * mm, name='c')
            sk.circle(centre, radius=4.0 * mm, name='od')
            sk.constrain(sk.fixed_point(centre))
        else:
            sk.polyline(
                [(-h, -h), (h, -h), (h, h), (-h, h)],
                name='outline',
            )
        return sk

    part.extrude(
        profile, depth_1=d1_mm * mm, depth_2=d2_mm * mm,
        direction='-Y', name='Pad')
    return part


def test_placed_two_sided_prism_extents_cover_the_field():
    part = _tilted_pad(circle=False)
    glsl = GlslSdfCompiler().compile(part)
    assert 'sdf_box(' in glsl or '_poly' in glsl
    _assert_bound_covers_field(part, sample_m=(-0.04, 0.04), n=21)


def test_placed_two_sided_cylinder_extents_cover_the_field():
    part = _tilted_pad(circle=True)
    glsl = GlslSdfCompiler().compile(part)
    assert 'sdf_cylinder' in glsl
    _assert_bound_covers_field(part, sample_m=(-0.04, 0.04), n=21)


def _offset_disk(*, d1_mm, d2_mm, cx_mm=15.0, r_mm=4.0, name='Boss'):
    """Circle off the YZ plane so a YZ mirror / Z orbit is a real copy."""
    part = _part(name.lower())
    cx = cx_mm * mm

    @part.sketch(part.XY_plane, name='sk_disc')
    def profile(sk):
        centre = sk.point(cx, 0.0 * mm, name='c')
        sk.circle(centre, radius=r_mm * mm, name='od')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(
        profile, depth_1=d1_mm * mm, depth_2=d2_mm * mm, name=name)
    return part, cx_mm * 1e-3


def test_two_sided_mirror_copy_covers_both_throws():
    """_emit_mirror rewrite: reflected cylinder sits on [−d2, +d1]."""
    part, cx = _offset_disk(d1_mm=10.0, d2_mm=5.0)
    seed = part.get_feature('Boss')
    part.mirror(seed, plane=part.YZ_plane, name='Mir')
    glsl = GlslSdfCompiler().compile(part)
    assert glsl.count('0.002500') >= 2
    assert '0.007500' in glsl or '0.015000' in glsl
    field = compile_part_field(part)
    z_in, z_lo, z_hi = 0.0025, -0.006, 0.011
    pts = np.array([
        [cx, 0.0, z_in], [-cx, 0.0, z_in],
        [cx, 0.0, z_lo], [-cx, 0.0, z_lo],
        [cx, 0.0, z_hi], [-cx, 0.0, z_hi],
    ])
    d = field(pts)
    assert d[0] < 0.0 and d[1] < 0.0
    assert d[2] > 0.0 and d[3] > 0.0
    assert d[4] > 0.0 and d[5] > 0.0
    _xmin, _xmax, _ymin, _ymax, zmin, zmax = _extents(part)
    assert zmin * 1000.0 == pytest.approx(-5.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(10.0, abs=_TOL_MM)


def test_two_sided_circular_pattern_copies_cover_both_throws():
    """_emit_pattern_circular rewrite: each copy uses the two-sided cz."""
    part, cx = _offset_disk(d1_mm=10.0, d2_mm=5.0)
    seed = part.get_feature('Boss')
    part.pattern_circular(
        seed, axis=part.axis.Z, count=4, angle=360 * degree, name='Ring')
    glsl = GlslSdfCompiler().compile(part)
    assert glsl.count('0.002500') >= 4
    field = compile_part_field(part)
    z_in = 0.0025
    pts = np.array([
        [cx, 0.0, z_in], [0.0, cx, z_in],
        [-cx, 0.0, z_in], [0.0, -cx, z_in],
        [cx, 0.0, -0.006], [cx, 0.0, 0.011],
    ])
    d = field(pts)
    assert all(d[i] < 0.0 for i in range(4))
    assert d[4] > 0.0 and d[5] > 0.0
    _xmin, xmax, _ymin, ymax, zmin, zmax = _extents(part)
    assert xmax * 1000.0 == pytest.approx(19.0, abs=_TOL_MM)
    assert ymax * 1000.0 == pytest.approx(19.0, abs=_TOL_MM)
    assert zmin * 1000.0 == pytest.approx(-5.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(10.0, abs=_TOL_MM)


def test_two_sided_linear_pattern_copy_uses_the_rewritten_cz():
    """pattern_linear circle unroll (cut2 target) keeps [−d2, +d1] cz."""
    part, _cx = _offset_disk(d1_mm=10.0, d2_mm=5.0, cx_mm=0.0)
    seed = part.get_feature('Boss')
    part.pattern_linear(
        seed, direction='+X', spacing=25.0 * mm, count=2, name='Row')
    glsl = GlslSdfCompiler().compile(part)
    assert glsl.count('0.002500') >= 2
    assert '0.015000' in glsl or '0.016000' in glsl


def test_one_sided_cut_glsl_is_still_half_depth():
    """cut_extrude has no depth_1/depth_2; the rewrite must be a no-op."""
    part = _part('cut_one')
    zero, side = 0.0 * mm, 40.0 * mm

    @part.sketch(part.XY_plane, name='sk_plate')
    def plate(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(plate, depth=20.0 * mm, name='Plate')

    @part.sketch(part.offset_plane(part.XY_plane, offset=20.0 * mm),
                 name='sk_hole')
    def hole(sk):
        c = sk.point(20.0 * mm, 20.0 * mm, name='c')
        sk.circle(c, 4.0 * mm, name='h')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(hole, depth=15.0 * mm, direction='-Z', name='Cut')
    glsl = GlslSdfCompiler().compile(part)
    assert '0.012500' in glsl
    assert '0.002500' not in glsl


def test_zero_depth_2_glsl_is_a_one_sided_plus_throw():
    part = _square_pad(d1_mm=10.0, d2_mm=0.0)
    glsl = GlslSdfCompiler().compile(part)
    assert '0.005000' in glsl
    _xmin, _xmax, _ymin, _ymax, zmin, zmax = _extents(part)
    assert zmin * 1000.0 == pytest.approx(0.0, abs=_TOL_MM)
    assert zmax * 1000.0 == pytest.approx(10.0, abs=_TOL_MM)
    _assert_bound_covers_field(part)
