"""Tests for HV EV/grid busbar ampacity, AC skin/proximity, IEC 60865 & IEC 60664."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.hv_busbar import (
    BUSBAR_MATERIALS,
    HVBusbarSpec,
    analyze_hv_busbar,
)
from kenforma.units import inch, mm


def test_dc_vs_ac_skin_proximity_and_material_comparison() -> None:
    dc = analyze_hv_busbar(
        HVBusbarSpec(
            bar_width=40.0 * mm,
            bar_thickness=6.0 * mm,
            support_span=250.0 * mm,
            phase_center_spacing=20.0 * mm,
            rms_current_a=450.0,
            frequency_hz=0.0,
            system_voltage_v=800.0,
            peak_short_circuit_ka=15.0,
            material='cu_etp_110',
        )
    )
    ac_10khz = analyze_hv_busbar(
        HVBusbarSpec(
            bar_width=40.0 * mm,
            bar_thickness=6.0 * mm,
            support_span=250.0 * mm,
            phase_center_spacing=20.0 * mm,
            rms_current_a=450.0,
            frequency_hz=10000.0,
            system_voltage_v=800.0,
            peak_short_circuit_ka=15.0,
            material='cu_etp_110',
        )
    )
    assert dc.skin_depth_mm is None
    assert dc.ac_skin_factor == pytest.approx(1.0)
    assert ac_10khz.skin_depth_mm is not None and ac_10khz.skin_depth_mm < 1.0
    assert ac_10khz.ac_skin_factor > 1.5
    assert ac_10khz.ac_resistance_uohm_m > dc.ac_resistance_uohm_m
    assert ac_10khz.steady_temp_c > dc.steady_temp_c

    # Aluminum 6101-T6 has higher resistivity -> higher temperature rise than copper
    al = analyze_hv_busbar(
        HVBusbarSpec(40.0 * mm, 6.0 * mm, 250.0 * mm, 20.0 * mm, rms_current_a=450.0, material='al_6101_t6')
    )
    assert al.steady_temp_c > dc.steady_temp_c


def test_iec60865_short_circuit_and_iec60664_altitude_derating() -> None:
    sea = analyze_hv_busbar(
        HVBusbarSpec(30.0 * mm, 5.0 * mm, 200.0 * mm, 20.0 * mm, rms_current_a=200.0, system_voltage_v=1000.0, altitude_m=0.0)
    )
    high_alt = analyze_hv_busbar(
        HVBusbarSpec(30.0 * mm, 5.0 * mm, 200.0 * mm, 20.0 * mm, rms_current_a=200.0, system_voltage_v=1000.0, altitude_m=4000.0)
    )
    assert high_alt.iec60664_min_clearance_mm > sea.iec60664_min_clearance_mm

    # Severe short-circuit over long span + tight gap triggers all warnings
    bad = analyze_hv_busbar(
        HVBusbarSpec(
            bar_width=20.0 * mm,
            bar_thickness=4.0 * mm,
            support_span=500.0 * mm,
            phase_center_spacing=6.0 * mm,
            rms_current_a=600.0,
            system_voltage_v=1000.0,
            peak_short_circuit_ka=40.0,
        )
    )
    assert not bad.is_compliant
    assert not bad.is_thermal_ok
    assert not bad.is_short_circuit_ok
    assert not bad.is_insulation_ok
    assert len(bad.warnings) == 3


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    r_mm = analyze_hv_busbar(HVBusbarSpec(50.8 * mm, 6.35 * mm, 254.0 * mm, 25.4 * mm, rms_current_a=400.0, frequency_hz=60.0))
    r_in = analyze_hv_busbar(HVBusbarSpec(2.0 * inch, 0.25 * inch, 10.0 * inch, 1.0 * inch, rms_current_a=400.0, frequency_hz=60.0))
    assert r_mm.steady_temp_c == pytest.approx(r_in.steady_temp_c, rel=1e-9)
    assert r_mm.iec60865_peak_force_n == pytest.approx(r_in.iec60865_peak_force_n, rel=1e-9)

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert isinstance(payload['warnings'], list)
    assert len(BUSBAR_MATERIALS) >= 4

    with pytest.raises(TypeError):
        analyze_hv_busbar(HVBusbarSpec(40.0, 6.0 * mm, 250.0 * mm, 20.0 * mm, rms_current_a=200.0))
    with pytest.raises(ValueError):
        analyze_hv_busbar(HVBusbarSpec(40.0 * mm, 10.0 * mm, 250.0 * mm, 10.0 * mm, rms_current_a=200.0))
    with pytest.raises(ValueError):
        analyze_hv_busbar(HVBusbarSpec(40.0 * mm, 6.0 * mm, 250.0 * mm, 20.0 * mm, rms_current_a=200.0, pollution_degree=4))


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.routing.hv_busbar\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
