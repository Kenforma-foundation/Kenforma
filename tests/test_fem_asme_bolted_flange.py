"""Tests for kenforma.fem.asme_bolted_flange (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.asme_bolted_flange import (
    ASMEFlangeSpec,
    analyze_asme_bolted_flange,
    compute_effective_gasket_geometry,
    taylor_forge_y_factor,
)
from kenforma.units import inch, mm


def test_gasket_effective_width_narrow_vs_wide_and_taylor_forge_y() -> None:
    # Narrow gasket: N = 10 mm -> b0 = 5 mm <= 6.35 -> b = 5 mm, G = mean diameter
    g_narrow = compute_effective_gasket_geometry(150.0 * mm, 170.0 * mm)
    assert g_narrow.basic_width_b0_mm == pytest.approx(5.0, abs=1e-12)
    assert g_narrow.effective_width_b_mm == pytest.approx(5.0, abs=1e-12)
    assert g_narrow.reaction_diameter_g_mm == pytest.approx(160.0, abs=1e-12)

    # Wide gasket: N = 20 mm -> b0 = 10 mm > 6.35 -> b = 2.52 * sqrt(10), G = D_go - 2*b
    g_wide = compute_effective_gasket_geometry(150.0 * mm, 190.0 * mm)
    expected_b = 2.52 * math.sqrt(10.0)
    assert g_wide.effective_width_b_mm == pytest.approx(expected_b, rel=1e-12)
    assert g_wide.reaction_diameter_g_mm == pytest.approx(190.0 - 2.0 * expected_b, rel=1e-12)

    # Taylor Forge Y(K) decreases with K; exact ASME Fig 2-7.1 Y(1.5) = 4.961
    y15 = taylor_forge_y_factor(1.5)
    y20 = taylor_forge_y_factor(2.0)
    assert y15 == pytest.approx(4.961, rel=1e-3)
    assert y15 > y20 > 1.0


@pytest.mark.parametrize('gasket_name', ['spiral_wound_ss', 'ptfe_filled', 'compressed_graphite', 'ring_joint_metal'])
def test_all_gasket_presets_and_exact_bolt_load_equations(gasket_name: str) -> None:
    spec = ASMEFlangeSpec(
        flange_od=280.0 * mm,
        flange_id=150.0 * mm,
        bolt_circle_diameter=240.0 * mm,
        flange_thickness=50.0 * mm,
        gasket_id=155.0 * mm,
        gasket_od=185.0 * mm,
        num_bolts=12,
        bolt_root_diameter=18.0 * mm,
        design_pressure_mpa=4.0,
        gasket=gasket_name,
    )
    res = analyze_asme_bolted_flange(spec)
    assert res.bolt_load_operating_wm1_n == pytest.approx(
        res.hydrostatic_end_force_n + res.gasket_compression_hp_n, rel=1e-12
    )
    expected_wm2 = math.pi * res.effective_width_b_mm * res.reaction_diameter_g_mm * res.gasket_y_mpa
    assert res.bolt_load_seating_wm2_n == pytest.approx(expected_wm2, rel=1e-12)
    assert res.actual_bolt_area_ab_mm2 == pytest.approx(12.0 * 0.25 * math.pi * (18.0 ** 2), rel=1e-12)
    assert res.passes_asme is True
    assert json.loads(json.dumps(res.to_dict()))['gasket_name'] == gasket_name


def test_thickness_scaling_hub_stress_and_underdesigned_failure() -> None:
    base = ASMEFlangeSpec(
        flange_od=280.0 * mm, flange_id=150.0 * mm, bolt_circle_diameter=240.0 * mm,
        flange_thickness=20.0 * mm, gasket_id=155.0 * mm, gasket_od=185.0 * mm,
        num_bolts=12, bolt_root_diameter=16.0 * mm, design_pressure_mpa=5.0,
    )
    thick = ASMEFlangeSpec(
        flange_od=280.0 * mm, flange_id=150.0 * mm, bolt_circle_diameter=240.0 * mm,
        flange_thickness=40.0 * mm, gasket_id=155.0 * mm, gasket_od=185.0 * mm,
        num_bolts=12, bolt_root_diameter=16.0 * mm, design_pressure_mpa=5.0,
    )
    r_base = analyze_asme_bolted_flange(base)
    r_thick = analyze_asme_bolted_flange(thick)
    # Tangential stress scales strictly as 1 / t^2
    assert r_thick.tangential_stress_op_mpa == pytest.approx(0.25 * r_base.tangential_stress_op_mpa, rel=1e-12)

    # Integral hub adds positive hub bending stress
    hub_spec = ASMEFlangeSpec(
        flange_od=280.0 * mm, flange_id=150.0 * mm, bolt_circle_diameter=240.0 * mm,
        flange_thickness=40.0 * mm, gasket_id=155.0 * mm, gasket_od=185.0 * mm,
        num_bolts=12, bolt_root_diameter=16.0 * mm, design_pressure_mpa=5.0,
        hub_thickness_g1=18.0 * mm,
    )
    r_hub = analyze_asme_bolted_flange(hub_spec)
    assert r_hub.hub_stress_op_mpa > 0.0 and r_hub.hub_stress_seat_mpa > 0.0

    # Under-bolted thin flange fails ASME check
    weak = ASMEFlangeSpec(
        flange_od=280.0 * mm, flange_id=150.0 * mm, bolt_circle_diameter=240.0 * mm,
        flange_thickness=10.0 * mm, gasket_id=155.0 * mm, gasket_od=185.0 * mm,
        num_bolts=4, bolt_root_diameter=8.0 * mm, design_pressure_mpa=10.0,
    )
    r_weak = analyze_asme_bolted_flange(weak)
    assert r_weak.bolts_pass is False
    assert r_weak.passes_asme is False


def test_inch_mm_parity_refusals_and_zero_occ_import_hygiene() -> None:
    s_mm = ASMEFlangeSpec(
        254.0 * mm, 127.0 * mm, 215.9 * mm, 38.1 * mm, 139.7 * mm, 165.1 * mm, 8, 19.05 * mm, 3.0
    )
    s_in = ASMEFlangeSpec(
        10.0 * inch, 5.0 * inch, 8.5 * inch, 1.5 * inch, 5.5 * inch, 6.5 * inch, 8, 0.75 * inch, 3.0
    )
    r_mm, r_in = analyze_asme_bolted_flange(s_mm), analyze_asme_bolted_flange(s_in)
    assert r_in.bolt_load_operating_wm1_n == pytest.approx(r_mm.bolt_load_operating_wm1_n, rel=1e-12)
    assert r_in.tangential_stress_op_mpa == pytest.approx(r_mm.tangential_stress_op_mpa, rel=1e-12)

    with pytest.raises(TypeError):
        compute_effective_gasket_geometry(150.0, 170.0 * mm)
    with pytest.raises(ValueError, match='must exceed'):
        compute_effective_gasket_geometry(180.0 * mm, 170.0 * mm)
    with pytest.raises(ValueError, match='Unknown gasket'):
        analyze_asme_bolted_flange(
            ASMEFlangeSpec(280.0 * mm, 150.0 * mm, 240.0 * mm, 30.0 * mm, 155.0 * mm, 185.0 * mm, 8, 16.0 * mm, 3.0, gasket='rubber_duck')
        )
    with pytest.raises(ValueError, match='num_bolts'):
        analyze_asme_bolted_flange(
            ASMEFlangeSpec(280.0 * mm, 150.0 * mm, 240.0 * mm, 30.0 * mm, 155.0 * mm, 185.0 * mm, 2, 16.0 * mm, 3.0)
        )

    code = (
        'import sys; '
        'import kenforma.fem.asme_bolted_flange as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_asme_bolted_flange")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
