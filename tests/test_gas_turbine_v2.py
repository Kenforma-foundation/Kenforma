"""End-to-end tests for the Gas Turbine Engine v2 modern showcase."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.runner import kenforma_check

REPO_ROOT = Path(__file__).resolve().parent.parent
SHOWCASE_DIR = REPO_ROOT / 'examples' / 'gas_turbine_v2'
SHOWCASE_MOD_PATH = SHOWCASE_DIR / 'turbine_v2.py'
SHOWCASE_KF_PATH = SHOWCASE_DIR / 'gas_turbine_v2.kenforma'


def _load_showcase():
    spec = importlib.util.spec_from_file_location(
        'test_gas_turbine_v2_mod', str(SHOWCASE_MOD_PATH),
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestGasTurbineV2Plain:
    """Plain-tier (zero OCC) tests of the full Sprints 1–9 stack."""

    @pytest.mark.parametrize('thrust_class', ['30N', '60N', '100N'])
    def test_all_thrust_configs_build_and_solve_se3(self, thrust_class):
        mod = _load_showcase()
        bundle = mod.build_gas_turbine_assembly(thrust_class)

        assert bundle.config.thrust_class == thrust_class
        assert set(bundle.parts) == {
            'nose_cone', 'compressor', 'diffuser', 'combustor_liner',
            'ngv', 'shaft', 'casing', 'turbine_rotor', 'exhaust_nozzle',
        }
        assert bundle.config.n_compressor_blades == 8
        assert bundle.config.n_compressor_splitters == 8
        assert bundle.config.n_diffuser_vanes == 12
        assert bundle.config.n_ngv_vanes == 12
        assert bundle.config.n_turbine_blades == 12
        assert bundle.solve_result.converged is True
        assert bundle.solve_result.residual < 1e-6

        # Plugin features registered cleanly on parts
        assert any(f.kind == 'dome' for f in bundle.parts['nose_cone'].features)
        if thrust_class != '60N':
            assert any(f.kind == 'scale' for f in bundle.parts['nose_cone'].features)
        assert any(
            f.kind == 'fillet_setback' for f in bundle.parts['compressor'].features
        )
        assert any(
            f.kind == 'mid_surface' for f in bundle.parts['casing'].features
        )

    def test_hole_series_in_context_and_envelope(self):
        mod = _load_showcase()
        bundle = mod.build_gas_turbine_assembly('60N')

        # HoleSeries spans casing + exhaust_nozzle
        assert bundle.hole_series.name == 'AftFlangeBoltSeries'
        assert len(bundle.hole_series.entries) == 2
        assert bundle.hole_series.entries[0].stage.hole_type == 'counterbore'
        assert bundle.hole_series.entries[1].stage.hole_type == 'tapped'

        # InContextGraph resolved all 3 cross-part bearing refs
        assert len(bundle.in_context_graph.references) == 3
        assert len(bundle.in_context_graph.resolved) == 3
        order = bundle.in_context_graph.topological_order()
        assert order.index('casing') < order.index('shaft')

        # Nominal nacelle envelope keeps all 6 components inside
        assert bundle.envelope_result.mode == 'keep_in'
        assert bundle.envelope_result.passed is True

        # Undersized nacelle envelope must flag violations
        from kenforma.assembly import CylinderEnvelope, query_envelope

        tight = CylinderEnvelope(
            name='too_small',
            origin_m=(0.0, 0.0, 0.0),
            axis=(0.0, 0.0, 1.0),
            radius_m=0.010,
            height_m=0.010,
        )
        tight_res = query_envelope(bundle.assembly, tight, mode='keep_in')
        assert tight_res.passed is False

    def test_rotor_thermal_and_modal_fem_studies(self):
        mod = _load_showcase()
        cfg = mod.get_thrust_config('60N')
        fem_out = mod.run_rotor_fem_studies(cfg)

        assert '[Kernels]' in fem_out['thermal_deck']
        assert 'HeatConduction' in fem_out['thermal_deck']
        assert fem_out['thermal_analytic'].heat_flux_w_m2 > 0.0
        assert fem_out['thermal_analytic'].t_max_k > fem_out['thermal_analytic'].t_min_k
        assert fem_out['thermal_analytic'].delta_t_k > 0.0

        assert '[Executioner]' in fem_out['modal_deck']
        freqs = fem_out['modal_analytic'].frequencies_hz
        assert len(freqs) == 6
        assert freqs[0] > 0.0
        assert list(freqs) == sorted(freqs)

    def test_kenforma_check_passes_cleanly(self):
        exit_code = kenforma_check([str(SHOWCASE_KF_PATH)])
        assert exit_code == 0

    def test_fresh_subprocess_zero_occ_import(self):
        code = (
            'import importlib.util, sys\n'
            f'sys.path.insert(0, {str(REPO_ROOT)!r})\n'
            f'spec = importlib.util.spec_from_file_location("gtv2", {str(SHOWCASE_MOD_PATH)!r})\n'
            'mod = importlib.util.module_from_spec(spec)\n'
            'sys.modules[spec.name] = mod\n'
            'spec.loader.exec_module(mod)\n'
            'mod.run_rotor_fem_studies(mod.get_thrust_config("60N"))\n'
            'occ = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
            'assert not occ, f"Unexpected OCC imports: {occ}"\n'
            'print("ZERO_OCC_OK")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        assert 'ZERO_OCC_OK' in proc.stdout


@pytest.mark.occ
class TestGasTurbineV2Occ:
    """OCC-tier end-to-end B-Rep, DFM, and STEP AP242DIS PMI verification."""

    def test_full_occ_brep_dfm_and_ap242_pmi_roundtrip(self, tmp_path):
        mod = _load_showcase()
        res = mod.run_full_occ_verification('60N', out_dir=tmp_path)

        # All 9 aerospace hero solids pass BRepCheck_Analyzer.IsValid()
        assert len(res['hero_valid']) == 9
        for name, ok in res['hero_valid'].items():
            assert ok is True, f'{name} failed BRepCheck_Analyzer.IsValid()'

        # Layer-2 watertight B-Rep invariants pass on evaluated solids
        for name, report in res['brep_reports'].items():
            assert report.solids >= 1, f'{name} missing solid: {report}'
            assert report.faces > 0, f'{name} missing faces: {report}'
            assert report.volume_mm3 > 0.0, f'{name} non-positive volume: {report}'
            assert report.surface_area_mm2 > 0.0

        # DFM report analyzed turbine rotor faces
        dfm = res['dfm_rotor']
        assert len(dfm.draft.faces) > 0
        assert len(dfm.wall_thickness.faces) > 0

        # STEP AP242DIS PMI export + read round-trip
        assert res['pmi_export'].success is True
        assert res['pmi_step_path'].exists()
        assert 'AP242' in res['pmi_read'].schema
        assert len(res['pmi_read'].datums) >= 2
