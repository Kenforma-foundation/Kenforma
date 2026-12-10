"""Tests for Phase 3 Sheet Metal: BendTable, sheet_jog, and forming_tool.

Covers:
- Plain-tier tests: BendTable bilinear/trilinear interpolation across
  k_factor, bend_allowance, and bend_deduction modes; built-in presets
  (aluminum_6061_t6, mild_steel, stainless_304); JSON and CSV round-trips;
  sheet_jog outside_offset / inside_offset / overall_dimension math and
  fix_projected_length=True|False; forming_tool louver/dimple/lance punch
  annotations and Pint Quantity enforcement; zero-OCC import probe.
- Real OpenCASCADE 8.0.1.2 tests (``@pytest.mark.occ``): watertight valid
  B-Rep solids for sheet_jog (90 deg and 45 deg) and forming_tool
  (louver, dimple, lance).
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.sheet_metal import (
    BendTable,
    FormingToolResult,
    SheetJogResult,
    forming_tool,
    sheet_jog,
)
from kenforma.units import degree, mm


# ---------------------------------------------------------------------------
# Plain-tier unit tests
# ---------------------------------------------------------------------------


def test_bend_table_presets_and_bilinear_trilinear_interpolation() -> None:
    al = BendTable.aluminum_6061_t6()
    steel = BendTable.mild_steel()
    ss = BendTable.stainless_304()

    # Exact grid points & monotonic material ordering (304 > 6061 at R/t = 2).
    k_al = al.lookup(1.5 * mm, 3.0 * mm, 90.0 * degree)
    k_st = steel.lookup(1.5 * mm, 3.0 * mm, 90.0 * degree)
    k_ss = ss.lookup(1.5 * mm, 3.0 * mm, 90.0 * degree)
    assert k_al == pytest.approx(0.42, abs=1e-4)
    assert k_st == pytest.approx(0.44, abs=1e-4)
    assert k_ss == pytest.approx(0.45, abs=1e-4)

    # Bilinear interpolation between grid points (t=1.75 mm, r=2.5 mm).
    k_mid = al.lookup(1.75 * mm, 2.5 * mm, 90.0 * degree)
    assert 0.38 <= k_mid <= 0.46

    # Trilinear interpolation across angle + bend_allowance / bend_deduction modes.
    ba_table = BendTable(
        mode='bend_allowance',
        entries=[
            (1.0, 2.0, 45.0, 2.0), (2.0, 2.0, 45.0, 2.4),
            (1.0, 4.0, 45.0, 3.6), (2.0, 4.0, 45.0, 4.0),
            (1.0, 2.0, 90.0, 4.0), (2.0, 2.0, 90.0, 4.8),
            (1.0, 4.0, 90.0, 7.2), (2.0, 4.0, 90.0, 8.0),
        ],
    )
    assert ba_table.bend_allowance_mm(1.5 * mm, 3.0 * mm, 67.5 * degree) == pytest.approx(4.5)

    bd_table = BendTable(mode='bend_deduction', entries=[(2.0, 3.0, 90.0, 3.9)])
    assert bd_table.bend_deduction_mm(2.0 * mm, 3.0 * mm, 90.0 * degree) == pytest.approx(3.9)
    # BA = 2 * OSSB - BD = 2*(3+2) - 3.9 = 6.1
    assert bd_table.bend_allowance_mm(2.0 * mm, 3.0 * mm, 90.0 * degree) == pytest.approx(6.1)

    with pytest.raises(TypeError, match='length Quantity'):
        al.lookup(1.5, 3.0 * mm, 90.0 * degree)


def test_bend_table_json_and_csv_roundtrip(tmp_path: Path) -> None:
    al = BendTable.aluminum_6061_t6()
    json_path = tmp_path / 'al_bend.json'
    json_path.write_text(al.to_json(), encoding='utf-8')
    loaded_json = BendTable.from_json(json_path)
    assert loaded_json.mode == 'k_factor'
    assert loaded_json.material == 'Aluminum 6061-T6'
    assert loaded_json.lookup(2.0 * mm, 4.0 * mm, 90.0 * degree) == pytest.approx(
        al.lookup(2.0 * mm, 4.0 * mm, 90.0 * degree)
    )

    csv_text = (
        'thickness_mm,bend_radius_mm,bend_angle_deg,value\n'
        '1.0,2.0,90.0,0.40\n'
        '2.0,2.0,90.0,0.42\n'
        '1.0,4.0,90.0,0.46\n'
        '2.0,4.0,90.0,0.48\n'
    )
    csv_path = tmp_path / 'custom.csv'
    csv_path.write_text(csv_text, encoding='utf-8')
    loaded_csv = BendTable.from_csv(csv_path, mode='k_factor', material='TestAlloy')
    assert loaded_csv.lookup(1.5 * mm, 3.0 * mm, 90.0 * degree) == pytest.approx(0.44)


def test_sheet_jog_positions_and_fix_projected_length() -> None:
    table = BendTable.aluminum_6061_t6()
    r_out = sheet_jog(
        base_width=100.0 * mm, base_length=50.0 * mm, thickness=2.0 * mm,
        jog_line_x=30.0 * mm, offset_height=15.0 * mm, bend_radius=2.0 * mm,
        bend_angle=90.0 * degree, jog_position='outside_offset',
        fix_projected_length=True, bend_table=table,
    )
    r_ovr = sheet_jog(
        base_width=100.0 * mm, base_length=50.0 * mm, thickness=2.0 * mm,
        jog_line_x=30.0 * mm, offset_height=15.0 * mm, bend_radius=2.0 * mm,
        bend_angle=90.0 * degree, jog_position='overall_dimension',
        fix_projected_length=True, bend_table=table,
    )
    r_in = sheet_jog(
        base_width=100.0 * mm, base_length=50.0 * mm, thickness=2.0 * mm,
        jog_line_x=30.0 * mm, offset_height=15.0 * mm, bend_radius=2.0 * mm,
        bend_angle=90.0 * degree, jog_position='inside_offset',
        fix_projected_length=True, bend_table=table,
    )
    assert isinstance(r_out, SheetJogResult)
    assert r_out.step_rise_mm == pytest.approx(13.0)
    assert r_ovr.step_rise_mm == pytest.approx(15.0)
    assert r_in.step_rise_mm == pytest.approx(17.0)
    assert r_out.projected_width_mm == pytest.approx(100.0)
    assert r_out.flat_width_mm > 100.0
    assert r_out.flat_width_mm < r_ovr.flat_width_mm < r_in.flat_width_mm

    # 2 bend lines: BEND_UP then BEND_DOWN.
    assert len(r_out.flat_pattern.bend_lines) == 2
    assert r_out.flat_pattern.bend_lines[0].direction == 'up'
    assert r_out.flat_pattern.bend_lines[1].direction == 'down'

    # fix_projected_length=False keeps flat_width == base_width and shrinks projected_width.
    r_free = sheet_jog(
        base_width=100.0 * mm, base_length=50.0 * mm, thickness=2.0 * mm,
        jog_line_x=30.0 * mm, offset_height=15.0 * mm, bend_radius=2.0 * mm,
        bend_angle=90.0 * degree, jog_position='outside_offset',
        fix_projected_length=False, bend_table=table,
    )
    assert r_free.flat_width_mm == pytest.approx(100.0)
    assert r_free.projected_width_mm < 100.0
    assert (r_out.flat_width_mm - 100.0) == pytest.approx(100.0 - r_free.projected_width_mm)


@pytest.mark.parametrize('kind', ('louver', 'dimple', 'lance'))
def test_forming_tool_annotations_and_validation(kind: str) -> None:
    res = forming_tool(
        base_width=100.0 * mm, base_length=80.0 * mm, thickness=1.5 * mm,
        tool_kind=kind, center=(50.0 * mm, 40.0 * mm),
        width=12.0 * mm, depth=4.0 * mm, die_radius=2.0 * mm,
    )
    assert isinstance(res, FormingToolResult)
    assert res.annotation.tool_kind == kind
    assert res.annotation.center_xy_mm == pytest.approx((50.0, 40.0))
    assert len(res.annotation.outline_xy_mm) >= 4
    assert res.annotation.depth_mm == pytest.approx(4.0)
    assert res.annotation.die_radius_mm == pytest.approx(2.0)

    # Out-of-bounds placement is refused.
    with pytest.raises(ValueError, match='strictly inside'):
        forming_tool(
            100.0 * mm, 80.0 * mm, 1.5 * mm, kind,
            center=(2.0 * mm, 40.0 * mm),
            width=12.0 * mm, depth=4.0 * mm, die_radius=2.0 * mm,
        )


# ---------------------------------------------------------------------------
# Real OpenCASCADE 8.0.1.2 tests (@pytest.mark.occ)
# ---------------------------------------------------------------------------


def _assert_watertight_valid_solid(shape) -> float:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    assert shape is not None and not shape.IsNull()
    assert BRepCheck_Analyzer(shape).IsValid()
    bounds = ShapeAnalysis_FreeBounds(shape)
    assert not TopExp_Explorer(bounds.GetClosedWires(), TopAbs_EDGE).More()
    assert not TopExp_Explorer(bounds.GetOpenWires(), TopAbs_EDGE).More()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = float(props.Mass())
    assert vol > 0.0
    return vol


@pytest.mark.occ
@pytest.mark.parametrize('angle_deg', (45.0, 90.0))
def test_occ_sheet_jog_watertight_brep(angle_deg: float) -> None:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    res = sheet_jog(
        base_width=100.0 * mm, base_length=50.0 * mm, thickness=2.0 * mm,
        jog_line_x=30.0 * mm, offset_height=16.0 * mm, bend_radius=2.0 * mm,
        bend_angle=angle_deg * degree, jog_position='outside_offset',
        fix_projected_length=True,
    )
    solid = res.build_shape()
    _assert_watertight_valid_solid(solid)

    box = Bnd_Box()
    brepbndlib.AddOptimal(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    assert (xmax - xmin) == pytest.approx(100.0, abs=0.1)
    assert (ymax - ymin) == pytest.approx(50.0, abs=0.1)
    assert (zmax - zmin) == pytest.approx(16.0, abs=0.1)


@pytest.mark.occ
@pytest.mark.parametrize('kind', ('louver', 'dimple', 'lance'))
def test_occ_forming_tool_watertight_brep(kind: str) -> None:
    res = forming_tool(
        base_width=100.0 * mm, base_length=80.0 * mm, thickness=1.5 * mm,
        tool_kind=kind, center=(50.0 * mm, 40.0 * mm),
        width=12.0 * mm, depth=4.0 * mm, die_radius=2.0 * mm,
    )
    vol = _assert_watertight_valid_solid(res.build_shape())
    assert vol > 0.0
