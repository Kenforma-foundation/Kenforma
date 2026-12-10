"""
tests/test_drawing_production_open_crossing.py
==============================================
#3487 N2 — pin production ``_open_segments_cross`` directly.

Main's S1 claim in ``tests/test_drawing_view_break_crop.py`` pins the
test helper ``_segments_properly_intersect``, not this production
strict-open predicate. This file imports the production function and
asserts explicit booleans, including shallow crossings, then exercises
``_point_on_or_in_ring(..., from_point=)`` on concrete U-slot geometry.

Expected values are authored independent facts (an X meets at an
interior point; a T-touch shares an endpoint). They are not the test
helper, and they are not the production predicate compared with itself.
No OCC. No production edits.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import pytest

from kenforma.drawing import __all__ as drawing_all
from kenforma.drawing.view import __all__ as drawing_view_all
from kenforma.drawing.view import break_crop as break_crop_mod
from kenforma.drawing.view.break_crop import (
    _ORIENT_EPS,
    _open_segments_cross,
    _point_on_or_in_ring,
)

# Proper X: (0,0)–(2,2) meets (0,2)–(2,0) at the interior point (1,1).
_X_A1 = (0.0, 0.0)
_X_A2 = (2.0, 2.0)
_X_B1 = (0.0, 2.0)
_X_B2 = (2.0, 0.0)

# Documented shallow crossing. Direction (10, -1) vs (10, 0):
# atan2(1, 10) ≈ 5.710593137° from parallel; |cos| = 10/√101 ≈ 0.995.
_SHALLOW_A1 = (0.0, 0.0)
_SHALLOW_A2 = (10.0, 0.0)
_SHALLOW_B1 = (0.0, 0.5)
_SHALLOW_B2 = (10.0, -0.5)
_SHALLOW_HEIGHT = 0.5

# Still shallower, but orientation 10·h = 1e-8 is 1e4 above 1e-12.
_STILL_SHALLOW_H = 1e-9

# U opening right: 5 mm left web, slot to the right of x=55, far
# verticals at x=80. Bottom arm y=0..10, top arm y=30..40.
_U_RING = [
    (50.0, 0.0), (80.0, 0.0), (80.0, 10.0),
    (55.0, 10.0), (55.0, 30.0), (80.0, 30.0),
    (80.0, 40.0), (50.0, 40.0), (50.0, 0.0),
]
_U_LEFT = (50.0, 20.0)          # on the outer left web
_U_WEB = (52.0, 20.0)           # interior of the original left web
_U_ALONG = (50.0, 25.0)         # same start edge, boundary touch
_U_OTHER = (70.0, 5.0)          # interior of the bottom arm
_U_TOP_OTHER = (70.0, 35.0)     # interior of the top arm
_U_SLOT_AIR = (56.0, 20.0)      # in the opening, not material


class SegCase(NamedTuple):
    a1: tuple[float, float]
    a2: tuple[float, float]
    b1: tuple[float, float]
    b2: tuple[float, float]
    expected: bool
    label: str


def _map_pt(point, dx, dy, scale):
    return (dx + scale * point[0], dy + scale * point[1])


def _map_ring(ring, dx=0.0, dy=0.0, scale=1.0):
    return [_map_pt(p, dx, dy, scale) for p in ring]


def _close_ring(ring, mode):
    opened = list(ring)
    if len(opened) >= 2 and opened[0] == opened[-1]:
        opened = opened[:-1]
    if mode == 'open':
        return opened
    closed = opened + [opened[0]]
    if mode == 'closed_twice':
        return closed + [opened[0]]
    return closed


def _oriented(ring, reverse):
    return list(reversed(ring)) if reverse else list(ring)


def _u_ring(mode='closed', *, reverse=False, dx=0.0, dy=0.0, scale=1.0):
    return _map_ring(
        _oriented(_close_ring(_U_RING, mode), reverse), dx, dy, scale)


def _cross(fn, case: SegCase) -> bool:
    return fn(case.a1, case.a2, case.b1, case.b2)


def _dir_cosabs(a1, a2, b1, b2) -> float:
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    na = math.hypot(ax, ay)
    nb = math.hypot(bx, by)
    if na == 0.0 or nb == 0.0:
        return 0.0
    return abs(ax * bx + ay * by) / (na * nb)


def _skip_near_parallel(a1, a2, b1, b2) -> bool:
    """Isolated mutant: the old |cos| > 0.95 filter, then production."""
    if _dir_cosabs(a1, a2, b1, b2) > 0.95:
        return False
    return _open_segments_cross(a1, a2, b1, b2)


def _constant_false(a1, a2, b1, b2) -> bool:
    return False


def _constant_true(a1, a2, b1, b2) -> bool:
    return True


def _assert_cases(fn, cases):
    for case in cases:
        assert _cross(fn, case) is case.expected, case.label


# ── Authored expected tables ──────────────────────────────────────────────────
# Each expected boolean is an independent geometric fact, written here,
# not computed from the production predicate or the test helper.

_PROPER_X = SegCase(
    _X_A1, _X_A2, _X_B1, _X_B2, True,
    'proper X meets at interior (1, 1)',
)

_PROPER_X_PERMUTATIONS = (
    _PROPER_X,
    SegCase(_X_A2, _X_A1, _X_B1, _X_B2, True, 'X, A endpoints reversed'),
    SegCase(_X_A1, _X_A2, _X_B2, _X_B1, True, 'X, B endpoints reversed'),
    SegCase(_X_A2, _X_A1, _X_B2, _X_B1, True, 'X, both endpoints reversed'),
    SegCase(_X_B1, _X_B2, _X_A1, _X_A2, True, 'X, segments exchanged'),
    SegCase(_X_B2, _X_B1, _X_A2, _X_A1, True, 'X, exchanged and reversed'),
)

_SHALLOW = SegCase(
    _SHALLOW_A1, _SHALLOW_A2, _SHALLOW_B1, _SHALLOW_B2, True,
    'shallow crossing height 0.5 meets at (5, 0)',
)

_STILL_SHALLOW = SegCase(
    _SHALLOW_A1, _SHALLOW_A2,
    (0.0, _STILL_SHALLOW_H), (10.0, -_STILL_SHALLOW_H),
    True,
    'still-shallower height 1e-9 meets at (5, 0)',
)

_NON_CROSSING = (
    SegCase(
        (0.0, 0.0), (1.0, 0.0), (2.0, 2.0), (3.0, 3.0), False,
        'disjoint segments',
    ),
    SegCase(
        (0.0, 0.0), (2.0, 0.0), (0.0, 1.0), (2.0, 1.0), False,
        'parallel offset, no overlap of interiors',
    ),
    SegCase(
        (0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (1.0, 1.0), False,
        'endpoint-only T-touch at (1, 0)',
    ),
    SegCase(
        (0.0, 0.0), (2.0, 0.0), (1.0, 1.0), (1.0, 0.0), False,
        'T-touch from above, dest on the base',
    ),
    SegCase(
        (0.0, 0.0), (2.0, 2.0), (0.0, 0.0), (2.0, 0.0), False,
        'shared endpoint (0, 0)',
    ),
    SegCase(
        (0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (3.0, 0.0), False,
        'collinear overlap',
    ),
    SegCase(
        (0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 0.0), False,
        'collinear disjoint',
    ),
    SegCase(
        _SHALLOW_A1, _SHALLOW_A2, (0.0, 0.5), (10.0, 0.5), False,
        'nearby non-crossing: parallel offset at height 0.5',
    ),
    SegCase(
        _SHALLOW_A1, _SHALLOW_A2, (0.0, 0.5), (10.0, 0.01), False,
        'nearby non-crossing: both ends stay above the axis',
    ),
    SegCase(
        _SHALLOW_A1, _SHALLOW_A2,
        (0.0, _STILL_SHALLOW_H), (10.0, 2.0 * _STILL_SHALLOW_H), False,
        'nearby non-crossing at still-shallower height, same side',
    ),
)

_ZERO_LENGTH = (
    SegCase(
        (5.0, 5.0), (5.0, 5.0), (0.0, 0.0), (10.0, 10.0), False,
        'zero-length A on a live B',
    ),
    SegCase(
        (0.0, 0.0), (2.0, 2.0), (1.0, 1.0), (1.0, 1.0), False,
        'zero-length B on a live A',
    ),
    SegCase(
        (0.0, 0.0), (0.0, 0.0), (1.0, 1.0), (1.0, 1.0), False,
        'both segments zero-length',
    ),
    SegCase(
        (1.0, 0.0), (1.0, 0.0), (0.0, 0.0), (2.0, 0.0), False,
        'zero-length A sitting on B',
    ),
)

_CROSSING_CASES = _PROPER_X_PERMUTATIONS + (_SHALLOW, _STILL_SHALLOW)
_FALSE_CASES = _NON_CROSSING + _ZERO_LENGTH


# ── Import / privacy ──────────────────────────────────────────────────────────

class TestImportsTheProductionPredicate:
    """The suite binds the production function, not a copied helper."""

    def test_imported_symbol_is_the_module_function(self):
        assert _open_segments_cross is break_crop_mod._open_segments_cross
        assert _point_on_or_in_ring is break_crop_mod._point_on_or_in_ring
        assert _ORIENT_EPS is break_crop_mod._ORIENT_EPS
        assert _ORIENT_EPS == 1e-12

    def test_predicate_is_not_a_public_export(self):
        assert '_open_segments_cross' not in drawing_all
        assert '_open_segments_cross' not in drawing_view_all
        assert '_point_on_or_in_ring' not in drawing_all
        assert '_point_on_or_in_ring' not in drawing_view_all


# ── Acceptance 1: proper X, permutations, strict-open non-crossings ───────────

class TestProperCrossingContract:
    """A genuine interior X is True; endpoint reverse and exchange stay True."""

    def test_interior_x_meets_at_one_one(self):
        # Independent: midpoint of both chords is (1, 1), strictly interior.
        mid_a = ((_X_A1[0] + _X_A2[0]) * 0.5, (_X_A1[1] + _X_A2[1]) * 0.5)
        mid_b = ((_X_B1[0] + _X_B2[0]) * 0.5, (_X_B1[1] + _X_B2[1]) * 0.5)
        assert mid_a == (1.0, 1.0)
        assert mid_b == (1.0, 1.0)
        assert _open_segments_cross(_X_A1, _X_A2, _X_B1, _X_B2) is True

    @pytest.mark.parametrize('case', _PROPER_X_PERMUTATIONS, ids=lambda c: c.label)
    def test_reversed_and_exchanged_stay_true(self, case):
        assert case.expected is True
        assert _cross(_open_segments_cross, case) is True


class TestStrictOpenNonCrossing:
    """Touch, overlap, and miss are False under the current strict-open contract."""

    @pytest.mark.parametrize('case', _NON_CROSSING, ids=lambda c: c.label)
    def test_disjoint_parallel_touch_and_overlap_are_false(self, case):
        assert case.expected is False
        assert _cross(_open_segments_cross, case) is False

    def test_t_touch_shares_an_endpoint_not_an_interior(self):
        a1, a2 = (0.0, 0.0), (2.0, 0.0)
        b1, b2 = (1.0, 0.0), (1.0, 1.0)
        # Independent: B starts at the midpoint of A, so the only hit
        # is an endpoint of B sitting on A.
        assert b1 == ((a1[0] + a2[0]) * 0.5, a1[1])
        assert b1[1] == a1[1] == a2[1]
        assert _open_segments_cross(a1, a2, b1, b2) is False


# ── Acceptance 2: shallow crossing and a still-shallower control ──────────────

class TestShallowCrossing:
    """Near-parallel chords that actually cross stay True; nearby misses stay False."""

    def test_documented_shallow_fixture_is_true(self):
        # Independent: y=0.5 − t meets y=0 at t=0.5, x=5, interior to both.
        t = _SHALLOW_HEIGHT / (_SHALLOW_HEIGHT - (-_SHALLOW_HEIGHT))
        assert t == pytest.approx(0.5)
        x = (1.0 - t) * _SHALLOW_A1[0] + t * _SHALLOW_A2[0]
        assert x == pytest.approx(5.0)
        assert 0.0 < t < 1.0
        assert _dir_cosabs(
            _SHALLOW_A1, _SHALLOW_A2, _SHALLOW_B1, _SHALLOW_B2,
        ) == pytest.approx(10.0 / math.hypot(10.0, 1.0))
        assert _open_segments_cross(
            _SHALLOW_A1, _SHALLOW_A2, _SHALLOW_B1, _SHALLOW_B2,
        ) is True

    def test_still_shallower_above_predicate_precision_is_true(self):
        # Independent numeric floor: |orient| = length · height = 1e-8.
        orient_mag = 10.0 * _STILL_SHALLOW_H
        assert orient_mag == pytest.approx(1e-8)
        assert orient_mag > _ORIENT_EPS
        assert _open_segments_cross(
            _SHALLOW_A1, _SHALLOW_A2,
            (0.0, _STILL_SHALLOW_H), (10.0, -_STILL_SHALLOW_H),
        ) is True

    def test_nearby_same_side_control_is_false(self):
        assert _open_segments_cross(
            _SHALLOW_A1, _SHALLOW_A2,
            (0.0, _STILL_SHALLOW_H), (10.0, 2.0 * _STILL_SHALLOW_H),
        ) is False
        assert _open_segments_cross(
            _SHALLOW_A1, _SHALLOW_A2, (0.0, 0.5), (10.0, 0.5),
        ) is False
        assert _open_segments_cross(
            _SHALLOW_A1, _SHALLOW_A2, (0.0, 0.5), (10.0, 0.01),
        ) is False


# ── Acceptance 3: zero-length, reverse order, translate, scale ────────────────

class TestZeroLengthAndRigidCopies:
    """Degenerate segments are False; finite rigid copies keep the authored boolean."""

    @pytest.mark.parametrize('case', _ZERO_LENGTH, ids=lambda c: c.label)
    def test_zero_length_is_false(self, case):
        assert case.expected is False
        assert _cross(_open_segments_cross, case) is False

    @pytest.mark.parametrize(
        'dx, dy, scale',
        [
            (0.0, 0.0, 1.0),
            (100.0, -50.0, 2.0),
            (1.0e3, 200.0, 0.5),
        ],
    )
    def test_translated_scaled_x_stays_true(self, dx, dy, scale):
        a1 = _map_pt(_X_A1, dx, dy, scale)
        a2 = _map_pt(_X_A2, dx, dy, scale)
        b1 = _map_pt(_X_B1, dx, dy, scale)
        b2 = _map_pt(_X_B2, dx, dy, scale)
        # Independent: the image of (1, 1) is still the midpoint of both.
        mid = _map_pt((1.0, 1.0), dx, dy, scale)
        assert (
            (a1[0] + a2[0]) * 0.5, (a1[1] + a2[1]) * 0.5,
        ) == pytest.approx(mid)
        assert (
            (b1[0] + b2[0]) * 0.5, (b1[1] + b2[1]) * 0.5,
        ) == pytest.approx(mid)
        assert _open_segments_cross(a1, a2, b1, b2) is True
        assert _open_segments_cross(a2, a1, b2, b1) is True
        assert _open_segments_cross(b1, b2, a1, a2) is True

    @pytest.mark.parametrize(
        'dx, dy, scale',
        [
            (0.0, 0.0, 1.0),
            (100.0, -50.0, 2.0),
            (1.0e3, 200.0, 0.5),
        ],
    )
    def test_translated_scaled_t_touch_stays_false(self, dx, dy, scale):
        a1 = _map_pt((0.0, 0.0), dx, dy, scale)
        a2 = _map_pt((2.0, 0.0), dx, dy, scale)
        b1 = _map_pt((1.0, 0.0), dx, dy, scale)
        b2 = _map_pt((1.0, 1.0), dx, dy, scale)
        assert _open_segments_cross(a1, a2, b1, b2) is False

    def test_translated_scaled_shallow_stays_true(self):
        dx, dy, scale = 40.0, -15.0, 3.0
        a1 = _map_pt(_SHALLOW_A1, dx, dy, scale)
        a2 = _map_pt(_SHALLOW_A2, dx, dy, scale)
        b1 = _map_pt(_SHALLOW_B1, dx, dy, scale)
        b2 = _map_pt(_SHALLOW_B2, dx, dy, scale)
        hit = _map_pt((5.0, 0.0), dx, dy, scale)
        t = 0.5
        ax = (1.0 - t) * a1[0] + t * a2[0]
        ay = (1.0 - t) * a1[1] + t * a2[1]
        bx = (1.0 - t) * b1[0] + t * b2[0]
        by = (1.0 - t) * b1[1] + t * b2[1]
        assert (ax, ay) == pytest.approx(hit)
        assert (bx, by) == pytest.approx(hit)
        assert _open_segments_cross(a1, a2, b1, b2) is True


# ── Acceptance 4: U-slot / from_point consumer ────────────────────────────────

class TestUSlotFromPointConsumer:
    """A jump into the other leg is refused; motion in the original leg is not."""

    def test_other_leg_is_inside_the_ring_without_from_point(self):
        # Independent: (70, 5) sits in the bottom arm 50≤x≤80, 0≤y≤10.
        assert 50.0 < _U_OTHER[0] < 80.0
        assert 0.0 < _U_OTHER[1] < 10.0
        assert _point_on_or_in_ring(_U_RING, _U_OTHER) is True
        assert _point_on_or_in_ring(_U_RING, _U_TOP_OTHER) is True
        assert _point_on_or_in_ring(_U_RING, _U_WEB) is True
        assert _point_on_or_in_ring(_U_RING, _U_SLOT_AIR) is False

    def test_path_to_other_leg_has_an_interior_ring_crossing(self):
        # Line (50,20)→(70,5): x=50+20t, y=20-15t. Inner edge y=10,
        # x in [55, 80] at t=2/3 → x=190/3 ≈ 63.33, interior on both.
        t = (20.0 - 10.0) / 15.0
        assert t == pytest.approx(2.0 / 3.0)
        x = 50.0 + 20.0 * t
        assert x == pytest.approx(190.0 / 3.0)
        assert 55.0 < x < 80.0
        assert 0.0 < t < 1.0
        assert _point_on_or_in_ring(
            _U_RING, _U_OTHER, from_point=_U_LEFT,
        ) is False
        assert _point_on_or_in_ring(
            _U_RING, _U_TOP_OTHER, from_point=_U_LEFT,
        ) is False

    def test_motion_inside_the_original_leg_is_accepted(self):
        # Independent: (52, 20) is in the 5 mm left web; the short
        # horizontal does not meet the inner wall x=55.
        assert 50.0 < _U_WEB[0] < 55.0
        assert _U_WEB[1] == _U_LEFT[1]
        assert _point_on_or_in_ring(
            _U_RING, _U_WEB, from_point=_U_LEFT,
        ) is True

    def test_shared_start_boundary_touch_is_accepted(self):
        # Dest on the start vertex, and dest further along the same
        # outer edge: collinear with that edge, so not a proper cross.
        assert _point_on_or_in_ring(
            _U_RING, _U_LEFT, from_point=_U_LEFT,
        ) is True
        assert _U_ALONG[0] == _U_LEFT[0]
        assert _point_on_or_in_ring(
            _U_RING, _U_ALONG, from_point=_U_LEFT,
        ) is True

    def test_slot_air_stays_outside(self):
        assert _point_on_or_in_ring(_U_RING, _U_SLOT_AIR) is False
        assert _point_on_or_in_ring(
            _U_RING, _U_SLOT_AIR, from_point=_U_LEFT,
        ) is False

    @pytest.mark.parametrize('mode', ['open', 'closed', 'closed_twice'])
    @pytest.mark.parametrize('reverse', [False, True])
    @pytest.mark.parametrize(
        'dx, dy, scale',
        [(0.0, 0.0, 1.0), (100.0, 50.0, 2.0)],
    )
    def test_winding_close_translate_scale(self, mode, reverse, dx, dy, scale):
        ring = _u_ring(mode, reverse=reverse, dx=dx, dy=dy, scale=scale)
        left = _map_pt(_U_LEFT, dx, dy, scale)
        web = _map_pt(_U_WEB, dx, dy, scale)
        along = _map_pt(_U_ALONG, dx, dy, scale)
        other = _map_pt(_U_OTHER, dx, dy, scale)
        assert _point_on_or_in_ring(ring, other) is True
        assert _point_on_or_in_ring(ring, other, from_point=left) is False
        assert _point_on_or_in_ring(ring, web, from_point=left) is True
        assert _point_on_or_in_ring(ring, along, from_point=left) is True
        assert _point_on_or_in_ring(ring, left, from_point=left) is True


# ── Acceptance 5: mutant sensitivity ──────────────────────────────────────────

class TestMutantSensitivity:
    """Isolated mutants disagree with the authored tables; production does not."""

    def test_production_matches_authored_tables(self):
        _assert_cases(_open_segments_cross, _CROSSING_CASES)
        _assert_cases(_open_segments_cross, _FALSE_CASES)

    def test_constant_false_fails_crossing_cases(self):
        with pytest.raises(AssertionError):
            _assert_cases(_constant_false, _CROSSING_CASES)

    def test_constant_true_fails_touch_and_disjoint_cases(self):
        with pytest.raises(AssertionError):
            _assert_cases(_constant_true, _FALSE_CASES)

    def test_near_parallel_skip_fails_shallow_crossings(self):
        assert _dir_cosabs(
            _SHALLOW_A1, _SHALLOW_A2, _SHALLOW_B1, _SHALLOW_B2,
        ) > 0.95
        assert _dir_cosabs(
            _SHALLOW_A1, _SHALLOW_A2,
            (0.0, _STILL_SHALLOW_H), (10.0, -_STILL_SHALLOW_H),
        ) > 0.95
        with pytest.raises(AssertionError):
            _assert_cases(_skip_near_parallel, (_SHALLOW, _STILL_SHALLOW))
        # A fat X is not near-parallel; the mutant still reports True,
        # so this is not a claim that every crossing dies under it.
        assert _dir_cosabs(_X_A1, _X_A2, _X_B1, _X_B2) < 0.95
        assert _skip_near_parallel(_X_A1, _X_A2, _X_B1, _X_B2) is True

    def test_constant_false_mutant_lets_the_other_leg_through(self, monkeypatch):
        expected_refused = False
        assert _point_on_or_in_ring(
            _U_RING, _U_OTHER, from_point=_U_LEFT,
        ) is expected_refused
        monkeypatch.setattr(
            break_crop_mod, '_open_segments_cross', _constant_false)
        got = _point_on_or_in_ring(
            _U_RING, _U_OTHER, from_point=_U_LEFT)
        assert got is not expected_refused
        assert got is True

    def test_constant_true_mutant_refuses_motion_in_the_original_leg(
            self, monkeypatch):
        expected_accepted = True
        assert _point_on_or_in_ring(
            _U_RING, _U_WEB, from_point=_U_LEFT,
        ) is expected_accepted
        monkeypatch.setattr(
            break_crop_mod, '_open_segments_cross', _constant_true)
        got = _point_on_or_in_ring(
            _U_RING, _U_WEB, from_point=_U_LEFT)
        assert got is not expected_accepted
        assert got is False
