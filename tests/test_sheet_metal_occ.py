"""OCC B-Rep tests for kenforma.sheet_metal. Requires pythonocc-core."""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for sheet-metal B-Rep')

from OCC.Core.Bnd import Bnd_Box
from OCC.Core.BRepBndLib import brepbndlib
from OCC.Core.BRepCheck import BRepCheck_Analyzer
from OCC.Core.BRepGProp import brepgprop
from OCC.Core.GProp import GProp_GProps

from kenforma.sheet_metal import SheetMetalPart


def _occ_bbox(shape) -> tuple[float, float, float, float, float, float]:
    box = Bnd_Box()
    brepbndlib.AddOptimal(shape, box, False, False)
    return box.Get()


def _occ_volume(shape) -> float:
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _occ_face_area(face) -> float:
    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    return float(props.Mass())


def _assert_k05_volume(sm: SheetMetalPart, rel: float = 1e-4) -> None:
    fp = sm.unfold()
    vol = _occ_volume(sm.build_solid())
    expected = fp.area * sm.thickness
    assert expected > 0.0
    assert math.isclose(vol, expected, rel_tol=rel), (
        f'volume {vol} vs area*t {expected} (rel {abs(vol - expected) / expected})'
    )


def test_single_edge_flange_3d_brep_and_2d_unfold():
    t, r, k = 2.0, 3.0, 0.44
    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(100.0, 80.0).edge_flange('right', 30.0, angle_deg=90.0, direction='up')

    solid = sm.build_solid()
    assert BRepCheck_Analyzer(solid).IsValid()
    x0, y0, z0, x1, y1, z1 = _occ_bbox(solid)
    assert math.isclose(x0, 0.0, abs_tol=1e-3)
    assert math.isclose(x1, 100.0, abs_tol=1e-3)
    assert math.isclose(y0, 0.0, abs_tol=1e-3)
    assert math.isclose(y1, 80.0, abs_tol=1e-3)
    assert math.isclose(z0, 0.0, abs_tol=1e-3)
    assert math.isclose(z1, 30.0, abs_tol=1e-3)
    assert _occ_volume(solid) > 1000.0

    fp = sm.unfold()
    face_2d = fp.to_occ_face()
    assert BRepCheck_Analyzer(face_2d).IsValid()


def test_hand_calc_3d_volume_5917():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0, angle_deg=90.0)
    vol = _occ_volume(sm.build_solid())
    assert math.isclose(vol, 5917.81, abs_tol=0.005)


def test_u_channel_two_flanges_and_down_direction():
    t, r, k = 1.5, 2.5, 0.44
    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(120.0, 60.0)
    sm.edge_flange('left', 25.0, angle_deg=90.0, direction='up')
    sm.edge_flange('right', 25.0, angle_deg=90.0, direction='down')

    solid = sm.shape
    assert BRepCheck_Analyzer(solid).IsValid()
    x0, y0, z0, x1, y1, z1 = _occ_bbox(solid)
    assert math.isclose(x1 - x0, 120.0, abs_tol=1e-3)
    assert math.isclose(y1 - y0, 60.0, abs_tol=1e-3)
    assert z1 >= 25.0 - 1e-3
    assert z0 <= -(25.0 - t) + 1e-3


def test_four_sided_box_corner_cutouts_and_non90_flange():
    sm = SheetMetalPart(thickness=2.0, bend_radius=2.0, k_factor=0.44)
    sm.base_flange(100.0, 80.0)
    sm.edge_flange('left', 20.0, angle_deg=90.0)
    sm.edge_flange('right', 20.0, angle_deg=90.0)
    sm.edge_flange('front', 20.0, angle_deg=60.0)
    sm.edge_flange('back', 20.0, angle_deg=120.0)

    solid = sm.build_solid()
    assert BRepCheck_Analyzer(solid).IsValid()
    fp = sm.unfold()
    assert len(fp.bend_lines) == 4
    assert len(fp.outer_contour) == 20


def test_hem_closed_open_teardrop_3d():
    for hem_type, gap, exp_ang in (
        ('closed', 0.0, 180.0),
        ('open', 2.0, 180.0),
        ('teardrop', 0.0, 225.0),
    ):
        sm = SheetMetalPart(thickness=1.5, bend_radius=1.5, k_factor=0.44)
        sm.base_flange(80.0, 50.0).hem(
            'right', 12.0, hem_type=hem_type, gap=gap, direction='up'
        )
        solid = sm.build_solid()
        assert BRepCheck_Analyzer(solid).IsValid()
        fp = sm.unfold()
        assert math.isclose(fp.bend_lines[0].angle_deg, exp_ang, abs_tol=1e-6)


def test_bend_relief_reduces_flat_area_and_cuts_3d():
    sm_no_rel = SheetMetalPart(thickness=2.0, bend_radius=2.0, k_factor=0.44)
    sm_no_rel.base_flange(100.0, 60.0).edge_flange('right', 25.0, angle_deg=90.0)
    fp_no_rel = sm_no_rel.unfold()

    sm_rel = SheetMetalPart(thickness=2.0, bend_radius=2.0, k_factor=0.44)
    sm_rel.base_flange(100.0, 60.0).edge_flange(
        'right', 25.0, angle_deg=90.0, relief=('rectangular', 3.0, 4.0)
    )
    solid_rel = sm_rel.build_solid()
    assert BRepCheck_Analyzer(solid_rel).IsValid()
    fp_rel = sm_rel.unfold()
    assert fp_rel.area < fp_no_rel.area
    assert _occ_volume(solid_rel) < _occ_volume(sm_no_rel.build_solid())


def test_relief_to_occ_face_valid_and_area():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).edge_flange(
        'front', 20.0, angle_deg=90.0, relief=('rectangular', 2.0, 3.0)
    )
    fp = sm.unfold()
    face = fp.to_occ_face()
    assert BRepCheck_Analyzer(face).IsValid()
    assert math.isclose(_occ_face_area(face), fp.area, rel_tol=1e-6)


@pytest.mark.parametrize('edge', ['left', 'right', 'front', 'back'])
def test_relief_occ_face_area_each_edge(edge):
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).edge_flange(
        edge, 20.0, angle_deg=90.0, relief=('rectangular', 2.0, 3.0)
    )
    fp = sm.unfold()
    face = fp.to_occ_face()
    assert BRepCheck_Analyzer(face).IsValid()
    assert math.isclose(_occ_face_area(face), fp.area, rel_tol=1e-6)


def test_k05_volume_agrees_single_flange():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0)
    _assert_k05_volume(sm)


def test_k05_volume_agrees_u_channel():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('left', 20.0, direction='up')
    sm.edge_flange('right', 20.0, direction='down')
    _assert_k05_volume(sm)


def test_k05_volume_agrees_four_sided_box_corner_cutouts():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('left', 20.0)
    sm.edge_flange('right', 20.0)
    sm.edge_flange('front', 20.0)
    sm.edge_flange('back', 20.0)
    _assert_k05_volume(sm, rel=1e-6)


def test_k05_volume_agrees_right_plus_front_up_up():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0, direction='up')
    sm.edge_flange('front', 20.0, direction='up')
    _assert_k05_volume(sm, rel=1e-6)


def test_k05_volume_agrees_box4_free_end_reliefs():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('left', 20.0)
    sm.edge_flange('right', 20.0)
    sm.edge_flange('front', 20.0)
    sm.edge_flange('back', 20.0)
    # Every corner is shared, so no free-end relief is allowed on box4.
    for edge in ('left', 'right', 'front', 'back'):
        with pytest.raises(
            ValueError,
            match=(
                r'^bend relief at a corner shared with another flange is not '
                r'supported; the corner is already filled$'
            ),
        ):
            sm.bend_relief(edge, width=2.0, depth=3.0, position='both')
    assert sm._reliefs == []
    _assert_k05_volume(sm, rel=1e-6)


def test_k05_volume_agrees_right_front_free_end_relief():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0)
    sm.edge_flange('front', 20.0)
    sm.bend_relief('right', width=2.0, depth=3.0, position='end')
    _assert_k05_volume(sm, rel=1e-6)


def test_k05_volume_agrees_right_plus_front_up_down():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0, direction='up')
    sm.edge_flange('front', 20.0, direction='down')
    _assert_k05_volume(sm, rel=1e-6)


@pytest.mark.parametrize('edge', ['left', 'right', 'front', 'back'])
def test_k05_volume_agrees_each_relief_edge(edge):
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0).edge_flange(
        edge, 20.0, relief=('rectangular', 2.0, 3.0)
    )
    _assert_k05_volume(sm)


def test_k05_volume_agrees_closed_hem():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0).hem('right', 10.0, hem_type='closed')
    _assert_k05_volume(sm)


@pytest.mark.parametrize('hem_len', [2.5, 5.0, 10.0])
def test_k05_volume_agrees_teardrop_hem(hem_len):
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.5)
    sm.base_flange(100.0, 50.0).hem('right', hem_len, hem_type='teardrop')
    _assert_k05_volume(sm, rel=1e-6)


def test_teardrop_3d_bbox_does_not_grow_past_width():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).hem('right', 10.0, hem_type='teardrop')
    solid = sm.build_solid()
    assert BRepCheck_Analyzer(solid).IsValid()
    x0, y0, z0, x1, y1, z1 = _occ_bbox(solid)
    assert x1 <= 100.0 + 1e-6
