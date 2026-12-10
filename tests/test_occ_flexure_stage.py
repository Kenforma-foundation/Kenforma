"""Tests for OCC Monolithic Compliant Flexure Hinge & Nanopositioning Stage Builder."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.assembly.occ_flexure_stage import (
    FlexureStageSpec,
    analyze_flexure_stage,
    build_flexure_stage_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_flexure_stage must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.assembly.occ_flexure_stage as fs; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_flexure_stiffness_paros_weisbord_stress_and_resonance() -> None:
    """Parallel leaf stiffness, Paros-Weisbord k_theta, parasitic shift, stress & f_n match formulas."""
    spec = FlexureStageSpec()
    res = analyze_flexure_stage(spec)

    e_mpa = 71_700.0
    exp_kx = 4.0 * (e_mpa * 16.0 * (1.0 ** 3)) / (22.0 ** 3)
    exp_k_theta_nm = ((2.0 * e_mpa * 16.0 * (0.8 ** 2.5)) / (9.0 * math.pi * math.sqrt(4.0))) * 1e-3
    exp_sigma = (3.0 * e_mpa * 1.0 * 0.20) / (22.0 ** 2)
    exp_parasitic_um = (3.0 * (0.20 ** 2)) / (5.0 * 22.0) * 1000.0

    assert res.translational_stiffness_n_per_mm == pytest.approx(exp_kx, rel=1e-12)
    assert res.paros_weisbord_k_theta_nm_per_rad == pytest.approx(exp_k_theta_nm, rel=1e-12)
    assert res.max_bending_stress_mpa == pytest.approx(exp_sigma, rel=1e-12)
    assert res.parasitic_shift_um == pytest.approx(exp_parasitic_um, rel=1e-12)
    assert res.actuation_force_n == pytest.approx(exp_kx * 0.20, rel=1e-12)
    assert res.static_yield_sf > 5.0
    assert res.fatigue_endurance_sf > 1.5
    assert res.first_resonant_freq_hz > 100.0
    assert res.passes_design is True

    # Doubling leaf thickness scales k_x by exactly 8x
    thick = analyze_flexure_stage(FlexureStageSpec(leaf_thickness=2.0 * mm))
    assert thick.translational_stiffness_n_per_mm == pytest.approx(8.0 * exp_kx, rel=1e-12)

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["passes_design"] is True


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch specs match mm identically; invalid geometry raises TypeError/ValueError."""
    r_mm = analyze_flexure_stage(
        FlexureStageSpec(
            stage_length=101.6 * mm,
            stage_width=76.2 * mm,
            stage_thickness=12.7 * mm,
            shuttle_length=25.4 * mm,
            shuttle_width=38.1 * mm,
            leaf_length=25.4 * mm,
            leaf_thickness=1.27 * mm,
            clearance_gap=6.35 * mm,
            target_stroke=0.254 * mm,
        )
    )
    r_in = analyze_flexure_stage(
        FlexureStageSpec(
            stage_length=4.0 * inch,
            stage_width=3.0 * inch,
            stage_thickness=0.5 * inch,
            shuttle_length=1.0 * inch,
            shuttle_width=1.5 * inch,
            leaf_length=1.0 * inch,
            leaf_thickness=0.05 * inch,
            clearance_gap=0.25 * inch,
            target_stroke=0.01 * inch,
        )
    )
    assert r_in.translational_stiffness_n_per_mm == pytest.approx(r_mm.translational_stiffness_n_per_mm, rel=1e-9)
    assert r_in.analytical_solid_volume_mm3 == pytest.approx(r_mm.analytical_solid_volume_mm3, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_flexure_stage(FlexureStageSpec(leaf_length=22.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="stage_length"):
        analyze_flexure_stage(FlexureStageSpec(stage_length=60.0 * mm))
    with pytest.raises(ValueError, match="stage_width"):
        analyze_flexure_stage(FlexureStageSpec(stage_width=45.0 * mm))
    with pytest.raises(ValueError, match="shuttle_width"):
        analyze_flexure_stage(FlexureStageSpec(shuttle_width=3.0 * mm))


@pytest.mark.occ
def test_occ_flexure_stage_validity_volume_bbox_and_step(tmp_path: Path) -> None:
    """Monolithic flexure stage solid with 4 wire-EDM pockets is valid & matches exact volume."""
    spec = FlexureStageSpec()
    step_file = tmp_path / "flexure_stage.step"
    res = build_flexure_stage_occ(spec, step_out=step_file)

    assert res.valid is True
    assert res.cutout_count == 4
    assert res.solid_volume_mm3 == pytest.approx(res.analysis.analytical_solid_volume_mm3, rel=1e-4)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmax - xmin == pytest.approx(104.0, abs=0.1)
    assert ymax - ymin == pytest.approx(80.0, abs=0.1)
    assert zmin == pytest.approx(0.0, abs=0.1)
    assert zmax == pytest.approx(16.0, abs=0.1)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["cutout_count"] == 4
