"""Tests for Issue #94: drawing.BOMRow/BOMTable schema compatibility and sparse_se3 plane_distance/coaxial mates."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, AxisRef, FaceRef
from kenforma.assembly.sparse_se3_solver import (
    MateConstraintSE3,
    SE3Pose,
    _assemble_se3_system,
    _retract_poses,
    so3_exp,
)
from kenforma.drawing import BOMRow as TopLevelBOMRow
from kenforma.drawing import BOMTable, Drawing, DrawingMetadata, Sheet, draw_drawing
from kenforma.drawing.tables import BOMRow as TablesBOMRow
from kenforma.units import UnitSystem, degree, mm

_BLOCK = 'examples/filleted_block.kenforma'


def test_bom_table_accepts_top_level_and_tables_bom_row(tmp_path: Path) -> None:
    top_rows = [
        TopLevelBOMRow(item=1, part_number='CYB-001', description='Chassis Frame', quantity=1, material='6061-T6'),
        TopLevelBOMRow(item=2, part_number='CYB-002', description='Steering Rack', quantity=2, material='4140 Steel'),
    ]
    tbl_top = BOMTable(rows=tuple(top_rows), pos=(20.0, 20.0))
    assert len(tbl_top.rows) == 2
    assert tbl_top.rows[0].item_no == 1
    assert tbl_top.rows[0].part_name == 'Chassis Frame'
    assert tbl_top.rows[0].part_number == 'CYB-001'
    assert tbl_top.rows[1].quantity == 2

    drawing = Drawing(sheet=Sheet.A3(scale='1:5'), metadata=DrawingMetadata(title='Issue 94 BOM'))
    drawing.add_bom_table(tbl_top)
    out_svg = tmp_path / 'bom_top_level.svg'
    res = draw_drawing(drawing, str(out_svg), backend='svg')
    assert res.success, res.errors
    assert not res.errors
    svg = out_svg.read_text(encoding='utf-8')
    assert 'Chassis Frame' in svg
    assert 'Steering Rack' in svg
    assert '4140 Steel' in svg

    tables_rows = (
        TablesBOMRow(item_no=1, part_name='Knuckle', material='7075-T6', quantity=2, unit_mass_g=420.0, part_number='CYB-010'),
    )
    tbl_native = BOMTable(rows=tables_rows, pos=(20.0, 20.0))
    assert tbl_native.rows[0].unit_mass_g == pytest.approx(420.0)
    assert 'Knuckle' in tbl_native.to_svg(20.0, 20.0)


def _build_rack_assembly() -> tuple[Assembly, object, object]:
    asm = Assembly(name='SteeringRackTest', units=UnitSystem('mm', 'degree'))
    housing = asm.insert(_BLOCK, name='SteeringRackHousing')
    housing.set_pose(tx=120.0 * mm, ty=50.0 * mm, tz=200.0 * mm)
    asm.mate_fixed(housing, name='GroundHousing')

    bar = asm.insert(_BLOCK, name='SteeringRackBar')
    bar.set_pose(tx=125.0 * mm, ty=50.0 * mm, tz=205.0 * mm, rx=5.0 * degree)

    asm.mate_concentric(
        AxisRef(housing, 'bore', direction_local=np.array([0.0, 1.0, 0.0]), point_local=np.array([0.0, 0.0, 0.0])),
        AxisRef(bar, 'shaft', direction_local=np.array([0.0, 1.0, 0.0]), point_local=np.array([0.0, 0.0, 0.0])),
        name='RackGuide',
    )
    asm.mate_distance(
        FaceRef(housing, 'stop', normal_local=np.array([0.0, 1.0, 0.0]), point_local=np.array([0.0, -0.44, 0.0])),
        FaceRef(bar, 'shoulder', normal_local=np.array([0.0, 1.0, 0.0]), point_local=np.array([0.0, 0.0, 0.0])),
        distance=0.0 * mm,
        name='RackStroke',
    )
    return asm, housing, bar


def test_sparse_se3_converges_on_rack_stroke_nonzero_point_local() -> None:
    asm_auto, _h_a, bar_auto = _build_rack_assembly()
    res_auto = asm_auto.solve_mates(tol=1e-6, max_iter=150, backend='auto')
    assert res_auto.converged is True

    asm_se3, h_s, bar_se3 = _build_rack_assembly()
    res_se3 = asm_se3.solve_mates(tol=1e-6, max_iter=150, backend='sparse_se3')
    assert res_se3.gradient_backend == 'sparse-se3'
    assert res_se3.converged is True
    assert res_se3.residual < 1e-6

    residuals = asm_se3.mate_residuals()
    assert residuals['RackStroke'] < 1e-6
    assert residuals['RackGuide'] < 1e-6
    # Bar sits at housing_y + (-0.44) = 0.05 - 0.44 = -0.39 m
    np.testing.assert_allclose(bar_se3.transform[:3, 3], h_s.transform[:3, 3] + np.array([0.0, -0.44, 0.0]), atol=1e-5)
    np.testing.assert_allclose(bar_se3.transform[:3, 3], bar_auto.transform[:3, 3], atol=1e-4)


@pytest.mark.parametrize('kind', ['plane_distance', 'coaxial'])
def test_plane_distance_and_coaxial_analytic_jacobians_match_fd(kind: str) -> None:
    poses = [
        SE3Pose(rotation=so3_exp(np.array([0.2, -0.3, 0.1])), translation=np.array([0.3, -0.2, 0.5])),
        SE3Pose(rotation=so3_exp(np.array([-0.15, 0.25, -0.2])), translation=np.array([0.7, 0.1, -0.4])),
    ]
    mate = MateConstraintSE3(
        kind=kind,
        body1=0,
        body2=1,
        p1=(0.1, -0.44, 0.05),
        p2=(-0.05, 0.2, -0.1),
        axis1=(0.0, 1.0, 0.0),
        value=0.12,
    )
    _, rows, cols, vals, m, _ = _assemble_se3_system(poses, [mate])
    jac = np.zeros((m, 12), dtype=np.float64)
    for r, c, v in zip(rows, cols, vals):
        jac[r, c] += v

    eps = 1e-7
    fd = np.zeros_like(jac)
    for j in range(12):
        dxi = np.zeros(12, dtype=np.float64)
        dxi[j] = eps
        rp, *_ = _assemble_se3_system(_retract_poses(poses, dxi), [mate])
        rm, *_ = _assemble_se3_system(_retract_poses(poses, -dxi), [mate])
        fd[:, j] = (rp - rm) / (2.0 * eps)

    np.testing.assert_allclose(jac, fd, atol=1e-6, rtol=1e-5)
