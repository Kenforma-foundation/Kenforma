"""Tests for PLM v9: Design FMEA (RPN & AIAG-VDA AP) & Fault-Tree Minimal Cut-Sets."""

from __future__ import annotations

import itertools
import json
import subprocess
import sys

import pytest

from kenforma.plm.fmea_fault_tree import (
    FMEAItemSpec,
    FaultTreeNode,
    aiag_vda_action_priority,
    analyze_dfmea,
    analyze_fault_tree,
)


def test_zero_occ_qt_gl_import_probe() -> None:
    """Module must import cleanly with zero OCC, PyQt6, or OpenGL loaded."""
    code = (
        "import sys; "
        "import kenforma.plm.fmea_fault_tree as fft; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_aiag_vda_action_priority_rules() -> None:
    """AIAG-VDA Action Priority classifies H/M/L properly across severity tiers."""
    assert aiag_vda_action_priority(9, 4, 2) == "H"
    assert aiag_vda_action_priority(10, 2, 5) == "H"
    assert aiag_vda_action_priority(9, 2, 3) == "M"
    assert aiag_vda_action_priority(9, 1, 5) == "L"
    assert aiag_vda_action_priority(7, 6, 3) == "H"
    assert aiag_vda_action_priority(6, 5, 5) == "M"
    assert aiag_vda_action_priority(3, 4, 4) == "L"
    assert aiag_vda_action_priority(1, 10, 10) == "L"


def test_dfmea_rpn_mitigation_ranking_and_dossier() -> None:
    """DFMEA computes RPN, ranks top risk by AP/RPN, and tracks mitigation reduction."""
    specs = [
        FMEAItemSpec(
            item_id="FM-02",
            component="Housing Seal",
            failure_mode="O-ring extrusion",
            effect="Slow oil weep",
            severity=5,
            occurrence=4,
            detection=4,
            recommended_action="Add PTFE backup ring",
            mitigated_occurrence=2,
            mitigated_detection=3,
        ),
        FMEAItemSpec(
            item_id="FM-01",
            component="Main Shaft",
            failure_mode="Fatigue fracture",
            effect="Loss of drive / safety hazard",
            severity=9,
            occurrence=4,
            detection=6,
            recommended_action="Increase fillet radius + shot peen",
            mitigated_occurrence=1,
            mitigated_detection=3,
        ),
        FMEAItemSpec(
            item_id="FM-03",
            component="Paint Coat",
            failure_mode="Surface scratch",
            effect="Cosmetic blemish",
            severity=2,
            occurrence=3,
            detection=3,
        ),
    ]
    rep = analyze_dfmea("Gearbox Assembly", specs)

    assert rep.top_risk_id == "FM-01"
    assert [it.item_id for it in rep.items] == ["FM-01", "FM-02", "FM-03"]
    assert rep.items[0].rpn == 9 * 4 * 6
    assert rep.items[0].action_priority == "H"
    assert rep.items[0].mitigated_rpn == 9 * 1 * 3
    assert rep.items[0].mitigated_action_priority == "L"
    assert rep.items[0].rpn_reduction_pct == pytest.approx((216 - 27) / 216 * 100.0)
    assert rep.priority_counts_before == {"H": 1, "M": 0, "L": 2}
    assert rep.priority_counts_after == {"H": 0, "M": 0, "L": 3}
    assert rep.total_rpn_before == 216 + 80 + 18
    assert rep.total_rpn_after == 27 + 30 + 18

    payload = json.loads(json.dumps(rep.to_dict()))
    assert payload["top_risk_id"] == "FM-01"
    md = rep.to_markdown()
    assert "Design FMEA Dossier" in md and "FM-01" in md and "Gearbox Assembly" in md


def test_fault_tree_minimal_cut_sets_exact_probability_and_importance() -> None:
    """Nested OR/AND tree with shared basic event matches exact 2^n enumeration & MCS subsumption."""
    # Top = OR(SPF_Valve, AND(OR(PowerA, SensorX), OR(PowerB, SensorX)))
    # Minimal cut sets should be: ('SPF_Valve',), ('SensorX',), ('PowerA', 'PowerB')
    # (redundant supersets like ('PowerA', 'SensorX') must be subsumed by ('SensorX',))
    probs = {"SPF_Valve": 0.002, "SensorX": 0.005, "PowerA": 0.02, "PowerB": 0.03}
    tree = FaultTreeNode(
        name="LossOfActuation",
        gate="OR",
        children=(
            FaultTreeNode(name="SPF_Valve", gate="BASIC", probability=probs["SPF_Valve"]),
            FaultTreeNode(
                name="RedundantControl",
                gate="AND",
                children=(
                    FaultTreeNode(
                        name="ChannelA",
                        gate="OR",
                        children=(
                            FaultTreeNode(name="PowerA", gate="BASIC", probability=probs["PowerA"]),
                            FaultTreeNode(name="SensorX", gate="BASIC", probability=probs["SensorX"]),
                        ),
                    ),
                    FaultTreeNode(
                        name="ChannelB",
                        gate="OR",
                        children=(
                            FaultTreeNode(name="PowerB", gate="BASIC", probability=probs["PowerB"]),
                            FaultTreeNode(name="SensorX", gate="BASIC", probability=probs["SensorX"]),
                        ),
                    ),
                ),
            ),
        ),
    )
    res = analyze_fault_tree(tree)
    assert set(res.minimal_cut_sets) == {("SPF_Valve",), ("SensorX",), ("PowerA", "PowerB")}
    assert set(res.single_point_failures) == {"SPF_Valve", "SensorX"}

    # Exact brute-force enumeration over 2^4 states
    names = list(probs.keys())
    exact = 0.0
    for bits in itertools.product((0, 1), repeat=len(names)):
        st = dict(zip(names, bits))
        top = st["SPF_Valve"] or ((st["PowerA"] or st["SensorX"]) and (st["PowerB"] or st["SensorX"]))
        if top:
            p = 1.0
            for k, v in st.items():
                p *= probs[k] if v else (1.0 - probs[k])
            exact += p

    assert res.top_probability_exact == pytest.approx(exact, rel=1e-12)
    assert res.top_probability_rare_event >= res.top_probability_exact
    # SensorX (p=0.005, SPF) must rank #1 in Fussell-Vesely importance
    assert res.basic_events[0].name == "SensorX"
    assert res.basic_events[0].birnbaum_importance > 0.99
    assert res.basic_events[0].min_cut_set_order == 1

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["top_event"] == "LossOfActuation"
    md = res.to_markdown()
    assert "Fault-Tree Analysis" in md and "SensorX" in md


def test_validation_refusals() -> None:
    """Invalid ratings, empty inputs, bad gates, and conflicting shared event probs raise ValueError."""
    with pytest.raises(ValueError, match="severity"):
        aiag_vda_action_priority(0, 5, 5)
    with pytest.raises(ValueError, match="occurrence"):
        aiag_vda_action_priority(5, 11, 5)
    with pytest.raises(ValueError, match="non-empty"):
        analyze_dfmea("Asm", [])
    with pytest.raises(ValueError, match="Unsupported gate"):
        analyze_fault_tree(FaultTreeNode(name="Top", gate="XOR", children=(FaultTreeNode("A", "BASIC", 0.1),)))
    with pytest.raises(ValueError, match="probability must be in"):
        analyze_fault_tree(FaultTreeNode(name="Bad", gate="BASIC", probability=1.5))
    with pytest.raises(ValueError, match="Inconsistent probabilities"):
        analyze_fault_tree(
            FaultTreeNode(
                name="Top",
                gate="OR",
                children=(
                    FaultTreeNode(name="Shared", gate="BASIC", probability=0.1),
                    FaultTreeNode(name="Shared", gate="BASIC", probability=0.2),
                ),
            )
        )
