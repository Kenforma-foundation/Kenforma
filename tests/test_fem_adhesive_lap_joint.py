"""Tests for kenforma.fem.adhesive_lap_joint (Volkersen & Goland-Reissner)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.adhesive_lap_joint import (
    ADHESIVE_PRESETS,
    AdhesiveLapJointSpec,
    ScarfJointSpec,
    analyze_adhesive_lap_joint,
    analyze_scarf_joint,
)
from kenforma.units import mm


def test_volkersen_and_goland_reissner_single_vs_double_lap() -> None:
    single = analyze_adhesive_lap_joint(AdhesiveLapJointSpec(
        overlap_length=25.0 * mm, bond_width=25.0 * mm,
        adherend1_thickness=2.0 * mm, adhesive_thickness=0.2 * mm,
        applied_load_n=1800.0, adhesive_preset='epoxy_structural',
        joint_type='single_lap',
    ))
    double = analyze_adhesive_lap_joint(AdhesiveLapJointSpec(
        overlap_length=25.0 * mm, bond_width=25.0 * mm,
        adherend1_thickness=2.0 * mm, adhesive_thickness=0.2 * mm,
        applied_load_n=1800.0, adhesive_preset='epoxy_structural',
        joint_type='double_lap',
    ))
    assert single.volkersen_scf > 1.0
    assert single.volkersen_peak_shear_mpa > single.average_shear_stress_mpa
    assert 0.25 < single.goland_reissner_k <= 1.0
    assert single.goland_reissner_peak_peel_mpa > 0.0
    assert double.goland_reissner_k == 0.0
    assert double.goland_reissner_peak_peel_mpa == 0.0
    assert double.average_shear_stress_mpa == pytest.approx(0.5 * single.average_shear_stress_mpa, rel=1e-9)
    assert double.governing_sf > single.governing_sf
    payload = json.loads(json.dumps(single.to_dict()))
    assert payload['adhesive_preset'] == 'epoxy_structural'


def test_flexible_adhesive_reduces_shear_lag_scf() -> None:
    stiff = analyze_adhesive_lap_joint(AdhesiveLapJointSpec(
        overlap_length=30.0 * mm, bond_width=25.0 * mm,
        adherend1_thickness=2.0 * mm, adhesive_thickness=0.2 * mm,
        applied_load_n=1500.0, adhesive_preset='epoxy_structural',
    ))
    flex = analyze_adhesive_lap_joint(AdhesiveLapJointSpec(
        overlap_length=30.0 * mm, bond_width=25.0 * mm,
        adherend1_thickness=2.0 * mm, adhesive_thickness=0.2 * mm,
        applied_load_n=1500.0, adhesive_preset='polyurethane_flex',
    ))
    assert flex.volkersen_scf < stiff.volkersen_scf
    assert flex.goland_reissner_peak_peel_mpa < stiff.goland_reissner_peak_peel_mpa
    assert set(ADHESIVE_PRESETS) == {'epoxy_structural', 'acrylic_toughened', 'polyurethane_flex', 'silicone_rtv'}


def test_scarf_joint_reduces_peel_and_shear_vs_single_lap() -> None:
    single = analyze_adhesive_lap_joint(AdhesiveLapJointSpec(
        overlap_length=25.0 * mm, bond_width=25.0 * mm,
        adherend1_thickness=2.0 * mm, adhesive_thickness=0.2 * mm,
        applied_load_n=2500.0, adhesive_preset='epoxy_structural',
    ))
    scarf = analyze_scarf_joint(ScarfJointSpec(
        adherend_thickness=2.0 * mm, bond_width=25.0 * mm,
        scarf_angle_deg=5.0, applied_load_n=2500.0, adhesive_preset='epoxy_structural',
    ))
    assert scarf.uniform_normal_stress_mpa < single.goland_reissner_peak_peel_mpa
    assert scarf.uniform_shear_stress_mpa < single.goland_reissner_peak_shear_mpa
    assert scarf.passes_design is True
    payload = json.loads(json.dumps(scarf.to_dict()))
    assert payload['passes_design'] is True


def test_validation_refuses_bare_numbers_and_bad_presets() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_adhesive_lap_joint(AdhesiveLapJointSpec(25.0, 25.0 * mm, 2.0 * mm, 0.2 * mm, 1000.0))
    with pytest.raises(ValueError, match='adhesive_preset'):
        analyze_adhesive_lap_joint(AdhesiveLapJointSpec(25.0 * mm, 25.0 * mm, 2.0 * mm, 0.2 * mm, 1000.0, adhesive_preset='glue'))
    with pytest.raises(ValueError, match='scarf_angle_deg'):
        analyze_scarf_joint(ScarfJointSpec(2.0 * mm, 25.0 * mm, 75.0, 1000.0))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.adhesive_lap_joint as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_adhesive_lap_joint")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
