"""Tests for kenforma.mold.injection_sizing (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.mold.injection_sizing import (
    POLYMER_PRESETS,
    STANDARD_GRAVITY_M_S2,
    ClampTonnageResult,
    CoolingTimeResult,
    InjectionSizingResult,
    ThermoplasticSpec,
    compute_clamp_tonnage,
    compute_cooling_time_s,
    resolve_polymer,
    size_injection_mold,
)
from kenforma.units import degree, inch, mm


class TestPolymerPresets:
    def test_required_presets_present_and_valid(self) -> None:
        expected = {
            'abs',
            'polycarbonate',
            'nylon_66',
            'polypropylene',
            'pom_acetal',
            'peek',
        }
        assert expected.issubset(set(POLYMER_PRESETS))
        for key in expected:
            spec = POLYMER_PRESETS[key]
            assert spec.key == key
            assert spec.melt_temp_c > spec.ejection_temp_c > spec.mold_temp_c
            assert spec.thermal_diffusivity_mm2_s > 0.0
            assert spec.cavity_pressure_mpa > 0.0
            assert spec.density_g_cm3 > 0.0
            assert spec.shrinkage_pct > 0.0
            assert 0.6 <= spec.gate_thickness_ratio <= 0.8
            d = spec.to_dict()
            assert d['key'] == key
            assert json.loads(json.dumps(d)) == d

    def test_resolve_polymer_normalization_and_errors(self) -> None:
        assert resolve_polymer('ABS') is POLYMER_PRESETS['abs']
        assert resolve_polymer('nylon-66') is POLYMER_PRESETS['nylon_66']
        assert resolve_polymer('  POM Acetal ') is POLYMER_PRESETS['pom_acetal']
        custom = ThermoplasticSpec(
            key='custom_tpu',
            name='Custom TPU',
            melt_temp_c=210.0,
            mold_temp_c=40.0,
            ejection_temp_c=75.0,
            thermal_diffusivity_mm2_s=0.09,
            cavity_pressure_mpa=40.0,
            density_g_cm3=1.18,
            shrinkage_pct=1.0,
            gate_thickness_ratio=0.72,
        )
        assert resolve_polymer(custom) is custom
        with pytest.raises(KeyError, match='Unknown polymer preset'):
            resolve_polymer('unobtainium')
        with pytest.raises(TypeError, match='preset name'):
            resolve_polymer(123)  # type: ignore[arg-type]

    def test_spec_rejects_unphysical_parameters(self) -> None:
        with pytest.raises(ValueError, match='melt_temp_c'):
            ThermoplasticSpec(
                key='bad', name='Bad', melt_temp_c=100.0, mold_temp_c=80.0,
                ejection_temp_c=110.0, thermal_diffusivity_mm2_s=0.1,
                cavity_pressure_mpa=50.0, density_g_cm3=1.0, shrinkage_pct=0.5,
            )
        with pytest.raises(ValueError, match='gate_thickness_ratio'):
            ThermoplasticSpec(
                key='bad_gate', name='Bad Gate', melt_temp_c=230.0, mold_temp_c=60.0,
                ejection_temp_c=90.0, thermal_diffusivity_mm2_s=0.1,
                cavity_pressure_mpa=50.0, density_g_cm3=1.0, shrinkage_pct=0.5,
                gate_thickness_ratio=0.5,
            )


class TestCoolingTime:
    def test_exact_1d_fourier_slab_equation(self) -> None:
        spec = POLYMER_PRESETS['abs']
        res = compute_cooling_time_s(2.5 * mm, 'abs')
        assert isinstance(res, CoolingTimeResult)
        expected = (
            (2.5 ** 2)
            / (math.pi ** 2 * spec.thermal_diffusivity_mm2_s)
            * math.log((4.0 / math.pi) * (spec.melt_temp_c - spec.mold_temp_c) / (spec.ejection_temp_c - spec.mold_temp_c))
        )
        assert math.isclose(res.cooling_time_s, expected, rel_tol=1e-12)
        assert math.isclose(res.wall_thickness_mm, 2.5, rel_tol=1e-12)
        assert res.polymer_key == 'abs'
        assert json.loads(json.dumps(res.to_dict())) == res.to_dict()

    def test_quadratic_wall_thickness_scaling(self) -> None:
        t1 = compute_cooling_time_s(1.5 * mm, 'polycarbonate').cooling_time_s
        t2 = compute_cooling_time_s(3.0 * mm, 'polycarbonate').cooling_time_s
        t3 = compute_cooling_time_s(4.5 * mm, 'polycarbonate').cooling_time_s
        assert math.isclose(t2 / t1, 4.0, rel_tol=1e-12)
        assert math.isclose(t3 / t1, 9.0, rel_tol=1e-12)

    def test_inch_vs_mm_equivalence(self) -> None:
        res_in = compute_cooling_time_s(0.1 * inch, 'nylon_66')
        res_mm = compute_cooling_time_s(2.54 * mm, 'nylon_66')
        assert math.isclose(res_in.wall_thickness_mm, res_mm.wall_thickness_mm, rel_tol=1e-12)
        assert math.isclose(res_in.cooling_time_s, res_mm.cooling_time_s, rel_tol=1e-12)

    def test_pint_type_and_value_refusals(self) -> None:
        for bad in (2.5, 3, True, '2.5mm', None):
            with pytest.raises(TypeError, match='length Quantity'):
                compute_cooling_time_s(bad, 'abs')
        with pytest.raises(TypeError, match='length Quantity'):
            compute_cooling_time_s(45.0 * degree, 'abs')
        with pytest.raises(ValueError, match='finite and > 0'):
            compute_cooling_time_s(0.0 * mm, 'abs')
        with pytest.raises(ValueError, match='finite and > 0'):
            compute_cooling_time_s(-1.0 * mm, 'abs')
        with pytest.raises(ValueError, match='finite and > 0'):
            compute_cooling_time_s(float('nan') * mm, 'abs')


class TestClampTonnage:
    def test_multi_cavity_linear_scaling_and_units(self) -> None:
        c1 = compute_clamp_tonnage(2500.0, 'abs', num_cavities=1, safety_factor=1.15)
        c4 = compute_clamp_tonnage(2500.0, 'abs', num_cavities=4, safety_factor=1.15)
        c8 = compute_clamp_tonnage(2500.0, 'abs', num_cavities=8, safety_factor=1.15)
        assert isinstance(c1, ClampTonnageResult)

        expected_kn = (2500.0 * POLYMER_PRESETS['abs'].cavity_pressure_mpa * 1.15) / 1000.0
        assert math.isclose(c1.force_kn, expected_kn, rel_tol=1e-12)
        assert math.isclose(c1.tonnage_metric, expected_kn / STANDARD_GRAVITY_M_S2, rel_tol=1e-12)

        assert math.isclose(c4.force_kn, 4.0 * c1.force_kn, rel_tol=1e-12)
        assert math.isclose(c4.tonnage_metric, 4.0 * c1.tonnage_metric, rel_tol=1e-12)
        assert math.isclose(c8.tonnage_metric, 8.0 * c1.tonnage_metric, rel_tol=1e-12)
        assert json.loads(json.dumps(c4.to_dict())) == c4.to_dict()

    def test_area_quantity_support(self) -> None:
        c_float = compute_clamp_tonnage(645.16, 'polypropylene', num_cavities=2)
        c_in2 = compute_clamp_tonnage(1.0 * inch ** 2, 'polypropylene', num_cavities=2)
        assert math.isclose(c_float.force_kn, c_in2.force_kn, rel_tol=1e-12)

    def test_invalid_inputs_refused(self) -> None:
        with pytest.raises(ValueError, match='finite and > 0'):
            compute_clamp_tonnage(0.0, 'abs')
        with pytest.raises(ValueError, match='finite and > 0'):
            compute_clamp_tonnage(-100.0, 'abs')
        with pytest.raises(TypeError, match='bool'):
            compute_clamp_tonnage(True, 'abs')
        with pytest.raises(TypeError, match='area Quantity'):
            compute_clamp_tonnage(5.0 * mm, 'abs')
        with pytest.raises(ValueError, match='>= 1'):
            compute_clamp_tonnage(1000.0, 'abs', num_cavities=0)
        with pytest.raises(TypeError, match='positive integer'):
            compute_clamp_tonnage(1000.0, 'abs', num_cavities=2.5)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match='>= 1.0'):
            compute_clamp_tonnage(1000.0, 'abs', safety_factor=0.9)


class TestPolymerComparisonsAndSizing:
    def test_abs_vs_peek_comparison(self) -> None:
        abs_res = size_injection_mold(
            part_mass_g=35.0,
            projected_area_mm2=4000.0,
            wall_thickness=2.5 * mm,
            polymer='abs',
            num_cavities=2,
        )
        peek_res = size_injection_mold(
            part_mass_g=35.0,
            projected_area_mm2=4000.0,
            wall_thickness=2.5 * mm,
            polymer='peek',
            num_cavities=2,
        )
        assert isinstance(abs_res, InjectionSizingResult)
        # PEEK has higher cavity pressure -> higher clamp tonnage
        assert peek_res.clamp_tonnage_metric > abs_res.clamp_tonnage_metric
        assert peek_res.clamp_force_kn > abs_res.clamp_force_kn
        # PEEK has higher thermal diffusivity -> faster cooling for same wall thickness
        assert peek_res.cooling_time_s < abs_res.cooling_time_s
        # PEEK has higher density -> smaller part volume for same mass
        assert peek_res.part_volume_cm3 < abs_res.part_volume_cm3
        # PEEK has higher nominal shrinkage than ABS
        assert peek_res.shrinkage_pct > abs_res.shrinkage_pct
        assert math.isclose(
            peek_res.shrinkage_scale_factor,
            1.0 + peek_res.shrinkage_pct / 100.0,
            rel_tol=1e-12,
        )

    def test_size_injection_mold_geometry_and_serialization(self) -> None:
        res = size_injection_mold(
            part_mass_g=40.0,
            projected_area_mm2=3200.0,
            wall_thickness=0.1 * inch,
            polymer='pom_acetal',
            num_cavities=4,
        )
        t_mm = 2.54
        assert math.isclose(res.wall_thickness_mm, t_mm, rel_tol=1e-12)
        assert math.isclose(res.gate_thickness_min_mm, 0.6 * t_mm, rel_tol=1e-12)
        assert math.isclose(res.gate_thickness_max_mm, 0.8 * t_mm, rel_tol=1e-12)
        assert res.gate_thickness_min_mm <= res.gate_thickness_mm <= res.gate_thickness_max_mm
        assert res.runner_diameter_mm >= 1.5 * t_mm
        assert res.shot_volume_cm3 > res.num_cavities * res.part_volume_cm3
        assert res.shot_mass_g > res.num_cavities * res.part_mass_g
        assert res.estimated_cycle_time_s > res.cooling_time_s
        assert math.isclose(
            res.estimated_cycle_time_s,
            res.cooling_time_s + res.fill_pack_time_s + res.mold_open_close_s,
            rel_tol=1e-12,
        )
        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload
        assert payload['polymer_key'] == 'pom_acetal'
        assert payload['num_cavities'] == 4
        assert payload['cooling']['polymer_key'] == 'pom_acetal'
        assert payload['clamp']['num_cavities'] == 4

    def test_size_injection_mold_refuses_bad_mass_or_wall(self) -> None:
        with pytest.raises(ValueError, match='finite and > 0'):
            size_injection_mold(0.0, 2000.0, 2.0 * mm, 'abs')
        with pytest.raises(TypeError, match='length Quantity'):
            size_injection_mold(20.0, 2000.0, 2.0, 'abs')


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "import kenforma.mold.injection_sizing as m; "
            "from kenforma.units import mm; "
            "r = m.size_injection_mold(25.0, 2000.0, 2.0 * mm, 'abs', num_cavities=2); "
            "assert r.cooling_time_s > 0 and r.clamp_tonnage_metric > 0; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
