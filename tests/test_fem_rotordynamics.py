"""Tests for kenforma.fem.rotordynamics (pure-Python + NumPy, zero OCC/Qt/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.fem.rotordynamics import (
    RotorDynamicsResult,
    RotorSpec,
    analyze_rotordynamics,
    build_rotor_mgk_matrices,
    compute_campbell_diagram,
    compute_unbalance_response,
)
from kenforma.units import inch, mm


def _sample_rotor(*, disk_pos_ratio: float = 0.5, op_rpm: float = 2000.0, shear: bool = True) -> RotorSpec:
    l_mm = 600.0
    return RotorSpec(
        shaft_length=l_mm * mm,
        shaft_diameter=30.0 * mm,
        disk_outer_diameter=200.0 * mm,
        disk_thickness=25.0 * mm,
        disk_position=(l_mm * disk_pos_ratio) * mm,
        elastic_modulus_gpa=207.0,
        density_kg_m3=7850.0,
        bearing_stiffness_n_m=1e12,
        damping_ratio=0.04,
        eccentricity=0.05 * mm,
        operating_rpm=op_rpm,
        include_shear_flexibility=shear,
    )


def test_mgk_matrix_symmetries_and_exact_jeffcott_stiffness() -> None:
    spec = _sample_rotor(disk_pos_ratio=0.5, shear=False)
    mgk = build_rotor_mgk_matrices(spec)

    assert np.allclose(mgk.m_4x4, mgk.m_4x4.T, atol=1e-12)
    assert np.allclose(mgk.k_4x4, mgk.k_4x4.T, atol=1e-12)
    assert np.allclose(mgk.g_4x4, -mgk.g_4x4.T, atol=1e-12)
    assert np.all(np.linalg.eigvalsh(mgk.m_4x4) > 0.0)
    assert np.all(np.linalg.eigvalsh(mgk.k_4x4) > 0.0)

    # Exact simply-supported midspan Euler-Bernoulli stiffness k = 48*E*I/L^3
    e_pa = 207e9
    i_s = math.pi * (0.03 ** 4) / 64.0
    k_exact = 48.0 * e_pa * i_s / (0.6 ** 3)
    assert float(mgk.k_c[0, 0]) == pytest.approx(k_exact, rel=1e-5)
    assert abs(float(mgk.k_c[0, 1])) < 1e-6

    # Timoshenko shear flexibility softens shaft slightly
    mgk_shear = build_rotor_mgk_matrices(_sample_rotor(disk_pos_ratio=0.5, shear=True))
    assert mgk_shear.jeffcott_1st_rpm < mgk.jeffcott_1st_rpm


def test_campbell_gyroscopic_whirl_split_and_1x_critical_speeds() -> None:
    # Off-center disk couples translation & tilt so both modes experience gyroscopic split
    spec = _sample_rotor(disk_pos_ratio=0.35)
    camp = compute_campbell_diagram(spec, rpm_min=0.0, rpm_max=20000.0, n_points=81)

    # Zero-speed forward == backward
    assert camp.forward_whirl_hz[0][0] == pytest.approx(camp.backward_whirl_hz[0][0], rel=1e-10)
    assert camp.forward_whirl_hz[0][1] == pytest.approx(camp.backward_whirl_hz[0][1], rel=1e-10)

    # At max speed, forward whirl stiffens (increases) and backward whirl softens (decreases)
    assert camp.forward_whirl_hz[-1][1] > camp.zero_speed_natural_hz[1]
    assert camp.backward_whirl_hz[-1][1] < camp.zero_speed_natural_hz[1]
    assert camp.forward_whirl_hz[-1][0] > camp.backward_whirl_hz[-1][0]

    assert len(camp.forward_critical_rpms) >= 1
    assert len(camp.backward_critical_rpms) >= 1
    assert camp.backward_critical_rpms[0] <= camp.forward_critical_rpms[0]


def test_unbalance_response_resonance_and_phase_transition() -> None:
    spec = _sample_rotor(disk_pos_ratio=0.5)
    mgk = build_rotor_mgk_matrices(spec)
    unbal = compute_unbalance_response(spec)

    # Peak amplitude occurs right near 1st critical speed
    assert unbal.peak_rpm == pytest.approx(mgk.jeffcott_1st_rpm, rel=0.04)
    assert unbal.peak_amplitude_mm > 5.0 * unbal.eccentricity_mm

    # Phase starts near 0 deg (subcritical) and transitions past -90 deg (supercritical)
    assert abs(unbal.phase_deg[0]) < 10.0
    assert unbal.phase_deg[-1] < -150.0


def test_api_617_separation_margin_and_json_roundtrip() -> None:
    base_mgk = build_rotor_mgk_matrices(_sample_rotor(disk_pos_ratio=0.5))
    nc1 = base_mgk.jeffcott_1st_rpm

    safe = analyze_rotordynamics(_sample_rotor(disk_pos_ratio=0.5, op_rpm=0.5 * nc1))
    assert isinstance(safe, RotorDynamicsResult)
    assert safe.api_617_compliant is True
    assert safe.separation_margin_pct > 40.0

    resonant = analyze_rotordynamics(_sample_rotor(disk_pos_ratio=0.5, op_rpm=nc1))
    assert resonant.api_617_compliant is False
    assert resonant.separation_margin_pct < 2.0

    payload = json.loads(json.dumps(safe.to_dict()))
    assert payload['api_617_compliant'] is True
    assert payload['campbell']['n_points'] == 51


def test_inch_mm_parity_and_refusals() -> None:
    r_mm = analyze_rotordynamics(
        RotorSpec(508.0 * mm, 25.4 * mm, 152.4 * mm, 25.4 * mm, operating_rpm=2500.0)
    )
    r_in = analyze_rotordynamics(
        RotorSpec(20.0 * inch, 1.0 * inch, 6.0 * inch, 1.0 * inch, operating_rpm=2500.0)
    )
    assert r_in.jeffcott_1st_rpm == pytest.approx(r_mm.jeffcott_1st_rpm, rel=1e-12)
    assert r_in.nearest_critical_rpm == pytest.approx(r_mm.nearest_critical_rpm, rel=1e-12)

    with pytest.raises(TypeError):
        build_rotor_mgk_matrices(RotorSpec(600.0, 30.0 * mm, 200.0 * mm, 25.0 * mm))
    with pytest.raises(ValueError, match='disk_outer_diameter'):
        build_rotor_mgk_matrices(RotorSpec(600.0 * mm, 30.0 * mm, 20.0 * mm, 25.0 * mm))
    with pytest.raises(ValueError, match='disk_position'):
        build_rotor_mgk_matrices(RotorSpec(600.0 * mm, 30.0 * mm, 200.0 * mm, 25.0 * mm, disk_position=600.0 * mm))
    with pytest.raises(ValueError, match='damping_ratio'):
        build_rotor_mgk_matrices(RotorSpec(600.0 * mm, 30.0 * mm, 200.0 * mm, 25.0 * mm, damping_ratio=1.2))
    with pytest.raises(ValueError, match='rpm_max'):
        compute_campbell_diagram(_sample_rotor(), rpm_min=5000.0, rpm_max=1000.0)


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.rotordynamics as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_rotordynamics")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
