"""Minimal Structural Diff & Reversible Patch Engine for Part IR Undo/Redo & Live Sync.

Pure-Python structural delta engine for nested JSON-compatible Part IR state:
- Computes minimal recursive diffs (``set``, ``add``, ``remove``) over nested
  mappings and lists with exact path tuples.
- Generates reversible ``IrDeltaPatch`` objects with canonical SHA-256 pre/post
  state digests and O(delta) ``invert_ir_patch`` for instant undo/redo.
- Includes ``IrUndoRedoStack`` managing linear undo/redo history without storing
  full deep snapshots per edit.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from kenforma.part._part_rollback_copy import fast_deepcopy
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Dict, List, Mapping, Tuple, Union


PathKey = Union[str, int]


@dataclass(frozen=True)
class DeltaOp:
    op: str                  # "set" | "add" | "remove"
    path: Tuple[PathKey, ...]
    old_value: Any = None
    new_value: Any = None


@dataclass(frozen=True)
class IrDeltaPatch:
    ops: Tuple[DeltaOp, ...]
    before_sha256: str
    after_sha256: str

    @property
    def op_count(self) -> int:
        return len(self.ops)


def hash_ir_state(state: Any) -> str:
    raw = json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _diff_recursive(old: Any, new: Any, path: Tuple[PathKey, ...], out: List[DeltaOp]) -> None:
    if old == new and type(old) is type(new):
        return
    if isinstance(old, Mapping) and isinstance(new, Mapping):
        old_keys = set(old.keys())
        new_keys = set(new.keys())
        for k in sorted(old_keys - new_keys):
            out.append(DeltaOp("remove", path + (k,), old_value=fast_deepcopy(old[k]), new_value=None))
        for k in sorted(new_keys - old_keys):
            out.append(DeltaOp("add", path + (k,), old_value=None, new_value=fast_deepcopy(new[k])))
        for k in sorted(old_keys & new_keys):
            _diff_recursive(old[k], new[k], path + (k,), out)
        return
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for i in range(len(old)):
            _diff_recursive(old[i], new[i], path + (i,), out)
        return
    out.append(DeltaOp("set", path, old_value=fast_deepcopy(old), new_value=fast_deepcopy(new)))


def compute_ir_delta(old_state: Mapping[str, Any], new_state: Mapping[str, Any]) -> IrDeltaPatch:
    """Compute minimal reversible structural diff between two Part IR mappings."""
    ops: List[DeltaOp] = []
    _diff_recursive(old_state, new_state, (), ops)
    return IrDeltaPatch(
        ops=tuple(ops),
        before_sha256=hash_ir_state(old_state),
        after_sha256=hash_ir_state(new_state),
    )


def invert_ir_patch(patch: IrDeltaPatch) -> IrDeltaPatch:
    """Return exact inverse patch that undoes ``patch``."""
    inv_ops: List[DeltaOp] = []
    for op in reversed(patch.ops):
        if op.op == "set":
            inv_ops.append(DeltaOp("set", op.path, old_value=fast_deepcopy(op.new_value), new_value=fast_deepcopy(op.old_value)))
        elif op.op == "add":
            inv_ops.append(DeltaOp("remove", op.path, old_value=fast_deepcopy(op.new_value), new_value=None))
        elif op.op == "remove":
            inv_ops.append(DeltaOp("add", op.path, old_value=None, new_value=fast_deepcopy(op.old_value)))
        else:
            raise ValueError(f"Unsupported DeltaOp {op.op!r}")
    return IrDeltaPatch(ops=tuple(inv_ops), before_sha256=patch.after_sha256, after_sha256=patch.before_sha256)


def apply_ir_patch(
    state: Mapping[str, Any],
    patch: IrDeltaPatch,
    *,
    verify_hash: bool = True,
) -> Dict[str, Any]:
    """Apply ``patch`` to ``state`` returning the updated Part IR mapping."""
    if verify_hash and hash_ir_state(state) != patch.before_sha256:
        raise ValueError("State hash does not match patch.before_sha256")

    root: Any = fast_deepcopy(dict(state))
    for op in patch.ops:
        if not op.path:
            if op.op == "set":
                root = fast_deepcopy(op.new_value)
            continue
        parent = root
        for key in op.path[:-1]:
            parent = parent[key]
        leaf = op.path[-1]
        if op.op in ("set", "add"):
            parent[leaf] = fast_deepcopy(op.new_value)
        elif op.op == "remove":
            del parent[leaf]
        else:
            raise ValueError(f"Unsupported DeltaOp {op.op!r}")

    if verify_hash and hash_ir_state(root) != patch.after_sha256:
        raise ValueError("Post-patch state hash does not match patch.after_sha256")
    return root


class IrUndoRedoStack:
    """Delta-based undo/redo history stack storing only minimal patches."""

    def __init__(self, initial_state: Mapping[str, Any]) -> None:
        self._state: Dict[str, Any] = fast_deepcopy(dict(initial_state))
        self._undo: List[IrDeltaPatch] = []
        self._redo: List[IrDeltaPatch] = []

    @property
    def current_state(self) -> Dict[str, Any]:
        return fast_deepcopy(self._state)

    @property
    def can_undo(self) -> bool:
        return len(self._undo) > 0

    @property
    def can_redo(self) -> bool:
        return len(self._redo) > 0

    def commit(self, new_state: Mapping[str, Any]) -> IrDeltaPatch:
        patch = compute_ir_delta(self._state, new_state)
        if patch.op_count == 0:
            return patch
        self._state = apply_ir_patch(self._state, patch)
        self._undo.append(patch)
        self._redo.clear()
        return patch

    def undo(self) -> IrDeltaPatch:
        if not self._undo:
            raise IndexError("Nothing to undo")
        patch = self._undo.pop()
        inv = invert_ir_patch(patch)
        self._state = apply_ir_patch(self._state, inv)
        self._redo.append(patch)
        return inv

    def redo(self) -> IrDeltaPatch:
        if not self._redo:
            raise IndexError("Nothing to redo")
        patch = self._redo.pop()
        self._state = apply_ir_patch(self._state, patch)
        self._undo.append(patch)
        return patch
