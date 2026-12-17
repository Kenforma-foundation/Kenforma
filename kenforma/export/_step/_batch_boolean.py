"""Cold-Path B-Rep Phase 3: unified multi-tool boolean batching & fast validation.

Coalesces consecutive independent subtractive features (``cut_extrude`` and
hollow ``revolve``) or additive ``extrude`` features into single-pass
multi-tool OCCT ``BRepAlgoAPI_Cut`` / ``BRepAlgoAPI_Fuse`` operations
(``SetArguments`` + ``SetTools`` + ``SetRunParallel(True)`` +
``SetUseOBB(True)`` + ``SetNonDestructive(True)``) with ``chunk_size=256`` and
fast topological intermediate checks instead of redundant per-batch
``BRepCheck_Analyzer`` and ``VolumeProperties`` passes.

Safety contract:
- Zero eager OCC imports at module load (all OCC classes imported lazily).
- Respects ``nodes[0]`` standalone, ``stop_after`` boundaries, and intra-batch
  ``source_face`` dependencies.
- Any disjoint tool AABB, ``BOPAlgo`` error, null shape, or non-solid result
  returns ``(current_solid, False)`` so the caller falls back cleanly to
  sequential per-feature evaluation.
"""
from __future__ import annotations

from typing import Any, Sequence

from kenforma.export._step._eval_cold_fastpath import (
    is_batchable_additive_extrude,
    is_batchable_cut_revolve,
)
from kenforma.export._step.batch_cut import (
    _node_plane_source_feature,
    is_batchable_cut_extrude,
)

DEFAULT_PHASE3_CHUNK_SIZE = 256


def _node_phase3_batch_mode(
    node: Any,
    sketches_by_name: dict[str, tuple[Any, Any]],
) -> str | None:
    """Classify *node* into ``'subtractive'``, ``'additive'``, or ``None``."""
    if is_batchable_cut_extrude(node) or is_batchable_cut_revolve(node, sketches_by_name):
        return 'subtractive'
    if is_batchable_additive_extrude(node, sketches_by_name):
        return 'additive'
    return None


def plan_phase3_cold_batches(
    nodes: Sequence[Any],
    sketches_by_name: dict[str, tuple[Any, Any]],
    *,
    stop_after: str | None = None,
) -> list[list[Any]]:
    """Group consecutive independent subtractive or additive features into batches.

    Consecutive ``cut_extrude`` and hollow ``revolve`` features that do not
    depend on each other's faces are coalesced into a single ``'subtractive'``
    multi-tool cut batch, avoiding rebuilding the OCCT BOP intersection graph
    twice on large solids.
    """
    groups: list[list[Any]] = []
    cur_group: list[Any] = []
    cur_mode: str | None = None
    cur_names: set[str] = set()

    def _flush() -> None:
        nonlocal cur_group, cur_mode, cur_names
        if cur_group:
            groups.append(cur_group)
            cur_group = []
            cur_mode = None
            cur_names = set()

    for idx, node in enumerate(nodes):
        if idx == 0:
            groups.append([node])
            if stop_after is not None and getattr(node, 'name', None) == stop_after:
                break
            continue

        mode = _node_phase3_batch_mode(node, sketches_by_name)
        src_feat = _node_plane_source_feature(node, sketches_by_name) if mode else None
        if mode is None:
            _flush()
            groups.append([node])
        elif cur_mode == mode and (src_feat is None or src_feat not in cur_names):
            cur_group.append(node)
            cur_names.add(getattr(node, 'name', ''))
        else:
            _flush()
            cur_group = [node]
            cur_mode = mode
            cur_names = {getattr(node, 'name', '')}

        if stop_after is not None and getattr(node, 'name', None) == stop_after:
            _flush()
            break

    _flush()
    return groups


def validate_solid_fast(shape: Any) -> bool:
    """Fast (< 0.1 ms) topological check that *shape* is non-null and holds a solid."""
    if shape is None:
        return False
    try:
        if shape.IsNull():
            return False
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer

        return bool(TopExp_Explorer(shape, TopAbs_SOLID).More())
    except Exception:
        return False


def _configure_phase3_bop(op: Any) -> None:
    if hasattr(op, 'SetRunParallel'):
        op.SetRunParallel(True)
    if hasattr(op, 'SetUseOBB'):
        op.SetUseOBB(True)
    if hasattr(op, 'SetNonDestructive'):
        op.SetNonDestructive(True)


def _run_chunked_multi_tool_op(
    op_cls: Any,
    base_shape: Any,
    tool_shapes: Sequence[Any],
    *,
    chunk_size: int = DEFAULT_PHASE3_CHUNK_SIZE,
    validate_brep: bool = False,
) -> tuple[Any, bool]:
    """Run a chunked multi-tool OCCT boolean with fast topological validation."""
    from OCC.Core.TopTools import TopTools_ListOfShape

    if base_shape is None or not tool_shapes:
        return base_shape, False

    solid = base_shape
    step = max(2, int(chunk_size))
    for start in range(0, len(tool_shapes), step):
        chunk = tool_shapes[start : start + step]
        args = TopTools_ListOfShape()
        args.Append(solid)
        tool_list = TopTools_ListOfShape()
        for t_shape in chunk:
            tool_list.Append(t_shape)

        op = op_cls()
        op.SetArguments(args)
        op.SetTools(tool_list)
        _configure_phase3_bop(op)
        op.Build()
        if not op.IsDone():
            return base_shape, False
        if hasattr(op, 'HasErrors') and op.HasErrors():
            return base_shape, False
        res = op.Shape()
        if not validate_solid_fast(res):
            return base_shape, False
        solid = res

    if validate_brep:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        if not BRepCheck_Analyzer(solid).IsValid():
            return base_shape, False

    return solid, True


def execute_fast_multi_tool_cut(
    evaluator: Any,
    current_solid: Any,
    group: Sequence[Any],
    *,
    chunk_size: int = DEFAULT_PHASE3_CHUNK_SIZE,
    validate_brep: bool = False,
) -> tuple[Any, bool]:
    """Execute a subtractive batch (``cut_extrude`` and/or hollow ``revolve``)."""
    if current_solid is None or len(group) < 2:
        return current_solid, False

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut

    from kenforma.export._step.batch_cut import _boxes_overlap, _shape_bbox_mm

    try:
        base_bbox = _shape_bbox_mm(current_solid)
        tools: list[tuple[Any, Any]] = []
        for node in group:
            params = getattr(node, 'params', None) or {}
            kind = getattr(node, 'kind', None)
            if kind == 'cut_extrude':
                t_shape = evaluator._extrude(node, params)
            elif kind == 'revolve':
                t_shape = evaluator._revolve(node, params)
            else:
                return current_solid, False
            if not _boxes_overlap(base_bbox, _shape_bbox_mm(t_shape)):
                # Preserve exact zero-removal warnings via sequential fallback.
                return current_solid, False
            tools.append((node, t_shape))

        res_solid, ok = _run_chunked_multi_tool_op(
            BRepAlgoAPI_Cut,
            current_solid,
            [t for _n, t in tools],
            chunk_size=chunk_size,
            validate_brep=validate_brep,
        )
        if not ok:
            return current_solid, False

        for node, t_shape in tools:
            evaluator._cache_seed_shape(node.name, t_shape, additive=False, node=node)
        return res_solid, True
    except Exception:
        return current_solid, False


def execute_fast_multi_tool_fuse(
    evaluator: Any,
    current_solid: Any,
    group: Sequence[Any],
    *,
    chunk_size: int = DEFAULT_PHASE3_CHUNK_SIZE,
    validate_brep: bool = False,
) -> tuple[Any, bool]:
    """Execute an additive ``extrude`` batch in a single multi-tool OCCT fuse."""
    if current_solid is None or len(group) < 2:
        return current_solid, False

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    try:
        tools: list[tuple[Any, Any]] = []
        for node in group:
            if getattr(node, 'kind', None) != 'extrude':
                return current_solid, False
            t_shape = evaluator._extrude(node, getattr(node, 'params', None) or {})
            tools.append((node, t_shape))

        res_solid, ok = _run_chunked_multi_tool_op(
            BRepAlgoAPI_Fuse,
            current_solid,
            [t for _n, t in tools],
            chunk_size=chunk_size,
            validate_brep=validate_brep,
        )
        if not ok:
            return current_solid, False

        for node, t_shape in tools:
            evaluator._cache_seed_shape(node.name, t_shape, additive=True, node=node)
        return res_solid, True
    except Exception:
        return current_solid, False


def execute_phase3_batch_group(
    evaluator: Any,
    current_solid: Any,
    group: Sequence[Any],
    *,
    chunk_size: int = DEFAULT_PHASE3_CHUNK_SIZE,
    validate_brep: bool = False,
) -> tuple[Any, bool]:
    """Execute a Phase 3 batch of additive or (possibly mixed) subtractive features."""
    if current_solid is None or len(group) < 2:
        return current_solid, False

    first_kind = getattr(group[0], 'kind', None)
    if first_kind == 'extrude':
        return execute_fast_multi_tool_fuse(
            evaluator, current_solid, group,
            chunk_size=chunk_size, validate_brep=validate_brep,
        )
    if first_kind in ('cut_extrude', 'revolve'):
        return execute_fast_multi_tool_cut(
            evaluator, current_solid, group,
            chunk_size=chunk_size, validate_brep=validate_brep,
        )
    return current_solid, False


def prefilter_faces_for_expected(
    faces: Sequence[Any],
    expected: dict[str, Any] | None,
    *,
    min_faces: int = 32,
    plane_tol_mm: float = 5.0,
) -> list[Any]:
    """Fast-path plane pre-filter for single-face binding on large solids.

    When binding a single planar ``NamedFace`` (e.g. ``InletChamfer`` on
    ``Tower.top`` in a 700+ face solid), rejects non-planar faces and planes
    whose normal or signed offset cannot match ``expected`` before computing
    full ``occ_face_attrs`` (which calls ``BRepGProp.SurfaceProperties`` and
    ``Bnd_Box`` on every face). Always falls back to the full ``faces`` list
    when the pre-filter is inapplicable or returns empty.
    """
    if len(faces) <= min_faces or not isinstance(expected, dict):
        return list(faces)
    if expected.get('kind') != 'plane':
        return list(faces)
    en = expected.get('normal')
    ep = expected.get('point')
    if en is None or ep is None or len(en) != 3 or len(ep) != 3:
        return list(faces)

    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Plane

        enx, eny, enz = float(en[0]), float(en[1]), float(en[2])
        epx, epy, epz = float(ep[0]), float(ep[1]), float(ep[2])
        filtered: list[Any] = []
        for f in faces:
            surf = BRepAdaptor_Surface(f)
            if surf.GetType() != GeomAbs_Plane:
                continue
            pln = surf.Plane()
            ax = pln.Axis().Direction()
            dot = ax.X() * enx + ax.Y() * eny + ax.Z() * enz
            if abs(dot) < 0.85:
                continue
            loc = pln.Location()
            dist = abs((loc.X() - epx) * enx + (loc.Y() - epy) * eny + (loc.Z() - epz) * enz)
            if dist <= plane_tol_mm:
                filtered.append(f)
        return filtered if filtered else list(faces)
    except Exception:
        return list(faces)


__all__ = [
    'DEFAULT_PHASE3_CHUNK_SIZE',
    'execute_fast_multi_tool_cut',
    'execute_fast_multi_tool_fuse',
    'execute_phase3_batch_group',
    'plan_phase3_cold_batches',
    'prefilter_faces_for_expected',
    'validate_solid_fast',
]
