"""SolidWorks-parity ``Part.cut_extrude`` thin / draft.

Target API::

    part.cut_extrude(sk, depth, thin=1 * mm, draft=3 * deg)

Authoring refusals are exact-string ``ValueError``s. Volume pins
need the OCC evaluator (``pytest.mark.occ``).
"""

from __future__ import annotations

import math

import pytest

from kenforma.part import (
    CUT_EXTRUDE_DRAFT_COLLAPSE,
    CUT_EXTRUDE_DRAFT_DIR,
    CUT_EXTRUDE_DRAFT_GE_90,
    CUT_EXTRUDE_MULTI_LOOP,
    CUT_EXTRUDE_OPEN_WITHOUT_THIN,
    CUT_EXTRUDE_THIN_DIR,
    CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
    CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
    CUT_EXTRUDE_THIN_NONPOSITIVE,
    Material,
    Part,
)
from kenforma.part._cut_extrude import (
    cut_extrude_profile,
    cut_extrude_profiles,
    draft_offset_si,
    offset_closed_polygon,
    profile_half_width_si,
    thin_profiles,
)
from kenforma.units import UnitSystem, degree, mm

deg = degree

_BLOCK = 40.0
_HEIGHT = 10.0
_PROFILE = 20.0
_THIN = 1.0
_DRAFT_DEG = 3.0


def _part(name='cut_thin'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _square(sk, x0, y0, side):
    sk.polyline([
        (x0 * mm, y0 * mm),
        ((x0 + side) * mm, y0 * mm),
        ((x0 + side) * mm, (y0 + side) * mm),
        (x0 * mm, (y0 + side) * mm),
    ], name='outline')
    return sk


def _polyline(sk, pts_mm, name):
    sk.polyline(
        [(x * mm, y * mm) for x, y in pts_mm],
        name=name,
    )
    return sk


def _l_pts_mm(x0=10.0, y0=10.0, long=20.0, arm=5.0):
    """L with ``arm`` mm walls, ``long`` mm outer sides."""
    return (
        (x0, y0),
        (x0 + long, y0),
        (x0 + long, y0 + arm),
        (x0 + arm, y0 + arm),
        (x0 + arm, y0 + long),
        (x0, y0 + long),
    )


def _u_pts_mm(x0=10.0, y0=10.0, long=20.0, arm=5.0):
    """U with ``arm`` mm walls, ``long`` mm outer sides."""
    return (
        (x0, y0),
        (x0 + long, y0),
        (x0 + long, y0 + long),
        (x0 + long - arm, y0 + long),
        (x0 + long - arm, y0 + arm),
        (x0 + arm, y0 + arm),
        (x0 + arm, y0 + long),
        (x0, y0 + long),
    )


def plate_with_cut(*, thin=None, draft=None, thin_dir='inward',
                   draft_dir='outward', open_profile=False, name='Slot',
                   profile='square'):
    """40 mm plate, 10 mm thick, 20 mm square (or open) cut from the top."""
    part = _part('plate')

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        return _square(sk, 0.0, 0.0, _BLOCK)

    part.extrude(block, depth=_HEIGHT * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=_HEIGHT * mm)

    @part.sketch(top, name='cut_profile')
    def cut_profile(sk):
        if open_profile:
            sk.polyline([
                (10 * mm, 20 * mm),
                (30 * mm, 20 * mm),
            ], closed=False, name='slot')
            return sk
        if profile == 'l':
            return _polyline(sk, _l_pts_mm(), 'l_outline')
        if profile == 'u':
            return _polyline(sk, _u_pts_mm(), 'u_outline')
        if profile == 'two_squares':
            _polyline(sk, (
                (6.0, 6.0), (16.0, 6.0),
                (16.0, 16.0), (6.0, 16.0),
            ), 'hole_a')
            return _polyline(sk, (
                (24.0, 24.0), (34.0, 24.0),
                (34.0, 34.0), (24.0, 34.0),
            ), 'hole_b')
        return _square(sk, 10.0, 10.0, _PROFILE)

    kwargs = {}
    if thin is not None:
        kwargs['thin'] = thin
        kwargs['thin_dir'] = thin_dir
    if draft is not None:
        kwargs['draft'] = draft
        kwargs['draft_dir'] = draft_dir
    part.cut_extrude(
        cut_profile, depth=_HEIGHT * mm, name=name, **kwargs)
    return part


def _cut_sketch(part):
    for node in part.features:
        if node.kind == 'sketch' and node.name == 'cut_profile':
            return node.params.get('sketch')
    return None


def _line_arc_slot(sk, *, x0=15.0, x1=25.0, y=20.0, radius=4.0):
    """Closed stadium: two lines and two semicircle caps."""
    r = radius
    a = sk.point(x0 * mm, (y - r) * mm)
    b = sk.point(x1 * mm, (y - r) * mm)
    c = sk.point(x1 * mm, (y + r) * mm)
    d = sk.point(x0 * mm, (y + r) * mm)
    sk.line(a, b)
    sk.arc(sk.point(x1 * mm, y * mm), r * mm,
           -90 * deg, 180 * deg, name='slot_r')
    sk.line(c, d)
    sk.arc(sk.point(x0 * mm, y * mm), r * mm,
           90 * deg, 180 * deg, name='slot_l')
    return sk


def plate_with_line_arc_slot(*, thin=None, draft=None, name='Slot'):
    """40 mm plate with a closed line+arc stadium cut."""
    part = _part('slot_plate')

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        return _square(sk, 0.0, 0.0, _BLOCK)

    part.extrude(block, depth=_HEIGHT * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=_HEIGHT * mm)

    @part.sketch(top, name='cut_profile')
    def cut_profile(sk):
        return _line_arc_slot(sk)

    kwargs = {}
    if thin is not None:
        kwargs['thin'] = thin
    if draft is not None:
        kwargs['draft'] = draft
    part.cut_extrude(
        cut_profile, depth=_HEIGHT * mm, name=name, **kwargs)
    return part


def _frustum_volume_mm3(a1, a2, height):
    return (height / 3.0) * (a1 + a2 + math.sqrt(a1 * a2))


def _drafted_side_mm(side, depth, angle_deg, *, outward=True):
    delta = 2.0 * depth * math.tan(math.radians(angle_deg))
    return side + delta if outward else side - delta


def expected_remaining_mm3(*, thin=None, draft=None):
    """Remaining volume of the 40×40×10 plate after the cut."""
    block = _BLOCK * _BLOCK * _HEIGHT
    start = _PROFILE
    if thin is None:
        a1 = start * start
        if draft is None:
            return block - a1 * _HEIGHT
        end = _drafted_side_mm(start, _HEIGHT, draft)
        return block - _frustum_volume_mm3(a1, end * end, _HEIGHT)
    inner = start - 2.0 * thin
    a1_outer = start * start
    a1_inner = inner * inner
    if draft is None:
        return block - (a1_outer - a1_inner) * _HEIGHT
    end_outer = _drafted_side_mm(start, _HEIGHT, draft)
    end_inner = _drafted_side_mm(inner, _HEIGHT, draft)
    removed = (
        _frustum_volume_mm3(a1_outer, end_outer * end_outer, _HEIGHT)
        - _frustum_volume_mm3(a1_inner, end_inner * end_inner, _HEIGHT)
    )
    return block - removed


class TestCutExtrudeThinDraftApi:
    def test_plain_cut_omits_thin_and_draft_keys(self):
        part = plate_with_cut()
        params = part.get_feature('Slot').params
        assert 'thin' not in params
        assert 'thickness_si' not in params
        assert 'draft_si' not in params
        assert params['depth_si'] == pytest.approx(0.010)

    def test_thin_quantity_stores_si_and_bool(self):
        part = plate_with_cut(thin=_THIN * mm)
        params = part.get_feature('Slot').params
        assert params['thin'] is True
        assert params['thickness_si'] == pytest.approx(0.001)
        assert params['thin_dir'] == 'inward'
        assert 'draft_si' not in params

    def test_draft_quantity_stores_si(self):
        part = plate_with_cut(draft=_DRAFT_DEG * deg)
        params = part.get_feature('Slot').params
        assert params['draft_si'] == pytest.approx(
            math.radians(_DRAFT_DEG), rel=1e-12)
        assert params['draft_dir'] == 'outward'
        assert 'thin' not in params

    def test_combined_target_api(self):
        part = plate_with_cut(thin=1 * mm, draft=3 * deg)
        params = part.get_feature('Slot').params
        assert params['thin'] is True
        assert params['thickness_si'] == pytest.approx(0.001)
        assert params['draft_si'] == pytest.approx(math.radians(3.0))

    def test_square_half_width_is_half_the_side(self):
        part = plate_with_cut()
        assert profile_half_width_si(_cut_sketch(part)) == pytest.approx(0.010)

    def test_l_profile_half_width_is_the_arm_inset(self):
        part = plate_with_cut(thin=1 * mm, profile='l')
        # 5 mm arms — true inset is 2.5 mm, not the vertex-centroid
        # distance (~3.3 mm) the old check used.
        assert profile_half_width_si(_cut_sketch(part)) == pytest.approx(
            0.0025)

    def test_inward_thin_profile_is_the_shrunken_square(self):
        outer = ('polygon', (
            (0.010, 0.010), (0.030, 0.010),
            (0.030, 0.030), (0.010, 0.030),
        ))
        grown, inner = thin_profiles(outer, 0.001, 'inward')
        assert grown[0] == 'polygon'
        assert inner[0] == 'polygon'
        expect = offset_closed_polygon(outer[1], -0.001)
        for got_pt, exp_pt in zip(inner[1], expect, strict=True):
            assert got_pt == pytest.approx(exp_pt, abs=1e-12)
        for x, y in inner[1]:
            assert 0.010 < x < 0.030
            assert 0.010 < y < 0.030

    def test_draft_offset_is_depth_times_tan(self):
        got = draft_offset_si(0.010, math.radians(3.0), 'outward')
        assert got == pytest.approx(0.010 * math.tan(math.radians(3.0)))

    def test_overshrunk_square_offset_is_refused(self):
        square = (
            (0.0, 0.0), (0.020, 0.0),
            (0.020, 0.020), (0.0, 0.020),
        )
        with pytest.raises(ValueError) as caught:
            offset_closed_polygon(square, -0.012)
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH

    def test_l_wall_fold_offset_is_refused(self):
        pts = tuple((x * 0.001, y * 0.001) for x, y in _l_pts_mm())
        with pytest.raises(ValueError) as caught:
            offset_closed_polygon(pts, -0.003)
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH
        kept = offset_closed_polygon(pts, -0.001)
        assert len(kept) == 6


class TestCutExtrudeThinDraftRefusals:
    def test_thin_zero(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=0 * mm)
        assert str(caught.value) == CUT_EXTRUDE_THIN_NONPOSITIVE

    def test_thin_negative(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=-1 * mm)
        assert str(caught.value) == CUT_EXTRUDE_THIN_NONPOSITIVE

    def test_thin_equals_half_width(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=10 * mm)
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH

    def test_thin_greater_than_half_width(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=12 * mm)
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH

    def test_draft_plus_90(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(draft=90 * deg)
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_GE_90

    def test_draft_minus_90(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(draft=-90 * deg)
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_GE_90

    def test_draft_above_90(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(draft=90.1 * deg)
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_GE_90

    def test_open_profile_without_thin(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(open_profile=True)
        assert str(caught.value) == CUT_EXTRUDE_OPEN_WITHOUT_THIN

    def test_open_profile_with_thin_is_accepted(self):
        part = plate_with_cut(open_profile=True, thin=2 * mm)
        assert part.get_feature('Slot').params['thin'] is True

    def test_bare_float_thin_is_a_quantity_typeerror(self):
        with pytest.raises(TypeError) as caught:
            plate_with_cut(thin=1.0)
        assert str(caught.value) == (
            "Part.cut_extrude(thin=...) requires a length Quantity "
            "(e.g. 1.0 * inch), got float."
        )

    def test_bare_float_draft_is_an_angle_typeerror(self):
        with pytest.raises(TypeError) as caught:
            plate_with_cut(draft=3.0)
        assert str(caught.value) == (
            "Part.cut_extrude(draft=...) requires an angle Quantity "
            "(e.g. 360 * degree), got float."
        )

    def test_bad_thin_dir(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=1 * mm, thin_dir='diagonal')
        assert str(caught.value) == CUT_EXTRUDE_THIN_DIR.format(
            value='diagonal')

    def test_inward_draft_collapses_the_far_profile(self):
        # 20 mm square, depth 10 mm, inward 50°: tan(50°)·10 ≈ 11.9 mm
        # past the 10 mm half-width, so the far profile inverts.
        with pytest.raises(ValueError) as caught:
            plate_with_cut(draft=50 * deg, draft_dir='inward')
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_COLLAPSE

    def test_inward_draft_that_fits_is_accepted(self):
        part = plate_with_cut(draft=3 * deg, draft_dir='inward')
        assert part.get_feature('Slot').params['draft_dir'] == 'inward'

    def test_l_profile_thin_beyond_arm_half_width(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=3 * mm, profile='l')
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH

    def test_u_profile_thin_beyond_arm_half_width(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=3 * mm, profile='u')
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH

    def test_l_profile_thin_inside_arm_is_accepted(self):
        part = plate_with_cut(thin=1 * mm, profile='l')
        assert part.get_feature('Slot').params['thin'] is True

    def test_multi_loop_thin_is_refused(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(thin=1 * mm, profile='two_squares')
        assert str(caught.value) == CUT_EXTRUDE_MULTI_LOOP

    def test_multi_loop_draft_is_refused(self):
        with pytest.raises(ValueError) as caught:
            plate_with_cut(draft=3 * deg, profile='two_squares')
        assert str(caught.value) == CUT_EXTRUDE_MULTI_LOOP

    def test_multi_loop_plain_cut_is_accepted(self):
        part = plate_with_cut(profile='two_squares')
        params = part.get_feature('Slot').params
        assert 'thin' not in params
        assert 'draft_si' not in params

    def test_cut_extrude_profiles_keeps_every_loop(self):
        part = plate_with_cut(profile='two_squares')
        profiles = cut_extrude_profiles(_cut_sketch(part))
        assert len(profiles) == 2
        assert {p[0] for p in profiles} == {'polygon'}

    def test_cut_extrude_profile_refuses_to_drop_a_loop(self):
        part = plate_with_cut(profile='two_squares')
        with pytest.raises(ValueError) as caught:
            cut_extrude_profile(_cut_sketch(part))
        assert str(caught.value) == CUT_EXTRUDE_MULTI_LOOP

    def test_closed_line_arc_slot_cuts_without_thin(self):
        part = plate_with_line_arc_slot()
        params = part.get_feature('Slot').params
        assert 'thin' not in params
        assert 'draft_si' not in params

    def test_line_arc_draft_needs_a_closed_profile(self):
        with pytest.raises(ValueError) as caught:
            plate_with_line_arc_slot(draft=3 * deg)
        assert str(caught.value) == CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED

    def test_thin_draft_refusals_do_not_consume_an_auto_name(self):
        part = _part()

        @part.sketch(part.XY_plane, name='block')
        def block(sk):
            return _square(sk, 0.0, 0.0, _BLOCK)

        part.extrude(block, depth=_HEIGHT * mm, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=_HEIGHT * mm)

        @part.sketch(top, name='cut_profile')
        def cut_profile(sk):
            return _square(sk, 10.0, 10.0, _PROFILE)

        with pytest.raises(ValueError) as caught:
            part.cut_extrude(cut_profile, depth=_HEIGHT * mm, thin=0 * mm)
        assert str(caught.value) == CUT_EXTRUDE_THIN_NONPOSITIVE
        with pytest.raises(ValueError) as caught:
            part.cut_extrude(
                cut_profile, depth=_HEIGHT * mm, draft=90 * deg)
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_GE_90
        with pytest.raises(ValueError) as caught:
            part.cut_extrude(
                cut_profile, depth=_HEIGHT * mm, draft=50 * deg,
                draft_dir='inward')
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_COLLAPSE
        with pytest.raises(ValueError) as caught:
            part.cut_extrude(cut_profile, depth=_HEIGHT * mm, thin=12 * mm)
        assert str(caught.value) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH
        node = part.cut_extrude(cut_profile, depth=_HEIGHT * mm)
        assert node.name == 'Cut1'

    def test_bad_draft_dir(self):
        part = _part()

        @part.sketch(part.XY_plane, name='block')
        def block(sk):
            return _square(sk, 0.0, 0.0, _BLOCK)

        part.extrude(block, depth=_HEIGHT * mm, name='Plate')

        @part.sketch(part.XY_plane, name='cut_profile')
        def cut_profile(sk):
            return _square(sk, 10.0, 10.0, _PROFILE)

        with pytest.raises(ValueError) as caught:
            part.cut_extrude(
                cut_profile, depth=_HEIGHT * mm, draft=3 * deg,
                draft_dir='sideways', name='Slot')
        assert str(caught.value) == CUT_EXTRUDE_DRAFT_DIR.format(
            value='sideways')


def _measure(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass())


def _solid(part):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    return FeatureEvaluator(part).evaluate()[1][0]


@pytest.mark.occ
class TestCutExtrudeThinDraftSolid:
    def test_plain_cut_volume_is_unchanged(self):
        remaining = _measure(_solid(plate_with_cut()))
        assert remaining == pytest.approx(
            expected_remaining_mm3(), rel=1e-6)

    def test_thin_cut_volume(self):
        remaining = _measure(_solid(plate_with_cut(thin=1 * mm)))
        assert remaining == pytest.approx(
            expected_remaining_mm3(thin=1.0), rel=1e-5)
        plain = expected_remaining_mm3()
        assert remaining > plain

    def test_draft_cut_volume(self):
        remaining = _measure(_solid(plate_with_cut(draft=3 * deg)))
        assert remaining == pytest.approx(
            expected_remaining_mm3(draft=3.0), rel=1e-5)
        assert remaining < expected_remaining_mm3()

    def test_combined_thin_and_draft_volume(self):
        remaining = _measure(_solid(plate_with_cut(
            thin=1 * mm, draft=3 * deg)))
        assert remaining == pytest.approx(
            expected_remaining_mm3(thin=1.0, draft=3.0), rel=1e-5)
        thin_only = expected_remaining_mm3(thin=1.0)
        assert remaining != pytest.approx(thin_only, rel=1e-4)

    def test_open_thin_cut_volume(self):
        remaining = _measure(_solid(plate_with_cut(
            open_profile=True, thin=2 * mm)))
        # Mid-plane strip 20 mm × 2 mm through 10 mm.
        expected = _BLOCK * _BLOCK * _HEIGHT - (20.0 * 2.0 * _HEIGHT)
        assert remaining == pytest.approx(expected, rel=1e-5)

    def test_closed_line_arc_slot_volume(self):
        remaining = _measure(_solid(plate_with_line_arc_slot()))
        length = 10.0
        radius = 4.0
        area = length * (2.0 * radius) + math.pi * radius * radius
        expected = _BLOCK * _BLOCK * _HEIGHT - area * _HEIGHT
        assert remaining == pytest.approx(expected, rel=1e-5)

    def test_open_extracted_draft_is_feature_build_error_not_runtime(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = plate_with_line_arc_slot()
        node = part.get_feature('Slot')
        node.params['draft_si'] = math.radians(3.0)
        node.params['draft_dir'] = 'outward'
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert type(caught.value) is FeatureBuildError
        assert str(caught.value) == CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED
