"""Tests for Routing v9 ISO cleanroom HEPA filtration, fan affinity & acoustics."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.routing.cleanroom_hvac_fan import (
    ASHRAE_FAN_KW_DB,
    FILTER_MEDIA_PRESETS,
    ISO_CLEANROOM_CLASSES,
    analyze_fan_affinity_and_acoustics,
    size_cleanroom_hepa_system,
)
from kenforma.units import inch, meter


def test_iso_cleanroom_classes_and_hepa_loading_curve() -> None:
    r5 = size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=5)
    r6 = size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=6)
    r7 = size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=7)
    r8 = size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=8)

    assert r5.airflow_m3_s > r6.airflow_m3_s > r7.airflow_m3_s > r8.airflow_m3_s
    assert r7.meets_iso_ach and r7.face_velocity_ok
    assert len(r7.loading_curve_dp_pa) == 5
    assert r7.loading_curve_dp_pa[0] == pytest.approx(r7.clean_filter_dp_pa, rel=1e-9)
    assert r7.loading_curve_dp_pa[-1] == pytest.approx(r7.final_filter_dp_pa, rel=1e-9)
    assert r7.clean_filter_dp_pa < r7.operating_filter_dp_pa < r7.final_filter_dp_pa

    # Undersized filter bank triggers face-velocity warning; low ACH triggers ISO warning
    bad = size_cleanroom_hepa_system(
        10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=7, ach=20.0, filter_module_count=2
    )
    assert not bad.meets_iso_ach
    assert not bad.face_velocity_ok
    assert any('below ISO Class 7' in w for w in bad.warnings)
    assert any('face velocity' in w for w in bad.warnings)


def test_fan_affinity_laws_vfd_savings_and_ashrae_acoustics() -> None:
    # 80% speed turndown at constant density
    res = analyze_fan_affinity_and_acoustics(
        q1_m3_s=5.0,
        dp1_pa=600.0,
        rpm1=1500.0,
        rpm2=1200.0,
        rho1_kg_m3=1.2,
        rho2_kg_m3=1.2,
        fan_type='backward_curved',
    )
    assert res.q2_m3_s == pytest.approx(5.0 * 0.8, rel=1e-9)
    assert res.dp2_pa == pytest.approx(600.0 * (0.8 ** 2), rel=1e-9)
    assert res.shaft_power_2_w == pytest.approx(res.shaft_power_1_w * (0.8 ** 3), rel=1e-9)
    assert res.annual_kwh_saved > 0.0 and res.annual_cost_saved_usd > 0.0
    assert res.power_reduction_pct > 40.0

    # Exact ASHRAE acoustic scaling: dLw = 50*log10(N2/N1) + 20*log10(rho2/rho1)
    expected_dlw = 50.0 * math.log10(0.8)
    assert res.sound_power_delta_db == pytest.approx(expected_dlw, rel=1e-9)

    # Altitude density change (rho2 = 1.0 kg/m3)
    res_alt = analyze_fan_affinity_and_acoustics(
        q1_m3_s=5.0, dp1_pa=600.0, rpm1=1500.0, rpm2=1500.0, rho1_kg_m3=1.2, rho2_kg_m3=1.0
    )
    assert res_alt.dp2_pa == pytest.approx(600.0 * (1.0 / 1.2), rel=1e-9)
    assert res_alt.sound_power_delta_db == pytest.approx(20.0 * math.log10(1.0 / 1.2), rel=1e-9)


def test_pint_unit_parity_json_and_refusals() -> None:
    c_si = size_cleanroom_hepa_system(2.54 * meter, 2.54 * meter, 2.54 * meter, iso_class=7)
    c_in = size_cleanroom_hepa_system(100.0 * inch, 100.0 * inch, 100.0 * inch, iso_class=7)
    assert c_si.airflow_m3_s == pytest.approx(c_in.airflow_m3_s, rel=1e-9)

    f_res = analyze_fan_affinity_and_acoustics(3.0, 500.0, 1200.0, 960.0)
    for obj in (c_si, f_res):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['warnings'], list)
    assert len(ISO_CLEANROOM_CLASSES) == 4
    assert len(FILTER_MEDIA_PRESETS) == 4
    assert len(ASHRAE_FAN_KW_DB) == 4

    with pytest.raises(TypeError):
        size_cleanroom_hepa_system(10.0, 8.0 * meter, 3.0 * meter)
    with pytest.raises(ValueError):
        size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=9)
    with pytest.raises(ValueError):
        size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, loading_fraction=1.5)
    with pytest.raises(ValueError):
        analyze_fan_affinity_and_acoustics(3.0, 500.0, 1200.0, 960.0, fan_type='turbine')


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.routing.cleanroom_hvac_fan\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
