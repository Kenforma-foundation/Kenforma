"""
tests/test_drawing_binding_diagnose.py
=======================================
The four gate verdicts, on synthetic candidates.

``classify_unbound`` never touches OCC: it reads the same attribute
dicts the scorer reads, and treats a face as an opaque object it only
needs to tell apart from other faces. So the gate logic is testable
without pythonocc, and this file does that — one part per category,
built to sit on the far side of exactly one gate.

``tests/test_drawing_binding_diagnose_occ.py`` is the other half: the
same classifier over the shipped examples, where the question is not
whether the gates work but what they are rejecting.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.binding import CATEGORIES, classify_unbound
from kenforma.drawing.binding.match import ABS_THRESHOLD, GAP_THRESHOLD


class _Name:
    """Stand-in for a ``NamedFace``.

    The classifier reads ``.identifier`` and uses the object as a dict
    key, which is the whole contract. Using a real ``NamedFace`` here
    would mean building a part to get one, and would test the kernel's
    registry rather than the gates.
    """

    def __init__(self, identifier: str):
        self.identifier = identifier


class _Face:
    """Stand-in for a ``TopoDS_Face`` — identity is all that is used."""


def _plane(x: float, y: float = 0.0, z: float = 0.0) -> dict:
    """A plane whose normal is +z, anchored at ``(x, y, z)``."""
    return {'kind': 'plane', 'normal': (0.0, 0.0, 1.0), 'point': (x, y, z),
            'bbox': (x - 1.0, y - 1.0, z, x + 1.0, y + 1.0, z)}


def _classify(expected_by_name: dict, actual: list) -> dict:
    """``{identifier: UnboundPrediction}`` for one synthetic part."""
    predictions = [(_Name(n), attrs) for n, attrs in expected_by_name.items()]
    faces = [(_Face(), attrs) for attrs in actual]
    return {v.identifier: v for v in classify_unbound(predictions, faces)}


class TestEachGateGetsItsOwnVerdict:
    def test_a_kind_nothing_in_the_solid_has_is_no_candidate(self):
        """A cylinder predicted into a solid of nothing but planes.

        ``score_match`` hard-rejects on kind, so there is no candidate
        to score at all — which is a geometry answer, not a matcher one.
        """
        verdicts = _classify(
            {'Boss1.lateral': {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
                               'axis': (0.0, 0.0, 1.0), 'radius': 5.0}},
            [_plane(0.0), _plane(50.0)],
        )
        assert verdicts['Boss1.lateral'].category == 'no_candidate'
        assert verdicts['Boss1.lateral'].best == float('inf')

    def test_a_far_lone_candidate_is_best_of_bad(self):
        """One candidate, well past ``ABS_THRESHOLD``.

        Nothing is ambiguous — there is no runner-up — and nothing
        outbid it. It is simply not the face the name describes.
        """
        far = 5.0 * ABS_THRESHOLD
        verdicts = _classify({'Cut1.bottom': _plane(0.0, 0.0, 0.0)},
                             [_plane(0.0, 0.0, far)])
        verdict = verdicts['Cut1.bottom']
        assert verdict.category == 'best_of_bad'
        assert verdict.best > ABS_THRESHOLD
        assert verdict.runner_up == float('inf')

    def test_two_indistinguishable_candidates_are_ambiguous(self):
        """Two coplanar faces the prediction cannot tell apart.

        Both score well inside ``ABS_THRESHOLD``; the gap between them
        is under ``GAP_THRESHOLD``, so binding either one would anchor
        a dimension to a coin flip.
        """
        verdicts = _classify(
            {'Ring.top': _plane(0.0, 0.0, 0.0)},
            [_plane(0.0, 0.0, 0.0), _plane(0.0, GAP_THRESHOLD / 10.0, 0.0)],
        )
        verdict = verdicts['Ring.top']
        assert verdict.category == 'ambiguous'
        assert verdict.runner_up - verdict.best < GAP_THRESHOLD

    def test_the_further_of_two_claimants_is_outbid(self):
        """Two names, one face, and the loser is not re-matched.

        ``Near.top`` sits on the face and ``Far.top`` a clear distance
        away, so both clear the gates and pass two hands the face to
        the closer. The loser is the category with the design question
        attached — see ``diagnose``'s docstring.
        """
        verdicts = _classify(
            {'Near.top': _plane(0.0, 0.0, 0.0), 'Far.top': _plane(0.0, 0.0, 2.0)},
            [_plane(0.0, 0.0, 0.0)],
        )
        assert 'Near.top' not in verdicts        # it bound
        assert verdicts['Far.top'].category == 'outbid'

    def test_an_outbid_name_with_a_free_face_of_its_own_is_recoverable(self):
        """The upper bound the measurement reports, in miniature.

        Two names prefer the same face and the closer one keeps it. The
        question ``recoverable`` answers is what the loser would do if
        pass two let it try again, and the only thing that changes
        between the two halves below is whether the unclaimed face is
        within reach.
        """
        names = {'Near.top': _plane(0.0, 0.0, 0.0),
                 'Far.top': _plane(0.0, 0.0, 1.5)}

        verdicts = _classify(names, [_plane(0.0), _plane(0.0, 0.0, 100.0)])
        assert verdicts['Far.top'].category == 'outbid'
        assert verdicts['Far.top'].recoverable is False, (
            'the only unclaimed face is 100 mm away — past ABS_THRESHOLD')

        verdicts = _classify(names, [_plane(0.0), _plane(0.0, 0.0, 4.0)])
        assert verdicts['Far.top'].category == 'outbid', (
            'the contested face is still its best — 2.5 against 4.5')
        assert verdicts['Far.top'].recoverable is True


class TestWhatTheClassifierDoesNotReport:
    @pytest.mark.parametrize('kind', ['unknown', 'nonexistent'])
    def test_a_name_that_never_reached_the_matcher_is_absent(self, kind):
        """Those names carry their own reason; repeating it here would
        put two accounts of the same fact in the audit's output."""
        verdicts = _classify({'Cut1.bottom': {'kind': kind, 'reason': 'why'}},
                             [_plane(0.0)])
        assert verdicts == {}

    def test_a_name_that_bound_is_absent(self):
        verdicts = _classify({'Boss1.top': _plane(0.0)}, [_plane(0.0)])
        assert verdicts == {}

    def test_every_verdict_uses_a_declared_category(self):
        """``CATEGORIES`` is what the audit and the docs iterate.

        ``unexplained`` is deliberately not in it: it marks a name the
        gates say should have bound, so if one ever appears it is a bug
        in pass two rather than a category to rank.
        """
        verdicts = _classify(
            {'Lonely.lateral': {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
                                'axis': (0.0, 0.0, 1.0), 'radius': 5.0},
             'Far.top': _plane(0.0, 0.0, 500.0),
             'A.top': _plane(0.0), 'B.top': _plane(0.0)},
            [_plane(0.0), _plane(0.0, 0.1)],
        )
        assert verdicts
        assert all(v.category in CATEGORIES for v in verdicts.values())
