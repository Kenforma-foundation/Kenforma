"""Tests for Design FMEA (RPN + AIAG-VDA AP) & Fault Tree Analysis (FTA)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm.fmea_fta import (
    FMEARowInput,
    FTANode,
    aiag_vda_action_priority,
    analyze_design_fmea,
    analyze_fault_tree,
)


def test_design_fmea_rpn_and_aiag_vda_action_priority() -> None:
    assert aiag_vda_action_priority(9, 4, 3) == 'HIGH'
    assert aiag_vda_action_priority(9, 2, 3) == 'MEDIUM'
    assert aiag_vda_action_priority(3, 2, 2) == 'LOW'

    rows = [
        FMEARowInput('F2', 'Housing', 'Cosmetic scratch', 'Visual', 'Handling', 2, 3, 2),
        FMEARowInput('F1', 'Valve', 'Seal burst', 'Leakage', 'Overpressure', 10, 5, 4, 'Add relief valve'),
        FMEARowInput('F3', 'Sensor', 'Drift', 'Degraded control', 'Thermal', 7, 3, 6),
    ]
    res = analyze_design_fmea(rows)
    assert res.total_items == 3
    assert res.max_rpn == 200
    assert res.counts_by_ap == {'HIGH': 1, 'MEDIUM': 1, 'LOW': 1}
    assert [r.item_id for r in res.rows] == ['F1', 'F3', 'F2']
    assert 'F1' in res.markdown and 'HIGH' in res.markdown

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['max_rpn'] == 200


def test_fault_tree_minimal_cut_sets_shared_events_and_fv_importance() -> None:
    # Shared basic event E_common in two branches + redundant AND pair (E_a, E_b)
    e_common = FTANode('E_common', 'basic', probability=0.01)
    e_a = FTANode('E_a', 'basic', probability=0.05)
    e_b = FTANode('E_b', 'basic', probability=0.04)
    g_and = FTANode('G_redundant', 'AND', children=(e_a, e_b))
    # Non-minimal branch (E_common AND E_a) should be absorbed by single-event {E_common}
    g_redundant_superset = FTANode('G_sup', 'AND', children=(e_common, e_a))
    top = FTANode('TOP_LOSS', 'OR', children=(e_common, g_and, g_redundant_superset))

    res = analyze_fault_tree(top)
    cut_tuples = [cs.events for cs in res.minimal_cut_sets]
    assert cut_tuples == [('E_common',), ('E_a', 'E_b')]
    assert res.single_point_failures == ('E_common',)

    # Exact probability: P(E_common U (E_a n E_b)) = 0.01 + 0.002 - 0.01*0.002 = 0.01198
    assert res.top_event_probability == pytest.approx(0.01198, rel=1e-9)
    assert res.rare_event_upper_bound == pytest.approx(0.012, rel=1e-9)
    assert res.fussell_vesely_importance['E_common'] > res.fussell_vesely_importance['E_a']

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['single_point_failures'] == ['E_common']


def test_validation_refusals() -> None:
    with pytest.raises(ValueError):
        FMEARowInput('F1', 'Sub', 'Mode', 'Eff', 'Cause', 11, 5, 5)
    with pytest.raises(ValueError):
        analyze_design_fmea([])
    with pytest.raises(ValueError):
        FTANode('E1', 'basic', probability=1.5)
    with pytest.raises(ValueError):
        FTANode('G1', 'AND', children=())
    with pytest.raises(TypeError):
        analyze_fault_tree('not-a-node')  # type: ignore[arg-type]


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.plm.fmea_fta\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
