"""Tests for Sprint 8 Track 2 sheet-metal workbench completion.

Plain-tier tests cover Pint Quantity refusals, exact K-factor flat-pattern math,
bend position modes, rip corners, gusset geometry, closed-corner types, and
zero-OCC import isolation. ``@pytest.mark.occ`` tests verify watertight 3D B-Rep
solids via ``BRepCheck_Analyzer``, ``ShapeAnalysis_FreeBounds``, and volume.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.sheet_metal import (
    ClosedCornerResult,
    ConvertedSheetMetalResult,
    SheetMetalGussetResult,
    SketchedBendResult,
    closed_corner,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
    convert_to_sheet_metal,
    sheet_metal_gusset,
    sketched_bend,
)
from kenforma.units import degree, mm


def _assert_valid_watertight_solid(shape) -> float:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    assert shape is not None and not shape.IsNull()
    assert BRepCheck_Analyzer(shape).IsValid()

    fb = ShapeAnalysis_FreeBounds(shape)
    closed_wires = fb.GetClosedWires()
    open_wires = fb.GetOpenWires()
    free_edges = 0
    for comp in (closed_wires, open_wires):
        exp = TopExp_Explorer(comp, TopAbs_EDGE)
        while exp.More():
            free_edges += 1
            exp.Next()
    assert free_edges == 0, f'Expected watertight solid, found {free_edges} free edges'

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = props.Mass()
    assert vol > 0.0
    return vol


# ---------------------------------------------------------------------------
# Plain-tier tests: zero-OCC import probe
# ---------------------------------------------------------------------------


def test_advanced_ops_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'import kenforma.sheet_metal as sm\n'
        'assert callable(sm.convert_to_sheet_metal)\n'
        'assert callable(sm.sketched_bend)\n'
        'assert callable(sm.sheet_metal_gusset)\n'
        'assert callable(sm.closed_corner)\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------------------
# Plain-tier tests: convert_to_sheet_metal
# ---------------------------------------------------------------------------


def test_convert_to_sheet_metal_enclosure_math_and_rips():
    res = convert_to_sheet_metal(
        100.0 * mm,
        80.0 * mm,
        30.0 * mm,
        2.0 * mm,
        bend_radius=3.0 * mm,
        k_factor=0.44,
        open_face='top',
    )
    assert isinstance(res, ConvertedSheetMetalResult)
    assert res.open_face == 'top'
    assert len(res.rip_corners) == 4
    assert res.rip_gap_mm == pytest.approx(1.0)
    assert len(res.flat_pattern.bend_lines) == 4
    assert res.bend_allowance_mm == pytest.approx(compute_bend_allowance(90.0, 3.0, 2.0, 0.44))
    assert res.bend_deduction_mm == pytest.approx(compute_bend_deduction(90.0, 3.0, 2.0, 0.44))
    assert res.outside_setback_mm == pytest.approx(compute_outside_setback(90.0, 3.0, 2.0))


def test_convert_to_sheet_metal_bottom_open_and_custom_rip():
    res = convert_to_sheet_metal(
        120.0 * mm,
        60.0 * mm,
        25.0 * mm,
        1.5 * mm,
        bend_radius=2.0 * mm,
        open_face='bottom',
        rip_gap=0.5 * mm,
    )
    assert res.open_face == 'bottom'
    assert res.rip_gap_mm == pytest.approx(0.5)
    assert all(rc.rip_gap_mm == pytest.approx(0.5) for rc in res.rip_corners)


def test_convert_to_sheet_metal_refusals():
    with pytest.raises(TypeError):
        convert_to_sheet_metal(100.0, 80.0 * mm, 30.0 * mm, 2.0 * mm, bend_radius=3.0 * mm)
    with pytest.raises(TypeError):
        convert_to_sheet_metal(100.0 * mm, 80.0 * mm, 30.0 * mm, 2.0 * mm, bend_radius=3.0)
    with pytest.raises(ValueError):
        convert_to_sheet_metal(
            100.0 * mm, 80.0 * mm, 30.0 * mm, 2.0 * mm, bend_radius=3.0 * mm, open_face='side'
        )
    with pytest.raises(ValueError):
        convert_to_sheet_metal(
            100.0 * mm, 80.0 * mm, 4.0 * mm, 2.0 * mm, bend_radius=3.0 * mm
        )


# ---------------------------------------------------------------------------
# Plain-tier tests: sketched_bend
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('pos', ['bend_centerline', 'material_inside', 'material_outside'])
def test_sketched_bend_positions_conserve_flat_length(pos):
    res = sketched_bend(
        100.0 * mm,
        50.0 * mm,
        2.0 * mm,
        40.0 * mm,
        90.0 * degree,
        bend_radius=3.0 * mm,
        k_factor=0.44,
        bend_position=pos,
    )
    assert isinstance(res, SketchedBendResult)
    assert res.bend_position == pos
    assert len(res.flat_pattern.bend_lines) == 1
    assert res.flat_pattern.width == pytest.approx(100.0)
    assert res.flat_pattern.height == pytest.approx(50.0)
    # Exact flat length conservation: flat_leg_1 + BA + flat_leg_2 == base_width
    assert res.tangent_start_x_mm + res.bend_allowance_mm + res.bent_leg_flat_mm == pytest.approx(100.0)


def test_sketched_bend_position_ordering_and_non_90():
    r_center = sketched_bend(
        100.0 * mm, 40.0 * mm, 2.0 * mm, 50.0 * mm, 90.0 * degree,
        bend_radius=3.0 * mm, bend_position='bend_centerline',
    )
    r_in = sketched_bend(
        100.0 * mm, 40.0 * mm, 2.0 * mm, 50.0 * mm, 90.0 * degree,
        bend_radius=3.0 * mm, bend_position='material_inside',
    )
    r_out = sketched_bend(
        100.0 * mm, 40.0 * mm, 2.0 * mm, 50.0 * mm, 90.0 * degree,
        bend_radius=3.0 * mm, bend_position='material_outside',
    )
    assert r_in.tangent_start_x_mm < r_center.tangent_start_x_mm < r_out.tangent_start_x_mm
    assert r_out.tangent_start_x_mm - r_in.tangent_start_x_mm == pytest.approx(2.0)

    r_45 = sketched_bend(
        100.0 * mm, 40.0 * mm, 2.0 * mm, 50.0 * mm, 45.0 * degree,
        bend_radius=3.0 * mm,
    )
    assert r_45.bend_allowance_mm == pytest.approx(compute_bend_allowance(45.0, 3.0, 2.0, 0.44))


def test_sketched_bend_refusals():
    with pytest.raises(TypeError):
        sketched_bend(100.0 * mm, 50.0 * mm, 2.0 * mm, 40.0 * mm, 90.0, bend_radius=3.0 * mm)
    with pytest.raises(ValueError):
        sketched_bend(
            100.0 * mm, 50.0 * mm, 2.0 * mm, 40.0 * mm, 90.0 * degree,
            bend_radius=3.0 * mm, bend_position='invalid',
        )
    with pytest.raises(ValueError):
        sketched_bend(
            100.0 * mm, 50.0 * mm, 2.0 * mm, 1.0 * mm, 90.0 * degree,
            bend_radius=3.0 * mm,
        )


# ---------------------------------------------------------------------------
# Plain-tier tests: sheet_metal_gusset & closed_corner
# ---------------------------------------------------------------------------


def test_sheet_metal_gusset_math_and_refusals():
    res = sheet_metal_gusset(
        3.0 * mm,
        2.0 * mm,
        indent_depth=6.0 * mm,
        gusset_width=8.0 * mm,
    )
    assert isinstance(res, SheetMetalGussetResult)
    expected_span = (3.0 + 6.0) * math.sqrt(2.0)
    assert res.leg_span_mm == pytest.approx(expected_span)
    assert res.fillet_radius_mm == pytest.approx(1.0)
    assert res.rib_volume_mm3 == pytest.approx(0.5 * expected_span * expected_span * 8.0)
    assert res.to_dict()['gusset_width_mm'] == pytest.approx(8.0)

    with pytest.raises(TypeError):
        sheet_metal_gusset(3.0, 2.0 * mm, indent_depth=6.0 * mm, gusset_width=8.0 * mm)
    with pytest.raises(ValueError):
        sheet_metal_gusset(3.0 * mm, 2.0 * mm, indent_depth=0.0 * mm, gusset_width=8.0 * mm)


@pytest.mark.parametrize(
    ('ctype', 'exp_a', 'exp_b'),
    [
        ('butt', 1.75, 1.75),
        ('overlap', 2.0, 0.0),
        ('underlap', 0.0, 2.0),
    ],
)
def test_closed_corner_types(ctype, exp_a, exp_b):
    res = closed_corner(25.0 * mm, 2.0 * mm, gap=0.5 * mm, corner_type=ctype)
    assert isinstance(res, ClosedCornerResult)
    assert res.corner_type == ctype
    assert res.flange_a_extension_mm == pytest.approx(exp_a)
    assert res.flange_b_extension_mm == pytest.approx(exp_b)
    assert res.to_dict()['corner_type'] == ctype


def test_closed_corner_refusals():
    with pytest.raises(TypeError):
        closed_corner(25.0 * mm, 2.0, gap=0.5 * mm)
    with pytest.raises(ValueError):
        closed_corner(25.0 * mm, 2.0 * mm, gap=0.5 * mm, corner_type='miter')
    with pytest.raises(ValueError):
        closed_corner(2.0 * mm, 2.0 * mm, gap=0.5 * mm)


# ---------------------------------------------------------------------------
# OCC B-Rep watertight solid tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_convert_to_sheet_metal_watertight():
    res = convert_to_sheet_metal(
        80.0 * mm, 60.0 * mm, 25.0 * mm, 2.0 * mm, bend_radius=3.0 * mm, rip_gap=1.0 * mm
    )
    vol = _assert_valid_watertight_solid(res.build_shape())
    assert vol > 1000.0


@pytest.mark.occ
@pytest.mark.parametrize('angle', [45.0, 90.0])
def test_occ_sketched_bend_watertight(angle):
    res = sketched_bend(
        100.0 * mm, 40.0 * mm, 2.0 * mm, 50.0 * mm, angle * degree, bend_radius=3.0 * mm
    )
    vol = _assert_valid_watertight_solid(res.build_shape())
    # Volume should be close to flat plate volume (100 * 40 * 2 = 8000 mm^3)
    assert 7000.0 < vol < 9000.0


@pytest.mark.occ
def test_occ_sheet_metal_gusset_watertight():
    res = sheet_metal_gusset(3.0 * mm, 2.0 * mm, indent_depth=5.0 * mm, gusset_width=8.0 * mm)
    vol = _assert_valid_watertight_solid(res.build_shape())
    assert vol > res.rib_volume_mm3


@pytest.mark.occ
@pytest.mark.parametrize('ctype', ['butt', 'overlap', 'underlap'])
def test_occ_closed_corner_watertight(ctype):
    res = closed_corner(25.0 * mm, 2.0 * mm, gap=0.5 * mm, corner_type=ctype)
    vol = _assert_valid_watertight_solid(res.build_shape())
    assert vol > 1000.0
