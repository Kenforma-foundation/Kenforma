"""Tests for kenforma.tolerance.kinematic_mount (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.tolerance.kinematic_mount import (
    KinematicMountSpec,
    analyze_kinematic_mount,
)
from kenforma.units import inch, mm


def test_maxwell_symmetric_equilibrium_stiffness_and_thermal_invariance() -> None:
    res = analyze_kinematic_mount(
        KinematicMountSpec(
            ball_diameter=10.0 * mm,
            coupling_radius=50.0 * mm,
            mount_type='maxwell',
            vee_half_angle_deg=45.0,
            preload_n=100.0,
            friction_coeff=0.15,
            delta_temp_c=30.0,
            cte_diff_ppm_k=12.0,
        )
    )
    expected_f = 100.0 / (6.0 * math.cos(math.radians(45.0)))
    for f_i in res.contact_forces_n:
        assert f_i == pytest.approx(expected_f, rel=1e-12)
    assert res.lateral_stiffness_x_n_um == pytest.approx(res.lateral_stiffness_y_n_um, rel=1e-9)
    assert res.axial_stiffness_n_um > 0.0
    assert 0.0 < res.repeatability_bound_um < 1.0
    assert res.thermal_center_invariant is True
    assert res.thermal_centroid_shift_um == pytest.approx(0.0, abs=1e-12)
    assert res.passes_design is True


def test_kelvin_coupling_concave_groove_and_liftoff_detection() -> None:
    kel = analyze_kinematic_mount(
        KinematicMountSpec(
            ball_diameter=10.0 * mm,
            coupling_radius=50.0 * mm,
            mount_type='kelvin',
            preload_n=180.0,
            delta_temp_c=20.0,
            cte_diff_ppm_k=10.0,
        )
    )
    assert kel.no_liftoff is True
    assert kel.thermal_center_invariant is False
    assert kel.thermal_centroid_shift_um == pytest.approx(50.0 * 10e-6 * 20.0 * 1e3, rel=1e-12)
    assert kel.wrench_condition_number < 1e4

    # Concave gothic-arch groove lowers Hertz contact stress vs flat-walled V-groove
    flat = analyze_kinematic_mount(KinematicMountSpec(10.0 * mm, 50.0 * mm, 'maxwell', preload_n=180.0))
    concave = analyze_kinematic_mount(
        KinematicMountSpec(10.0 * mm, 50.0 * mm, 'maxwell', groove_radius=6.0 * mm, preload_n=180.0)
    )
    assert concave.max_hertz_stress_mpa < flat.max_hertz_stress_mpa

    # Excessive external overturning moment causes lift-off
    lift = analyze_kinematic_mount(
        KinematicMountSpec(10.0 * mm, 50.0 * mm, 'maxwell', preload_n=100.0, external_mx_nm=15.0)
    )
    assert lift.no_liftoff is False
    assert lift.passes_design is False


def test_inch_mm_parity_json_refusals_and_zero_occ_import_hygiene() -> None:
    r_mm = analyze_kinematic_mount(KinematicMountSpec(12.7 * mm, 50.8 * mm, 'maxwell', preload_n=150.0))
    r_in = analyze_kinematic_mount(KinematicMountSpec(0.5 * inch, 2.0 * inch, 'maxwell', preload_n=150.0))
    assert r_in.max_hertz_stress_mpa == pytest.approx(r_mm.max_hertz_stress_mpa, rel=1e-12)
    assert r_in.axial_stiffness_n_um == pytest.approx(r_mm.axial_stiffness_n_um, rel=1e-12)
    assert json.loads(json.dumps(r_mm.to_dict()))['mount_type'] == 'maxwell'

    with pytest.raises(TypeError):
        analyze_kinematic_mount(KinematicMountSpec(10.0, 50.0 * mm))
    with pytest.raises(ValueError, match='mount_type'):
        analyze_kinematic_mount(KinematicMountSpec(10.0 * mm, 50.0 * mm, mount_type='invalid'))
    with pytest.raises(ValueError, match='groove_radius'):
        analyze_kinematic_mount(KinematicMountSpec(10.0 * mm, 50.0 * mm, groove_radius=4.0 * mm))
    with pytest.raises(ValueError, match='coupling_radius'):
        analyze_kinematic_mount(KinematicMountSpec(10.0 * mm, 8.0 * mm))

    code = (
        'import sys; '
        'import kenforma.tolerance.kinematic_mount as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_kinematic_mount")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
