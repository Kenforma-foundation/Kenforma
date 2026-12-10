"""Tests for 3D structural weldment frame, cut-list BOM & OCC compound (Sprint 113 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.weldment_structural_3d import (
    WeldmentFrameSpec,
    analyze_weldment_frame,
    build_weldment_frame_brep,
    export_weldment_step,
)
from kenforma.units import mm


def test_weldment_frame_cutlist_and_mass() -> None:
    spec = WeldmentFrameSpec(
        frame_length=800.0 * mm,
        frame_width=500.0 * mm,
        frame_height=600.0 * mm,
        profile_name='HSS_50x50x4',
        joint_treatment='miter_45',
        include_gussets=True,
        include_end_caps=True,
    )
    rep = analyze_weldment_frame(spec)
    assert rep.n_structural_members == 10
    assert rep.n_gussets == 4
    assert rep.n_end_caps == 4
    assert len(rep.cut_list) == 5
    assert rep.total_steel_length_m > 5.5
    assert rep.total_mass_kg > 30.0


@pytest.mark.occ
def test_weldment_frame_occ_compound_and_step(tmp_path: Path) -> None:
    res = build_weldment_frame_brep(WeldmentFrameSpec())
    assert res.is_valid is True
    # 10 hollow tubes + 4 end-caps + 4 corner gussets = 18 solids
    assert res.n_solids == 18
    assert res.total_mass_kg > 30.0

    step_file = export_weldment_step(res, tmp_path / 'weldment_frame.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 15_000


def test_weldment_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.weldment_structural_3d import WeldmentFrameSpec, analyze_weldment_frame\n'
        'r = analyze_weldment_frame(WeldmentFrameSpec())\n'
        'assert r.n_structural_members == 10\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
