"""Tests for collision-free assembly disassembly planner and explode trails."""

from __future__ import annotations

import json

import pytest

from kenforma.assembly.exploded_step_planner import (
    ExplodablePartSpec,
    plan_exploded_disassembly,
)


def test_stacked_flange_assembly_fasteners_extract_before_cover() -> None:
    parts = [
        ExplodablePartSpec("BASE", "ValveBody", (0.0, 0.0, 0.0), (100.0, 100.0, 30.0), is_base=True),
        ExplodablePartSpec("GSK", "Gasket", (10.0, 10.0, 30.0), (90.0, 90.0, 32.0), preferred_axis="+Z"),
        ExplodablePartSpec("CVR", "TopCover", (0.0, 0.0, 32.0), (100.0, 100.0, 48.0), preferred_axis="+Z"),
        ExplodablePartSpec("BLT1", "BoltM6_1", (12.0, 12.0, 48.0), (22.0, 22.0, 62.0), is_fastener=True, preferred_axis="+Z"),
        ExplodablePartSpec("BLT2", "BoltM6_2", (78.0, 78.0, 48.0), (88.0, 88.0, 62.0), is_fastener=True, preferred_axis="+Z"),
    ]
    res = plan_exploded_disassembly(parts, clearance_margin_mm=15.0)
    assert res.collision_free is True
    assert res.deadlocked_part_ids == ()
    assert len(res.disassembly_steps) == 4
    # Fasteners come off first, then cover, then gasket
    order = [s.part_id for s in res.disassembly_steps]
    assert order[:2] == ["BLT1", "BLT2"]
    assert order[2] == "CVR"
    assert order[3] == "GSK"
    # Assembly order is exact reverse starting with BASE
    assert res.assembly_order == ("BASE", "GSK", "CVR", "BLT2", "BLT1")
    wi = json.loads(res.work_instructions_json)
    assert len(wi["assembly_instructions"]) == 5


def test_determinism_and_validation() -> None:
    parts = [
        ExplodablePartSpec("A", "Base", (0.0, 0.0, 0.0), (20.0, 20.0, 10.0), is_base=True),
        ExplodablePartSpec("B", "Cap", (0.0, 0.0, 10.0), (20.0, 20.0, 20.0)),
    ]
    r1 = plan_exploded_disassembly(parts)
    r2 = plan_exploded_disassembly(parts)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        plan_exploded_disassembly([])
    with pytest.raises(ValueError):
        ExplodablePartSpec("X", "Bad", (10.0, 0.0, 0.0), (5.0, 10.0, 10.0))
