"""Tests for automated STEP/IGES import healing pipeline & semantic face naming."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.geometry.step_import_healer import (
    StepHealConfig,
    heal_imported_shape,
    import_and_heal_step,
)


def test_step_healer_config_and_zero_occ_import() -> None:
    StepHealConfig().validate()
    with pytest.raises(ValueError):
        StepHealConfig(tolerance_mm=-1e-3).validate()
    with pytest.raises(FileNotFoundError):
        import_and_heal_step("/tmp/nonexistent_kenforma_step_file_xyz.step")

    code = (
        "import sys; import kenforma.geometry.step_import_healer as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'import_and_heal_step')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_import_and_heal_step_roundtrip_and_unify(tmp_path) -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    b1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()
    b2 = BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()
    fused = BRepAlgoAPI_Fuse(b1, b2).Shape()

    step_file = tmp_path / "two_boxes.step"
    writer = STEPControl_Writer()
    writer.Transfer(fused, STEPControl_AsIs)
    writer.Write(str(step_file))

    res = import_and_heal_step(
        step_file,
        config=StepHealConfig(unify_same_domain=True, auto_name_faces=True),
        face_prefix="ImportBox",
    )
    assert res.valid_after is True
    assert res.n_solids == 1
    assert res.n_faces_after == 6
    assert res.volume_mm3 == pytest.approx(8000.0, rel=1e-3)
    assert len(res.semantic_faces) == 6
    assert res.semantic_faces[0].semantic_name.startswith("ImportBox.plane_")
    assert '"valid_after": true' in json.dumps(res.to_dict())

    direct = heal_imported_shape(b1)
    assert direct.valid_after and direct.n_faces_after == 6
