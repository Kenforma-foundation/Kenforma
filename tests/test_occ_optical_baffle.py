"""Tests for OCC Satellite Star-Tracker Optical Baffle & Stray-Light Vane Builder."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.physics.occ_optical_baffle import (
    OpticalBaffleSpec,
    analyze_optical_baffle,
    build_optical_baffle_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_optical_baffle must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.physics.occ_optical_baffle as ob; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_stray_light_exclusion_vanes_and_pst() -> None:
    """Direct sun exclusion, Smith/Breault vane spacing ratio, FOV clearance & PST scaling."""
    spec = OpticalBaffleSpec(
        aperture_diameter=40.0 * mm,
        fov_half_angle_deg=10.0,
        sun_exclusion_angle_deg=35.0,
        baffle_length=140.0 * mm,
        outer_wall_clearance=12.0 * mm,
        surface_reflectivity=0.015,
    )
    res = analyze_optical_baffle(spec)

    exp_l_direct = 40.0 / (math.tan(math.radians(35.0)) - math.tan(math.radians(10.0)))
    assert res.min_direct_exclusion_length_mm == pytest.approx(exp_l_direct, rel=1e-12)
    assert res.blocks_direct_sun is True
    assert res.min_bounces_to_aperture == 2
    assert res.vane_count >= 4
    assert res.pst_estimate < 1e-5
    assert res.pst_log10 < -5.0

    # Consecutive vane axial positions obey exact geometric progression 2*r0 / (2*r0 + c_wall)
    ratio = 40.0 / (40.0 + 12.0)
    for i in range(len(res.vanes) - 1):
        assert res.vanes[i].z_mm / res.vanes[i + 1].z_mm == pytest.approx(ratio, rel=1e-9)
        expected_inner_d = 40.0 + 2.0 * res.vanes[i].z_mm * math.tan(math.radians(10.0))
        assert res.vanes[i].inner_aperture_diameter_mm == pytest.approx(expected_inner_d, rel=1e-9)

    # Darker black coating strictly reduces PST
    darker = analyze_optical_baffle(OpticalBaffleSpec(surface_reflectivity=0.005))
    assert darker.pst_estimate < res.pst_estimate

    # Too-short baffle fails direct sun exclusion
    short = analyze_optical_baffle(OpticalBaffleSpec(baffle_length=50.0 * mm))
    assert short.blocks_direct_sun is False

    payload = json.loads(json.dumps(res.to_dict()))
    assert len(payload["vanes"]) == res.vane_count


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch specs match mm identically; invalid inputs raise TypeError/ValueError."""
    r_mm = analyze_optical_baffle(
        OpticalBaffleSpec(aperture_diameter=50.8 * mm, baffle_length=152.4 * mm, outer_wall_clearance=12.7 * mm)
    )
    r_in = analyze_optical_baffle(
        OpticalBaffleSpec(aperture_diameter=2.0 * inch, baffle_length=6.0 * inch, outer_wall_clearance=0.5 * inch)
    )
    assert r_in.vane_count == r_mm.vane_count
    assert r_in.total_volume_mm3 == pytest.approx(r_mm.total_volume_mm3, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_optical_baffle(OpticalBaffleSpec(aperture_diameter=40.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="sun_exclusion_angle_deg"):
        analyze_optical_baffle(OpticalBaffleSpec(fov_half_angle_deg=20.0, sun_exclusion_angle_deg=15.0))
    with pytest.raises(ValueError, match="surface_reflectivity"):
        analyze_optical_baffle(OpticalBaffleSpec(surface_reflectivity=1.2))
    with pytest.raises(ValueError, match="max_vanes"):
        analyze_optical_baffle(OpticalBaffleSpec(max_vanes=0))


@pytest.mark.occ
def test_occ_optical_baffle_validity_volumes_bbox_and_step(tmp_path: Path) -> None:
    """Revolved shroud + knife-edge vanes compound is valid, matches exact volumes & exports STEP."""
    spec = OpticalBaffleSpec()
    step_file = tmp_path / "optical_baffle.step"
    res = build_optical_baffle_occ(spec, step_out=step_file)

    assert res.valid is True
    assert res.solid_count == 1 + res.analysis.vane_count
    assert res.shroud_volume_mm3 == pytest.approx(res.analysis.shroud_volume_mm3, rel=1e-3)
    assert res.vanes_volume_mm3 == pytest.approx(res.analysis.vanes_volume_mm3, rel=1e-3)
    assert res.total_volume_mm3 == pytest.approx(res.analysis.total_volume_mm3, rel=1e-3)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmax - xmin == pytest.approx(res.analysis.front_outer_diameter_mm, abs=0.2)
    assert ymax - ymin == pytest.approx(res.analysis.front_outer_diameter_mm, abs=0.2)
    assert zmin == pytest.approx(0.0, abs=0.2)
    assert zmax == pytest.approx(140.0, abs=0.2)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["solid_count"] == res.solid_count
