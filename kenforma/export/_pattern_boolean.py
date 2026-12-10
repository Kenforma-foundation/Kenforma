"""Multi-tool pattern fuse and cut, with pairwise fallback.

Additive circular and linear patterns fuse every non-seed copy in
one ``BRepAlgoAPI_Fuse``: the current solid is the argument and
``placements[1:]`` are the tools, in that order. That op sets
``SetRunParallel(True)``, ``SetUseOBB(True)``,
``SetNonDestructive(True)``, and leaves history on so
``Modified`` / ``Generated`` naming still works.

Cut patterns use one ``BRepAlgoAPI_Cut`` of every tool when the
tool AABBs are pairwise disjoint (cheap ``Bnd`` / ``Add``). Overlap
falls back to one ``_cut`` per instance.

Any Build failure, ``BRepCheck``-invalid result, or (on Cut) a
tool that left no Modified / Generated history or did not
remove its volume falls back to the pairwise / sequential
path. ``IsDeleted`` is true for a tool that missed the body as
well as one that cut, so it is not the trace. OCC 7.9 can
Build a valid multi-tool Cut that leaves every copy in place
(bracket bolt pattern). The multi-tool attempt is exact-only:
no heal and no ``SetFuzzyValue``. Fuzzy retry stays on pairwise
``_native_boolean`` (``SetFuzzyValue(1e-6)`` once). CellsBuilder
is not used: the pattern-plan harness (PR #3402) measured no
gain against parallel+OBB multi-tool.
"""

from __future__ import annotations


def aabb_corners(shape):
    """``(xmin, ymin, zmin, xmax, ymax, zmax)`` via cheap ``Add``, or None.

    ``Add`` is the Bnd check the cut gate uses. ``AddOptimal`` is
    reserved for inclusion. A void or unreadable box is ``None``.
    """
    if shape is None:
        return None
    try:
        if shape.IsNull():
            return None
    except Exception:
        return None
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    try:
        box = Bnd_Box()
        brepbndlib.Add(shape, box)
        if box.IsVoid():
            return None
        return tuple(box.Get())
    except Exception:
        return None


def aabbs_disjoint(a, b) -> bool:
    """True when two axis-aligned boxes miss (touching counts as overlap)."""
    if a is None or b is None:
        return False
    return (
        a[3] < b[0] or b[3] < a[0]
        or a[4] < b[1] or b[4] < a[1]
        or a[5] < b[2] or b[5] < a[2]
    )


def boxes_pairwise_disjoint(boxes) -> bool:
    """True when every pair of corner-tuples misses."""
    items = list(boxes)
    for index, first in enumerate(items):
        for other in items[index + 1:]:
            if not aabbs_disjoint(first, other):
                return False
    return True


def tool_aabbs_pairwise_disjoint(tools) -> bool:
    """True when every tool's cheap AABB misses every other.

    A missing or void box is not disjoint: the cut gate then
    refuses the multi-tool path and sequential ``_cut`` runs.
    One tool, or none, is vacuously disjoint.
    """
    boxes = []
    for tool in tools:
        corners = aabb_corners(tool)
        if corners is None:
            return False
        boxes.append(corners)
    return boxes_pairwise_disjoint(boxes)


def _history_list_nonempty(listed) -> bool:
    """True when a Modified / Generated list has members.

    OCC 8.0 ``TopTools_ListOfShape`` has ``IsEmpty``; 7.9 does not.
    ``Size`` exists on both. An ``IsEmpty`` AttributeError used to
    abort the whole pattern (swallowed as a warning) and leave the
    bracket's three copy holes uncut.
    """
    if listed is None:
        return False
    size = getattr(listed, 'Size', None)
    if callable(size):
        try:
            return int(size()) > 0
        except Exception:
            pass
    empty = getattr(listed, 'IsEmpty', None)
    if callable(empty):
        try:
            return not empty()
        except Exception:
            pass
    return False


def _tool_left_cut_trace(op, tool) -> bool:
    """True when ``tool`` left Modified / Generated history.

    ``IsDeleted`` is true for a tool that missed the body as well
    as one that cut, so it is not proof of removal.
    """
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    shapes = [tool]
    walk = TopExp_Explorer(tool, TopAbs_FACE)
    while walk.More():
        shapes.append(walk.Current())
        walk.Next()
    for shape in shapes:
        for hist in (op.Modified, op.Generated):
            try:
                listed = hist(shape)
            except Exception:
                continue
            if _history_list_nonempty(listed):
                return True
    return False


def every_tool_left_cut_trace(op, tools) -> bool:
    """True when every cut tool left a history trace on ``op``."""
    if op is None:
        return False
    for tool in tools:
        if tool is None or not _tool_left_cut_trace(op, tool):
            return False
    return True


def run_boolean_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                   report_out=None, use_obb=False, op_out=None):
    """One Fuse / Cut / Common, optionally with ``SetFuzzyValue``.

    The empty-constructor form is required so the fuzzy value is
    set before ``Build``. Native ``_fuse`` / ``_cut`` / ``_common``
    go through ``_native_boolean``, which retries this helper at
    :data:`kenforma.export.step._BOOLEAN_FUZZY_TOLERANCE_MM` when
    the exact solid is BRepCheck-invalid or a cut is
    volume-inconsistent. ``HasWarnings`` is forwarded onto
    ``warnings`` when given. ``b`` is one tool or a sequence of
    tools. A list / tuple (including ``shapes[1:]`` of length 1)
    and any other iterable of shapes are walked; a single OCC
    shape is not. Class-level
    ``FeatureEvaluator._boolean_op(kind, a, b)`` still works
    (staticmethod alias of this function). ``parallel`` is
    ``SetRunParallel`` on this op only (pattern copies); it does
    not set ``BOPAlgo_Options.SetParallelMode``. ``use_obb`` is
    ``SetUseOBB`` on the same op (multi-tool pattern copies
    only). ``SetNonDestructive`` is set when the wrap has it so
    arguments are not rewritten. History stays on
    (``SetToFillHistory(True)``) so ``Modified`` / ``Generated``
    naming still works. ``report_out`` collects the BOPAlgo
    report (never blank). ``op_out`` keeps the algo so a
    multi-tool Cut can read Modified / Generated.
    """
    from OCC.Core.TopTools import TopTools_ListOfShape

    from kenforma.export.step import (
        _as_boolean_tools,
        _boolean_algo_makers,
        _boolean_op_report,
        _forward_boolean_op_warnings,
    )

    makers = _boolean_algo_makers()
    op = makers[kind]()
    args = TopTools_ListOfShape()
    args.Append(a)
    tools = TopTools_ListOfShape()
    for tool in _as_boolean_tools(b):
        tools.Append(tool)
    op.SetArguments(args)
    op.SetTools(tools)
    setter = getattr(op, 'SetNonDestructive', None)
    if callable(setter):
        setter(True)
    history = getattr(op, 'SetToFillHistory', None)
    if callable(history):
        history(True)
    if parallel and hasattr(op, 'SetRunParallel'):
        op.SetRunParallel(True)
    if use_obb and hasattr(op, 'SetUseOBB'):
        op.SetUseOBB(True)
    if fuzzy is not None:
        op.SetFuzzyValue(float(fuzzy))
    op.Build()
    _forward_boolean_op_warnings(warnings, op, kind)
    report = _boolean_op_report(op)
    if report_out is not None:
        if report:
            report_out.append(report)
        elif hasattr(op, 'HasErrors') and op.HasErrors():
            report_out.append('HasErrors')
        elif not op.IsDone():
            report_out.append('not IsDone')
        else:
            report_out.append('exact Build finished')
    suffix = f': {report}' if report else ''
    if hasattr(op, 'HasErrors') and op.HasErrors():
        raise RuntimeError(
            f'BRepAlgoAPI {kind} reported errors{suffix}')
    if not op.IsDone():
        raise RuntimeError(f'BRepAlgoAPI {kind} failed{suffix}')
    if op_out is not None:
        op_out.append(op)
    return op.Shape()


def _cut_removed_tool_material(evaluator, base, result, tools) -> bool:
    """True when the Cut removed at least the tool volumes.

    The trace gate (``every_tool_left_cut_trace``) is the per-tool
    check. This volume gate is aggregate: ``V(base) − V(result)``
    against ``Σ V(tool)``. A dropped small hole can sit inside
    ``_boolean_volume_tol``; the trace still refuses that copy.
    Over-removal is not checked here — ``_validate_boolean_result``
    on the Cut path is.

    A multi-tool Cut can Build and look BRepCheck-valid while
    leaving every copy in place (OCC 7.9 on the bracket bolt
    pattern: 7 faces / seed hole only). History Modified /
    Generated can still fire. Volume is the proof of removal.
    """
    try:
        v_base = evaluator._solid_volume(base)
        v_result = evaluator._solid_volume(result)
        expected = 0.0
        for tool in tools:
            expected += float(evaluator._solid_volume(tool))
    except Exception:
        return False
    removed = float(v_base) - float(v_result)
    try:
        tol = float(evaluator._boolean_volume_tol(v_base, expected))
    except Exception:
        tol = max(1e-3, 1e-9 * max(abs(float(v_base)), abs(expected)))
    return removed + tol >= expected


def try_multitool_boolean(evaluator, op_name, base, tools):
    """One exact parallel+OBB Fuse or Cut. ``None`` means fall back.

    ``tools`` is the non-seed clone list in placement order. History
    stays on (``_boolean_op`` sets ``SetToFillHistory(True)``).
    Exact-only: no heal and no ``SetFuzzyValue``. Any Build error,
    invalid ``BRepCheck``, a tool with no Modified / Generated
    trace, or a Cut that did not remove the tool volumes returns
    ``None`` so the caller runs pairwise / sequential ``_cut``,
    which keep their own fuzzy retry.
    """
    if base is None or not tools:
        return None
    from kenforma.export.step import _NATIVE_BOOLEAN_ALGO

    ops = []
    try:
        result = evaluator._boolean_op(
            _NATIVE_BOOLEAN_ALGO[op_name], base, tools,
            parallel=True, use_obb=True, op_out=ops)
    except Exception:
        return None
    if result is None:
        return None
    try:
        if not evaluator._shape_is_valid(result):
            return None
    except Exception:
        return None
    if op_name == 'cut':
        try:
            traced = every_tool_left_cut_trace(
                ops[0] if ops else None, tools)
            removed = _cut_removed_tool_material(
                evaluator, base, result, tools)
        except Exception:
            return None
        if not traced or not removed:
            return None
    return result


def pairwise_fuse_many(evaluator, base, tools):
    """The sequential pairwise ``_fuse_parallel`` fold.

    Pairwise calls keep only the volume floor and ceiling
    (``_fuse_pairwise_inclusion`` is False). The caller runs the
    post-fold inclusion check on ``base, *live``.
    """
    result = base
    previous = getattr(evaluator, '_fuse_pairwise_inclusion', True)
    evaluator._fuse_pairwise_inclusion = False
    try:
        for tool in tools:
            result = evaluator._fuse_parallel(result, tool)
    finally:
        evaluator._fuse_pairwise_inclusion = previous
    return result


def fuse_pattern_copies(evaluator, base, tools):
    """Multi-tool Fuse of ``tools``, or the pairwise fold.

    On Build failure, an invalid ``BRepCheck``, or a post-fold
    drop-check refuse, the pairwise path runs. Pairwise still
    refuses a dropped copy. Overlapping copies whose group-Fuse
    volume probe fails take inclusion Common (#3463), not the
    dense AABB-axis samples, so a lost or merged-away
    through-slot is not a cheap accept.
    """
    from kenforma.export.step import FeatureBuildError

    live = [tool for tool in tools if tool is not None]
    used_multitool = False
    result = None
    if live:
        result = try_multitool_boolean(evaluator, 'fuse', base, live)
        used_multitool = result is not None
    if result is None:
        result = pairwise_fuse_many(evaluator, base, live)
    if not live:
        return result
    placements = getattr(evaluator, '_fuse_copy_placements', None)
    try:
        evaluator._validate_boolean_result(
            'fuse', result, base, *live, placements=placements)
    except FeatureBuildError:
        if not used_multitool:
            raise
        result = pairwise_fuse_many(evaluator, base, live)
        evaluator._validate_boolean_result(
            'fuse', result, base, *live, placements=placements)
    return result


def sequential_cut_copies(evaluator, base, tools):
    """One ``_cut`` per clone, including a ``None`` slot (``_cut`` refuses)."""
    current = base
    for tool in tools:
        current = evaluator._cut(current, tool)
    return current


def cut_pattern_copies(evaluator, base, tools):
    """Multi-tool Cut when tool AABBs miss; otherwise sequential.

    Two or more live tools whose cheap AABBs are pairwise disjoint
    take one exact parallel+OBB Cut. Failure, an invalid result, a
    tool with no Modified / Generated, a Cut that left the tool
    volumes in place, or ``_validate_boolean_result('cut')``
    (over-removal or growth) falls back to one ``_cut`` per
    instance. Overlapping AABBs never try the multi-tool path:
    that solid can differ.
    """
    from kenforma.export.step import FeatureBuildError

    live = [tool for tool in tools if tool is not None]
    if len(live) >= 2 and tool_aabbs_pairwise_disjoint(live):
        result = try_multitool_boolean(evaluator, 'cut', base, live)
        if result is not None:
            try:
                evaluator._validate_boolean_result(
                    'cut', result, base, *live, valid=True)
            except FeatureBuildError:
                return sequential_cut_copies(evaluator, base, tools)
            return result
    return sequential_cut_copies(evaluator, base, tools)
