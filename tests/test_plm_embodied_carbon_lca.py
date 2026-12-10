"""Tests for PLM v7 embodied carbon footprint (CO2e LCA) & Material Circularity Indicator."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm.embodied_carbon_lca import (
    BOMCarbonReport,
    LCAPartSpec,
    evaluate_bom_carbon_lca,
)


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.plm.embodied_carbon_lca import LCAPartSpec, evaluate_bom_carbon_lca\n'
        'assert callable(evaluate_bom_carbon_lca)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_bom_carbon_lca_virgin_vs_recycled_and_freight_modes():
    virgin_bom = [
        LCAPartSpec('HSG-01', 'Main Housing', 'al_6061_virgin', 'cnc_5axis', 2.0, qty=1, buy_to_fly_ratio=2.5, freight_mode='air', freight_distance_km=4000.0),
        LCAPartSpec('CVR-02', 'Top Cover', 'abs', 'injection_molding', 0.4, qty=1, buy_to_fly_ratio=1.1, freight_mode='truck', freight_distance_km=500.0),
    ]
    recycled_bom = [
        LCAPartSpec('HSG-01', 'Main Housing', 'al_6061_recycled', 'cnc_5axis', 2.0, qty=1, buy_to_fly_ratio=2.5, freight_mode='sea', freight_distance_km=4000.0),
        LCAPartSpec('CVR-02', 'Top Cover', 'abs', 'injection_molding', 0.4, qty=1, buy_to_fly_ratio=1.1, freight_mode='truck', freight_distance_km=500.0),
    ]
    r_virg = evaluate_bom_carbon_lca('Actuator Unit', 'A', virgin_bom, grid_co2e_kg_per_kwh=0.45)
    r_rec = evaluate_bom_carbon_lca('Actuator Unit', 'B', recycled_bom, grid_co2e_kg_per_kwh=0.10)

    assert isinstance(r_virg, BOMCarbonReport)
    assert r_virg.hotspot_part_number == 'HSG-01'
    assert r_virg.total_finished_mass_kg == pytest.approx(2.4)
    assert r_rec.total_co2e_kg < 0.35 * r_virg.total_co2e_kg
    assert r_rec.weighted_mci > r_virg.weighted_mci
    assert 0.1 <= r_virg.weighted_mci <= 1.0
    assert 0.1 <= r_rec.weighted_mci <= 1.0

    md = r_rec.to_markdown()
    assert 'Embodied Carbon & Circularity Dossier' in md
    assert 'HSG-01' in md
    parsed = json.loads(json.dumps(r_rec.to_dict()))
    assert parsed['hotspot_part_number'] == 'HSG-01'


def test_validation_refusals():
    with pytest.raises(ValueError, match='Unknown material'):
        LCAPartSpec('P1', 'Part', 'unobtainium', 'cnc_3axis', 1.0)
    with pytest.raises(ValueError, match='Unknown process'):
        LCAPartSpec('P1', 'Part', 'ti6al4v', 'telekinesis', 1.0)
    with pytest.raises(ValueError, match='buy_to_fly_ratio'):
        LCAPartSpec('P1', 'Part', 'ti6al4v', 'cnc_3axis', 1.0, buy_to_fly_ratio=0.8)
    with pytest.raises(ValueError, match='non-empty'):
        evaluate_bom_carbon_lca('Asm', 'A', [])
