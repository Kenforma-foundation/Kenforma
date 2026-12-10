"""
tests/test_fem_thermal_modal.py
===============================
Plain-tier tests for Sprint 8 Simulation / FEM Expansion:
``SteadyStateThermalStudy`` and ``ModalStudy`` (``kenforma.fem.thermal_modal``).

Covers:
- Thermal material presets & strict Pint Quantity validation (bare floats refused)
- Deterministic MOOSE ``HeatConduction`` and ``Eigenvalue`` ``.i`` deck syntax
- Exact 1-D steady-state thermal conduction/convection analytic verification
- Exact Euler-Bernoulli cantilever & simply-supported beam natural frequencies
- JSON round-trip for AI/MCP consumption
- Fresh-subprocess zero-OCC / zero-gmsh import probe
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys

import pytest

from kenforma.fem import (
    ALUMINUM_6061_T6,
    COPPER_C110,
    STEEL_1018,
    THERMAL_MATERIALS,
    TITANIUM_6AL4V,
    ConvectionBC,
    FixedDisplacementBC,
    FixedTemperatureBC,
    HeatFluxBC,
    InternalHeatGeneration,
    ModalStudy,
    SteadyStateThermalStudy,
)
from kenforma.units import _ureg, meter, mm

K = _ureg.kelvin
W = _ureg.watt


class TestSteadyStateThermalStudy:

    def test_material_presets_and_moose_heat_conduction_deck(self):
        assert set(THERMAL_MATERIALS) == {
            'ALUMINUM_6061_T6',
            'STEEL_1018',
            'TITANIUM_6AL4V',
            'COPPER_C110',
        }
        assert COPPER_C110.thermal_conductivity_w_mk > ALUMINUM_6061_T6.thermal_conductivity_w_mk
        assert STEEL_1018.thermal_conductivity_w_mk > TITANIUM_6AL4V.thermal_conductivity_w_mk

        study = SteadyStateThermalStudy(
            'heatsink',
            material='ALUMINUM_6061_T6',
            fixed_temperatures=[FixedTemperatureBC('Base.bottom', 350.0 * K)],
            heat_fluxes=[HeatFluxBC('Base.top', 5000.0 * W / (meter ** 2))],
            convections=[ConvectionBC('Base.side_0', 25.0 * W / (meter ** 2 * K), 295.0 * K)],
            heat_generations=[InternalHeatGeneration(1e5 * W / (meter ** 3))],
            name='heatsink_thermal',
        )
        deck = study.generate_moose_deck()
        for expected in (
            '[Mesh]',
            '[Variables]',
            'type = HeatConduction',
            'type = HeatSource',
            'type = GenericConstantMaterial',
            'type = DirichletBC',
            'type = NeumannBC',
            'type = ConvectiveHeatFluxBC',
            'type = Steady',
            '[Postprocessors]',
            'exodus = true',
        ):
            assert expected in deck

        # Strictly JSON-serializable for AI/MCP
        parsed = json.loads(json.dumps(study.to_dict()))
        assert parsed['study_kind'] == 'steady_state_thermal'
        assert parsed['material']['name'] == 'ALUMINUM_6061_T6'

    def test_exact_1d_conduction_and_convection_analytic(self):
        # 1. Pure 1-D conduction across L = 100 mm aluminum slab (k = 167 W/(m*K))
        # T0 = 400 K, T1 = 300 K -> q'' = 167 * 100 / 0.1 = 167,000 W/m^2
        s_cond = SteadyStateThermalStudy(
            'slab',
            material='ALUMINUM_6061_T6',
            fixed_temperatures=[
                FixedTemperatureBC('Slab.bottom', 400.0 * K),
                FixedTemperatureBC('Slab.top', 300.0 * K),
            ],
        )
        res = s_cond.solve_1d_analytic(100.0 * mm, cross_section_area=0.01 * (meter ** 2))
        assert res.delta_t_k == pytest.approx(100.0, rel=1e-9)
        assert res.heat_flux_w_m2 == pytest.approx(167000.0, rel=1e-9)
        assert res.total_heat_rate_w == pytest.approx(1670.0, rel=1e-9)

        # 2. Fixed T0 + applied heat flux -> deltaT = q'' * L / k
        s_flux = SteadyStateThermalStudy(
            'rod',
            material='COPPER_C110',
            fixed_temperatures=[FixedTemperatureBC('Rod.left', 300.0 * K)],
            heat_fluxes=[HeatFluxBC('Rod.right', 38800.0 * W / (meter ** 2))],
        )
        res_f = s_flux.solve_1d_analytic(200.0 * mm)
        # 38800 * 0.2 / 388 = 20 K rise
        assert res_f.delta_t_k == pytest.approx(20.0, rel=1e-9)
        assert res_f.t_max_k == pytest.approx(320.0, rel=1e-9)

        # 3. Conduction + convection series resistance: R'' = L/k + 1/h
        s_conv = SteadyStateThermalStudy(
            'fin',
            material='STEEL_1018',
            fixed_temperatures=[FixedTemperatureBC('Fin.base', 380.0 * K)],
            convections=[ConvectionBC('Fin.tip', 50.0 * W / (meter ** 2 * K), 300.0 * K)],
        )
        res_c = s_conv.solve_1d_analytic(51.9 * mm)
        # L/k = 0.0519/51.9 = 0.001; 1/h = 0.02 -> R'' = 0.021 -> q'' = 80 / 0.021
        assert res_c.thermal_resistance_k_m2_per_w == pytest.approx(0.021, rel=1e-6)
        assert res_c.heat_flux_w_m2 == pytest.approx(80.0 / 0.021, rel=1e-6)

    def test_thermal_pint_refusals_and_well_posed_check(self):
        with pytest.raises(TypeError):
            FixedTemperatureBC('Face.a', 300.0)
        with pytest.raises(TypeError):
            HeatFluxBC('Face.a', 5000.0)
        with pytest.raises(TypeError):
            ConvectionBC('Face.a', 25.0, 300.0 * K)
        with pytest.raises(TypeError):
            InternalHeatGeneration(1e5)
        with pytest.raises(ValueError, match='well-posed'):
            SteadyStateThermalStudy(
                'ill_posed',
                heat_fluxes=[HeatFluxBC('Face.a', 100.0 * W / (meter ** 2))],
            )


class TestModalStudy:

    def test_modal_moose_eigenvalue_deck_and_beam_frequencies(self):
        study = ModalStudy(
            'cantilever_beam',
            material='ALUMINUM_6061_T6',
            n_modes=4,
            fixed_displacements=[FixedDisplacementBC('Beam.root')],
            name='beam_modal',
        )
        deck = study.generate_moose_deck()
        for expected in (
            'type = Eigenvalue',
            'n_eigen_pairs = 4',
            'type = ComputeIsotropicElasticityTensor',
            'type = DirichletBC',
            'type = Eigenvalues',
            'exodus = true',
        ):
            assert expected in deck

        # Exact cantilever beam: L=200 mm, w=20 mm, h=10 mm, Aluminum 6061-T6
        L, w, h = 0.2, 0.02, 0.01
        E = ALUMINUM_6061_T6.youngs_modulus_pa
        rho = ALUMINUM_6061_T6.density_kg_m3
        I = (w * h ** 3) / 12.0
        A = w * h
        f1_expected = ((1.875104068711961 ** 2) / (2.0 * math.pi * L * L)) * math.sqrt(E * I / (rho * A))

        cant = study.solve_beam_modes(200.0 * mm, 20.0 * mm, 10.0 * mm, support='cantilever')
        assert cant.n_modes == 4
        assert cant.frequencies_hz[0] == pytest.approx(f1_expected, rel=1e-6)
        assert list(cant.frequencies_hz) == sorted(cant.frequencies_hz)
        assert cant.periods_s[0] == pytest.approx(1.0 / f1_expected, rel=1e-6)

        # Simply supported fundamental frequency: (pi^2 / (2*pi*L^2)) * sqrt(EI / rhoA)
        ss = study.solve_beam_modes(200.0 * mm, 20.0 * mm, 10.0 * mm, support='simply_supported')
        f1_ss = ((math.pi ** 2) / (2.0 * math.pi * L * L)) * math.sqrt(E * I / (rho * A))
        assert ss.frequencies_hz[0] == pytest.approx(f1_ss, rel=1e-6)
        assert ss.frequencies_hz[1] == pytest.approx(4.0 * f1_ss, rel=1e-6)

        # Strictly JSON-serializable
        parsed = json.loads(json.dumps(study.to_dict()))
        assert parsed['study_kind'] == 'modal'
        assert parsed['n_modes'] == 4

    def test_modal_validation_and_zero_occ_gmsh_import_probe(self):
        with pytest.raises(ValueError):
            ModalStudy('x', n_modes=0)
        with pytest.raises(ValueError):
            FixedDisplacementBC('Face.a', dofs=('q',))

        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        code = (
            'import sys; '
            'from kenforma.fem import SteadyStateThermalStudy, ModalStudy, THERMAL_MATERIALS; '
            'assert len(THERMAL_MATERIALS) == 4; '
            'assert not any(m == "OCC" or m.startswith("OCC.") for m in sys.modules); '
            'assert not any(m == "gmsh" or m.startswith("gmsh.") for m in sys.modules); '
            'print("FEM_PROBE_OK")'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'FEM_PROBE_OK' in proc.stdout
