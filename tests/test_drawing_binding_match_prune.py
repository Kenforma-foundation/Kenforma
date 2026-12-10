"""#3264: candidate prune and expected_attrs cache keep match results.

Kernel's castle profile was O(names × faces) ``score_match`` (~1.1M
calls), not a per-pair Cut. Prune drops kind-incompatible faces and
any face whose cheap lower bound already exceeds ``abs + gap``.
These tests pin that winners stay the same, that a near runner-up
is not dropped, and that a castle-shaped grid pays far fewer scorer
calls.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from kenforma.drawing.binding import expected as expected_mod
from kenforma.drawing.binding.expected import expected_attrs
from kenforma.drawing.binding.match import (
    ABS_THRESHOLD,
    GAP_THRESHOLD,
    _actual_kind_is_compatible,
    _finite_scores,
    assign_matches_multi,
    match_candidate_prune,
    score_match,
)


@dataclass
class _NF:
    identifier: str

    def __hash__(self):
        return hash(self.identifier)


@dataclass
class _MockFace:
    identifier: str
    created_by: str = 'feat'


_KINDS = (
    'plane', 'cylinder', 'cone', 'sphere', 'torus',
    'extruded_ellipse', 'revolved_ellipse',
    'extruded_hyperbola', 'revolved_hyperbola',
    'extruded_parabola', 'revolved_parabola',
    'extruded_bezier', 'revolved_bezier',
    'extruded_bspline', 'revolved_bspline',
    'bezier_surface', 'bspline_surface',
    'revolution_surface', 'canal', 'pipe', 'loft',
    'hyperboloid', 'paraboloid', 'ellipsoid',
    'hyperbolic_paraboloid', 'elliptic_paraboloid',
    'elliptic_cone', 'elliptic_cylinder',
    'hyperbolic_cylinder', 'parabolic_cylinder',
    'hyperbolic_cone', 'parabolic_cone',
    'other', 'unknown', 'nonexistent',
)


def _assign_pairs(named, occ):
    result = assign_matches_multi(named, occ)
    return {nf.identifier: tuple(result.get(nf) or ()) for nf, _ in named}


class TestCompatibleKindsMatchTheScorer:
    @pytest.mark.parametrize('e_kind', _KINDS)
    @pytest.mark.parametrize('a_kind', _KINDS)
    def test_kind_gate_agrees_with_score_match(self, e_kind, a_kind):
        expected = {'kind': e_kind}
        actual = {'kind': a_kind}
        inf = score_match(expected, actual) == float('inf')
        compat = _actual_kind_is_compatible(e_kind, a_kind)
        # Leftover scorers may still return inf after the kind
        # gate. Prune must never skip a pair the scorer accepts.
        if not inf:
            assert compat


def _pruned_finite(expected, actual):
    """Cheap prune + scorer. Empty means the face cannot bind."""
    limit = ABS_THRESHOLD + GAP_THRESHOLD
    candidates = [(('f',), actual)]
    with match_candidate_prune(True):
        return _finite_scores(
            expected, candidates, span_term=False, limit=limit)


class TestHopelessIsALowerBound:
    def test_far_plane_is_hopeless(self):
        expected = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
        }
        actual = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (80.0, 80.0, 0.0, 90.0, 90.0, 0.0),
        }
        limit = ABS_THRESHOLD + GAP_THRESHOLD
        assert score_match(expected, actual) > limit
        assert _pruned_finite(expected, actual) == []

    def test_near_runner_up_is_not_hopeless(self):
        """Gap-gating needs this face. Dropping it would accept a 9.9."""
        expected = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
        }
        # Coplanar. Score is distance-outside-bbox (pad 0.5 mm).
        winner = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (10.4, -1.0, 0.0, 12.4, 1.0, 0.0),
        }
        runner = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (10.7, -1.0, 0.0, 12.7, 1.0, 0.0),
        }
        nf = _NF('Pad.top')
        named = [(nf, expected)]
        occ = [('win', winner), ('run', runner)]
        with match_candidate_prune(True):
            on = _assign_pairs(named, occ)
        with match_candidate_prune(False):
            off = _assign_pairs(named, occ)
        assert on == off == {'Pad.top': ()}

    def test_wrong_radius_cylinder_is_hopeless(self):
        expected = {
            'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'radius': 5.0,
        }
        actual = {
            'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'radius': 20.0,
            'bbox': (-20.0, -20.0, 0.0, 20.0, 20.0, 10.0),
        }
        limit = ABS_THRESHOLD + GAP_THRESHOLD
        assert score_match(expected, actual) > limit
        assert _pruned_finite(expected, actual) == []


class TestPruneKeepsAssignments:
    def test_split_plane_still_groups(self):
        poly = (
            (0.0, 0.0, 8.0), (10.0, 0.0, 8.0),
            (10.0, 10.0, 8.0), (0.0, 10.0, 8.0),
        )
        expected = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (5.0, 5.0, 8.0),
            'region_bbox': (0.0, 0.0, 8.0, 10.0, 10.0, 8.0),
            'region_polygon': poly,
        }
        left = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (2.5, 5.0, 8.0),
            'bbox': (0.0, 0.0, 8.0, 5.0, 10.0, 8.0),
        }
        right = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (7.5, 5.0, 8.0),
            'bbox': (5.0, 0.0, 8.0, 10.0, 10.0, 8.0),
        }
        far = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (100.0, 5.0, 8.0),
            'bbox': (90.0, 0.0, 8.0, 110.0, 10.0, 8.0),
        }
        cyl = {
            'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'radius': 5.0,
            'bbox': (-5.0, -5.0, 0.0, 5.0, 5.0, 10.0),
        }
        nf = _NF('Pad.top')
        named = [(nf, expected)]
        occ = [('L', left), ('R', right), ('far', far), ('wall', cyl)]
        with match_candidate_prune(True):
            on = _assign_pairs(named, occ)
        with match_candidate_prune(False):
            off = _assign_pairs(named, occ)
        assert on == off
        assert set(on['Pad.top']) == {'L', 'R'}

    def test_dense_grid_prunes_score_match_calls(self):
        """Castle-shaped: many small planes plus far neighbours."""
        names = []
        occ = []
        for i in range(40):
            x = float(i * 20)
            expected = {
                'kind': 'plane',
                'normal': (0.0, 0.0, 1.0),
                'point': (x + 5.0, 5.0, 0.0),
                'region_polygon': (
                    (x, 0.0, 0.0), (x + 10.0, 0.0, 0.0),
                    (x + 10.0, 10.0, 0.0), (x, 10.0, 0.0),
                ),
            }
            names.append((_NF(f'Cell_{i}.top'), expected))
            occ.append((
                f'occ_{i}',
                {
                    'kind': 'plane',
                    'normal': (0.0, 0.0, 1.0),
                    'point': (x + 5.0, 5.0, 0.0),
                    'bbox': (x, 0.0, 0.0, x + 10.0, 10.0, 0.0),
                },
            ))
        for j in range(20):
            occ.append((
                f'cyl_{j}',
                {
                    'kind': 'cylinder',
                    'point': (0.0, 0.0, float(j)),
                    'axis': (0.0, 0.0, 1.0),
                    'radius': 3.0,
                    'bbox': (-3.0, -3.0, float(j), 3.0, 3.0, float(j) + 1.0),
                },
            ))

        with match_candidate_prune(False):
            off = _assign_pairs(names, occ)
        with match_candidate_prune(True):
            on = _assign_pairs(names, occ)
        assert on == off
        for i in range(40):
            assert on[f'Cell_{i}.top'] == (f'occ_{i}',)

        expected0 = names[0][1]
        candidates = [((face,), attrs) for face, attrs in occ]
        limit = ABS_THRESHOLD + GAP_THRESHOLD
        calls = {'n': 0}
        real = score_match

        def counted(expected, actual, *, span_term=None):
            calls['n'] += 1
            return real(expected, actual, span_term=span_term)

        import kenforma.drawing.binding.match as match_mod
        match_mod.score_match = counted
        try:
            with match_candidate_prune(False):
                _finite_scores(
                    expected0, candidates, span_term=False, limit=limit)
            unpruned = calls['n']
            calls['n'] = 0
            with match_candidate_prune(True):
                _finite_scores(
                    expected0, candidates, span_term=False, limit=limit)
            pruned = calls['n']
        finally:
            match_mod.score_match = real
        assert unpruned == 60
        assert pruned < 8


class TestExpectedAttrsCache:
    def test_second_call_does_not_walk_the_tree(self, monkeypatch):
        face = _MockFace('Boss.top')
        calls = []

        def once(named_face, part):
            calls.append(named_face.identifier)
            return {'kind': 'plane', 'point': (0.0, 0.0, 0.0),
                    'normal': (0.0, 0.0, 1.0)}

        monkeypatch.setattr(expected_mod, '_expected_attrs_from_tree', once)
        first = expected_attrs(face, None)
        second = expected_attrs(face, None)
        assert first == second
        assert calls == ['Boss.top']
        assert face._cached_expected_attrs[1] is first

    def test_tree_edit_misses_the_face_cache(self, monkeypatch):
        """NamedFace is stable. A depth edit must re-walk (#3264 B1)."""

        class _Node:
            name = 'Boss'
            kind = 'extrude'
            suppressed = False

            def __init__(self):
                self.params = {'depth_si': 8.0}

        class _Part:
            _features = None

        node = _Node()
        part = _Part()
        part._features = [node]
        face = _MockFace('Boss.top')
        calls = []

        def walk(named_face, tree):
            depth = tree._features[0].params['depth_si']
            calls.append(depth)
            return {'kind': 'plane', 'depth_si': depth}

        monkeypatch.setattr(expected_mod, '_expected_attrs_from_tree', walk)
        first = expected_attrs(face, part)
        assert calls == [8.0]
        assert first['depth_si'] == 8.0
        node.params['depth_si'] = 12.0
        second = expected_attrs(face, part)
        assert calls == [8.0, 12.0]
        assert second['depth_si'] == 12.0
        assert second is not first
        assert face._cached_expected_attrs[1] is second

    def test_draft_node_list_is_cached_on_the_part(self):
        """Castle paid ``active_feature_nodes`` once per name (#3264)."""
        from kenforma.drawing.binding.expected import _active_draft_nodes

        class _Part:
            _features = []

        part = _Part()
        first = _active_draft_nodes(part)
        second = _active_draft_nodes(part)
        assert first == ()
        assert second is first
        assert part._cached_active_draft_nodes[1] is first
