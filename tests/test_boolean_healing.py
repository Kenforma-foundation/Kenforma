"""Tests for B-Rep Boolean Healing, Fuzzy Retry Ladder & Self-Intersection Diagnostics."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.geometry.boolean_healing import (
    BooleanHealConfig,
    DEFAULT_FUZZY_LADDER_MM,
    execute_healed_boolean,
    export_healed_step,
)


def test_config_validation_and_zero_occ_import_hygiene():
    cfg = BooleanHealConfig()
    assert cfg.fuzzy_ladder_mm == DEFAULT_FUZZY_LADDER_MM
    assert cfg.unify_same_domain is True

    with pytest.raises(ValueError, match='fuzzy_ladder_mm'):
        BooleanHealConfig(fuzzy_ladder_mm=())
    with pytest.raises(ValueError, match='fuzzy_ladder_mm'):
        BooleanHealConfig(fuzzy_ladder_mm=(-1e-4,))
    with pytest.raises(ValueError, match='op must be one of'):
        execute_healed_boolean('xor', None, None)

    code = (
        'import sys, kenforma.geometry.boolean_healing; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_healed_coplanar_fuse_unifies_faces_and_exports_step(tmp_path: Path):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # Two adjacent boxes sharing a coplanar face at x=20 mm -> UnifySameDomain merges to 6 faces
    box1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()
    box2 = BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()

    res = execute_healed_boolean('fuse', box1, box2)
    assert res.success is True
    assert res.is_valid is True
    assert res.diagnostics.has_self_intersection is False
    assert res.volume_mm3 == pytest.approx(8000.0, rel=1e-4)
    assert res.unified_faces_after <= res.unified_faces_before
    assert res.unified_faces_after == 6
    assert json.dumps(res.to_dict())

    step_file = export_healed_step(res, tmp_path / 'healed_fuse.step')
    assert 'ISO-10303-21' in step_file.read_text(encoding='utf-8', errors='ignore')


@pytest.mark.occ
def test_healed_cut_and_common_booleans():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    plate = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 40.0, 10.0).Shape()
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 6.0, 14.0).Shape()

    cut_res = execute_healed_boolean('cut', plate, cyl)
    assert cut_res.success is True
    assert cut_res.is_valid is True
    assert cut_res.volume_mm3 < 16000.0

    common_res = execute_healed_boolean('common', plate, cyl)
    assert common_res.success is True
    assert common_res.is_valid is True
    assert common_res.volume_mm3 == pytest.approx(3.14159265 * 36.0 * 10.0, rel=1e-2)
