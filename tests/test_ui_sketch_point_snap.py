"""
Point-snap cue: endpoint / midpoint / centre glyph next to the cursor.

No Qt. The window half is ``tests/test_ui_sketch_point_snap_display.py``.
Dots, S / Ctrl, and View ▸ Sketch on Plane ▸ Snap already ship
(#2928 / #2947). This file pins the missing overlay cue.
"""

from __future__ import annotations

from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine
from kenforma.ui.sketch_entity_feedback import (
    DOT_CENTRE, DOT_ENDPOINT, DOT_MIDPOINT, DOT_POINT,
    SNAP_INDICATOR_OFFSET_PX, SNAP_INDICATOR_PX,
    EntityHover, FeedbackDot, entity_hover_at, feedback_dots,
    snap_indicator_anchor, snap_indicator_kind,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_constraint import overlay_entities
from kenforma.ui.sketch_snap import (
    KIND_ENDPOINT, KIND_INTERSECTION, KIND_ON_CURVE,
    SNAP_OFF_STATUS, SKETCH_SNAP_SETTING,
    SnapTarget, snap_hover, snap_target_from_dot,
)


SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(20.0 * mm, 15.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    A1 = sk.arc(O, 8.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

PX = 1000.0


def _entities():
    placed = place_on_standard('xy')
    got = overlay_entities(SOURCE, placed)
    assert not hasattr(got, 'message')
    return got


def _named(entities, cls, name):
    return next(
        item for item in entities
        if isinstance(item, cls) and item.name == name)


def _hover(uv, entities):
    return entity_hover_at(uv, entities, px_per_m=PX)


class TestSnapIndicatorKind:

    def setup_method(self):
        self.entities = _entities()

    def test_endpoint_is_the_point_glyph(self):
        line = _named(self.entities, OverlayLine, 'L1')
        end = next(d for d in feedback_dots(line) if d.kind == DOT_ENDPOINT)
        hover = snap_hover(snap_target_from_dot(end, line))
        assert hover is not None
        assert hover.dot.kind == DOT_ENDPOINT
        assert snap_indicator_kind(hover) == 'point'

    def test_midpoint_keeps_its_own_glyph(self):
        line = _named(self.entities, OverlayLine, 'L1')
        mid = feedback_dots(line)[2]
        assert mid.kind == DOT_MIDPOINT
        hover = _hover(mid.uv, self.entities)
        assert hover is not None
        assert hover.dot.kind == DOT_MIDPOINT
        assert snap_indicator_kind(hover) == 'midpoint'

    def test_circle_centre_is_the_centre_glyph(self):
        circle = _named(self.entities, OverlayCircle, 'C1')
        centre = next(d for d in feedback_dots(circle) if d.kind == DOT_CENTRE)
        hover = snap_hover(snap_target_from_dot(centre, circle))
        assert hover is not None
        assert hover.dot.kind == DOT_CENTRE
        assert snap_indicator_kind(hover) == 'centre'

    def test_curve_hover_is_not_a_snap_cue(self):
        line = _named(self.entities, OverlayLine, 'L1')
        # 10 mm from the start, 20 mm from the mid — outside both 6 px marks.
        hover = _hover(
            ((line.start_uv[0] + line.end_uv[0]) * 0.25, line.start_uv[1]),
            self.entities,
        )
        assert hover is not None
        assert hover.entity.name == 'L1'
        assert hover.dot is None
        assert snap_indicator_kind(hover) == ''
        body = EntityHover(entity=line, badge='line', kind='line', dot=None)
        assert snap_indicator_kind(body) == ''
        assert snap_indicator_kind(None) == ''

    def test_standalone_point_and_origin_share_the_point_glyph(self):
        hover = EntityHover(
            entity=object(),
            badge='point',
            kind=DOT_POINT,
            dot=FeedbackDot(DOT_POINT, (0.0, 0.0), 'origin', 'origin'),
        )
        assert snap_indicator_kind(hover) == 'point'


    def test_a_snap_target_lock_uses_its_kind(self):
        lock = SnapTarget(kind=KIND_ENDPOINT, uv=(0.0, 0.0))
        assert snap_indicator_kind(lock) == 'point'

    def test_intersection_is_the_x_glyph(self):
        lock = SnapTarget(kind=KIND_INTERSECTION, uv=(0.0, 0.0))
        assert snap_indicator_kind(lock) == 'intersection'
        hover = snap_hover(lock)
        assert snap_indicator_kind(hover) == 'intersection'

    def test_on_curve_is_the_on_curve_glyph(self):
        lock = SnapTarget(kind=KIND_ON_CURVE, uv=(0.0, 0.0))
        assert snap_indicator_kind(lock) == 'on_curve'
        hover = snap_hover(lock)
        assert snap_indicator_kind(hover) == 'on_curve'


class TestPublicStrings:

    def test_settings_key_and_off_status_are_the_literals(self):
        assert SKETCH_SNAP_SETTING == 'sketchSnap'
        assert SNAP_OFF_STATUS == 'Snap off (S)'


class TestSnapIndicatorAnchor:

    def test_offset_is_lower_right_of_the_mark(self):
        assert SNAP_INDICATOR_OFFSET_PX == (14, 8)
        assert SNAP_INDICATOR_PX == 10
        assert snap_indicator_anchor((100, 40)) == (114, 48)
        assert snap_indicator_anchor(None) is None
        assert snap_indicator_anchor((1,)) is None
