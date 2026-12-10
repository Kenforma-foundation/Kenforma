"""Tests for bidirectional patterns with skip_instances & vary_sketch (Sprint 103 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.pattern_vary_sketch import (
    CircularPatternVarySpec,
    LinearPatternVarySpec,
    build_vary_pattern_brep,
    evaluate_circular_vary_pattern,
    evaluate_linear_vary_pattern,
    export_vary_pattern_step,
)
from kenforma.units import mm


def test_linear_and_circular_vary_sketch_patterns() -> None:
    lin = evaluate_linear_vary_pattern(
        LinearPatternVarySpec(
            count_dir1=3,
            count_dir2=2,
            bidirectional_dir1=True,
            base_radius=4.0 * mm,
            vary_radius_dir1=1.0 * mm,
            skip_indices=((0, 1), (2, 0)),
        )
    )
    # Bidirectional count_dir1=3 -> i in [-2, -1, 0, 1, 2] (5) x 2 = 10 slots, 2 skipped -> 8 active
    assert lin.total_slots == 10
    assert lin.skipped_count == 2
    assert lin.active_count == 8
    assert lin.min_radius_mm == pytest.approx(4.0)
    assert lin.max_radius_mm == pytest.approx(6.0)

    circ = evaluate_circular_vary_pattern(
        CircularPatternVarySpec(
            count_ccw=4,
            count_cw=2,
            base_radius=3.0 * mm,
            vary_radius_per_step=0.5 * mm,
            skip_indices=(-1,),
        )
    )
    assert circ.total_slots == 6
    assert circ.active_count == 5
    assert circ.max_radius_mm == pytest.approx(4.5)


@pytest.mark.occ
def test_vary_pattern_occ_cut_and_step(tmp_path: Path) -> None:
    rep = evaluate_linear_vary_pattern(
        LinearPatternVarySpec(
            origin_xy_mm=(20.0, 20.0),
            count_dir1=3,
            spacing_dir1=25.0 * mm,
            count_dir2=2,
            spacing_dir2=25.0 * mm,
            base_radius=3.5 * mm,
            base_depth=10.0 * mm,
            vary_radius_dir1=0.75 * mm,
            skip_indices=((1, 0),),
        )
    )
    res = build_vary_pattern_brep((100.0, 70.0, 10.0), rep.instances, operation='cut')
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.active_instances == 5
    assert res.volume_delta_mm3 < -2000.0

    step_file = export_vary_pattern_step(res, tmp_path / 'vary_pattern.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 5_000


def test_vary_pattern_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.pattern_vary_sketch import LinearPatternVarySpec, evaluate_linear_vary_pattern\n'
        'r = evaluate_linear_vary_pattern(LinearPatternVarySpec())\n'
        'assert r.active_count == 8\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
