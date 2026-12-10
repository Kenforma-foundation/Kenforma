"""SolidWorks-parity thin / two-direction ``Part.revolve``.

Target API: ``part.revolve(sk, axis, angle, thin=1*mm, angle2=30*deg)``.

Volume is Pappus (no OCC). The washer formula in this file is the
oracle; ``revolve_volume_si`` is the kernel helper under test.
Existing one-direction full revolves keep the same params.
"""

from __future__ import annotations

import math
import re

import pytest

from kenforma.geometry._propagation import (
    _revolve_angle2_rad,
    offset_closed_polyline,
    revolve_is_partial,
    revolve_sweep_angle_rad,
    revolve_volume_si,
    thin_offset_is_invalid,
)
from kenforma.part import (
    REVOLVE_NEGATIVE_ANGLE2,
    REVOLVE_NONPOSITIVE_THIN,
    REVOLVE_PROFILE_CROSSES_AXIS,
    REVOLVE_SWEEP_EXCEEDS_360,
    REVOLVE_THIN_COLLAPSES_PROFILE,
    REVOLVE_THIN_NEEDS_POLYLINE,
    Material,
    Part,
)
from kenforma.units import UnitSystem, degree, mm


R0 = 0.010
R1 = 0.020
H = 0.010
THIN = 0.001


def _washer_m3(r0, r1, height, angle_deg, thin=0.0) -> float:
    """Independent washer volume: V = (θ/2) (r1² − r0²) h, minus the core."""
    theta = math.radians(angle_deg)
    def ring(inner, outer, thick):
        return 0.5 * theta * (outer * outer - inner * inner) * thick
    volume = ring(r0, r1, height)
    if thin:
        volume -= ring(r0 + thin, r1 - thin, height - 2.0 * thin)
    return volume


def _ring_part():
    part = Part(
        name='revolve_parity',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    r0, r1, z1 = R0 * 1000.0 * mm, R1 * 1000.0 * mm, H * 1000.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XZ_plane, name='sk_ring')
    def profile(sk):
        sk.polyline(
            [(r0, zero), (r1, zero), (r1, z1), (r0, z1)],
            name='ring',
        )
        return sk

    return part, profile


def _crossing_part():
    part = Part(
        name='revolve_cross',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XZ_plane, name='sk_cross')
    def profile(sk):
        sk.polyline(
            [
                (-5.0 * mm, 0.0 * mm),
                (10.0 * mm, 0.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (-5.0 * mm, 10.0 * mm),
            ],
            name='crosser',
        )
        return sk

    return part, profile


def test_one_direction_does_not_grow_thin_or_angle2_keys():
    part, profile = _ring_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=360 * degree, name='Body')
    assert 'thin_si' not in node.params
    assert 'angle2_rad' not in node.params
    assert 'angle2_deg' not in node.params
    assert node.params['angle_deg'] == pytest.approx(360.0)
    assert node.params['angle_rad'] == pytest.approx(2.0 * math.pi)


def test_thin_revolve_volume():
    part, profile = _ring_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=360 * degree,
        thin=1 * mm, name='ThinBody')
    assert node.params['thin_si'] == pytest.approx(THIN)
    got = revolve_volume_si(part, node)
    expect = _washer_m3(R0, R1, H, 360.0, thin=THIN)
    assert got == pytest.approx(expect, rel=1e-9)
    solid, solid_profile = _ring_part()
    solid_node = solid.revolve(
        solid_profile, axis=solid.axis.Z, angle=360 * degree, name='Solid')
    solid_vol = revolve_volume_si(solid, solid_node)
    assert got < solid_vol
    assert solid_vol == pytest.approx(_washer_m3(R0, R1, H, 360.0), rel=1e-9)


def test_two_direction_total_sweep_is_angle_plus_angle2():
    part, profile = _ring_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=90 * degree,
        angle2=30 * degree, name='Wedge')
    assert node.params['angle_deg'] == pytest.approx(90.0)
    assert node.params['angle2_deg'] == pytest.approx(30.0)
    total = revolve_sweep_angle_rad(node.params)
    assert total == pytest.approx(math.radians(120.0))
    assert node.params['angle_rad'] + node.params['angle2_rad'] == pytest.approx(
        math.radians(120.0))
    got = revolve_volume_si(part, node)
    one, one_profile = _ring_part()
    one_node = one.revolve(
        one_profile, axis=one.axis.Z, angle=120 * degree, name='One')
    assert got == pytest.approx(revolve_volume_si(one, one_node), rel=1e-12)
    assert got == pytest.approx(_washer_m3(R0, R1, H, 120.0), rel=1e-9)


def test_combined_thin_and_two_direction():
    part, profile = _ring_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=90 * degree,
        thin=1 * mm, angle2=30 * degree, name='ThinWedge')
    assert node.params['thin_si'] == pytest.approx(THIN)
    assert revolve_sweep_angle_rad(node.params) == pytest.approx(
        math.radians(120.0))
    got = revolve_volume_si(part, node)
    expect = _washer_m3(R0, R1, H, 120.0, thin=THIN)
    assert got == pytest.approx(expect, rel=1e-9)


def test_360_full_one_direction_two_direction_and_default():
    default, default_profile = _ring_part()
    default_node = default.revolve(
        default_profile, axis=default.axis.Z, name='Default')
    explicit, explicit_profile = _ring_part()
    explicit_node = explicit.revolve(
        explicit_profile, axis=explicit.axis.Z, angle=360 * degree,
        name='Explicit')
    split, split_profile = _ring_part()
    split_node = split.revolve(
        split_profile, axis=split.axis.Z, angle=180 * degree,
        angle2=180 * degree, name='Split')
    v_default = revolve_volume_si(default, default_node)
    v_explicit = revolve_volume_si(explicit, explicit_node)
    v_split = revolve_volume_si(split, split_node)
    expect = _washer_m3(R0, R1, H, 360.0)
    assert v_default == pytest.approx(expect, rel=1e-9)
    assert v_explicit == pytest.approx(expect, rel=1e-9)
    assert v_split == pytest.approx(expect, rel=1e-9)
    assert not revolve_is_partial(default_node.params)
    assert not revolve_is_partial(explicit_node.params)
    assert not revolve_is_partial(split_node.params)
    assert revolve_sweep_angle_rad(split_node.params) == pytest.approx(
        2.0 * math.pi)


def test_refuses_angle_plus_angle2_greater_than_360():
    part, profile = _ring_part()
    with pytest.raises(ValueError, match=re.escape(REVOLVE_SWEEP_EXCEEDS_360)):
        part.revolve(
            profile, axis=part.axis.Z, angle=200 * degree,
            angle2=200 * degree, name='Over')


def test_refuses_non_positive_thin():
    part, profile = _ring_part()
    with pytest.raises(ValueError, match=re.escape(REVOLVE_NONPOSITIVE_THIN)):
        part.revolve(
            profile, axis=part.axis.Z, angle=360 * degree,
            thin=0 * mm, name='ZeroThin')
    with pytest.raises(ValueError, match=re.escape(REVOLVE_NONPOSITIVE_THIN)):
        part.revolve(
            profile, axis=part.axis.Z, angle=360 * degree,
            thin=-1 * mm, name='NegThin')


def test_refuses_profile_crossing_axis():
    part, profile = _crossing_part()
    with pytest.raises(ValueError, match=re.escape(REVOLVE_PROFILE_CROSSES_AXIS)):
        part.revolve(
            profile, axis=part.axis.Z, angle=360 * degree,
            thin=1 * mm, name='Cross')


def test_refuses_negative_angle2():
    part, profile = _ring_part()
    with pytest.raises(ValueError, match=re.escape(REVOLVE_NEGATIVE_ANGLE2)):
        part.revolve(
            profile, axis=part.axis.Z, angle=90 * degree,
            angle2=-30 * degree, name='Neg2')


def test_thin_and_angle2_refusals_do_not_consume_an_auto_name():
    part, profile = _ring_part()
    with pytest.raises(ValueError, match=re.escape(REVOLVE_NONPOSITIVE_THIN)):
        part.revolve(profile, axis=part.axis.Z, thin=0 * mm)
    with pytest.raises(ValueError, match=re.escape(REVOLVE_NEGATIVE_ANGLE2)):
        part.revolve(
            profile, axis=part.axis.Z, angle=90 * degree, angle2=-10 * degree)
    with pytest.raises(ValueError, match=re.escape(REVOLVE_SWEEP_EXCEEDS_360)):
        part.revolve(
            profile, axis=part.axis.Z, angle=200 * degree, angle2=200 * degree)
    with pytest.raises(
            ValueError, match=re.escape(REVOLVE_THIN_COLLAPSES_PROFILE)):
        part.revolve(profile, axis=part.axis.Z, thin=5 * mm)
    node = part.revolve(profile, axis=part.axis.Z, angle=360 * degree)
    assert node.name == 'Revolve1'


def test_crossing_without_thin_still_warns():
    """Existing one-direction path keeps the runner warning, not a raise."""
    part, profile = _crossing_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=360 * degree, name='Warned')
    warnings = node.params.get('_axis_crossing_warnings') or []
    assert warnings
    assert 'crosser' in warnings[0]


def test_inward_offset_of_a_rectangle_shrinks_each_side():
    pts = [(R0, 0.0), (R1, 0.0), (R1, H), (R0, H)]
    inner = offset_closed_polyline(pts, THIN)
    xs = [p[0] for p in inner]
    ys = [p[1] for p in inner]
    assert min(xs) == pytest.approx(R0 + THIN)
    assert max(xs) == pytest.approx(R1 - THIN)
    assert min(ys) == pytest.approx(THIN)
    assert max(ys) == pytest.approx(H - THIN)


def test_refuses_thin_at_least_half_the_minimum_width():
    part, profile = _ring_part()
    with pytest.raises(
            ValueError, match=re.escape(REVOLVE_THIN_COLLAPSES_PROFILE)):
        part.revolve(
            profile, axis=part.axis.Z, angle=360 * degree,
            thin=5 * mm, name='HalfWidth')


def _skinny_triangle_part():
    """Base 20 mm, height 3 mm. Inradius ≈ 1.47 mm; half min-width = 1.5 mm."""
    part = Part(
        name='skinny',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XZ_plane, name='sk_skinny')
    def profile(sk):
        sk.polyline(
            [
                (10.0 * mm, 0.0 * mm),
                (30.0 * mm, 0.0 * mm),
                (20.0 * mm, 3.0 * mm),
            ],
            name='wedge',
        )
        return sk

    return part, profile


def test_refuses_thin_when_inward_offset_degenerates():
    part, profile = _skinny_triangle_part()
    pts = [
        (0.010, 0.0), (0.030, 0.0), (0.020, 0.003),
    ]
    assert not thin_offset_is_invalid(pts, 0.001)
    assert thin_offset_is_invalid(pts, 0.00148)
    with pytest.raises(
            ValueError, match=re.escape(REVOLVE_THIN_COLLAPSES_PROFILE)):
        part.revolve(
            profile, axis=part.axis.Z, angle=360 * degree,
            thin=1.48 * mm, name='Sharp')


def test_refuses_thin_unless_exactly_one_closed_polyline():
    part = Part(
        name='circle_revolve',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XZ_plane, name='sk_disc')
    def disc(sk):
        sk.circle(sk.point(15.0 * mm, 5.0 * mm), 4.0 * mm, name='disc')
        return sk

    with pytest.raises(
            ValueError, match=re.escape(REVOLVE_THIN_NEEDS_POLYLINE)):
        part.revolve(
            disc, axis=part.axis.Z, angle=360 * degree,
            thin=1 * mm, name='CircThin')


def test_revolve_volume_uses_the_authored_axis_not_z():
    """XZ profile revolved about X: sketch-y is the radius, not sketch-x."""
    part = Part(
        name='about_x',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    axial, r0, r1 = H * 1000.0 * mm, R0 * 1000.0 * mm, R1 * 1000.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XZ_plane, name='sk_x')
    def profile(sk):
        sk.polyline(
            [(zero, r0), (axial, r0), (axial, r1), (zero, r1)],
            name='ring_x',
        )
        return sk

    node = part.revolve(
        profile, axis=part.axis.X, angle=360 * degree, name='AboutX')
    got = revolve_volume_si(part, node)
    expect = _washer_m3(R0, R1, H, 360.0)
    assert got == pytest.approx(expect, rel=1e-9)
    # The Z-assumption (sketch-x as radius) would use r̄ = 5 mm, not 15 mm.
    wrong = _washer_m3(0.0, H, (R1 - R0), 360.0)
    assert got != pytest.approx(wrong, rel=1e-3)


def test_angle2_deg_is_read_when_angle2_rad_is_absent():
    assert _revolve_angle2_rad({'angle2_deg': 30.0}) == pytest.approx(
        math.radians(30.0))
    part, profile = _ring_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=90 * degree,
        angle2=30 * degree, name='DegOnly')
    del node.params['angle2_rad']
    assert 'angle2_deg' in node.params
    assert 'angle2_rad' not in node.params
    assert revolve_sweep_angle_rad(node.params) == pytest.approx(
        math.radians(120.0))
    assert _revolve_angle2_rad(node.params) == pytest.approx(math.radians(30.0))


def _occ_evaluate(part):
    from kenforma.export.step import FeatureEvaluator
    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate()
    assert shapes, f'{part.name} built no solid'
    return evaluator, shapes[0]


def _occ_volume_mm3(shape) -> float:
    from kenforma.export.step import FeatureEvaluator
    return FeatureEvaluator._solid_volume(shape)


@pytest.mark.occ
def test_occ_volumes_match_analytic_thin_two_dir_and_combined():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for revolve STEP volume')
    cases = (
        ('thin', dict(angle=360 * degree, thin=1 * mm),
         _washer_m3(R0, R1, H, 360.0, thin=THIN)),
        ('two_dir', dict(angle=90 * degree, angle2=30 * degree),
         _washer_m3(R0, R1, H, 120.0)),
        ('combined', dict(angle=90 * degree, thin=1 * mm, angle2=30 * degree),
         _washer_m3(R0, R1, H, 120.0, thin=THIN)),
    )
    for label, kwargs, expect_m3 in cases:
        part, profile = _ring_part()
        node = part.revolve(
            profile, axis=part.axis.Z, name=label, **kwargs)
        _evaluator, shape = _occ_evaluate(part)
        occ_mm3 = _occ_volume_mm3(shape)
        analytic_mm3 = revolve_volume_si(part, node) * 1e9
        assert occ_mm3 == pytest.approx(analytic_mm3, rel=1e-6), label
        assert occ_mm3 == pytest.approx(expect_m3 * 1e9, rel=1e-6), label


@pytest.mark.occ
def test_occ_honors_angle2_deg_without_angle2_rad():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for angle2_deg STEP')
    part, profile = _ring_part()
    node = part.revolve(
        profile, axis=part.axis.Z, angle=90 * degree,
        angle2=30 * degree, name='DegOnly')
    del node.params['angle2_rad']
    _evaluator, shape = _occ_evaluate(part)
    occ_mm3 = _occ_volume_mm3(shape)
    expect_mm3 = _washer_m3(R0, R1, H, 120.0) * 1e9
    assert occ_mm3 == pytest.approx(expect_mm3, rel=1e-6)
    xmin, ymin, zmin, xmax, ymax, zmax = _occ_bbox_mm(shape)
    # Two-direction starts at −30°: the sector reaches −Y. A 120°
    # one-direction sweep from the XZ face would stay at y ≥ 0.
    assert ymin < -1.0


def _occ_bbox_mm(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()
