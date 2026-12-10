"""Tests for sheet metal cross-break stiffening creases (Sprint 92 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.sheet_metal.cross_break import (
    CrossBreakSpec,
    analyze_cross_break,
    build_cross_break_brep,
    export_cross_break_step,
)
from kenforma.units import mm


def test_cross_break_analysis() -> None:
    spec = CrossBreakSpec(
        panel_width=300.0 * mm,
        panel_length=400.0 * mm,
        thickness=1.5 * mm,
        break_angle_deg=3.0,
    )
    ana = analyze_cross_break(spec)
    assert ana.diagonal_length_mm == pytest.approx(500.0)
    assert ana.apex_height_mm > 7.0
    assert ana.formed_area_mm2 > ana.flat_area_mm2
    assert ana.stiffness_gain_factor > 10.0
    assert len(ana.bend_lines) == 2
    assert ana.bend_lines[0].length_mm == pytest.approx(500.0)


def test_cross_break_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_cross_break(CrossBreakSpec(thickness=1.5))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='break_angle_deg'):
        analyze_cross_break(CrossBreakSpec(break_angle_deg=35.0))


@pytest.mark.occ
def test_cross_break_brep_and_step(tmp_path: Path) -> None:
    spec = CrossBreakSpec(panel_width=240.0 * mm, panel_length=320.0 * mm, thickness=2.0 * mm, break_angle_deg=4.0)
    res = build_cross_break_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.volume_mm3 == pytest.approx(240.0 * 320.0 * 2.0, rel=0.05)
    assert res.mass_kg > 1.0

    step_file = export_cross_break_step(res, tmp_path / 'cross_break.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 5_000


def test_cross_break_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.cross_break import CrossBreakSpec, analyze_cross_break\n'
        'a = analyze_cross_break(CrossBreakSpec())\n'
        'assert a.stiffness_gain_factor > 5.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
