"""Tests for modular OCC surface & sheet-metal flange/bend evaluator."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.export._step.eval_surfaces_sheet import (
    compute_bend_allowance_mm,
    eval_sheet_flange_bend_occ,
    eval_surface_extrude_occ,
    eval_surface_knit_occ,
    eval_surface_offset_occ,
    eval_surface_revolve_occ,
)


def test_bend_allowance_and_zero_occ_import() -> None:
    ba = compute_bend_allowance_mm(2.0, 3.0, 90.0, k_factor=0.44)
    assert ba == pytest.approx(6.0946897, rel=1e-4)
    with pytest.raises(ValueError):
        compute_bend_allowance_mm(-1.0, 3.0, 90.0)

    code = (
        "import sys; import kenforma.export._step.eval_surfaces_sheet as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'eval_sheet_flange_bend_occ')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_surface_ops_and_sheet_flange_bend() -> None:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    se = eval_surface_extrude_occ([(0.0, 0.0), (20.0, 0.0), (20.0, 10.0)], 15.0)
    assert se.is_valid and se.surface_area_mm2 == pytest.approx(450.0, rel=1e-3)

    sr = eval_surface_revolve_occ([(10.0, 0.0), (10.0, 20.0)], 180.0)
    assert sr.is_valid and sr.surface_area_mm2 > 600.0

    def _quad(pts):
        p = BRepBuilderAPI_MakePolygon()
        for x, y, z in pts:
            p.Add(gp_Pnt(x, y, z))
        p.Close()
        return BRepBuilderAPI_MakeFace(p.Wire(), True).Face()

    f1 = _quad([(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.0, 10.0, 0.0), (0.0, 10.0, 0.0)])
    f2 = _quad([(10.0, 0.0, 0.0), (20.0, 0.0, 0.0), (20.0, 10.0, 0.0), (10.0, 10.0, 0.0)])
    off = eval_surface_offset_occ(f1, 3.0)
    assert off.is_valid and off.surface_area_mm2 == pytest.approx(100.0, rel=1e-3)

    kn = eval_surface_knit_occ([f1, f2])
    assert kn.is_valid and kn.surface_area_mm2 == pytest.approx(200.0, rel=1e-3)

    fl = eval_sheet_flange_bend_occ(60.0, 40.0, 30.0, 2.0, 3.0)
    assert fl.is_valid and fl.volume_mm3 > 6000.0
    assert '"op_kind": "sheet_flange_bend"' in json.dumps(fl.to_dict())
