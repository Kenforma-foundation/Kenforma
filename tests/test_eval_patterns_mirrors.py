"""Tests for modular OCC pattern & mirror evaluators."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.export._step.eval_patterns_mirrors import (
    eval_circular_pattern_occ,
    eval_linear_pattern_occ,
    eval_mirror_body_occ,
    eval_table_pattern_occ,
    plan_circular_pattern_angles,
    plan_fill_pattern_points,
    plan_linear_pattern_offsets,
)


def test_pattern_planners_and_zero_occ_import() -> None:
    offs, skip = plan_linear_pattern_offsets(3, 20.0, count_y=2, pitch_y_mm=15.0, skip_indices=(2,))
    assert len(offs) == 5 and skip == 1

    angs, skip_c = plan_circular_pattern_angles(6, total_angle_deg=360.0, skip_indices=(3,))
    assert len(angs) == 5 and skip_c == 1

    fill = plan_fill_pattern_points(100.0, 60.0, 25.0, 20.0, margin_mm=10.0, staggered=True)
    assert len(fill) >= 6

    code = (
        "import sys; import kenforma.export._step.eval_patterns_mirrors as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'eval_mirror_body_occ')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_linear_circular_table_and_mirror() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    seed = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 0.0, 0.0), 5.0, 5.0, 5.0).Shape()

    lin = eval_linear_pattern_occ(seed, 3, 10.0, skip_indices=(1,), fuse=False)
    assert lin.is_valid and lin.instance_count == 2 and lin.skipped_count == 1
    assert lin.volume_mm3 == pytest.approx(250.0, rel=1e-3)
    assert '"op_kind": "pattern_linear"' in json.dumps(lin.to_dict())

    circ = eval_circular_pattern_occ(seed, 4, fuse=False)
    assert circ.is_valid and circ.instance_count == 4
    assert circ.volume_mm3 == pytest.approx(500.0, rel=1e-3)

    tbl = eval_table_pattern_occ(seed, [(0.0, 0.0, 0.0), (0.0, 20.0, 0.0)])
    assert tbl.is_valid and tbl.volume_mm3 == pytest.approx(250.0, rel=1e-3)

    # Touching mirror across x=0 merges into one 20x10x10 solid
    touch_box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
    mir = eval_mirror_body_occ(touch_box, plane_origin_mm=(0.0, 0.0, 0.0), plane_normal=(1.0, 0.0, 0.0), merge_with_original=True)
    assert mir.is_valid and mir.volume_mm3 == pytest.approx(2000.0, rel=1e-3)
