"""Tests for Sprint 20 Track 3 — PDM / PLM Revision & Structured BOM Diff Engine.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL import probe
- Multi-level shared-fastener rollup, make-vs-buy cost split, and where-used map
- Circular BOM cycle refusal (direct & multi-level) and BOMNode validation
- All 6 ECO diff change types (``added``, ``removed``, ``qty_changed``,
  ``rev_changed``, ``cost_changed``, ``material_changed``)
- Exact delta cost (USD) and delta mass (kg) accuracy + JSON & Markdown output
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm import (
    BOMNode,
    ECODiffReport,
    FlattenedBOM,
    diff_boms,
    flatten_bom,
)


def test_plm_bom_diff_zero_occ_qt_opengl_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.plm import BOMNode, flatten_bom, diff_boms\n'
        'assert callable(flatten_bom) and callable(diff_boms)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_multilevel_shared_fastener_rollup_and_where_used():
    bolt = BOMNode('HW-M6', 'A', 'M6 Bolt', qty=4, unit_cost_usd=0.25, unit_mass_kg=0.01, material='304SS', make_or_buy='buy')
    sub_a = BOMNode('SUB-A', 'A', 'Bracket Sub', qty=2, unit_cost_usd=5.0, unit_mass_kg=0.2, material='6061-T6', make_or_buy='make', children=(bolt,))
    sub_b = BOMNode('SUB-B', 'A', 'Cover Sub', qty=1, unit_cost_usd=10.0, unit_mass_kg=0.3, material='6061-T6', make_or_buy='make', children=(bolt,))
    top = BOMNode('ASM-100', 'A', 'Top Assembly', qty=1, children=(sub_a, sub_b))

    flat = flatten_bom(top)
    assert isinstance(flat, FlattenedBOM)
    by_pn = flat.by_part_number()
    # Shared fastener: 2*4 (from SUB-A) + 1*4 (from SUB-B) = 12 bolts
    assert by_pn['HW-M6'].total_qty == 12
    assert by_pn['HW-M6'].where_used == ('SUB-A', 'SUB-B')
    assert flat.make_cost_usd == pytest.approx(2 * 5.0 + 1 * 10.0)
    assert flat.buy_cost_usd == pytest.approx(12 * 0.25)
    assert flat.total_cost_usd == pytest.approx(23.0)
    assert flat.total_mass_kg == pytest.approx(2 * 0.2 + 0.3 + 12 * 0.01)
    assert flat.to_dict()['n_unique_parts'] == 4


def test_cycle_refusal_and_node_validation():
    leaf_back = BOMNode('ASM-1', 'A', 'Loop Back')
    child = BOMNode('SUB-1', 'A', 'Sub', children=(leaf_back,))
    root = BOMNode('ASM-1', 'A', 'Top', children=(child,))
    with pytest.raises(ValueError, match='Circular BOM cycle'):
        flatten_bom(root)

    with pytest.raises(ValueError):
        BOMNode('P-1', 'A', 'Bad Qty', qty=0)
    with pytest.raises(ValueError):
        BOMNode('P-1', 'A', 'Bad Cost', unit_cost_usd=-1.0)
    with pytest.raises(ValueError):
        BOMNode('P-1', 'A', 'Bad Mode', make_or_buy='rent')


def test_diff_boms_all_six_change_types_and_reports():
    old_root = BOMNode(
        'ASM-1', 'A', 'Pump',
        children=(
            BOMNode('P-REMOVE', 'A', 'Old Gasket', qty=1, unit_cost_usd=2.0, unit_mass_kg=0.05, material='NBR', make_or_buy='buy'),
            BOMNode('P-QTY', 'A', 'Bolt', qty=4, unit_cost_usd=0.5, unit_mass_kg=0.02, material='Steel', make_or_buy='buy'),
            BOMNode('P-REV-MAT', 'A', 'Housing', qty=1, unit_cost_usd=40.0, unit_mass_kg=1.2, material='6061-T6', make_or_buy='make'),
            BOMNode('P-COST', 'A', 'Seal', qty=2, unit_cost_usd=3.0, unit_mass_kg=0.01, material='FKM', make_or_buy='buy'),
        ),
    )
    new_root = BOMNode(
        'ASM-1', 'B', 'Pump',
        children=(
            BOMNode('P-ADD', 'A', 'Washer', qty=6, unit_cost_usd=0.1, unit_mass_kg=0.005, material='304SS', make_or_buy='buy'),
            BOMNode('P-QTY', 'A', 'Bolt', qty=6, unit_cost_usd=0.5, unit_mass_kg=0.02, material='Steel', make_or_buy='buy'),
            BOMNode('P-REV-MAT', 'B', 'Housing', qty=1, unit_cost_usd=40.0, unit_mass_kg=1.2, material='7075-T6', make_or_buy='make'),
            BOMNode('P-COST', 'A', 'Seal', qty=2, unit_cost_usd=4.5, unit_mass_kg=0.01, material='FKM', make_or_buy='buy'),
        ),
    )

    eco = diff_boms(old_root, new_root, eco_id='ECO-2026-01', description='Upgrade housing & fasteners')
    assert isinstance(eco, ECODiffReport)
    assert eco.has_changes is True
    kinds = {e.change_type for e in eco.entries}
    assert kinds == {'added', 'removed', 'qty_changed', 'rev_changed', 'cost_changed', 'material_changed'}

    # Old cost: 2.0 + 2.0 + 40.0 + 6.0 = 50.0; New cost: 0.6 + 3.0 + 40.0 + 9.0 = 52.6 -> delta = +2.6
    assert eco.delta_cost_usd == pytest.approx(2.6)
    # Old mass: 0.05 + 0.08 + 1.2 + 0.02 = 1.35; New mass: 0.03 + 0.12 + 1.2 + 0.02 = 1.37 -> delta = +0.02
    assert eco.delta_mass_kg == pytest.approx(0.02)

    # JSON & Markdown roundtrip
    d = json.loads(json.dumps(eco.to_dict()))
    assert d['eco_id'] == 'ECO-2026-01'
    assert d['delta_cost_usd'] == pytest.approx(2.6)
    md = eco.to_markdown()
    assert '# ECO-2026-01: BOM Impact Report' in md
    assert '`P-ADD`' in md and '`material_changed`' in md
