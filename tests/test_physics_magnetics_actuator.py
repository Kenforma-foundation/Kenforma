"""Tests for kenforma.physics.magnetics_actuator (Halbach, solenoid & VCM)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.physics.magnetics_actuator import (
    MAGNET_GRADE_PRESETS,
    HalbachArraySpec,
    SolenoidSpec,
    VoiceCoilSpec,
    analyze_halbach_array,
    analyze_solenoid_actuator,
    analyze_voice_coil_motor,
)
from kenforma.units import mm


def test_linear_and_cylindrical_halbach_array_flux() -> None:
    lin4 = analyze_halbach_array(HalbachArraySpec(
        geometry='linear', magnet_grade='ndfeb_n52', segments_m=4,
        wavelength=40.0 * mm, magnet_thickness=10.0 * mm, air_gap=2.0 * mm,
    ))
    lin8 = analyze_halbach_array(HalbachArraySpec(
        geometry='linear', magnet_grade='ndfeb_n52', segments_m=8,
        wavelength=40.0 * mm, magnet_thickness=10.0 * mm, air_gap=2.0 * mm,
    ))
    assert lin4.segment_factor == pytest.approx(math.sin(math.pi / 4.0) / (math.pi / 4.0), rel=1e-9)
    assert lin8.peak_gap_flux_t > lin4.peak_gap_flux_t > 0.5
    assert lin8.magnetic_pressure_kpa > 0.0

    cyl = analyze_halbach_array(HalbachArraySpec(
        geometry='cylindrical', magnet_grade='smco_28', segments_m=12,
        inner_radius=15.0 * mm, outer_radius=40.0 * mm, pole_pairs=1,
    ))
    assert cyl.peak_gap_flux_t > 0.9
    assert set(MAGNET_GRADE_PRESETS) == {'ndfeb_n52', 'ndfeb_n42sh', 'smco_28', 'ferrite_y30'}
    payload = json.loads(json.dumps(cyl.to_dict()))
    assert payload['geometry'] == 'cylindrical'


def test_solenoid_pull_force_gap_scaling_and_saturation() -> None:
    open_gap = analyze_solenoid_actuator(SolenoidSpec(
        num_turns=400, current_a=2.0, coil_resistance_ohm=4.0,
        plunger_diameter=16.0 * mm, air_gap=3.0 * mm,
    ))
    closed_sat = analyze_solenoid_actuator(SolenoidSpec(
        num_turns=400, current_a=2.0, coil_resistance_ohm=4.0,
        plunger_diameter=16.0 * mm, air_gap=0.1 * mm,
    ))
    assert open_gap.is_saturated is False
    assert closed_sat.is_saturated is True
    assert closed_sat.air_gap_flux_t == pytest.approx(1.8, rel=1e-9)
    assert closed_sat.pull_force_n > open_gap.pull_force_n > 0.0


def test_voice_coil_motor_constants_and_power() -> None:
    res = analyze_voice_coil_motor(VoiceCoilSpec(
        air_gap_flux_t=0.65,
        coil_mean_diameter=32.0 * mm,
        num_turns_in_gap=120,
        wire_diameter=0.5 * mm,
        current_a=1.5,
    ))
    assert res.force_constant_kf_n_per_a == pytest.approx(0.65 * res.active_wire_length_m, rel=1e-9)
    assert res.motor_constant_km_n_per_sqrt_w == pytest.approx(
        res.force_constant_kf_n_per_a / math.sqrt(res.coil_resistance_ohm), rel=1e-9,
    )
    assert res.lorentz_force_n == pytest.approx(res.force_constant_kf_n_per_a * 1.5, rel=1e-9)
    assert res.thermal_current_ok is True
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['thermal_current_ok'] is True


def test_validation_refuses_bare_numbers_and_bad_grades() -> None:
    with pytest.raises(ValueError, match='magnet_grade'):
        analyze_halbach_array(HalbachArraySpec('linear', 'alnico', 8, 40.0 * mm, 10.0 * mm))
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_solenoid_actuator(SolenoidSpec(200, 1.0, 2.0, 15.0, 1.0 * mm))
    with pytest.raises(ValueError, match='outer_radius'):
        analyze_halbach_array(HalbachArraySpec('cylindrical', 'ndfeb_n52', 8, inner_radius=30.0 * mm, outer_radius=20.0 * mm))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.magnetics_actuator as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_voice_coil_motor")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
