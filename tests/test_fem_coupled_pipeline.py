"""Tests for kenforma.fem.coupled_pipeline (zero OCC/PyQt6/OpenGL/gmsh)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.coupled_pipeline import (
    CoupledThermoFatigueResult,
    run_coupled_thermo_fatigue,
)
from kenforma.fem.fatigue_and_bolts import StressCycleBlock, analyze_fatigue
from kenforma.physics.thermal_transfer import ThermalLayer
from kenforma.units import mm


class TestCoupledThermoFatigue:
    def test_zero_restraint_matches_pure_mechanical_fatigue(self) -> None:
        wall = [ThermalLayer('steel_wall', 10.0 * mm, 50.0)]
        coupled = run_coupled_thermo_fatigue(
            layers=wall,
            area_mm2=10000.0,
            t_hot_c=280.0,
            t_cold_c=60.0,
            reference_temp_c=20.0,
            elastic_modulus_gpa=205.0,
            cte_per_c=12e-6,
            restraint_factor=0.0,
            mechanical_amp_mpa=360.0,
            mechanical_mean_mpa=80.0,
            cycles=50_000.0,
            fatigue_material='steel_4140',
            correction='goodman',
        )
        pure = analyze_fatigue(
            [StressCycleBlock('mech', 440.0, -280.0, 50_000.0)],
            'steel_4140',
            correction='goodman',
        )
        assert isinstance(coupled, CoupledThermoFatigueResult)
        assert math.isclose(coupled.thermal_stress_mpa, 0.0, abs_tol=1e-12)
        assert math.isclose(coupled.combined_mean_mpa, 80.0, rel_tol=1e-12)
        assert math.isclose(coupled.miner_damage, pure.total_damage, rel_tol=1e-12)
        assert math.isclose(
            coupled.cycles_to_failure, pure.blocks[0].cycles_to_failure, rel_tol=1e-12
        )
        assert math.isclose(coupled.safety_factor, pure.safety_factor, rel_tol=1e-12)
        payload = coupled.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_higher_hot_temp_increases_thermal_mean_and_reduces_life(self) -> None:
        wall = [ThermalLayer('al_wall', 8.0 * mm, 167.0)]
        cool = run_coupled_thermo_fatigue(
            layers=wall,
            area_mm2=5000.0,
            t_hot_c=80.0,
            t_cold_c=30.0,
            reference_temp_c=20.0,
            elastic_modulus_gpa=69.0,
            cte_per_c=23.6e-6,
            restraint_factor=0.45,
            mechanical_amp_mpa=95.0,
            mechanical_mean_mpa=20.0,
            cycles=100_000.0,
            fatigue_material='aluminum_6061_t6',
            correction='goodman',
        )
        hot = run_coupled_thermo_fatigue(
            layers=wall,
            area_mm2=5000.0,
            t_hot_c=260.0,
            t_cold_c=30.0,
            reference_temp_c=20.0,
            elastic_modulus_gpa=69.0,
            cte_per_c=23.6e-6,
            restraint_factor=0.45,
            mechanical_amp_mpa=95.0,
            mechanical_mean_mpa=20.0,
            cycles=100_000.0,
            fatigue_material='aluminum_6061_t6',
            correction='goodman',
        )
        assert hot.avg_wall_temp_c > cool.avg_wall_temp_c
        assert hot.thermal_stress_mpa > cool.thermal_stress_mpa
        assert hot.combined_mean_mpa > cool.combined_mean_mpa
        assert hot.cycles_to_failure < cool.cycles_to_failure
        assert hot.miner_damage > cool.miner_damage
        assert hot.safety_factor < cool.safety_factor

    def test_multilayer_insulation_lowers_structural_temp_and_extends_life(self) -> None:
        bare_steel = [ThermalLayer('steel', 10.0 * mm, 50.0)]
        insulated = [
            ThermalLayer('ceramic_barrier', 4.0 * mm, 0.5),
            ThermalLayer('steel', 10.0 * mm, 50.0),
        ]
        bare_res = run_coupled_thermo_fatigue(
            layers=bare_steel,
            area_mm2=10000.0,
            t_hot_c=400.0,
            t_cold_c=40.0,
            reference_temp_c=20.0,
            elastic_modulus_gpa=205.0,
            cte_per_c=12e-6,
            restraint_factor=0.5,
            mechanical_amp_mpa=320.0,
            mechanical_mean_mpa=50.0,
            cycles=50_000.0,
            fatigue_material='steel_4140',
            correction='goodman',
            h_hot_w_m2k=200.0,
            h_cold_w_m2k=150.0,
        )
        ins_res = run_coupled_thermo_fatigue(
            layers=insulated,
            area_mm2=10000.0,
            t_hot_c=400.0,
            t_cold_c=40.0,
            reference_temp_c=20.0,
            elastic_modulus_gpa=205.0,
            cte_per_c=12e-6,
            restraint_factor=0.5,
            mechanical_amp_mpa=320.0,
            mechanical_mean_mpa=50.0,
            cycles=50_000.0,
            fatigue_material='steel_4140',
            correction='goodman',
            h_hot_w_m2k=200.0,
            h_cold_w_m2k=150.0,
            structural_layer_index=-1,
        )
        # Insulation lowers heat flux and structural steel temperature -> longer life
        assert ins_res.thermal.heat_transfer_w < bare_res.thermal.heat_transfer_w
        assert ins_res.avg_wall_temp_c < bare_res.avg_wall_temp_c
        assert ins_res.thermal_stress_mpa < bare_res.thermal_stress_mpa
        assert ins_res.cycles_to_failure > bare_res.cycles_to_failure
        assert ins_res.miner_damage < bare_res.miner_damage
        assert ins_res.regime in ('infinite_life', 'finite_life')

    def test_infinite_life_and_failed_regimes(self) -> None:
        wall = [ThermalLayer('steel', 10.0 * mm, 50.0)]
        inf_res = run_coupled_thermo_fatigue(
            wall, 10000.0, 40.0, 20.0, 20.0, 205.0, 12e-6, 0.2,
            mechanical_amp_mpa=50.0, mechanical_mean_mpa=10.0,
            cycles=1e6, fatigue_material='steel_4140',
        )
        assert inf_res.regime == 'infinite_life'
        assert inf_res.to_dict()['cycles_to_failure'] is None

        fail_res = run_coupled_thermo_fatigue(
            wall, 10000.0, 500.0, 100.0, 20.0, 205.0, 12e-6, 0.9,
            mechanical_amp_mpa=450.0, mechanical_mean_mpa=200.0,
            cycles=1e6, fatigue_material='steel_4140',
        )
        assert fail_res.regime == 'failed'
        assert fail_res.fatigue.failed is True

    def test_invalid_inputs_refused(self) -> None:
        wall = [ThermalLayer('steel', 10.0 * mm, 50.0)]
        with pytest.raises(ValueError, match='restraint_factor'):
            run_coupled_thermo_fatigue(
                wall, 1000.0, 200.0, 50.0, 20.0, 205.0, 12e-6, 1.5,
                100.0, 20.0, 1e4, 'steel_4140',
            )
        with pytest.raises(ValueError, match='restraint_factor'):
            run_coupled_thermo_fatigue(
                wall, 1000.0, 200.0, 50.0, 20.0, 205.0, 12e-6, -0.1,
                100.0, 20.0, 1e4, 'steel_4140',
            )
        with pytest.raises(ValueError, match='reference_temp_c'):
            run_coupled_thermo_fatigue(
                wall, 1000.0, 200.0, 50.0, -300.0, 205.0, 12e-6, 0.5,
                100.0, 20.0, 1e4, 'steel_4140',
            )
        with pytest.raises(KeyError, match='Unknown fatigue_material'):
            run_coupled_thermo_fatigue(
                wall, 1000.0, 200.0, 50.0, 20.0, 205.0, 12e-6, 0.5,
                100.0, 20.0, 1e4, 'adamantium',
            )
        with pytest.raises(IndexError, match='structural_layer_index'):
            run_coupled_thermo_fatigue(
                wall, 1000.0, 200.0, 50.0, 20.0, 205.0, 12e-6, 0.5,
                100.0, 20.0, 1e4, 'steel_4140', structural_layer_index=3,
            )


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl_gmsh(self) -> None:
        code = (
            "import sys; "
            "from kenforma.fem.coupled_pipeline import run_coupled_thermo_fatigue; "
            "from kenforma.physics.thermal_transfer import ThermalLayer; "
            "from kenforma.units import mm; "
            "r = run_coupled_thermo_fatigue([ThermalLayer('s', 10 * mm, 50.0)], "
            "10000.0, 200.0, 40.0, 20.0, 205.0, 12e-6, 0.3, 150.0, 20.0, 1e5, 'steel_4140'); "
            "assert r.thermal_stress_mpa > 0; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL', 'gmsh'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
