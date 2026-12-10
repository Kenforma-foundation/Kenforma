"""Every ``Part.surface_extend`` refusal names the value it refuses.

l39_371: #4372 Kernel F4 (value-bearing sentences), OCC LOW-B (curved
face names the face), OCC LOW-C (a set of edges has one order), and
#4378 Kernel NIT-3 (the could-not-bind sentence is published with a
count). Offscreen, no display.
"""

from __future__ import annotations

import pytest

from kenforma.units import mm
from tests.test_surfaces_extend import (
    _assert_refused_before_naming,
    _bodies,
    _disable_occ,
    _part,
    _surfaces,
    _tube,
    _wall,
)


def _occ():
    pytest.importorskip('OCC')


def test_a_bad_edge_names_what_it_got(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(wall, ['Wall.side_0'], 5 * mm, name='Ext'),
        ValueError,
        "Part.surface_extend(edges=...) takes named edges "
        "(<face>.edge_<N>), got 'Wall.side_0'.")


def test_a_bad_mode_names_what_it_got(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, mode='tangent',
            name='Ext'),
        ValueError,
        "Part.surface_extend(mode=...) must be 'same', got 'tangent'.")


def test_mode_linear_says_what_to_use(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, mode='linear',
            name='Ext'),
        ValueError,
        "Part.surface_extend(mode='linear') is not in v1. Use "
        "mode='same', which continues the face's own plane.")


def test_a_solid_target_is_called_a_solid_feature(monkeypatch):
    from tests.test_surfaces_extend import _boss
    _disable_occ(monkeypatch)
    part = _part()
    boss = _boss(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            boss, ['Boss.top.edge_0'], 5 * mm, name='Ext'),
        TypeError,
        "'Ext': surface_extend needs a surface body; 'Boss' is a "
        "solid feature.")


@pytest.mark.parametrize('edges, count', [
    (['Wall.side_0.edge_0', 'Wall.side_0.edge_0'], 2),
    (['Wall.side_0.edge_0', 'Wall.side_0.edge_1',
      'Wall.side_0.edge_2'], 3),
])
def test_edges_on_one_face_are_counted(edges, count, monkeypatch):
    # A repeated edge is the one-per-face refusal (Kernel residual NIT),
    # and the count is the whole call's count, not "the second one".
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(wall, edges, 5 * mm, name='Ext'),
        ValueError,
        f"'Ext': surface_extend takes at most one edge per face; "
        f"'Wall.side_0' has {count}.")


class _Unsorted(set):
    """A set that always iterates in reverse-sorted order.

    A plain set iterates in hash order, which is sorted on some
    PYTHONHASHSEED values, so it cannot pin the sort (#4386 Kernel
    LOW-1). This one never iterates sorted.
    """

    def __iter__(self):
        return iter(sorted(set.__iter__(self), reverse=True))


def test_a_set_of_edges_records_one_order(monkeypatch):
    _disable_occ(monkeypatch)
    picks = ['Wall.side_3.edge_2', 'Wall.side_0.edge_2', 'Wall.side_1.edge_2']
    for edges in (set(picks), _Unsorted(picks)):
        part = _part()
        wall = _tube(part)
        node = part.surface_extend(wall, edges, 5 * mm, name='Ext')
        assert node.params['edges'] == sorted(picks)


def test_a_sketch_target_is_not_called_a_solid(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            'edge', ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
        TypeError,
        "'Ext': surface_extend needs a surface body; 'edge' is a "
        "sketch or reference feature, not a body.")


def test_a_shared_edge_names_the_surface():
    _occ()
    part = _part()
    wall = _tube(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
        ValueError,
        "'Ext': 'Wall.side_0.edge_0' is shared with another face of "
        "'Wall'. Extend a free (boundary) edge.")


@pytest.mark.parametrize('extra', [1, 2])
def test_build_counts_every_edge_on_one_face(extra):
    from kenforma.export._step.errors import FeatureBuildError
    _occ()
    part = _part()
    wall = _wall(part)
    node = part.surface_extend(
        wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
    # A hand-edited file: Part refuses this, so only build can see it.
    node.params['edges'] = [
        f'Wall.side_0.edge_{index}' for index in range(extra + 1)]
    with pytest.raises(FeatureBuildError) as caught:
        _bodies(part)
    assert str(caught.value) == (
        f"'Ext': surface_extend takes at most one edge per face; "
        f"'Wall.side_0' has {extra + 1}.")


def test_stale_names_the_surface_and_the_fix():
    from kenforma.export._step.errors import FeatureBuildError
    _occ()
    part = _part()
    wall = _wall(part)
    node = part.surface_extend(
        wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
    node.params['n_faces'] = 3
    with pytest.raises(FeatureBuildError) as caught:
        _bodies(part)
    assert str(caught.value) == (
        "'Ext': surface_extend now builds 1 face(s) of 'Wall', but its "
        "face names were made for 3. Delete the extend and extend "
        "again.")


def test_an_unbound_face_is_counted(monkeypatch):
    from kenforma.export._step import surfaces as module
    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.export.step import FeatureEvaluator
    _occ()
    part = _part()
    wall = _tube(part)
    part.surface_extend(wall, ['Wall.side_0.edge_2'], 5 * mm, name='Ext')
    monkeypatch.setattr(module, '_side_index', lambda *a, **k: None)
    monkeypatch.setattr(
        FeatureEvaluator, '_matched_faces_on', lambda self, *a, **k: [])
    with pytest.raises(FeatureBuildError) as caught:
        _bodies(part)
    assert str(caught.value) == _surfaces().EXTEND_NOT_BOUND.format(
        name='Ext', face='Wall.side_0', surface='Wall', count=0)
    assert str(caught.value).endswith("(found 0).")


def test_a_curved_face_names_the_face_not_the_edge(monkeypatch):
    # OCC LOW-B: the planar-face refusal inside the grow step used to
    # pass the edge id as {face!r}.
    from kenforma.export._step import surfaces as module
    from kenforma.export._step.errors import FeatureBuildError
    _occ()
    part = _part()
    wall = _tube(part)
    part.surface_extend(wall, ['Wall.side_1.edge_2'], 5 * mm, name='Ext')
    monkeypatch.setattr(module, '_outward_in_plane', lambda *a, **k: None)
    with pytest.raises(FeatureBuildError) as caught:
        _bodies(part)
    assert str(caught.value) == _surfaces().EXTEND_CURVED_FACE.format(
        name='Ext', face='Wall.side_1')


@pytest.mark.parametrize('edge_id, face', [
    ('Wall.side_1.edge_2', 'Wall.side_1'),
    ('Ext.side_0.edge_10', 'Ext.side_0'),
    ('odd', 'odd'),
    ('Wall.side_1.edge_x', 'Wall.side_1.edge_x'),
])
def test_face_of_edge_id(edge_id, face):
    from kenforma.export._step.surfaces import _face_of_edge_id
    assert _face_of_edge_id(edge_id) == face
