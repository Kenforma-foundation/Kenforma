"""Tests for OCC Parabolic Dish / Cassegrain Antenna Reflector & Feed-Strut Builder."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.physics.occ_parabolic_dish import (
    SPEED_OF_LIGHT_M_S,
    ParabolicDishSpec,
    analyze_parabolic_dish,
    build_parabolic_dish_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_parabolic_dish must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.physics.occ_parabolic_dish as pd; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_parabolic_rf_gain_ruze_and_wind_load() -> None:
    """Focal length, dish depth, aperture gain, Ruze degradation & wind moment match formulas."""
    spec = ParabolicDishSpec(
        dish_diameter=1200.0 * mm,
        f_over_d=0.40,
        frequency_ghz=12.0,
        aperture_efficiency=0.65,
        surface_rms=0.25 * mm,
        wind_speed_m_s=30.0,
    )
    res = analyze_parabolic_dish(spec)

    wl_mm = (SPEED_OF_LIGHT_M_S / 12e9) * 1000.0
    exp_gain = 10.0 * math.log10(0.65 * ((math.pi * 1200.0 / wl_mm) ** 2))
    exp_ruze = math.exp(-((4.0 * math.pi * 0.25 / wl_mm) ** 2))

    assert res.focal_length_mm == pytest.approx(480.0, rel=1e-12)
    assert res.dish_depth_mm == pytest.approx((1200.0 ** 2) / (16.0 * 480.0), rel=1e-12)
    assert res.ideal_gain_dbi == pytest.approx(exp_gain, rel=1e-12)
    assert res.ruze_efficiency == pytest.approx(exp_ruze, rel=1e-12)
    assert res.net_gain_dbi < res.ideal_gain_dbi
    assert 1.0 < res.beamwidth_3db_deg < 2.0
    assert res.wind_drag_force_n > 500.0
    assert res.wind_overturning_moment_nm == pytest.approx(res.wind_drag_force_n * 0.8, rel=1e-12)

    # Rougher surface increases Ruze loss; higher frequency narrows beamwidth
    rough = analyze_parabolic_dish(ParabolicDishSpec(surface_rms=1.0 * mm))
    assert rough.ruze_loss_db > res.ruze_loss_db
    ka_band = analyze_parabolic_dish(ParabolicDishSpec(frequency_ghz=30.0))
    assert ka_band.beamwidth_3db_deg < res.beamwidth_3db_deg

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["focal_length_mm"] == pytest.approx(480.0)


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch specs match mm identically; invalid inputs raise TypeError/ValueError."""
    r_mm = analyze_parabolic_dish(ParabolicDishSpec(dish_diameter=1219.2 * mm, shell_thickness=5.08 * mm))
    r_in = analyze_parabolic_dish(ParabolicDishSpec(dish_diameter=48.0 * inch, shell_thickness=0.2 * inch))
    assert r_in.ideal_gain_dbi == pytest.approx(r_mm.ideal_gain_dbi, rel=1e-9)
    assert r_in.analytical_dish_volume_mm3 == pytest.approx(r_mm.analytical_dish_volume_mm3, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_parabolic_dish(ParabolicDishSpec(dish_diameter=1200.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="f_over_d"):
        analyze_parabolic_dish(ParabolicDishSpec(f_over_d=0.1))
    with pytest.raises(ValueError, match="aperture_efficiency"):
        analyze_parabolic_dish(ParabolicDishSpec(aperture_efficiency=1.5))
    with pytest.raises(ValueError, match="n_profile_samples"):
        build_parabolic_dish_occ(ParabolicDishSpec(), n_profile_samples=3)


@pytest.mark.occ
def test_occ_parabolic_dish_validity_volumes_bbox_and_step(tmp_path: Path) -> None:
    """5-solid parabolic dish + feed horn + 3 tripod struts is valid & matches Cavalieri volume."""
    spec = ParabolicDishSpec()
    step_file = tmp_path / "parabolic_dish.step"
    res = build_parabolic_dish_occ(spec, n_profile_samples=24, step_out=step_file)

    assert res.valid is True
    assert res.solid_count == 5
    assert res.dish_volume_mm3 == pytest.approx(res.analysis.analytical_dish_volume_mm3, rel=1e-3)
    assert res.feed_volume_mm3 == pytest.approx(res.analysis.analytical_feed_volume_mm3, rel=1e-3)
    assert res.struts_volume_mm3 == pytest.approx(res.analysis.analytical_struts_volume_mm3, rel=1e-3)
    assert res.total_volume_mm3 == pytest.approx(res.analysis.analytical_total_volume_mm3, rel=1e-3)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmax - xmin == pytest.approx(1200.0, abs=0.5)
    assert ymax - ymin == pytest.approx(1200.0, abs=0.5)
    assert zmin == pytest.approx(-4.0, abs=0.5)
    assert zmax == pytest.approx(480.0 + 45.0, abs=0.5)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["solid_count"] == 5
