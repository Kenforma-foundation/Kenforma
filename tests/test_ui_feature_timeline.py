"""
tests/test_ui_feature_timeline.py
=================================
The FreeCAD / Fusion-style feature timeline, read from the Part.

No Qt. The strip is a thin shell over ``kenforma.ui.feature_timeline``;
these tests are the claim that the playhead is ``Part.rollback_index``
and that play starts at the *first* feature — not a redo of #719
``rollback_step(-1)``, which parks idle on the last feature.

The fixture is the same two-sketch slab the feature tree already uses:
profile → Boss1 → hole → Cut1.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.ui.feature_timeline import (
    FeatureTimeline,
    STATE_BUILT,
    STATE_FUTURE,
    STATE_PLAYHEAD,
    empty_timeline,
    feature_timeline,
    timeline_park,
    timeline_play_step,
    timeline_play_target,
    timeline_restart,
    timeline_scrub,
)
from kenforma.units import UnitSystem, degree, inch


def _part(name: str = 'bracket') -> Part:
    return Part(name=name, units=UnitSystem(length=inch, angle=degree),
                material=Material.aluminum())


def _slab(name: str = 'bracket') -> Part:
    part = _part(name)

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(profile, depth=0.5 * inch, name='Boss1')

    @part.sketch(part.XY_plane, name='hole')
    def hole(sk):
        centre = sk.point(1 * inch, 0.5 * inch, name='hole_centre')
        sk.circle(center=centre, radius=0.1 * inch)
        return sk
    part.cut_extrude(hole, depth=0.5 * inch, name='Cut1')
    return part


@pytest.fixture
def part():
    return _slab()


@pytest.fixture
def timeline(part):
    return feature_timeline(part)


# ── Shape of the idle strip ───────────────────────────────────────────────────

class TestTheIdleStrip:
    """No rollback bar: every feature is built, playhead is idle."""

    def test_every_feature_is_a_node_in_build_order(self, part, timeline):
        assert timeline.names() == tuple(f.name for f in part.features)
        assert [n.index for n in timeline.nodes] == list(range(len(part.features)))

    def test_idle_has_no_playhead(self, timeline):
        assert timeline.playhead is None
        assert timeline.playhead_name() is None
        assert all(n.state == STATE_BUILT for n in timeline.nodes)
        assert timeline.future_names() == ()
        assert timeline.built_names() == timeline.names()

    def test_the_part_name_is_carried(self, timeline):
        assert timeline.part_name == 'bracket'

    def test_len_is_the_feature_count(self, part, timeline):
        assert len(timeline) == len(part.features)

    def test_can_play_from_idle(self, timeline):
        assert timeline.can_play() is True
        assert timeline.can_restart() is True
        assert timeline_play_target(timeline) == 'profile'


class TestAParkedPlayhead:
    def test_nodes_before_are_built_and_after_are_future(self, part):
        part.rollback_to('Boss1', record=False)
        strip = feature_timeline(part)
        assert strip.playhead == 1
        assert strip.playhead_name() == 'Boss1'
        assert strip.node('profile').state == STATE_BUILT
        assert strip.node('Boss1').state == STATE_PLAYHEAD
        assert strip.node('hole').state == STATE_FUTURE
        assert strip.node('Cut1').state == STATE_FUTURE
        assert strip.built_names() == ('profile', 'Boss1')
        assert strip.future_names() == ('hole', 'Cut1')

    def test_a_suppressed_feature_stays_on_the_strip(self, part):
        part.get_feature('hole').suppressed = True
        strip = feature_timeline(part)
        assert strip.node('hole').suppressed is True
        assert 'hole' in strip.names()


class TestScrub:
    def test_scrub_parks_after_the_named_feature(self, timeline):
        parked = timeline_scrub(timeline, 'Boss1')
        assert parked.playhead_name() == 'Boss1'
        assert parked.node('Boss1').state == STATE_PLAYHEAD
        assert parked.node('Cut1').state == STATE_FUTURE

    def test_unknown_name_raises(self, timeline):
        with pytest.raises(KeyError):
            timeline_scrub(timeline, 'no-such-feature')

    def test_park_none_returns_to_idle(self, timeline):
        parked = timeline_scrub(timeline, 'Boss1')
        assert timeline_park(parked, None).playhead is None
        assert all(n.state == STATE_BUILT for n in timeline_park(parked, None).nodes)

    def test_park_name_matches_scrub(self, timeline):
        assert timeline_park(timeline, 'hole') == timeline_scrub(timeline, 'hole')


class TestHistoryPlayerStep:
    """Play from idle starts at the first feature — the opposite of
    #719 ``rollback_step(-1)``, which parks idle on the last."""

    def test_idle_play_starts_at_the_first_feature(self, timeline, part):
        assert part.rollback_index is None
        stepped = timeline_play_step(timeline)
        assert stepped.playhead_name() == part.features[0].name
        assert stepped.playhead_name() != part.features[-1].name
        assert stepped.node('profile').state == STATE_PLAYHEAD
        assert stepped.future_names() == ('Boss1', 'hole', 'Cut1')

    def test_play_walks_forward_then_returns_to_idle(self, timeline):
        first = timeline_play_step(timeline)
        second = timeline_play_step(first)
        third = timeline_play_step(second)
        fourth = timeline_play_step(third)
        done = timeline_play_step(fourth)
        assert [s.playhead_name() for s in (first, second, third, fourth)] == [
            'profile', 'Boss1', 'hole', 'Cut1',
        ]
        assert done.playhead is None
        assert done.future_names() == ()
        assert all(n.state == STATE_BUILT for n in done.nodes)

    def test_play_target_names_the_next_park(self, timeline):
        assert timeline_play_target(timeline) == 'profile'
        parked = timeline_scrub(timeline, 'hole')
        assert timeline_play_target(parked) == 'Cut1'
        last = timeline_scrub(timeline, 'Cut1')
        assert timeline_play_target(last) is None

    def test_empty_play_is_a_no_op(self):
        empty = feature_timeline(_part('empty'))
        assert timeline_play_step(empty) == empty
        assert empty.can_play() is False
        assert timeline_play_target(empty) is None


class TestRestart:
    def test_restart_from_idle_parks_on_the_first(self, timeline):
        restarted = timeline_restart(timeline)
        assert restarted.playhead_name() == 'profile'
        assert restarted.can_restart() is False

    def test_restart_from_the_middle_jumps_to_the_first(self, timeline):
        mid = timeline_scrub(timeline, 'Cut1')
        assert timeline_restart(mid).playhead_name() == 'profile'

    def test_empty_restart_stays_empty(self):
        empty = empty_timeline()
        assert timeline_restart(empty) == empty
        assert empty.can_restart() is False


class TestAnEmptyPart:
    def test_there_are_no_nodes(self):
        strip = feature_timeline(_part('empty'))
        assert strip.nodes == ()
        assert strip.playhead is None
        assert strip.names() == ()

    def test_none_is_empty(self):
        assert feature_timeline(None) == empty_timeline()


class TestTheTimelineType:
    def test_an_empty_timeline_has_no_part_name(self):
        assert empty_timeline() == FeatureTimeline(
            part_name='', nodes=(), playhead=None)

    def test_node_raises_for_an_unknown_feature(self, timeline):
        with pytest.raises(KeyError):
            timeline.node('no-such-feature')


class TestAStaleRollbackIndex:
    def test_an_out_of_range_index_is_idle(self, part):
        part._rollback_index = 99
        strip = feature_timeline(part)
        assert strip.playhead is None
        assert all(n.state == STATE_BUILT for n in strip.nodes)
