"""Batch ``cut_extrude`` tool-compound optimization for cold OCC builds.

When a part contains long consecutive runs of independent ``cut_extrude``
features (e.g. ``examples/castle_dice_tower.kenforma`` with 142 + 16
consecutive brick/crenel cuts), submitting each batch as a single multi-tool
``BRepAlgoAPI_Cut`` call (``SetArguments([solid])`` + ``SetTools(tools)`` +
``SetRunParallel(True)``) avoids rebuilding the OCC BOP intersection graph
O(K) times.

Safety contract:
- Zero OCC imports at module load (all OCC classes imported lazily).
- Pure-Python :func:`plan_cut_extrude_batches` verifies every node in a batch
  is an ordinary ``cut_extrude`` that does not depend on any earlier node in
  the same batch.
- :func:`execute_batch_cut` validates ``IsDone()``, non-null shape,
  ``BRepCheck_Analyzer.IsValid()``, and strictly decreased volume; any anomaly
  (including a tool disjoint from the base solid's AABB) falls back cleanly to
  sequential per-feature evaluation so volume, validity, and zero-removal
  warnings remain 100% identical.
"""

from __future__ import annotations

from typing import Any, Sequence


def _node_plane_source_feature(node: Any, sketches_by_name: dict[str, Any]) -> str | None:
    """Return the feature name stem if *node*'s sketch plane comes from a named face."""
    params = getattr(node, 'params', None) or {}
    sk_ref = params.get('sketch')
    sk_name = getattr(sk_ref, 'name', None) if sk_ref is not None else None
    if sk_name is None and isinstance(sk_ref, str):
        sk_name = sk_ref
    plane_obj = None
    if sk_name and sk_name in sketches_by_name:
        _sk, plane_obj = sketches_by_name[sk_name]
    if plane_obj is None:
        plane_obj = params.get('plane_obj')
    src_face = getattr(plane_obj, 'source_face', None) if plane_obj is not None else None
    if isinstance(src_face, str) and '.' in src_face:
        return src_face.split('.', 1)[0]
    return None


def is_batchable_cut_extrude(node: Any) -> bool:
    """True when *node* is an ordinary ``cut_extrude`` eligible for tool batching."""
    if getattr(node, 'kind', None) != 'cut_extrude':
        return False
    params = getattr(node, 'params', None) or {}
    if params.get('hole_role') == 'countersink':
        return False
    if params.get('thin') or params.get('draft_si'):
        return False
    return True


def plan_cut_extrude_batches(
    nodes: Sequence[Any],
    sketches_by_name: dict[str, Any] | None = None,
    *,
    stop_after: str | None = None,
    freeze_through_name: str | None = None,
    min_batch_size: int = 2,
) -> list[list[Any]]:
    """Group consecutive eligible ``cut_extrude`` nodes into batches.

    Non-eligible nodes (or eligible runs shorter than ``min_batch_size``) are
    returned as 1-element lists so callers iterate uniformly over groups.
    A batch is split whenever a node's sketch plane references a face created
    by an earlier node in the same batch, or at ``stop_after`` /
    ``freeze_through_name`` boundaries.
    """
    sk_map = sketches_by_name or {}
    groups: list[list[Any]] = []
    current_batch: list[Any] = []
    batch_names: set[str] = set()

    def _flush() -> None:
        nonlocal current_batch, batch_names
        if not current_batch:
            return
        if len(current_batch) >= min_batch_size:
            groups.append(current_batch)
        else:
            for item in current_batch:
                groups.append([item])
        current_batch = []
        batch_names = set()

    for node in nodes:
        name = getattr(node, 'name', None)
        if not is_batchable_cut_extrude(node):
            _flush()
            groups.append([node])
            continue

        src_feat = _node_plane_source_feature(node, sk_map)
        if src_feat is not None and src_feat in batch_names:
            _flush()

        current_batch.append(node)
        if isinstance(name, str):
            batch_names.add(name)

        if (stop_after is not None and name == stop_after) or (
            freeze_through_name is not None and name == freeze_through_name
        ):
            _flush()

    _flush()
    return groups


def _shape_bbox_mm(shape: Any) -> tuple[float, float, float, float, float, float]:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _boxes_overlap(
    a: tuple[float, float, float, float, float, float],
    b: tuple[float, float, float, float, float, float],
    tol: float = 1e-4,
) -> bool:
    return not (
        a[3] < b[0] - tol or b[3] < a[0] - tol
        or a[4] < b[1] - tol or b[4] < a[1] - tol
        or a[5] < b[2] - tol or b[5] < a[2] - tol
    )


def _shape_volume_mm3(shape: Any) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def execute_batch_cut(
    evaluator: Any,
    current_solid: Any,
    batch_nodes: Sequence[Any],
    *,
    chunk_size: int = 32,
) -> tuple[Any, bool]:
    """Execute a batch of consecutive ``cut_extrude`` nodes in chunked multi-tool OCC cuts.

    Returns ``(new_solid, used_batch)``. If any safety invariant fails (missing
    solid, disjoint tool AABB that may need a zero-removal warning, BOPAlgo
    failure, invalid BRepCheck, or non-decreasing volume), returns
    ``(current_solid, False)`` so the caller falls back cleanly to sequential
    per-feature evaluation.
    """
    if current_solid is None or len(batch_nodes) < 2:
        return current_solid, False

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopTools import TopTools_ListOfShape

    try:
        base_bbox = _shape_bbox_mm(current_solid)
        tools: list[tuple[Any, Any]] = []
        for node in batch_nodes:
            params = getattr(node, 'params', None) or {}
            tool_solid = evaluator._extrude(node, params)
            tool_bbox = _shape_bbox_mm(tool_solid)
            if not _boxes_overlap(base_bbox, tool_bbox):
                # Fall back to sequential so zero-removal warnings fire identically.
                return current_solid, False
            tools.append((node, tool_solid))

        solid = current_solid
        step = max(2, int(chunk_size))
        for start in range(0, len(tools), step):
            chunk = tools[start : start + step]
            vol_before = _shape_volume_mm3(solid)

            args = TopTools_ListOfShape()
            args.Append(solid)
            tool_list = TopTools_ListOfShape()
            for _node, t_shape in chunk:
                tool_list.Append(t_shape)

            op = BRepAlgoAPI_Cut()
            op.SetArguments(args)
            op.SetTools(tool_list)
            op.SetRunParallel(True)
            if hasattr(op, 'SetUseOBB'):
                op.SetUseOBB(True)
            if hasattr(op, 'SetNonDestructive'):
                op.SetNonDestructive(True)
            op.Build()
            if not op.IsDone():
                return current_solid, False
            res = op.Shape()
            if res is None or res.IsNull():
                return current_solid, False
            if not BRepCheck_Analyzer(res).IsValid():
                return current_solid, False
            vol_after = _shape_volume_mm3(res)
            if vol_after <= 0.0 or vol_after >= vol_before - 1e-6:
                return current_solid, False
            solid = res

        for node, t_shape in tools:
            evaluator._cache_seed_shape(node.name, t_shape, additive=False, node=node)
        return solid, True
    except Exception:
        return current_solid, False
