"""Tests for Minimal Structural Diff & Reversible Patch Engine for Part IR."""

from __future__ import annotations

import copy
import pytest

from kenforma.part.delta_state_patcher import (
    IrUndoRedoStack,
    apply_ir_patch,
    compute_ir_delta,
    hash_ir_state,
    invert_ir_patch,
)


def test_minimal_delta_patch_and_reversible_undo_redo() -> None:
    s0 = {
        "part_name": "Housing",
        "material": "aluminum_6061",
        "features": {
            "Pad": {"kind": "extrude", "depth_mm": 10.0},
            "Hole": {"kind": "cut_extrude", "diameter_mm": 8.0},
        },
        "tags": ["flight", "revA"],
    }
    s1 = copy.deepcopy(s0)
    s1["features"]["Pad"]["depth_mm"] = 14.0
    s1["features"]["Fillet"] = {"kind": "fillet", "radius_mm": 2.0}
    del s1["features"]["Hole"]
    s1["tags"][1] = "revB"

    patch = compute_ir_delta(s0, s1)
    assert patch.op_count == 4
    applied = apply_ir_patch(s0, patch)
    assert applied == s1

    inv = invert_ir_patch(patch)
    reverted = apply_ir_patch(applied, inv)
    assert reverted == s0
    assert hash_ir_state(reverted) == hash_ir_state(s0)

    # Undo/Redo stack verification
    stack = IrUndoRedoStack(s0)
    stack.commit(s1)
    assert stack.can_undo is True and stack.can_redo is False
    stack.undo()
    assert stack.current_state == s0
    assert stack.can_redo is True
    stack.redo()
    assert stack.current_state == s1


def test_mismatched_state_hash_raises() -> None:
    p = compute_ir_delta({"a": 1}, {"a": 2})
    with pytest.raises(ValueError, match="before_sha256"):
        apply_ir_patch({"a": 99}, p, verify_hash=True)
