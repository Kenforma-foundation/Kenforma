"""Tests for modular OCC boolean dispatcher with healing fallback & volume guard."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.export._step.eval_booleans import (
    BooleanEvalConfig,
    BooleanEvalError,
    eval_boolean_chain,
    eval_boolean_op,
    normalize_boolean_op,
)


def test_boolean_config_normalization_and_zero_occ_import() -> None:
    assert normalize_boolean_op("union") == "fuse"
    assert normalize_boolean_op("difference") == "cut"
    assert normalize_boolean_op("intersection") == "common"
    with pytest.raises(ValueError):
        normalize_boolean_op("xor_invalid")
    with pytest.raises(ValueError):
        BooleanEvalConfig(min_volume_mm3=-1.0).validate()

    code = (
        "import sys; import kenforma.export._step.eval_booleans as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert m.normalize_boolean_op('union') == 'fuse'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_eval_boolean_ops_volume_guard_and_noop_warning() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    box_a = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 20.0, 20.0).Shape()
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 0.0, 0.0), 20.0, 20.0, 20.0).Shape()
    box_far = BRepPrimAPI_MakeBox(gp_Pnt(100.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()

    fused = eval_boolean_op("union", box_a, box_b, feature_name="FuseAB")
    assert fused.is_valid is True
    assert fused.volume_after_mm3 == pytest.approx(12_000.0, rel=1e-3)
    assert '"is_valid": true' in json.dumps(fused.to_dict())

    cut_noop = eval_boolean_op("cut", box_a, box_far, feature_name="NoopCut")
    assert cut_noop.is_valid is True
    assert len(cut_noop.warnings) == 1
    assert "removed no material" in cut_noop.warnings[0]

    with pytest.raises(BooleanEvalError, match="no solid volume"):
        eval_boolean_op("intersection", box_a, box_far, feature_name="EmptyCommon")

    final_shape, hist = eval_boolean_chain(
        box_a,
        [("AddB", "union", box_b), ("CutCorner", "cut", BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 5.0, 5.0, 20.0).Shape())],
    )
    assert final_shape is not None
    assert len(hist) == 2
    assert hist[-1].volume_after_mm3 == pytest.approx(11_500.0, rel=1e-3)
