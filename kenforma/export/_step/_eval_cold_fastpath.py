"""Cold-path B-Rep fastpath: default-on bounded prefix cache & batched OCCT booleans.

Provides:
- Process-level bounded LRU ``PrefixCheckpointStore`` enabled by default
  (opt-out via ``KENFORMA_PREFIX_CACHE=0`` or ``prefix_checkpoints=False``) so
  editing a late feature automatically resumes from the deepest cached prefix.
- Parallel multi-tool OCCT ``BRepAlgoAPI_Cut`` / ``BRepAlgoAPI_Fuse`` helpers
  using ``TopTools_ListOfShape`` + ``SetRunParallel(True)`` + ``SetUseOBB(True)``
  with ``BRepCheck_Analyzer`` validation and automatic safe pairwise fallback.

All OCC imports are strictly lazy inside functions.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import threading
from typing import Any, Sequence

from kenforma.export._step._eval_prefix_checkpoint import PrefixCheckpointStore

DEFAULT_PREFIX_CACHE_MAX_ENTRIES = 256

_DEFAULT_STORE_LOCK = threading.Lock()
_DEFAULT_PREFIX_STORE: PrefixCheckpointStore | None = None


@dataclass(frozen=True)
class BatchedBooleanResult:
    """Result of a batched multi-tool OCCT boolean operation."""

    shape: Any
    used_batched: bool
    tool_count: int
    is_valid: bool


def prefix_cache_enabled() -> bool:
    """Return True unless disabled via ``KENFORMA_PREFIX_CACHE=0``.

    When ``KENFORMA_BREP_CACHE_DIR`` is explicitly set (e.g. disk-checkpoint
    test harnesses) and ``KENFORMA_PREFIX_CACHE`` is not explicitly set, yield
    to the on-disk checkpoint store so disk-format tests observe disk I/O.
    """
    raw = os.environ.get('KENFORMA_PREFIX_CACHE')
    if raw is not None:
        return raw.strip().lower() not in ('0', 'false', 'no', 'off')
    if os.environ.get('KENFORMA_BREP_CACHE_DIR'):
        return False
    return True


def get_default_prefix_checkpoint_store() -> PrefixCheckpointStore:
    """Return the process-level bounded LRU ``PrefixCheckpointStore`` singleton."""
    global _DEFAULT_PREFIX_STORE
    with _DEFAULT_STORE_LOCK:
        if _DEFAULT_PREFIX_STORE is None:
            _DEFAULT_PREFIX_STORE = PrefixCheckpointStore(
                max_entries=DEFAULT_PREFIX_CACHE_MAX_ENTRIES,
            )
        return _DEFAULT_PREFIX_STORE


def clear_default_prefix_checkpoint_store() -> None:
    """Clear the process-level default ``PrefixCheckpointStore``."""
    with _DEFAULT_STORE_LOCK:
        if _DEFAULT_PREFIX_STORE is not None:
            _DEFAULT_PREFIX_STORE.clear()


def resolve_prefix_checkpoint_store(
    prefix_checkpoints: Any,
) -> tuple[PrefixCheckpointStore | None, bool]:
    """Resolve ``(store, is_explicit)`` for ``FeatureEvaluator.__init__``.

    When ``prefix_checkpoints is None`` and ``prefix_cache_enabled()`` is True,
    returns ``(get_default_prefix_checkpoint_store(), False)`` so whole-part
    caches still fire on unchanged parts while edits automatically resume from
    the deepest prefix checkpoint.
    """
    if prefix_checkpoints is False:
        return None, False
    if prefix_checkpoints is True:
        return PrefixCheckpointStore(), True
    if prefix_checkpoints is not None:
        return prefix_checkpoints, True
    if prefix_cache_enabled():
        return get_default_prefix_checkpoint_store(), False
    return None, False


def _configure_bop(
    op: Any,
    *,
    run_parallel: bool = True,
    use_obb: bool = True,
) -> None:
    if run_parallel and hasattr(op, 'SetRunParallel'):
        op.SetRunParallel(True)
    if use_obb and hasattr(op, 'SetUseOBB'):
        op.SetUseOBB(True)
    if hasattr(op, 'SetNonDestructive'):
        op.SetNonDestructive(True)


def _run_batched_bop(
    op_cls: Any,
    base_shape: Any,
    tool_shapes: Sequence[Any],
    *,
    run_parallel: bool = True,
    use_obb: bool = True,
    check_valid: bool = True,
) -> BatchedBooleanResult:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopTools import TopTools_ListOfShape

    tools = [t for t in tool_shapes if t is not None and not t.IsNull()]
    if not tools:
        return BatchedBooleanResult(base_shape, False, 0, True)

    # Attempt single parallel multi-tool OCCT boolean first
    if len(tools) >= 2:
        try:
            args = TopTools_ListOfShape()
            args.Append(base_shape)
            tlist = TopTools_ListOfShape()
            for t in tools:
                tlist.Append(t)
            op = op_cls()
            op.SetArguments(args)
            op.SetTools(tlist)
            _configure_bop(op, run_parallel=run_parallel, use_obb=use_obb)
            op.Build()
            if op.IsDone():
                res = op.Shape()
                if res is not None and not res.IsNull():
                    valid = (not check_valid) or bool(BRepCheck_Analyzer(res).IsValid())
                    if valid:
                        return BatchedBooleanResult(res, True, len(tools), True)
        except Exception:
            pass

    # Safe pairwise fallback (preserves correctness on degenerate/tangent tools)
    acc = base_shape
    for t in tools:
        args = TopTools_ListOfShape()
        args.Append(acc)
        tlist = TopTools_ListOfShape()
        tlist.Append(t)
        op = op_cls()
        op.SetArguments(args)
        op.SetTools(tlist)
        _configure_bop(op, run_parallel=run_parallel, use_obb=use_obb)
        op.Build()
        if not op.IsDone():
            return BatchedBooleanResult(acc, False, len(tools), False)
        nxt = op.Shape()
        if nxt is None or nxt.IsNull():
            return BatchedBooleanResult(acc, False, len(tools), False)
        acc = nxt

    valid = (not check_valid) or bool(BRepCheck_Analyzer(acc).IsValid())
    return BatchedBooleanResult(acc, False, len(tools), valid)


def batched_boolean_cut_tools(
    base_shape: Any,
    tool_shapes: Sequence[Any],
    *,
    run_parallel: bool = True,
    use_obb: bool = True,
    check_valid: bool = True,
) -> BatchedBooleanResult:
    """Subtract ``tool_shapes`` from ``base_shape`` via parallel multi-tool OCCT Cut."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut

    return _run_batched_bop(
        BRepAlgoAPI_Cut,
        base_shape,
        tool_shapes,
        run_parallel=run_parallel,
        use_obb=use_obb,
        check_valid=check_valid,
    )


def batched_boolean_fuse_tools(
    base_shape: Any,
    tool_shapes: Sequence[Any],
    *,
    run_parallel: bool = True,
    use_obb: bool = True,
    check_valid: bool = True,
) -> BatchedBooleanResult:
    """Fuse ``tool_shapes`` into ``base_shape`` via parallel multi-tool OCCT Fuse."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    return _run_batched_bop(
        BRepAlgoAPI_Fuse,
        base_shape,
        tool_shapes,
        run_parallel=run_parallel,
        use_obb=use_obb,
        check_valid=check_valid,
    )


def evaluate_batched_pattern_tools(
    seed_shape: Any,
    placements: Sequence[Any],
    *,
    additive: bool,
    base_shape: Any,
    run_parallel: bool = True,
    check_valid: bool = True,
) -> BatchedBooleanResult:
    """Transform ``seed_shape`` by ``placements`` and apply a batched Fuse or Cut."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

    tools = [
        BRepBuilderAPI_Transform(seed_shape, trsf, True).Shape()
        for trsf in placements
    ]
    if additive:
        return batched_boolean_fuse_tools(
            base_shape,
            tools,
            run_parallel=run_parallel,
            check_valid=check_valid,
        )
    return batched_boolean_cut_tools(
        base_shape,
        tools,
        run_parallel=run_parallel,
        check_valid=check_valid,
    )


__all__ = [
    'BatchedBooleanResult',
    'DEFAULT_PREFIX_CACHE_MAX_ENTRIES',
    'batched_boolean_cut_tools',
    'batched_boolean_fuse_tools',
    'clear_default_prefix_checkpoint_store',
    'evaluate_batched_pattern_tools',
    'get_default_prefix_checkpoint_store',
    'prefix_cache_enabled',
    'resolve_prefix_checkpoint_store',
]
