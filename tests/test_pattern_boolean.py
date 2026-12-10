"""Plain-tier gates for the multi-tool pattern AABB predicate."""

from __future__ import annotations

import inspect

from kenforma.export._pattern_boolean import (
    aabbs_disjoint,
    boxes_pairwise_disjoint,
    run_boolean_op,
    try_multitool_boolean,
)


def test_aabbs_disjoint_misses_and_overlaps():
    left = (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    right = (2.0, 0.0, 0.0, 3.0, 1.0, 1.0)
    overlap = (0.5, 0.0, 0.0, 1.5, 1.0, 1.0)
    touch = (1.0, 0.0, 0.0, 2.0, 1.0, 1.0)
    assert aabbs_disjoint(left, right)
    assert aabbs_disjoint(right, left)
    assert not aabbs_disjoint(left, overlap)
    assert not aabbs_disjoint(left, touch)
    assert not aabbs_disjoint(left, None)
    assert not aabbs_disjoint(None, right)


def test_boxes_pairwise_disjoint_needs_every_pair():
    a = (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    b = (2.0, 0.0, 0.0, 3.0, 1.0, 1.0)
    c = (4.0, 0.0, 0.0, 5.0, 1.0, 1.0)
    overlap_c = (2.5, 0.0, 0.0, 4.5, 1.0, 1.0)
    assert boxes_pairwise_disjoint([a, b, c])
    assert boxes_pairwise_disjoint([a])
    assert boxes_pairwise_disjoint([])
    assert not boxes_pairwise_disjoint([a, b, overlap_c])


def test_cellsbuilder_is_not_on_the_product_path():
    import kenforma.export._pattern_boolean as pb

    source = inspect.getsource(pb)
    assert 'BOPAlgo_CellsBuilder' not in source
    assert 'from OCC.Core.BOPAlgo' not in source


def test_history_list_nonempty_accepts_size_without_isempty():
    """OCC 7.9 ``TopTools_ListOfShape`` has ``Size``, not ``IsEmpty``."""
    from kenforma.export._pattern_boolean import _history_list_nonempty

    class SevenNineList:
        def Size(self):
            return 1

    class EmptySevenNine:
        def Size(self):
            return 0

    class SizeTwo:
        def Size(self):
            return 2

    class EightList:
        def IsEmpty(self):
            return False

        def Size(self):
            return 2

    class SizeRaises:
        def Size(self):
            raise RuntimeError('no Size')

    assert _history_list_nonempty(SevenNineList())
    assert not _history_list_nonempty(EmptySevenNine())
    assert _history_list_nonempty(SizeTwo())
    assert _history_list_nonempty(EightList())
    assert not _history_list_nonempty(SizeRaises())
    assert not _history_list_nonempty(None)


def test_product_path_names_the_new_module():
    from kenforma.export.step import FeatureEvaluator

    copies = inspect.getsource(FeatureEvaluator._apply_pattern_copies)
    many = inspect.getsource(FeatureEvaluator._fuse_many)
    native = inspect.getsource(FeatureEvaluator._native_boolean)
    op = inspect.getsource(run_boolean_op)
    assert FeatureEvaluator._boolean_op is run_boolean_op
    assert 'cut_pattern_copies' in copies
    assert 'fuse_pattern_copies' in many
    assert "inclusion=False" in copies
    assert 'current_solid, *clones' in copies
    assert 'placements=clone_trsfs' in copies
    assert 'return self._fuse(current_solid, ring)' not in copies
    assert 'not self._inclusion_common_heavy(result, b)' in native
    assert 'use_obb' in native
    assert 'SetUseOBB' in op
    assert 'SetToFillHistory' in op
    assert 'SetRunParallel' in op
    fuse_parallel = inspect.getsource(FeatureEvaluator._fuse_parallel)
    assert 'use_obb=True' not in fuse_parallel
    assert 'use_obb=True' not in inspect.getsource(FeatureEvaluator._fuse)
    assert 'use_obb=True' not in inspect.getsource(FeatureEvaluator._cut)
    try_src = inspect.getsource(try_multitool_boolean)
    assert '_native_boolean' not in try_src
    assert '_boolean_op' in try_src
    assert 'every_tool_left_cut_trace' in try_src
    assert '_cut_removed_tool_material' in try_src
    import kenforma.export._pattern_boolean as pb
    cut_src = inspect.getsource(pb.cut_pattern_copies)
    assert '_validate_boolean_result' in cut_src
    assert 'sequential_cut_copies' in cut_src
    trace_src = inspect.getsource(pb._tool_left_cut_trace)
    assert 'Modified' in trace_src
    assert 'Generated' in trace_src
    assert 'if op.IsDeleted' not in trace_src
    hist_src = inspect.getsource(pb._history_list_nonempty)
    assert 'Size' in hist_src
    assert 'IsEmpty' in hist_src
