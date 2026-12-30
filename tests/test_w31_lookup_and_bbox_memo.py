"""Plain-tier tests for Wave 31 PR 1/3: O(1) lookup_sketch & check_build_order bbox memo."""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

import pytest

from kenforma.build_order import check_build_order
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part import _part_bbox_helpers as bbox_helpers
from kenforma.part.feature_names import (
    OccurrenceFeatureIndex,
    lookup_face_source,
    lookup_sketch,
)
from kenforma.units import UnitSystem, degree, mm


def _make_part(name: str = 'w31_test') -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _add_rect_sketch(part: Part, name: str, w_mm: float = 20.0, h_mm: float = 10.0):
    @part.sketch(part.XY_plane, name=name)
    def _sk(sk):
        sk.polyline(
            [(0.0 * mm, 0.0 * mm), (w_mm * mm, 0.0 * mm),
             (w_mm * mm, h_mm * mm), (0.0 * mm, h_mm * mm)],
            name=f'{name}_poly',
        )
        return sk

    return _sk


def test_lookup_sketch_and_face_source_cache_unpinned_and_append_incrementally():
    """Unpinned part caches lookup_sketch & lookup_face_source and updates on append."""
    part = _make_part('unpinned_cache')
    assert getattr(part, '_pinned_tree_token', None) is None

    s1 = _add_rect_sketch(part, 'S1', 20.0, 10.0)
    b1 = part.extrude(s1, depth=5.0 * mm, name='Boss')

    assert lookup_sketch(part, 'S1') is not None
    cached1 = part._cached_sketch_map
    assert cached1[0] == 'live'
    smap_obj = cached1[6]
    assert lookup_sketch(part, 'S1') is smap_obj['S1']
    assert part._cached_sketch_map[6] is smap_obj

    assert lookup_face_source(part, 'Boss') is b1
    fmap_obj = part._cached_stem_map[6]
    assert lookup_face_source(part, 'Boss') is b1
    assert part._cached_stem_map[6] is fmap_obj

    # Append a second sketch and a duplicate-named extrude -> incremental O(1) update
    s2 = _add_rect_sketch(part, 'S2', 12.0, 12.0)
    b2 = part.extrude(s2, depth=4.0 * mm, name='Boss')

    assert lookup_sketch(part, 'S2') is not None
    assert part._cached_sketch_map[6] is smap_obj
    assert lookup_face_source(part, 'Boss') is b1
    assert lookup_face_source(part, 'Boss.occ_2') is b2
    assert part._cached_stem_map[6] is fmap_obj


def test_lookup_sketch_invalidates_on_pop_replace_and_list_swap():
    """Removing, replacing in-place, or swapping _features invalidates the live cache."""
    f0 = SimpleNamespace(name='S0', kind='sketch')
    f1 = SimpleNamespace(name='S1', kind='sketch')
    f2 = SimpleNamespace(name='E1', kind='extrude')
    features = [f0, f1, f2]
    index = OccurrenceFeatureIndex(features)
    part = SimpleNamespace(_features=features, _feature_index=index)

    assert lookup_sketch(part, 'S0') is f0
    assert lookup_sketch(part, 'S1') is f1
    assert lookup_face_source(part, 'E1') is f2

    # In-place mutation via OccurrenceFeatureIndex.__setitem__ bumps _mutation_rev
    f1_new = SimpleNamespace(name='S1_renamed', kind='sketch')
    features[1] = f1_new
    index[1] = f1_new
    assert lookup_sketch(part, 'S1') is None
    assert lookup_sketch(part, 'S1_renamed') is f1_new

    # Popping removes from both list and index
    features.pop()
    index.pop(2)
    assert lookup_face_source(part, 'E1') is None

    # Swapping _features list invalidates cache
    f_only = SimpleNamespace(name='Only', kind='sketch')
    part._features = [f_only]
    part._feature_index = OccurrenceFeatureIndex(part._features)
    assert lookup_sketch(part, 'S0') is None
    assert lookup_sketch(part, 'Only') is f_only


def test_check_build_order_memoizes_feature_bbox_single_eval(monkeypatch):
    """check_build_order evaluates each bounded feature bbox at most once."""
    part = _make_part('bbox_memo')
    s1 = _add_rect_sketch(part, 'BaseSk', 20.0, 10.0)
    base_node = part.extrude(s1, depth=8.0 * mm, name='Base')
    pat_node = part.pattern_circular(
        base_node, axis='Z', count=4, angle=360.0 * degree, name='Pat1',
    )
    part.mirror(pat_node, plane='XZ', name='Mir1')
    part.fillet(part.named_face('Base.top'), radius=1.0 * mm, name='Fil1')

    calls: Counter[str] = Counter()
    orig = bbox_helpers._compute_feature_bbox_uncached

    def _counting(self, feature, *, include_subtractive=True, memo=None):
        calls[getattr(feature, 'name', '')] += 1
        return orig(self, feature, include_subtractive=include_subtractive, memo=memo)

    monkeypatch.setattr(bbox_helpers, '_compute_feature_bbox_uncached', _counting)

    check_build_order(part)

    # Seed 'Base' and 'Pat1' are referenced recursively by Pat1 and Mir1,
    # yet each bounded feature is computed exactly once inside check_build_order.
    assert calls['Base'] == 1
    assert calls['Pat1'] == 1
    assert calls['Mir1'] == 1
    # Unbounded kinds short-circuit before _compute_feature_bbox_uncached.
    assert calls['BaseSk'] == 0
    assert calls['Fil1'] == 0

    # Outside check_build_order, bbox is not stale if depth changes.
    base_node = part.get_feature('Base')
    bb_before = part.feature_bbox_si(base_node)
    base_node.params['depth_si'] = 0.020
    bb_after = part.feature_bbox_si(base_node)
    assert bb_before is not None and bb_after is not None
    assert bb_after[1][2] == pytest.approx(0.020, abs=1e-9)
    assert bb_before[1][2] == pytest.approx(0.008, abs=1e-9)
