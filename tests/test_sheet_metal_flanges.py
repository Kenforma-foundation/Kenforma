"""Tests for sheet-metal edge_flange, miter_flange, and flat-pattern DXF R12 export.

Covers:
- Plain-tier unit tests (no OCC or ezdxf required): K-factor bend allowance /
  deduction / setback math, SolidWorks/NX flange positions (material_inside,
  material_outside, bend_outside), Pint Quantity validation, chained multi-edge
  miter_flange corner reliefs, and deterministic DXF R12 output with
  OUTER_CONTOUR, BEND_UP, and BEND_DOWN layers + bend annotations.
- Real OpenCASCADE 8.0.1.2 tests (``@pytest.mark.occ``): watertight B-Rep
  validity, zero free boundary edges, positive volume, and exact outer envelope
  offsets across all three flange positions and multi-edge miter flanges.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.sheet_metal import (
    BendLine,
    EdgeFlangeResult,
    FlatPattern,
    MiterFlangeResult,
    SheetMetalPart,
    edge_flange,
    export_flat_pattern_dxf,
    miter_flange,
)
from kenforma.units import degree, mm


# ---------------------------------------------------------------------------
# Plain-tier unit tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    'position, expected_offset',
    [
        ('material_inside', 0.0),
        ('material_outside', 2.0),
        ('bend_outside', 5.0),  # R=3 + t=2 at 90 deg -> OSSB = 5.0 mm
    ],
)
def test_edge_flange_positions_and_k_factor_math(
    position: str, expected_offset: float
) -> None:
    res = edge_flange(
        base_width=100.0 * mm,
        base_length=60.0 * mm,
        thickness=2.0 * mm,
        bend_radius=3.0 * mm,
        edge='right',
        flange_length=25.0 * mm,
        bend_angle=90.0 * degree,
        flange_position=position,
        k_factor=0.44,
    )
    assert isinstance(res, EdgeFlangeResult)
    expected_ba = math.radians(90.0) * (3.0 + 0.44 * 2.0)
    expected_ossb = (3.0 + 2.0) * math.tan(math.radians(45.0))
    expected_bd = 2.0 * expected_ossb - expected_ba

    assert res.bend_allowance_mm == pytest.approx(expected_ba, rel=1e-9)
    assert res.outside_setback_mm == pytest.approx(expected_ossb, rel=1e-9)
    assert res.bend_deduction_mm == pytest.approx(expected_bd, rel=1e-9)
    assert res.position_offset_mm == pytest.approx(expected_offset, rel=1e-9)

    # Developed flat width = (base_width + offset) + flange_length - BD
    expected_flat_w = (100.0 + expected_offset) + 25.0 - expected_bd
    assert res.flat_pattern.width == pytest.approx(expected_flat_w, rel=1e-6)
    assert res.flat_pattern.height == pytest.approx(60.0, rel=1e-6)
    assert len(res.flat_pattern.bend_lines) == 1
    assert res.flat_pattern.bend_lines[0].direction == 'up'


def test_edge_flange_non_90_angle_and_pint_validation() -> None:
    res = edge_flange(
        base_width=80.0 * mm,
        base_length=50.0 * mm,
        thickness=1.5 * mm,
        bend_radius=2.0 * mm,
        edge='front',
        flange_length=20.0 * mm,
        bend_angle=45.0 * degree,
        direction='down',
        flange_position='bend_outside',
        k_factor=0.40,
    )
    expected_ossb = (2.0 + 1.5) * math.tan(math.radians(22.5))
    assert res.outside_setback_mm == pytest.approx(expected_ossb, rel=1e-9)
    assert res.position_offset_mm == pytest.approx(expected_ossb, rel=1e-9)
    assert res.flat_pattern.bend_lines[0].direction == 'down'
    assert res.flat_pattern.bend_lines[0].angle_deg == pytest.approx(45.0)

    # Bare numbers must be refused with TypeError.
    with pytest.raises(TypeError, match='length Quantity'):
        edge_flange(100.0, 50.0 * mm, 1.5 * mm, 2.0 * mm, 'right', 20.0 * mm, 90.0 * degree)
    with pytest.raises(TypeError, match='angle Quantity'):
        edge_flange(100.0 * mm, 50.0 * mm, 1.5 * mm, 2.0 * mm, 'right', 20.0 * mm, 90.0)
    with pytest.raises(ValueError, match='flange_position'):
        edge_flange(
            100.0 * mm, 50.0 * mm, 1.5 * mm, 2.0 * mm,
            'right', 20.0 * mm, 90.0 * degree,
            flange_position='invalid_pos',
        )
    with pytest.raises(ValueError, match='edge'):
        edge_flange(
            100.0 * mm, 50.0 * mm, 1.5 * mm, 2.0 * mm,
            'diagonal', 20.0 * mm, 90.0 * degree,
        )


def test_miter_flange_chained_edges_and_corner_relief() -> None:
    res_u = miter_flange(
        base_width=100.0 * mm,
        base_length=80.0 * mm,
        thickness=2.0 * mm,
        bend_radius=2.0 * mm,
        edges=('front', 'right', 'back'),
        flange_length=20.0 * mm,
        bend_angle=90.0 * degree,
        miter_gap=1.0 * mm,
    )
    assert isinstance(res_u, MiterFlangeResult)
    assert len(res_u.miter_corners) == 2
    assert len(res_u.flat_pattern.bend_lines) == 3
    assert all(c.miter_angle_deg == pytest.approx(45.0) for c in res_u.miter_corners)
    assert all(c.gap_mm == pytest.approx(1.0) for c in res_u.miter_corners)

    # 4-edge box miter has 4 shared corners.
    res_box = miter_flange(
        base_width=100.0 * mm,
        base_length=80.0 * mm,
        thickness=2.0 * mm,
        bend_radius=2.0 * mm,
        edges=('front', 'right', 'back', 'left'),
        flange_length=20.0 * mm,
        bend_angle=90.0 * degree,
    )
    assert len(res_box.miter_corners) == 4
    assert len(res_box.flat_pattern.bend_lines) == 4
    # Corner miter bevels add vertices compared to un-beveled flat unfold.
    raw_flat = res_box.part.unfold()
    assert len(res_box.flat_pattern.outer_contour) > len(raw_flat.outer_contour)

    # Non-adjacent edges must be refused.
    with pytest.raises(ValueError, match='not adjacent'):
        miter_flange(
            100.0 * mm, 80.0 * mm, 2.0 * mm, 2.0 * mm,
            edges=('front', 'back'),
            flange_length=20.0 * mm,
            bend_angle=90.0 * degree,
        )


def test_export_flat_pattern_dxf_layers_annotations_and_determinism(
    tmp_path: Path,
) -> None:
    part = SheetMetalPart(thickness=1.5, bend_radius=2.0, k_factor=0.44)
    part.base_flange(100.0, 60.0)
    part.edge_flange('right', length=20.0, angle_deg=90.0, direction='up')
    part.edge_flange('left', length=20.0, angle_deg=90.0, direction='down')
    flat = part.unfold()

    dxf_path = tmp_path / 'bracket_flat.dxf'
    payload1 = export_flat_pattern_dxf(flat, dxf_path)
    payload2 = export_flat_pattern_dxf(flat)

    assert payload1 == payload2
    assert dxf_path.read_text(encoding='utf-8') == payload1
    assert 'AC1009' in payload1
    assert 'OUTER_CONTOUR' in payload1
    assert 'BEND_UP' in payload1
    assert 'BEND_DOWN' in payload1
    assert 'POLYLINE' in payload1
    assert 'VERTEX' in payload1
    assert 'SEQEND' in payload1
    assert 'UP 90.0 DEG R2.00' in payload1
    assert 'DOWN 90.0 DEG R2.00' in payload1
    assert payload1.rstrip().endswith('EOF')

    # Verify no-annotation mode omits TEXT entities.
    no_text = export_flat_pattern_dxf(flat, include_annotations=False)
    assert '\nTEXT\n' not in no_text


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
def test_occ_edge_flange_positions_watertight_brep() -> None:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    extents: dict[str, float] = {}
    for pos in ('material_inside', 'material_outside', 'bend_outside'):
        res = edge_flange(
            base_width=80.0 * mm,
            base_length=50.0 * mm,
            thickness=2.0 * mm,
            bend_radius=3.0 * mm,
            edge='right',
            flange_length=20.0 * mm,
            bend_angle=90.0 * degree,
            flange_position=pos,
        )
        solid = res.build_shape()
        _assert_watertight_valid_solid(solid)
        box = Bnd_Box()
        brepbndlib.AddOptimal(solid, box)
        xmin, _ymin, _zmin, xmax, _ymax, _zmax = box.Get()
        extents[pos] = xmax - xmin

    assert extents['material_inside'] == pytest.approx(80.0, abs=0.1)
    assert extents['material_outside'] == pytest.approx(82.0, abs=0.1)
    assert extents['bend_outside'] == pytest.approx(85.0, abs=0.1)


@pytest.mark.occ
def test_occ_miter_flange_watertight_brep() -> None:
    res_u = miter_flange(
        base_width=80.0 * mm,
        base_length=60.0 * mm,
        thickness=2.0 * mm,
        bend_radius=2.0 * mm,
        edges=('front', 'right', 'back'),
        flange_length=18.0 * mm,
        bend_angle=90.0 * degree,
        miter_gap=1.0 * mm,
    )
    vol_u = _assert_watertight_valid_solid(res_u.build_shape())
    assert vol_u > 80.0 * 60.0 * 2.0

    res_box = miter_flange(
        base_width=80.0 * mm,
        base_length=60.0 * mm,
        thickness=2.0 * mm,
        bend_radius=2.0 * mm,
        edges=('front', 'right', 'back', 'left'),
        flange_length=18.0 * mm,
        bend_angle=90.0 * degree,
        miter_gap=1.0 * mm,
    )
    vol_box = _assert_watertight_valid_solid(res_box.build_shape())
    assert vol_box > vol_u
