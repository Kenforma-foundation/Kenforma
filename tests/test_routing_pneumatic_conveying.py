"""Tests for Routing v11 pneumatic conveying, saltation & cyclone separator."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.pneumatic_conveying import (
    BULK_SOLIDS_PRESETS,
    CYCLONE_DESIGNS,
    CycloneSeparatorSpec,
    PneumaticConveyingSpec,
    analyze_cyclone_separator,
    analyze_pneumatic_conveying,
)
from kenforma.units import inch, meter, mm


def test_pneumatic_conveying_saltation_pressure_drop_and_regimes() -> None:
    res = analyze_pneumatic_conveying(
        PneumaticConveyingSpec(
            pipe_diameter=100.0 * mm,
            horizontal_length=35.0 * meter,
            vertical_lift=10.0 * meter,
            solids_mass_flow_kg_s=1.2,
            air_velocity_m_s=24.0,
            n_elbows=3,
            material='plastic_pellets_hdpe',
        )
    )
    assert res.phase_regime == 'dilute'
    assert res.is_above_saltation
    # Exact sum of all 4 pressure-drop components
    dp_sum = (
        res.dp_air_only_kpa
        + res.dp_solids_accel_kpa
        + res.dp_solids_friction_kpa
        + res.dp_solids_elevation_kpa
    )
    assert res.total_pressure_drop_kpa == pytest.approx(dp_sum, rel=1e-9)
    assert res.blower_shaft_power_kw > 0.0

    # Low air velocity triggers saltation plugging warning
    slow = analyze_pneumatic_conveying(
        PneumaticConveyingSpec(
            pipe_diameter=100.0 * mm,
            horizontal_length=35.0 * meter,
            vertical_lift=5.0 * meter,
            solids_mass_flow_kg_s=2.5,
            air_velocity_m_s=8.0,
            material='silica_sand',
        )
    )
    assert not slow.is_above_saltation
    assert any('plugging risk' in w for w in slow.warnings)


def test_cyclone_separator_d50_efficiency_curve_and_designs() -> None:
    st = analyze_cyclone_separator(
        CycloneSeparatorSpec(body_diameter=0.5 * meter, airflow_m3_s=0.45, design='stairmand_he')
    )
    sw = analyze_cyclone_separator(
        CycloneSeparatorSpec(body_diameter=0.5 * meter, airflow_m3_s=0.45, design='swift_ht')
    )
    assert st.inlet_velocity_ok
    # High-efficiency Stairmand has smaller cut-size d_50 than high-throughput Swift
    assert st.cut_size_d50_um < sw.cut_size_d50_um

    # Monotonic Lapple efficiency curve and exact 50% at d == d_50
    effs = st.fractional_efficiencies
    assert all(effs[i] < effs[i + 1] for i in range(len(effs) - 1))
    at_d50 = analyze_cyclone_separator(
        CycloneSeparatorSpec(
            body_diameter=0.5 * meter,
            airflow_m3_s=0.45,
            design='stairmand_he',
            eval_diameters_um=(st.cut_size_d50_um,),
        )
    )
    assert at_d50.fractional_efficiencies[0] == pytest.approx(0.5, rel=1e-9)


def test_pint_unit_parity_json_and_refusals() -> None:
    p_si = analyze_pneumatic_conveying(
        PneumaticConveyingSpec(101.6 * mm, 25.4 * meter, 2.54 * meter, solids_mass_flow_kg_s=1.0)
    )
    p_in = analyze_pneumatic_conveying(
        PneumaticConveyingSpec(4.0 * inch, 1000.0 * inch, 100.0 * inch, solids_mass_flow_kg_s=1.0)
    )
    assert p_si.total_pressure_drop_kpa == pytest.approx(p_in.total_pressure_drop_kpa, rel=1e-9)

    c_si = analyze_cyclone_separator(CycloneSeparatorSpec(508.0 * mm, airflow_m3_s=0.5))
    c_in = analyze_cyclone_separator(CycloneSeparatorSpec(20.0 * inch, airflow_m3_s=0.5))
    assert c_si.cut_size_d50_um == pytest.approx(c_in.cut_size_d50_um, rel=1e-9)

    for obj in (p_si, c_si):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['warnings'], list)
    assert len(BULK_SOLIDS_PRESETS) >= 5 and len(CYCLONE_DESIGNS) == 3

    with pytest.raises(TypeError):
        analyze_pneumatic_conveying(PneumaticConveyingSpec(100.0, 20.0 * meter, 5.0 * meter, 1.0))
    with pytest.raises(ValueError):
        analyze_pneumatic_conveying(PneumaticConveyingSpec(100.0 * mm, 0.0 * meter, 0.0 * meter, 1.0))
    with pytest.raises(ValueError):
        analyze_cyclone_separator(CycloneSeparatorSpec(0.5 * meter, 0.5, design='unknown_cyc'))


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.routing.pneumatic_conveying\n'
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
