"""Tests for kenforma.additive.graded_lattice_cost (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.graded_lattice_cost import (
    PowderBedCostSpec,
    analyze_graded_lattice,
    estimate_powder_bed_cost,
)
from kenforma.units import degree, inch, mm


class TestGradedLatticeSizing:
    def test_stretch_vs_bending_gibson_ashby_scaling_and_grading(self) -> None:
        # Uniform 20% density: stretch-dominated octet_truss (n=1) is stiffer than bending BCC (n=2)
        octet = analyze_graded_lattice([(20.0 * mm, 0.20)], topology='octet_truss')
        bcc = analyze_graded_lattice([(20.0 * mm, 0.20)], topology='bcc')
        assert octet.effective_column_modulus_gpa > bcc.effective_column_modulus_gpa
        assert octet.mass_savings_pct == pytest.approx(80.0, rel=1e-9)

        # Functionally graded gyroid stack: dense skin (0.45) + light core (0.20) + dense skin (0.45)
        graded = analyze_graded_lattice(
            [(5.0 * mm, 0.45), (20.0 * mm, 0.20), (5.0 * mm, 0.45)],
            topology='gyroid',
            axial_load_n=5000.0,
        )
        assert graded.total_height_mm == pytest.approx(30.0, rel=1e-9)
        assert graded.mean_relative_density == pytest.approx((5 * 0.45 + 20 * 0.20 + 5 * 0.45) / 30.0, rel=1e-9)
        # Weakest (middle) zone governs minimum safety factor
        assert graded.min_safety_factor == pytest.approx(graded.zones[1].zone_safety_factor, rel=1e-9)
        assert graded.axial_deflection_mm > 0.0

        # Inch/mm Pint parity
        g_in = analyze_graded_lattice([(1.0 * inch, 0.25)], topology='diamond')
        g_mm = analyze_graded_lattice([(25.4 * mm, 0.25)], topology='diamond')
        assert g_in.axial_deflection_mm == pytest.approx(g_mm.axial_deflection_mm, rel=1e-9)

        payload = graded.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_graded_lattice_refusals(self) -> None:
        with pytest.raises(ValueError, match='at least one'):
            analyze_graded_lattice([])
        with pytest.raises(TypeError, match='Pint length Quantity'):
            analyze_graded_lattice([(10.0, 0.25)])
        with pytest.raises(TypeError, match='length dimensionality'):
            analyze_graded_lattice([(10.0 * degree, 0.25)])
        with pytest.raises(ValueError, match='Unknown lattice topology'):
            analyze_graded_lattice([(10.0 * mm, 0.25)], topology='honeycomb_fake')
        with pytest.raises(ValueError, match='in \\(0, 1\\]'):
            analyze_graded_lattice([(10.0 * mm, 1.5)])


class TestPowderBedEconomics:
    def test_batch_amortization_and_powder_recycling_savings(self) -> None:
        single = estimate_powder_bed_cost(PowderBedCostSpec(
            part_volume_cm3=25.0,
            support_volume_cm3=5.0,
            build_height=80.0 * mm,
            batch_size=1,
            recycle_blend_ratio=0.70,
        ))
        batch10 = estimate_powder_bed_cost(PowderBedCostSpec(
            part_volume_cm3=25.0,
            support_volume_cm3=5.0,
            build_height=80.0 * mm,
            batch_size=10,
            recycle_blend_ratio=0.70,
        ))
        # Batching amortizes setup, recoating, and sieve loss -> much lower unit cost
        assert batch10.unit_part_cost_usd < single.unit_part_cost_usd
        assert batch10.powder_utilization_pct > single.powder_utilization_pct

        # All-virgin powder (recycle_blend_ratio=0.0) costs more than 70% recycled blend
        virgin_only = estimate_powder_bed_cost(PowderBedCostSpec(
            part_volume_cm3=25.0,
            support_volume_cm3=5.0,
            build_height=80.0 * mm,
            batch_size=10,
            recycle_blend_ratio=0.0,
        ))
        assert virgin_only.powder_cost_usd > batch10.powder_cost_usd

        # Inch/mm Pint parity
        c_in = estimate_powder_bed_cost(PowderBedCostSpec(25.0, 5.0, 2.0 * inch, batch_size=4))
        c_mm = estimate_powder_bed_cost(PowderBedCostSpec(25.0, 5.0, 50.8 * mm, batch_size=4))
        assert c_in.unit_part_cost_usd == pytest.approx(c_mm.unit_part_cost_usd, rel=1e-9)

        with pytest.raises(ValueError, match='exceeds build-chamber cake'):
            estimate_powder_bed_cost(PowderBedCostSpec(500.0, 0.0, 10.0 * mm, build_plate_area_cm2=100.0, batch_size=2))

        payload = batch10.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.additive.graded_lattice_cost import "
            "analyze_graded_lattice, estimate_powder_bed_cost, PowderBedCostSpec; "
            "from kenforma.units import mm; "
            "assert analyze_graded_lattice([(10*mm, 0.3)]).mass_savings_pct > 50; "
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
