"""Balanced O(log N) Parallel Binary Reduction Tree for N-Body CSG Unions & Cuts.

Pure-Python + ThreadPoolExecutor binary reduction scheduler for associative
N-body boolean unions (`reduce_balanced_tree`) and batched base-minus-N-tools
cuts (`balanced_cut_many`), preserving strict left-to-right deterministic merge
order while reducing sequential O(N) boolean depth to O(log N) parallel rounds.
Includes lazy-imported OCC B-Rep helpers (`occ_balanced_union`, `occ_balanced_cut`).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import math
from typing import Any, Callable, Generic, List, Sequence, Tuple, TypeVar


T = TypeVar("T")


@dataclass(frozen=True)
class ReductionRoundStat:
    round_index: int
    pair_count: int
    passthrough_count: int


@dataclass(frozen=True)
class BalancedTreeResult(Generic[T]):
    value: T
    input_count: int
    total_ops: int
    depth: int
    rounds: Tuple[ReductionRoundStat, ...]
    worker_count: int


def reduce_balanced_tree(
    items: Sequence[T],
    combine_fn: Callable[[T, T], T],
    *,
    max_workers: int = 4,
) -> BalancedTreeResult[T]:
    """Reduce ``N`` items via a deterministic left-to-right O(log N) binary tree."""
    if not items:
        raise ValueError("items must be non-empty")
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")

    current: List[T] = list(items)
    n_in = len(current)
    total_ops = 0
    rounds: List[ReductionRoundStat] = []
    round_idx = 0

    while len(current) > 1:
        pairs: List[Tuple[T, T]] = []
        limit = len(current) - (len(current) % 2)
        for i in range(0, limit, 2):
            pairs.append((current[i], current[i + 1]))
        has_odd = (len(current) % 2) == 1

        workers = min(int(max_workers), len(pairs))
        if workers <= 1 or len(pairs) == 1:
            merged = [combine_fn(a, b) for a, b in pairs]
        else:
            def _eval_pair(ab: Tuple[T, T]) -> T:
                return combine_fn(ab[0], ab[1])

            with ThreadPoolExecutor(max_workers=workers) as pool:
                merged = list(pool.map(_eval_pair, pairs))

        if has_odd:
            merged.append(current[-1])

        total_ops += len(pairs)
        rounds.append(ReductionRoundStat(round_idx, len(pairs), 1 if has_odd else 0))
        round_idx += 1
        current = merged

    expected_depth = 0 if n_in == 1 else int(math.ceil(math.log2(n_in)))
    return BalancedTreeResult(
        value=current[0],
        input_count=n_in,
        total_ops=total_ops,
        depth=expected_depth,
        rounds=tuple(rounds),
        worker_count=int(max_workers),
    )


def balanced_cut_many(
    base: T,
    tools: Sequence[T],
    union_fn: Callable[[T, T], T],
    cut_fn: Callable[[T, T], T],
    *,
    max_workers: int = 4,
) -> BalancedTreeResult[T]:
    """Compute ``base - (t_0 U t_1 U ... U t_{N-1})`` via O(log N) tool union + 1 cut."""
    if not tools:
        return BalancedTreeResult(base, 1, 0, 0, (), int(max_workers))
    tool_union = reduce_balanced_tree(tools, union_fn, max_workers=max_workers)
    final_shape = cut_fn(base, tool_union.value)
    final_round = ReductionRoundStat(len(tool_union.rounds), 1, 0)
    return BalancedTreeResult(
        value=final_shape,
        input_count=len(tools) + 1,
        total_ops=tool_union.total_ops + 1,
        depth=tool_union.depth + 1,
        rounds=tool_union.rounds + (final_round,),
        worker_count=int(max_workers),
    )


def _occ_fuse_pair(a: Any, b: Any, fuzzy_tol: float) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.TopTools import TopTools_ListOfShape

    algo = BRepAlgoAPI_Fuse()
    la = TopTools_ListOfShape()
    la.Append(a)
    lb = TopTools_ListOfShape()
    lb.Append(b)
    algo.SetArguments(la)
    algo.SetTools(lb)
    if fuzzy_tol > 0.0:
        algo.SetFuzzyValue(float(fuzzy_tol))
    algo.Build()
    if not algo.IsDone():
        raise RuntimeError("OCC balanced union step failed")
    return algo.Shape()


def _occ_cut_pair(base: Any, tool: Any, fuzzy_tol: float) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.TopTools import TopTools_ListOfShape

    algo = BRepAlgoAPI_Cut()
    la = TopTools_ListOfShape()
    la.Append(base)
    lb = TopTools_ListOfShape()
    lb.Append(tool)
    algo.SetArguments(la)
    algo.SetTools(lb)
    if fuzzy_tol > 0.0:
        algo.SetFuzzyValue(float(fuzzy_tol))
    algo.Build()
    if not algo.IsDone():
        raise RuntimeError("OCC balanced cut step failed")
    return algo.Shape()


def occ_balanced_union(
    shapes: Sequence[Any],
    *,
    fuzzy_tol: float = 1e-5,
    max_workers: int = 4,
) -> BalancedTreeResult[Any]:
    """Fuse N OCC shapes via an O(log N) balanced binary reduction tree."""
    def _fuse(a: Any, b: Any) -> Any:
        return _occ_fuse_pair(a, b, fuzzy_tol)

    return reduce_balanced_tree(shapes, _fuse, max_workers=max_workers)


def occ_balanced_cut(
    base_shape: Any,
    tool_shapes: Sequence[Any],
    *,
    fuzzy_tol: float = 1e-5,
    max_workers: int = 4,
) -> BalancedTreeResult[Any]:
    """Cut N OCC tool shapes from ``base_shape`` via balanced tool union + single cut."""
    def _fuse(a: Any, b: Any) -> Any:
        return _occ_fuse_pair(a, b, fuzzy_tol)

    def _cut(a: Any, b: Any) -> Any:
        return _occ_cut_pair(a, b, fuzzy_tol)

    return balanced_cut_many(base_shape, tool_shapes, _fuse, _cut, max_workers=max_workers)
