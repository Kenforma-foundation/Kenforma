"""Tests for kenforma.routing.pcb_thermal_emi (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.pcb_thermal_emi import (
    analyze_emi_shielding,
    analyze_pcb_trace,
    analyze_thermal_via_array,
)
from kenforma.units import degree, inch, mm


class TestPCBTraceAmpacity:
    def test_external_vs_internal_and_ohm_joule_laws(self) -> None:
        # 1 oz copper ~ 0.035 mm thick, 2.0 mm wide, 100 mm long, 3 A
        ext = analyze_pcb_trace(2.0 * mm, 0.035 * mm, 100.0 * mm, 3.0, layer='external')
        intr = analyze_pcb_trace(2.0 * mm, 0.035 * mm, 100.0 * mm, 3.0, layer='internal')

        # External layer carries 2x current of internal for same 10C rise
        assert ext.max_current_10c_a == pytest.approx(2.0 * intr.max_current_10c_a, rel=1e-9)
        assert intr.temp_rise_c > ext.temp_rise_c
        assert ext.voltage_drop_v == pytest.approx(3.0 * ext.resistance_ohm, rel=1e-9)
        assert ext.power_loss_w == pytest.approx(9.0 * ext.resistance_ohm, rel=1e-9)

        # Inch/mm Pint parity
        ext_in = analyze_pcb_trace(0.1 * inch, 0.0014 * inch, 4.0 * inch, 2.0)
        ext_mm = analyze_pcb_trace(2.54 * mm, 0.03556 * mm, 101.6 * mm, 2.0)
        assert ext_in.resistance_ohm == pytest.approx(ext_mm.resistance_ohm, rel=1e-9)

        payload = ext.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_trace_refusals(self) -> None:
        with pytest.raises(TypeError, match='Pint length Quantity'):
            analyze_pcb_trace(2.0, 0.035 * mm, 50.0 * mm, 1.0)
        with pytest.raises(TypeError, match='length dimensionality'):
            analyze_pcb_trace(2.0 * degree, 0.035 * mm, 50.0 * mm, 1.0)
        with pytest.raises(ValueError, match='external'):
            analyze_pcb_trace(2.0 * mm, 0.035 * mm, 50.0 * mm, 1.0, layer='buried')


class TestThermalViaArray:
    def test_parallel_via_scaling_and_fr4_parallel_conduction(self) -> None:
        r1 = analyze_thermal_via_array(1, 0.3 * mm, 0.025 * mm, 1.6 * mm, power_w=5.0)
        r9 = analyze_thermal_via_array(9, 0.3 * mm, 0.025 * mm, 1.6 * mm, power_w=5.0)
        assert r9.via_array_r_th_c_per_w == pytest.approx(r1.single_via_r_th_c_per_w / 9.0, rel=1e-9)
        assert r9.delta_t_c == pytest.approx(5.0 * r9.total_r_th_c_per_w, rel=1e-9)

        # Adding parallel FR4 conduction reduces total R_th slightly
        r9_fr4 = analyze_thermal_via_array(
            9, 0.3 * mm, 0.025 * mm, 1.6 * mm, power_w=5.0, pad_area_mm2=25.0,
        )
        assert r9_fr4.fr4_r_th_c_per_w is not None
        assert r9_fr4.total_r_th_c_per_w < r9.total_r_th_c_per_w

        with pytest.raises(ValueError, match='drill_diameter'):
            analyze_thermal_via_array(4, 0.3 * mm, 0.16 * mm, 1.6 * mm, power_w=2.0)

        payload = r9_fr4.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestEMIShielding:
    def test_schelkunoff_absorption_and_slot_aperture_degradation(self) -> None:
        # 1 mm aluminum at 100 MHz -> thick relative to skin depth (~8.2 um), B ~ 0 dB
        solid = analyze_emi_shielding(1.0 * mm, 100e6, material='aluminum')
        assert solid.skin_depth_mm == pytest.approx(0.0082, rel=0.05)
        assert solid.absorption_loss_db > 100.0
        assert solid.multiple_reflection_db == pytest.approx(0.0, abs=1e-6)
        assert solid.wall_se_db == pytest.approx(
            solid.reflection_loss_db + solid.absorption_loss_db + solid.multiple_reflection_db,
            rel=1e-9,
        )

        # Adding a 50 mm un-deepened slot degrades effective SE dramatically
        slotted = analyze_emi_shielding(
            1.0 * mm, 100e6, material='aluminum', slot_length=50.0 * mm,
        )
        assert slotted.slot_se_db is not None
        assert slotted.effective_se_db == pytest.approx(slotted.slot_se_db, rel=1e-9)
        assert slotted.effective_se_db < solid.wall_se_db

        # Deep waveguide chimney slot adds 27.3 * (d / L) dB attenuation
        chimney = analyze_emi_shielding(
            1.0 * mm, 100e6, material='aluminum', slot_length=50.0 * mm, slot_depth=25.0 * mm,
        )
        assert chimney.slot_se_db == pytest.approx(slotted.slot_se_db + 27.3 * 0.5, rel=1e-9)

        # Electrically thin foil at 10 kHz has negative multiple-reflection correction B < 0
        thin = analyze_emi_shielding(0.05 * mm, 10e3, material='copper')
        assert thin.multiple_reflection_db < 0.0

        with pytest.raises(ValueError, match='Unknown EMI shield material'):
            analyze_emi_shielding(1.0 * mm, 1e6, material='wood')

        payload = chimney.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.routing.pcb_thermal_emi import "
            "analyze_pcb_trace, analyze_thermal_via_array, analyze_emi_shielding; "
            "from kenforma.units import mm; "
            "assert analyze_emi_shielding(1.0 * mm, 1e6).wall_se_db > 50.0; "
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
