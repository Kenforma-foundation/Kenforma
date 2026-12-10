"""Tests for modular OCC hole wizard, SAE port, O-ring groove & ISO thread evaluator."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.export._step.eval_holes_threads import (
    HoleWizardSpec,
    IsoMetricThreadSpec,
    OringGrooveSpec,
    SaePortSpec,
    eval_hole_wizard_cut_occ,
    eval_iso_thread_solid_occ,
    eval_oring_groove_cut_occ,
    eval_sae_port_cut_occ,
)


def test_hole_thread_specs_and_zero_occ_import() -> None:
    t = IsoMetricThreadSpec(major_diameter_mm=10.0, pitch_mm=1.5, length_mm=25.0)
    t.validate()
    assert t.minor_diameter_mm < t.pitch_diameter_mm < t.major_diameter_mm

    with pytest.raises(ValueError):
        HoleWizardSpec(kind="invalid").validate()
    with pytest.raises(ValueError):
        OringGrooveSpec(groove_id_mm=30.0, groove_od_mm=20.0).validate()

    code = (
        "import sys; import kenforma.export._step.eval_holes_threads as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'eval_sae_port_cut_occ')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_hole_wizard_sae_port_oring_and_thread() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    block = BRepPrimAPI_MakeBox(50.0, 50.0, 25.0).Shape()

    cb = eval_hole_wizard_cut_occ(block, HoleWizardSpec(kind="counterbore", position_xy_mm=(15.0, 15.0), z_top_mm=25.0))
    assert cb.is_valid and cb.removed_volume_mm3 > 500.0
    assert '"op_kind": "hole_counterbore"' in json.dumps(cb.to_dict())

    cs = eval_hole_wizard_cut_occ(block, HoleWizardSpec(kind="countersink", position_xy_mm=(35.0, 15.0), z_top_mm=25.0))
    assert cs.is_valid and cs.removed_volume_mm3 > 500.0

    sae = eval_sae_port_cut_occ(block, SaePortSpec(position_xy_mm=(25.0, 25.0), z_top_mm=25.0))
    assert sae.is_valid and sae.removed_volume_mm3 > 3000.0

    oring = eval_oring_groove_cut_occ(block, OringGrooveSpec(center_xy_mm=(25.0, 25.0), z_top_mm=25.0))
    assert oring.is_valid and oring.removed_volume_mm3 > 300.0

    thr = eval_iso_thread_solid_occ(IsoMetricThreadSpec(10.0, 1.5, 20.0))
    assert thr.is_valid and thr.volume_mm3 > 1000.0
