"""Tests for Additive v7: Injection-Molding vs CNC vs 3DP Breakeven & Selector."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.process_breakeven import (
    PartManufacturingSpec,
    evaluate_manufacturing_processes,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing process_breakeven in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.additive.process_breakeven\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_polymer_breakeven_3dp_low_vol_to_injection_molding_high_vol() -> None:
    """Polymer part selects 3DP at N=10 and Injection_Molding at N=50000 with exact crossover."""
    spec = PartManufacturingSpec(
        part_volume_cm3=35.0, bounding_box_max_dim=120.0 * mm, min_wall_thickness=1.5 * mm,
        material_family='polymer',
    )
    low = evaluate_manufacturing_processes(spec, target_qty=10)
    high = evaluate_manufacturing_processes(spec, target_qty=50000)

    assert low.recommended_process in ('SLS', 'MJF', 'SLA')
    assert high.recommended_process == 'Injection_Molding'
    assert 'LPBF_metal' in low.infeasible_reasons
    assert 'Die_Casting' in low.infeasible_reasons
    assert low.volume_winners[100000] == 'Injection_Molding'

    # Exact pairwise breakeven verification: unit costs match at breakeven_qty
    by_name = {e.process_name: e for e in low.evaluations}
    im_cross = [b for b in low.breakevens if b.high_volume_process == 'Injection_Molding']
    assert len(im_cross) >= 1
    b0 = im_cross[0]
    assert by_name[b0.low_volume_process].unit_cost(b0.breakeven_qty) == pytest.approx(
        by_name[b0.high_volume_process].unit_cost(b0.breakeven_qty), rel=1e-9
    )

    md = high.to_markdown()
    assert '| Injection_Molding |' in md
    payload = json.loads(json.dumps(high.to_dict()))
    assert payload['recommended_process'] == 'Injection_Molding'


def test_metal_breakeven_and_feasibility_filters_with_inch_parity() -> None:
    """Metal part selects CNC/LPBF at low vol & Die_Casting at high vol; lead-time filters work."""
    spec_mm = PartManufacturingSpec(
        part_volume_cm3=50.0, bounding_box_max_dim=127.0 * mm, min_wall_thickness=2.54 * mm,
        material_family='metal',
    )
    spec_in = PartManufacturingSpec(
        part_volume_cm3=50.0, bounding_box_max_dim=5.0 * inch, min_wall_thickness=0.1 * inch,
        material_family='metal',
    )
    r_mm = evaluate_manufacturing_processes(spec_mm, target_qty=50000)
    r_in = evaluate_manufacturing_processes(spec_in, target_qty=50000)
    assert r_mm.recommended_process == 'Die_Casting'
    assert r_in.recommended_process == 'Die_Casting'
    assert r_in.evaluations[0].unit_cost_at_target_usd == pytest.approx(
        r_mm.evaluations[0].unit_cost_at_target_usd, rel=1e-9
    )

    # Tight lead time excludes Die_Casting (35 d)
    rush = PartManufacturingSpec(
        part_volume_cm3=50.0, bounding_box_max_dim=127.0 * mm, min_wall_thickness=2.54 * mm,
        material_family='metal', max_lead_time_days=10.0,
    )
    r_rush = evaluate_manufacturing_processes(rush, target_qty=50000)
    assert 'Die_Casting' in r_rush.infeasible_reasons
    assert r_rush.recommended_process in ('CNC_3axis', 'LPBF_metal')


def test_refusals_pint_types_and_invalid_inputs() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        PartManufacturingSpec(35.0, 120.0, 1.5 * mm)
    with pytest.raises(TypeError):
        PartManufacturingSpec(35.0, 120.0 * degree, 1.5 * mm)
    with pytest.raises(ValueError, match='material_family'):
        PartManufacturingSpec(35.0, 120.0 * mm, 1.5 * mm, material_family='wood')
    spec = PartManufacturingSpec(35.0, 120.0 * mm, 1.5 * mm)
    with pytest.raises(ValueError, match='target_qty'):
        evaluate_manufacturing_processes(spec, target_qty=0)
