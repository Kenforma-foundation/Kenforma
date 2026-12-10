"""Tests for Continuous-Fiber (CFRP/Kevlar/Fiberglass) 3DP Anisotropic Layup Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.continuous_fiber_3dp import (
    CONTINUOUS_FIBER_PRESETS,
    ContinuousFiberLayupSpec,
    analyze_continuous_fiber_layup,
    compute_ply_micromechanics,
    get_continuous_fiber_preset,
)


def test_presets_and_halpin_tsai_micromechanics():
    assert set(CONTINUOUS_FIBER_PRESETS) == {
        'carbon_onyx', 'kevlar_onyx', 'fiberglass_nylon', 'hsht_fiberglass',
    }
    cf = get_continuous_fiber_preset('carbon_onyx')
    kv = get_continuous_fiber_preset('kevlar_onyx')
    hs = get_continuous_fiber_preset('hsht_fiberglass')
    fg = get_continuous_fiber_preset('fiberglass_nylon')

    p_cf = compute_ply_micromechanics(cf, fiber_volume_fraction=0.35)
    p_kv = compute_ply_micromechanics(kv, fiber_volume_fraction=0.35)
    p_hs = compute_ply_micromechanics(hs, fiber_volume_fraction=0.35)
    p_fg = compute_ply_micromechanics(fg, fiber_volume_fraction=0.35)

    assert p_cf.e1_gpa == pytest.approx(0.35 * 230.0 + 0.65 * 2.4, rel=1e-9)
    assert p_cf.e1_gpa > p_kv.e1_gpa > p_hs.e1_gpa > p_fg.e1_gpa
    assert p_cf.e1_gpa > p_cf.e2_gpa > cf.matrix_modulus_gpa
    assert p_cf.nu21 / p_cf.e2_gpa == pytest.approx(p_cf.nu12 / p_cf.e1_gpa, rel=1e-9)

    p_hi = compute_ply_micromechanics(cf, fiber_volume_fraction=0.50)
    assert p_hi.e1_gpa > p_cf.e1_gpa
    assert p_hi.e2_gpa > p_cf.e2_gpa
    assert p_hi.g12_gpa > p_cf.g12_gpa

    with pytest.raises(KeyError, match='Unknown preset'):
        get_continuous_fiber_preset('boron_peek')


def test_isotropic_vs_concentric_layup_and_sandwich_flexural_boost():
    cf = get_continuous_fiber_preset('carbon_onyx')
    iso_spec = ContinuousFiberLayupSpec(
        material=cf, part_length_mm=120.0, part_width_mm=30.0, fill_pattern='isotropic',
        floor_layers=4, roof_layers=4, lower_fiber_layers=4, upper_fiber_layers=4,
        core_matrix_layers=16, core_infill_fraction=0.37, min_feature_radius_mm=6.0,
    )
    iso_res = analyze_continuous_fiber_layup(iso_spec)
    assert iso_res.ex_axial_gpa == pytest.approx(iso_res.ey_axial_gpa, rel=1e-3)
    assert iso_res.ex_flexural_gpa > iso_res.ex_axial_gpa
    assert iso_res.turn_radius_feasible is True
    assert iso_res.total_cost_usd == pytest.approx(iso_res.fiber_cost_usd + iso_res.matrix_cost_usd, rel=1e-9)
    assert iso_res.fiber_length_m > 0.0
    assert iso_res.total_mass_g > 0.0

    # Concentric 0-deg rings give strongly anisotropic Ex > Ey
    conc_spec = ContinuousFiberLayupSpec(
        material=cf, part_length_mm=120.0, part_width_mm=20.0, fill_pattern='concentric',
        floor_layers=4, roof_layers=4, lower_fiber_layers=4, upper_fiber_layers=4,
        core_matrix_layers=16, concentric_rings=5, min_feature_radius_mm=6.0,
    )
    conc_res = analyze_continuous_fiber_layup(conc_spec)
    assert conc_res.ex_axial_gpa > 3.0 * conc_res.ey_axial_gpa
    assert conc_res.ex_flexural_gpa > conc_res.ex_axial_gpa
    assert conc_res.turn_radius_feasible is True

    # More fiber layers increase flexural stiffness and cost
    heavy_spec = ContinuousFiberLayupSpec(
        material=cf, part_length_mm=120.0, part_width_mm=30.0, fill_pattern='isotropic',
        floor_layers=4, roof_layers=4, lower_fiber_layers=8, upper_fiber_layers=8,
        core_matrix_layers=16, min_feature_radius_mm=6.0,
    )
    heavy_res = analyze_continuous_fiber_layup(heavy_spec)
    assert heavy_res.ex_flexural_gpa > iso_res.ex_flexural_gpa
    assert heavy_res.total_cost_usd > iso_res.total_cost_usd


def test_turn_radius_feasibility_warnings_and_json_roundtrip():
    cf = get_continuous_fiber_preset('carbon_onyx')
    bad_rad = ContinuousFiberLayupSpec(
        material=cf, part_length_mm=80.0, part_width_mm=8.0, fill_pattern='concentric',
        concentric_rings=6, min_feature_radius_mm=2.0,
    )
    res = analyze_continuous_fiber_layup(bad_rad)
    assert res.turn_radius_feasible is False
    assert res.turn_radius_margin_mm == pytest.approx(2.0 - cf.min_turn_radius_mm, rel=1e-9)
    assert len(res.feasibility_warnings) == 3

    blob = json.dumps(res.to_dict())
    assert '"material_name": "carbon_onyx"' in blob
    assert '"turn_radius_feasible": false' in blob


def test_validation_guards():
    cf = get_continuous_fiber_preset('carbon_onyx')
    with pytest.raises(ValueError, match='fiber_volume_fraction'):
        compute_ply_micromechanics(cf, fiber_volume_fraction=0.95)
    with pytest.raises(ValueError, match='fill_pattern'):
        analyze_continuous_fiber_layup(ContinuousFiberLayupSpec(cf, 100.0, 25.0, fill_pattern='gyroid'))
    with pytest.raises(ValueError, match='core_infill_fraction'):
        analyze_continuous_fiber_layup(ContinuousFiberLayupSpec(cf, 100.0, 25.0, core_infill_fraction=1.2))
    with pytest.raises(ValueError, match='Total layer count'):
        analyze_continuous_fiber_layup(
            ContinuousFiberLayupSpec(
                cf, 100.0, 25.0, floor_layers=0, roof_layers=0,
                lower_fiber_layers=0, upper_fiber_layers=0, core_matrix_layers=0,
            )
        )


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.additive.continuous_fiber_3dp; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
