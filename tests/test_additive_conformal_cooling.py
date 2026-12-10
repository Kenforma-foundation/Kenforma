"""Tests for Additive v8: Conformal-Cooling Mold-Insert Thermal & Pressure Drop."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.conformal_cooling import (
    CoolingChannelSpec,
    MoldCoolingSpec,
    analyze_curved_cooling_channel,
    compare_conformal_vs_straight_cooling,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing conformal_cooling in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.additive.conformal_cooling\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_curved_channel_dean_nusselt_enhancement_and_ito_pressure_drop() -> None:
    """Curved channel enhances Nusselt/HTC and increases pressure drop vs straight channel."""
    straight = analyze_curved_cooling_channel(
        CoolingChannelSpec(6.0 * mm, 400.0 * mm, flow_rate_lpm=6.0, bend_radius=None)
    )
    curved = analyze_curved_cooling_channel(
        CoolingChannelSpec(6.0 * mm, 400.0 * mm, flow_rate_lpm=6.0, bend_radius=15.0 * mm)
    )
    assert straight.dean_number == 0.0
    assert straight.nusselt_enhancement_ratio == pytest.approx(1.0, rel=1e-9)
    assert curved.dean_number > 0.0
    assert curved.nusselt_enhancement_ratio > 1.0
    assert curved.htc_w_m2k > straight.htc_w_m2k
    assert curved.pressure_drop_kpa > straight.pressure_drop_kpa
    assert curved.pressure_drop_penalty_ratio > 1.0


def test_conformal_vs_straight_cooling_reduction_and_inch_parity() -> None:
    """Conformal cooling reduces cycle time & surface temperature ripple; inch/mm match."""
    spec_mm = MoldCoolingSpec(
        polymer='ABS', part_wall_thickness=2.54 * mm, mold_steel='maraging_18ni300',
        channel_diameter=6.35 * mm, channel_length=508.0 * mm,
        conformal_pitch=12.7 * mm, conformal_depth=10.16 * mm, conformal_bend_radius=15.24 * mm,
        straight_pitch=25.4 * mm, straight_depth=20.32 * mm, flow_rate_lpm=6.0,
    )
    spec_in = MoldCoolingSpec(
        polymer='ABS', part_wall_thickness=0.1 * inch, mold_steel='maraging_18ni300',
        channel_diameter=0.25 * inch, channel_length=20.0 * inch,
        conformal_pitch=0.5 * inch, conformal_depth=0.4 * inch, conformal_bend_radius=0.6 * inch,
        straight_pitch=1.0 * inch, straight_depth=0.8 * inch, flow_rate_lpm=6.0,
    )
    r_mm = compare_conformal_vs_straight_cooling(spec_mm)
    r_in = compare_conformal_vs_straight_cooling(spec_in)

    assert r_mm.conformal_cooling_time_s < r_mm.straight_cooling_time_s
    assert r_mm.cooling_time_reduction_pct > 0.0
    assert r_mm.conformal_temp_nonuniformity_c < r_mm.straight_temp_nonuniformity_c
    assert r_mm.uniformity_improvement_pct > 0.0
    assert r_in.conformal_cooling_time_s == pytest.approx(r_mm.conformal_cooling_time_s, rel=1e-9)

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert payload['polymer'] == 'ABS'
    assert payload['cooling_time_reduction_pct'] > 0.0


def test_refusals_pint_types_and_invalid_geometry() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        CoolingChannelSpec(6.0, 400.0 * mm, 6.0)
    with pytest.raises(TypeError):
        CoolingChannelSpec(6.0 * degree, 400.0 * mm, 6.0)
    with pytest.raises(ValueError, match='bend_radius'):
        CoolingChannelSpec(6.0 * mm, 400.0 * mm, 6.0, bend_radius=2.5 * mm)
    with pytest.raises(ValueError, match='Unknown polymer'):
        MoldCoolingSpec('Kryptonite', 2.5 * mm, 'H13', 6.0 * mm, 400.0 * mm, 12.0 * mm, 10.0 * mm, 15.0 * mm, 24.0 * mm, 20.0 * mm, 6.0)
    with pytest.raises(ValueError, match='conformal_depth'):
        MoldCoolingSpec('ABS', 2.5 * mm, 'H13', 6.0 * mm, 400.0 * mm, 12.0 * mm, 5.0 * mm, 15.0 * mm, 24.0 * mm, 20.0 * mm, 6.0)
