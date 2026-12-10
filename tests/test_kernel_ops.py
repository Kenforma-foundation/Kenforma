"""Tests for modular typed OCC kernel primitives (kenforma/export/_step/kernel_ops.py)."""

from __future__ import annotations

import pytest

from kenforma.export._step.kernel_ops import (
    has_occ,
    occ_boolean_op,
    occ_fillet_all_edges,
    occ_pipe_sweep,
    occ_shape_metrics,
    occ_tessellate_shape,
    validate_boolean_op,
)


def test_validate_boolean_op_and_inputs() -> None:
    assert validate_boolean_op("FUSE") == "fuse"
    assert validate_boolean_op("cut") == "cut"
    assert validate_boolean_op("common") == "common"
    with pytest.raises(ValueError, match="Unsupported boolean op"):
        validate_boolean_op("xor")
    with pytest.raises(ValueError, match="positive"):
        occ_fillet_all_edges(None, radius_mm=-1.0)
    with pytest.raises(ValueError, match="positive"):
        occ_tessellate_shape(None, linear_deflection=0.0)


@pytest.mark.occ
def test_occ_boolean_fillet_tessellation_and_metrics() -> None:
    assert has_occ() is True
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    box = BRepPrimAPI_MakeBox(40.0, 40.0, 20.0).Shape()
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 24.0).Shape()

    cut_res = occ_boolean_op(box, cyl, op="cut", fuzzy_tol=1e-4)
    assert cut_res.is_valid is True
    expected_vol = 40.0 * 40.0 * 20.0 - 3.141592653589793 * 64.0 * 20.0
    assert cut_res.volume_mm3 == pytest.approx(expected_vol, rel=1e-3)

    filleted = occ_fillet_all_edges(box, radius_mm=2.0)
    f_metrics = occ_shape_metrics(filleted)
    assert f_metrics.is_valid is True
    assert f_metrics.volume_mm3 < 40.0 * 40.0 * 20.0
    assert f_metrics.n_solids == 1

    tess = occ_tessellate_shape(filleted, linear_deflection=0.5, angular_deflection=0.5)
    assert tess.n_faces_meshed > 6
    assert tess.vertices.shape[0] > 0
    assert tess.indices.shape[0] > 0


@pytest.mark.occ
def test_occ_pipe_sweep_primitive() -> None:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 5.0)
    profile = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circ).Edge()).Wire()
    spine = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(0.0, 0.0, 30.0)).Edge()).Wire()

    swept = occ_pipe_sweep(profile, spine, make_solid=True)
    m = occ_shape_metrics(swept)
    assert m.is_valid is True
    assert m.volume_mm3 == pytest.approx(3.141592653589793 * 25.0 * 30.0, rel=1e-2)
