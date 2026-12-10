"""
Box-select rules — cloud tier, no Qt.

``kenforma.ui.box_select`` is the policy half: window vs crossing, what
a projected AABB or a face extent has to do to count, and the shader-UV
projection that puts a world point in widget pixels. The widget half
(which button, the rubber-band, what the window does with the hit) is
``tests/test_ui_box_select_wiring.py``.

Decisions pinned here, each its own test:

* **Right-to-left is crossing**, left-to-right is window. NX / SolidWorks.
* **Assemblies select instances** (AABB) unless the filter bar
  says otherwise. **Auto** (#533) selects that instance's faces
  when exactly one is already selected. **Faces** selects named
  faces of every instance, without first selecting one.
  **Instances** stays instance-grab. **Part runs select faces.**
* A face **with extent** uses the same window/crossing test as an
  instance. A face we could not bound is still a point.
* Projection inverts ``camera_ray``'s UV, including the Qt/GL flip.
* **Hidden** instances (no part / ``visible`` False / alpha ≤ 0)
  and **inactive** faces (suppressed) are not targets.
* **Occluded** targets — screen AABB fully inside a closer same-kind
  AABB, depths not overlapping — are dropped when no pick-buffer
  is supplied. A peek that sticks out stays. A depth overlap stays.
* **Pick-buffer** (``PickVisible``) replaces that AABB test:
  only instances / faces that wrote a pixel stay. A covered peek
  drops; a hole keeps the part behind.
"""

from __future__ import annotations

import math

import pytest

from kenforma.gpu.face_pick import camera_ray
from kenforma.ui.box_select import (
    BoxHit, EdgeTarget, FaceTarget, InstanceTarget, PickVisible,
    aabb_depth_range, aabb_inside_rect, aabb_intersects_rect, aabb_matches,
    camera_depth, drop_invisible, drop_occluded, entirely_discarded,
    face_aabb_si, face_is_drawn, face_targets, hits, instance_is_drawn,
    instance_targets, is_crossing, lasso_device_mask, lasso_device_pixels,
    normalize_rect,
    occludes, point_in_polygon, point_in_rect, project_aabb, project_point,
    normalize_filter, selects_edges, selects_faces, widget_rect_to_gl,
    world_aabb, world_point,
    FILTER_AUTO, FILTER_EDGES, FILTER_FACES, FILTER_INSTANCES,
)


# A camera looking down −Z at the origin, widget 200×100, fov 90°.
# tan(45°) = 1, so a point at (0, 0, 0) with eye at (0, 0, 1) is
# the centre of the widget.

def _cam():
    return (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), 90.0, 200.0, 100.0


class TestWindowVersusCrossing:

    def test_left_to_right_is_a_window(self):
        assert is_crossing(10, 40) is False

    def test_right_to_left_is_crossing(self):
        assert is_crossing(40, 10) is True

    def test_a_vertical_drag_is_still_a_window(self):
        """Y does not decide. NX keys the mode off the horizontal."""
        assert is_crossing(10, 10) is False


class TestTheRectangle:

    def test_it_normalises_either_direction(self):
        assert normalize_rect(40, 30, 10, 5) == (10, 5, 40, 30)

    def test_a_point_on_the_edge_counts(self):
        """Inclusive: a face origin sitting on the line is in."""
        assert point_in_rect(10, 5, (10, 5, 40, 30))
        assert point_in_rect(40, 30, (10, 5, 40, 30))

    def test_a_point_just_outside_does_not(self):
        assert not point_in_rect(9, 20, (10, 5, 40, 30))


class TestInstanceAabb:

    def test_window_wants_the_whole_box(self):
        box = (12, 12, 20, 20)
        rect = (10, 10, 30, 30)
        assert aabb_inside_rect(box, rect)
        assert aabb_matches(box, rect, crossing=False)

    def test_window_refuses_a_box_that_sticks_out(self):
        box = (5, 12, 20, 20)
        rect = (10, 10, 30, 30)
        assert not aabb_inside_rect(box, rect)
        assert not aabb_matches(box, rect, crossing=False)

    def test_crossing_accepts_an_overlap(self):
        box = (5, 12, 20, 20)
        rect = (10, 10, 30, 30)
        assert aabb_intersects_rect(box, rect)
        assert aabb_matches(box, rect, crossing=True)

    def test_crossing_refuses_a_disjoint_box(self):
        box = (0, 0, 4, 4)
        rect = (10, 10, 30, 30)
        assert not aabb_intersects_rect(box, rect)
        assert not aabb_matches(box, rect, crossing=False)
        assert not aabb_matches(box, rect, crossing=True)


class TestHitsOnFaces:

    def _faces(self):
        return [
            FaceTarget(None, 'Boss.top', 20, 20),
            FaceTarget(None, 'Boss.side', 80, 20),
            FaceTarget(None, 'Boss.bottom', 20, 80),
        ]

    def test_a_window_around_two_selects_those_two(self):
        hit = hits(10, 10, 90, 30, self._faces())
        assert hit.crossing is False
        assert hit.faces == ((None, 'Boss.top'), (None, 'Boss.side'))
        assert hit.instances == ()

    def test_crossing_the_same_rectangle_agrees_for_a_point(self):
        """A face we could not bound is a point. Direction cannot change it."""
        window = hits(10, 10, 90, 30, self._faces())
        crossing = hits(90, 10, 10, 30, self._faces())
        assert crossing.crossing is True
        assert crossing.faces == window.faces

    def test_a_miss_is_empty_not_an_error(self):
        hit = hits(0, 0, 5, 5, self._faces())
        assert hit.empty
        assert hit.faces == ()


class TestHitsOnFaceExtents:

    def _face(self):
        # Origin at (20, 20). Extent reaches from x=0 to x=80, so a
        # strip on the right misses the origin and still clips the face.
        return FaceTarget(None, 'Plate.top', 20, 20,
                          0, 10, 80, 30)

    def test_crossing_grabs_a_face_whose_origin_is_outside(self):
        face = self._face()
        rect = (50, 12, 70, 28)
        assert not point_in_rect(face.x, face.y, rect)
        hit = hits(70, 12, 50, 28, [face])
        assert hit.crossing is True
        assert hit.faces == ((None, 'Plate.top'),)

    def test_window_misses_when_it_does_not_contain_the_whole_extent(self):
        face = self._face()
        hit = hits(50, 12, 70, 28, [face])
        assert hit.crossing is False
        assert hit.faces == ()

    def test_window_takes_the_face_when_the_extent_fits(self):
        hit = hits(0, 0, 90, 40, [self._face()])
        assert hit.crossing is False
        assert hit.faces == ((None, 'Plate.top'),)


class TestHitsOnInstances:

    def _instances(self):
        return [
            InstanceTarget(0, 'arm', 10, 10, 30, 30),
            InstanceTarget(1, 'base', 40, 10, 80, 40),
            InstanceTarget(2, 'bolt', 5, 50, 15, 60),
        ]

    def test_window_takes_only_what_fits(self):
        hit = hits(0, 0, 90, 45, self._instances())
        assert hit.crossing is False
        assert hit.instances == ((0, 'arm'), (1, 'base'))
        assert hit.faces == ()

    def test_crossing_takes_what_it_clips(self):
        # Rectangle covers the right half of `arm` and misses `base`.
        hit = hits(20, 0, 5, 45, self._instances())
        assert hit.crossing is True
        assert hit.instances == ((0, 'arm'),)

    def test_window_of_the_same_clip_misses(self):
        hit = hits(5, 0, 20, 45, self._instances())
        assert hit.crossing is False
        assert hit.instances == ()


class TestProjection:

    def test_the_look_target_is_the_widget_centre(self):
        pos, tgt, fov, w, h = _cam()
        x, y = project_point((0.0, 0.0, 0.0), pos, tgt, fov, w, h)
        assert x == 100.0
        # camera_ray's GL y at the centre is (h-1)/2 after the flip:
        # py_gl = 50, sy = 99 - 50 = 49.
        assert y == 49.0

    def test_it_inverts_camera_ray(self):
        """A pixel that projects a point, ray-traced, aims at that point."""
        pos, tgt, fov, w, h = _cam()
        world = (0.1, -0.05, 0.0)
        sx, sy = project_point(world, pos, tgt, fov, w, h)
        # Continuous GL coords, not pick_at's pixel-centre +0.5:
        # sy = (height - 1) - py_gl, so py_gl = (height - 1) - sy.
        px = sx
        py = (h - 1.0) - sy
        origin, direction = camera_ray(px, py, int(w), int(h), pos, tgt, fov)
        # The point is 1 m along +Z in front of the eye at z=1.
        to = [world[i] - origin[i] for i in range(3)]
        length = math.sqrt(sum(v * v for v in to))
        unit = [v / length for v in to]
        assert direction[0] == pytest.approx(unit[0], abs=1e-5)
        assert direction[1] == pytest.approx(unit[1], abs=1e-5)
        assert direction[2] == pytest.approx(unit[2], abs=1e-5)

    def test_a_point_behind_the_camera_is_dropped(self):
        pos, tgt, fov, w, h = _cam()
        assert project_point((0.0, 0.0, 2.0), pos, tgt, fov, w, h) is None

    def test_an_aabb_around_the_target_covers_the_centre(self):
        pos, tgt, fov, w, h = _cam()
        box = project_aabb((-0.05, -0.05, -0.05), (0.05, 0.05, 0.05),
                           pos, tgt, fov, w, h)
        assert box is not None
        assert point_in_rect(100.0, 49.0, box)

    def test_a_camera_inside_the_aabb_fills_the_widget(self):
        pos, tgt, fov, w, h = _cam()
        box = project_aabb((-2, -2, -2), (2, 2, 2), pos, tgt, fov, w, h)
        assert box == (0.0, 0.0, w, h)


class TestTargetBuilders:

    def test_face_targets_drop_what_will_not_project(self):
        pos, tgt, fov, w, h = _cam()
        rows = [
            (None, 'front', (0.0, 0.0, 0.0)),
            (None, 'behind', (0.0, 0.0, 2.0)),
        ]
        got = face_targets(rows, pos, tgt, fov, w, h)
        assert [t.identifier for t in got] == ['front']

    def test_face_targets_carry_a_projected_extent(self):
        pos, tgt, fov, w, h = _cam()
        rows = [
            (None, 'Plate.top', (0.0, 0.0, 0.0),
             ((-0.2, -0.1, 0.0), (0.2, 0.1, 0.0))),
        ]
        got = face_targets(rows, pos, tgt, fov, w, h)
        assert len(got) == 1
        assert got[0].identifier == 'Plate.top'
        assert got[0].x_min is not None
        assert got[0].x_max > got[0].x_min
        assert point_in_rect(got[0].x, got[0].y, got[0].box)

    def test_instance_targets_drop_a_missing_bbox(self):
        pos, tgt, fov, w, h = _cam()
        rows = [
            (0, 'arm', ((-0.05, -0.05, -0.05), (0.05, 0.05, 0.05))),
            (1, 'ghost', None),
        ]
        got = instance_targets(rows, pos, tgt, fov, w, h)
        assert [t.name for t in got] == ['arm']


class TestWorldPoint:

    def test_no_transform_is_a_part_run(self):
        assert world_point((1.0, 2.0, 3.0), None) == (1.0, 2.0, 3.0)

    def test_a_translation_moves_it(self):
        T = (
            (1, 0, 0, 0.5),
            (0, 1, 0, 0.0),
            (0, 0, 1, -0.25),
            (0, 0, 0, 1),
        )
        assert world_point((1.0, 2.0, 3.0), T) == (1.5, 2.0, 2.75)

    def test_an_aabb_follows_the_same_transform(self):
        T = (
            (1, 0, 0, 0.5),
            (0, 1, 0, 0.0),
            (0, 0, 1, -0.25),
            (0, 0, 0, 1),
        )
        assert world_aabb((0, 0, 0), (1, 1, 1), T) == (
            (0.5, 0.0, -0.25), (1.5, 1.0, 0.75))


class TestFaceAabb:

    def test_a_plate_top_is_the_slab_not_the_origin(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='wide', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (-500 * mm, -200 * mm), (500 * mm, -200 * mm),
                (500 * mm, 200 * mm), (-500 * mm, 200 * mm),
            ], name='p')
            return sk

        part.extrude(outline, depth=10 * mm, name='Plate')
        box = face_aabb_si(part, 'Plate.top')
        assert box is not None
        lo, hi = box
        # Flattened onto z = depth: thin in Z, wide in X.
        assert hi[0] - lo[0] == pytest.approx(1.0, abs=1e-6)
        assert hi[1] - lo[1] == pytest.approx(0.4, abs=1e-6)
        assert hi[2] == pytest.approx(lo[2], abs=1e-6)
        # The origin sits at the centre; the box reaches past it.
        assert lo[0] < 0.0 < hi[0]


class TestBoxHit:

    def test_empty_is_the_miss(self):
        assert BoxHit().empty is True
        assert BoxHit(faces=((None, 'A'),)).empty is False


class TestSelectsFaces:
    """Auto is a count. The bar can override it."""

    def test_a_part_run_always_grabs_faces(self):
        assert selects_faces(0, 0) is True
        assert selects_faces(0, 4) is True
        assert selects_faces(0, 0, box_filter=FILTER_INSTANCES) is True

    def test_an_assembly_with_nothing_selected_grabs_instances(self):
        assert selects_faces(3, 0) is False
        assert selects_faces(3, 0, box_filter=FILTER_AUTO) is False

    def test_exactly_one_selected_instance_grabs_faces(self):
        assert selects_faces(3, 1) is True

    def test_many_selected_instances_stay_instance_grab(self):
        assert selects_faces(3, 2) is False
        assert selects_faces(3, 3) is False

    def test_faces_filter_grabs_faces_without_a_selected_instance(self):
        assert selects_faces(3, 0, box_filter=FILTER_FACES) is True
        assert selects_faces(3, 2, box_filter=FILTER_FACES) is True

    def test_instances_filter_stays_instance_grab_with_one_selected(self):
        assert selects_faces(3, 1, box_filter=FILTER_INSTANCES) is False

    def test_an_unknown_filter_is_auto(self):
        assert normalize_filter('nope') == FILTER_AUTO
        assert selects_faces(3, 1, box_filter='nope') is True
        assert selects_faces(3, 0, box_filter='nope') is False


class _DrawnInst:
    """Enough of a PartInstance for ``instance_is_drawn``."""

    def __init__(self, part='body', transparency=1.0, visible=True,
                 hidden=False, suppressed=False):
        self.part = part
        self.transparency = transparency
        self.visible = visible
        self.hidden = hidden
        self.suppressed = suppressed


class TestDrawn:

    def test_an_opaque_instance_is_drawn(self):
        assert instance_is_drawn(_DrawnInst()) is True

    def test_a_see_through_instance_is_still_drawn(self):
        """Alpha 0.3 is a casing, not a hide."""
        assert instance_is_drawn(_DrawnInst(transparency=0.3)) is True

    def test_transparency_zero_is_a_hidden_shell(self):
        assert instance_is_drawn(_DrawnInst(transparency=0.0)) is False

    def test_no_part_is_not_drawn(self):
        assert instance_is_drawn(_DrawnInst(part=None)) is False
        assert instance_is_drawn(None) is False

    def test_visible_false_is_the_hide_hook(self):
        assert instance_is_drawn(_DrawnInst(visible=False)) is False

    def test_hidden_true_is_a_product_hide(self):
        """Context-menu Hide writes ``PartInstance.hidden``."""
        assert instance_is_drawn(_DrawnInst(hidden=True)) is False

    def test_suppressed_true_is_a_product_hide(self):
        """An assembly configuration suppress is not a display hide."""
        assert instance_is_drawn(_DrawnInst(suppressed=True)) is False

    def test_a_live_plate_face_is_drawn(self):
        part = _wide_plate()
        assert face_is_drawn(part, 'Plate.top') is True

    def test_a_suppressed_feature_is_not_drawn(self):
        part = _wide_plate()
        part.suppress(part.get_feature('Plate'))
        assert face_is_drawn(part, 'Plate.top') is False
        assert part.named_faces() == []


def _wide_plate():
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='wide', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (-500 * mm, -200 * mm), (500 * mm, -200 * mm),
            (500 * mm, 200 * mm), (-500 * mm, 200 * mm),
        ], name='p')
        return sk

    part.extrude(outline, depth=10 * mm, name='Plate')
    return part


class TestOcclusion:

    def test_camera_depth_is_metres_along_forward(self):
        pos, tgt, _fov, _w, _h = _cam()
        assert camera_depth((0.0, 0.0, 0.0), pos, tgt) == pytest.approx(1.0)
        assert camera_depth((0.0, 0.0, 2.0), pos, tgt) is None

    def test_an_aabb_range_orders_near_then_far(self):
        pos, tgt, _fov, _w, _h = _cam()
        near, far = aabb_depth_range((-0.05, -0.05, -0.1),
                                     (0.05, 0.05, 0.1), pos, tgt)
        assert near < far
        assert near == pytest.approx(0.9)
        assert far == pytest.approx(1.1)

    def test_a_box_behind_another_is_occluded(self):
        front = InstanceTarget(0, 'front', 10, 10, 90, 90,
                               depth_near=0.8, depth_far=1.0)
        back = InstanceTarget(1, 'back', 20, 20, 80, 80,
                              depth_near=1.5, depth_far=1.8)
        assert occludes(front, back) is True
        assert occludes(back, front) is False
        assert [t.name for t in drop_occluded([front, back])] == ['front']

    def test_a_peek_stays(self):
        """The back box sticks out — not fully covered, so not a proof."""
        front = InstanceTarget(0, 'front', 20, 20, 60, 60,
                               depth_near=0.8, depth_far=1.0)
        peek = InstanceTarget(1, 'peek', 50, 20, 90, 60,
                              depth_near=1.5, depth_far=1.8)
        assert occludes(front, peek) is False
        assert [t.name for t in drop_occluded([front, peek])] == [
            'front', 'peek']
        hit = hits(0, 0, 100, 100, [front, peek])
        assert hit.instances == ((0, 'front'), (1, 'peek'))

    def test_a_depth_overlap_stays(self):
        front = InstanceTarget(0, 'front', 10, 10, 90, 90,
                               depth_near=0.8, depth_far=1.6)
        back = InstanceTarget(1, 'back', 20, 20, 80, 80,
                              depth_near=1.5, depth_far=1.8)
        assert occludes(front, back) is False

    def test_targets_without_depth_are_not_occluded(self):
        """Constructed the old way — no depth, no proof, both stay."""
        a = InstanceTarget(0, 'arm', 10, 10, 30, 30)
        b = InstanceTarget(1, 'base', 12, 12, 28, 28)
        assert occludes(a, b) is False
        hit = hits(0, 0, 40, 40, [a, b])
        assert hit.instances == ((0, 'arm'), (1, 'base'))

    def test_a_window_misses_the_instance_fully_behind(self):
        pos, tgt, fov, w, h = _cam()
        rows = [
            (0, 'front', ((-0.15, -0.15, 0.0), (0.15, 0.15, 0.1))),
            (1, 'back', ((-0.05, -0.05, -0.5), (0.05, 0.05, -0.4))),
        ]
        targets = instance_targets(rows, pos, tgt, fov, w, h)
        assert [t.name for t in targets] == ['front', 'back']
        hit = hits(0, 0, w, h, targets)
        assert hit.instances == ((0, 'front'),)
        assert hit.crossing is False

    def test_side_by_side_instances_both_stay(self):
        pos, tgt, fov, w, h = _cam()
        rows = [
            (0, 'left', ((-0.4, -0.1, 0.0), (-0.2, 0.1, 0.1))),
            (1, 'right', ((0.2, -0.1, 0.0), (0.4, 0.1, 0.1))),
        ]
        hit = hits(0, 0, w, h, instance_targets(rows, pos, tgt, fov, w, h))
        assert hit.instances == ((0, 'left'), (1, 'right'))

    def test_the_back_face_of_a_plate_is_occluded(self):
        """Looking down −Z, Plate.bottom sits behind Plate.top."""
        pos, tgt, fov, w, h = _cam()
        part = _wide_plate()
        from kenforma.geometry.face_frame import named_face_frame

        rows = []
        for identifier in ('Plate.top', 'Plate.bottom'):
            frame = named_face_frame(part, identifier)
            rows.append((None, identifier, frame.point,
                         face_aabb_si(part, identifier)))
        targets = face_targets(rows, pos, tgt, fov, w, h)
        names = {t.identifier for t in targets}
        assert names == {'Plate.top', 'Plate.bottom'}
        hit = hits(0, 0, w, h, targets)
        assert (None, 'Plate.top') in hit.faces
        assert (None, 'Plate.bottom') not in hit.faces


class TestPickVisible:
    """Pixel-accurate visible-only replaces AABB occlusion when supplied."""

    def test_a_covered_peek_drops(self):
        """The buffer did not see the peek, so the peek is absent.

        The bounded AABB form keeps it: the peek sticks out, so
        containment is not a proof. The buffer wins when it is read.
        """
        front = InstanceTarget(0, 'front', 20, 20, 60, 60,
                               depth_near=0.8, depth_far=1.0)
        peek = InstanceTarget(1, 'peek', 50, 20, 90, 60,
                              depth_near=1.5, depth_far=1.8)
        assert occludes(front, peek) is False
        hit = hits(0, 0, 100, 100, [front, peek],
                   visible=PickVisible(instances=frozenset({0})))
        assert hit.instances == ((0, 'front'),)

    def test_a_hole_keeps_the_part_behind(self):
        """AABB would drop a fully contained back box. The buffer saw
        it through a hole, so it stays."""
        front = InstanceTarget(0, 'front', 10, 10, 90, 90,
                               depth_near=0.8, depth_far=1.0)
        back = InstanceTarget(1, 'back', 20, 20, 80, 80,
                              depth_near=1.5, depth_far=1.8)
        assert occludes(front, back) is True
        without = hits(0, 0, 100, 100, [front, back])
        assert without.instances == ((0, 'front'),)
        hit = hits(0, 0, 100, 100, [front, back],
                   visible=PickVisible(instances=frozenset({0, 1})))
        assert hit.instances == ((0, 'front'), (1, 'back'))

    def test_an_empty_buffer_is_a_miss_not_a_fallback(self):
        front = InstanceTarget(0, 'front', 10, 10, 90, 90,
                               depth_near=0.8, depth_far=1.0)
        hit = hits(0, 0, 100, 100, [front], visible=PickVisible())
        assert hit.empty
        assert hit.instances == ()

    def test_no_buffer_still_uses_aabb_occlusion(self):
        front = InstanceTarget(0, 'front', 10, 10, 90, 90,
                               depth_near=0.8, depth_far=1.0)
        back = InstanceTarget(1, 'back', 20, 20, 80, 80,
                              depth_near=1.5, depth_far=1.8)
        hit = hits(0, 0, 100, 100, [front, back], visible=None)
        assert hit.instances == ((0, 'front'),)

    def test_only_listed_faces_stay(self):
        top = FaceTarget(None, 'Plate.top', 20, 20, 0, 10, 80, 30)
        bottom = FaceTarget(None, 'Plate.bottom', 20, 20, 0, 10, 80, 30)
        kept = drop_invisible(
            [top, bottom],
            PickVisible(faces=frozenset({(None, 'Plate.top')})))
        assert [t.identifier for t in kept] == ['Plate.top']
        hit = hits(0, 0, 90, 40, [top, bottom],
                   visible=PickVisible(faces=frozenset({(None, 'Plate.top')})))
        assert hit.faces == ((None, 'Plate.top'),)

    def test_window_versus_crossing_is_unchanged(self):
        """The buffer answers visibility, not the NX/SW test."""
        face = FaceTarget(None, 'Plate.top', 20, 20, 0, 10, 80, 30)
        visible = PickVisible(faces=frozenset({(None, 'Plate.top')}))
        window = hits(50, 12, 70, 28, [face], visible=visible)
        crossing = hits(70, 12, 50, 28, [face], visible=visible)
        assert window.faces == ()
        assert crossing.faces == ((None, 'Plate.top'),)


class TestWidgetRectToGl:
    """The rubber-band maps the way pick_at maps one pixel."""

    def test_a_pixel_matches_pick_at(self):
        # pick_at: gx = int(mx * dpr), gy = int((h - my - 1) * dpr)
        mx, my, h, dpr = 40, 10, 100.0, 2.0
        fb_w, fb_h = 400, 200
        gx = int(mx * dpr)
        gy = int((h - my - 1) * dpr)
        assert widget_rect_to_gl(mx, my, mx, my, h, dpr, fb_w, fb_h) == (
            gx, gy, 1, 1)

    def test_y_is_flipped(self):
        # Qt y=0 is the top row → high GL y.
        top = widget_rect_to_gl(0, 0, 0, 0, 100.0, 1.0, 200, 100)
        bottom = widget_rect_to_gl(0, 99, 0, 99, 100.0, 1.0, 200, 100)
        assert top == (0, 99, 1, 1)
        assert bottom == (0, 0, 1, 1)

    def test_the_corners_span_an_inclusive_rect(self):
        got = widget_rect_to_gl(10, 10, 19, 14, 100.0, 1.0, 200, 100)
        # gy for y=10 is 89; gy for y=14 is 85.
        assert got == (10, 85, 10, 5)

    def test_a_collapsed_framebuffer_is_none(self):
        assert widget_rect_to_gl(0, 0, 10, 10, 100.0, 1.0, 0, 100) is None


def _front_and_peek():
    front = InstanceTarget(0, 'front', 20, 20, 60, 60,
                           depth_near=0.8, depth_far=1.0)
    peek = InstanceTarget(1, 'peek', 50, 20, 90, 60,
                          depth_near=1.5, depth_far=1.8)
    return front, peek


class TestVisibleOnlyGesture:
    """W1, select-through, lasso, clip, and the device-pixel mask."""

    def test_window_needs_the_whole_box_and_a_pixel(self):
        front, _peek = _front_and_peek()
        visible = PickVisible(instances=frozenset({0}))
        # The screen box is 20..60. A window of 30..50 does not contain it.
        window = hits(30, 30, 50, 50, [front], visible=visible)
        assert window.faces == ()
        assert window.instances == ()
        contained = hits(0, 0, 100, 100, [front], visible=visible)
        assert contained.instances == ((0, 'front'),)

    def test_crossing_is_one_visible_pixel(self):
        front, _peek = _front_and_peek()
        visible = PickVisible(instances=frozenset({0}))
        # Right-to-left, and the box is not fully inside, but a pixel was.
        hit = hits(80, 10, 40, 70, [front], visible=visible)
        assert hit.crossing is True
        assert hit.instances == ((0, 'front'),)

    def test_select_through_keeps_the_peek(self):
        front, peek = _front_and_peek()
        visible = PickVisible(instances=frozenset({0}))
        off = hits(0, 0, 100, 100, [front, peek], visible=visible)
        on = hits(0, 0, 100, 100, [front, peek], visible=visible,
                  select_through=True)
        assert off.instances == ((0, 'front'),)
        assert (1, 'peek') in on.instances

    def test_lasso_inside_hits_and_outside_misses(self):
        body = InstanceTarget(0, 'body', 10, 10, 20, 20,
                              depth_near=1.0, depth_far=1.2)
        poly = [(0, 0), (40, 0), (40, 40), (0, 40)]
        visible = PickVisible(instances=frozenset({0}))
        # Stroke ends to the right of its start: window. The box is inside.
        hit = hits(0, 0, 40, 0, [body], visible=visible, polygon=poly)
        assert hit.instances == ((0, 'body'),)
        outside = InstanceTarget(1, 'out', 80, 80, 90, 90,
                                 depth_near=1.0, depth_far=1.2)
        miss = hits(0, 0, 40, 0, [outside],
                    visible=PickVisible(instances=frozenset({1})),
                    polygon=poly)
        assert miss.instances == ()

    def test_a_discarded_box_stays_gone_with_select_through(self):
        # Kept half-space is z <= 0. The box sits entirely at z > 0.
        gone = InstanceTarget(
            0, 'gone', 0, 0, 10, 10,
            world_min=(0.0, 0.0, 1.0), world_max=(1.0, 1.0, 2.0))
        stay = InstanceTarget(
            1, 'stay', 0, 0, 10, 10,
            world_min=(-1.0, -1.0, -1.0), world_max=(1.0, 1.0, 1.0))
        plane = (0.0, 0.0, 1.0, 0.0)
        assert entirely_discarded(gone.world_min, gone.world_max, plane)
        assert not entirely_discarded(stay.world_min, stay.world_max, plane)
        for flag in (False, True):
            hit = hits(0, 0, 20, 20, [gone, stay], select_through=flag,
                       clip_plane=plane)
            assert hit.instances == ((1, 'stay'),)

    def test_an_edge_needs_a_visible_sample(self):
        edge = EdgeTarget('arm', 'Plate.top.edge_0', 0, 0, 40, 10)
        other = EdgeTarget('arm', 'Plate.top.edge_1', 0, 0, 40, 10)
        visible = PickVisible(edges=frozenset({edge.key}))
        hit = hits(0, 0, 50, 20, [edge, other], visible=visible)
        assert hit.edges == (edge.key,)
        assert selects_edges(FILTER_EDGES) is True

    def test_edge_samples_are_about_every_two_pixels(self):
        from kenforma.ui.box_select import curve_piece_count, samples_along_segment

        chain = samples_along_segment(0, 5, 1.0, 20, 5, 1.0)
        assert len(chain) >= 11
        gaps = [math.hypot(chain[i + 1][0] - chain[i][0],
                           chain[i + 1][1] - chain[i][1])
                for i in range(len(chain) - 1)]
        assert max(gaps) == pytest.approx(2.0)
        assert curve_piece_count(100.0, 0) == 8
        assert curve_piece_count(1.5, 8) == 8
        assert curve_piece_count(4.0, 8) == 16

    def test_device_pixel_ratio_2_masks_the_polygon(self):
        # Widget square 10..14. At dpr 2 the device grid is twice as fine.
        poly = [(10, 10), (14, 10), (14, 14), (10, 14)]
        pixels = lasso_device_pixels(poly, 100.0, 2.0, 400, 200)
        assert pixels
        # A device pixel whose widget centre is inside the square stays.
        inside = [p for p in pixels if 10 <= (p[0] + 0.5) / 2 <= 14]
        assert inside
        # Nothing outside the widget square's x range.
        assert all(8 <= (px + 0.5) / 2 <= 16 for px, _py in pixels)
        assert point_in_polygon(12, 12, poly)
        assert not point_in_polygon(0, 0, poly)

    def test_lasso_mask_includes_the_top_and_bottom_rows(self):
        """A vertex on the top row and the bottom row stays inside.

        The device-pixel centre maps as ``widget_h - (py + 0.5) / dpr``.
        The old extra ``- 1`` widget pixel shifted a dpr-2 mask by two
        device pixels and dropped the top row.
        """
        widget_h = 10.0
        dpr = 2.0
        fb = 20
        poly = [(0.0, 0.0), (10.0, 0.0), (10.0, widget_h), (0.0, widget_h)]
        packed = lasso_device_mask(poly, widget_h, dpr, fb, fb)
        assert packed is not None
        gx, gy, mask = packed
        top = bottom = False
        for iy in range(mask.shape[0]):
            wy = widget_h - (gy + iy + 0.5) / dpr
            if 0.0 <= wy < 1.0:
                top = True
                assert bool(mask[iy].any())
            if widget_h - 1.0 <= wy < widget_h:
                bottom = True
                assert bool(mask[iy].any())
        assert top and bottom
        assert gx == 0


class TestEdgeGestureStatus:
    """One edge is the fillet handle. Several edges refuse the write."""

    def _win(self):
        class _Bar:
            def __init__(self):
                self.messages = []
                self.errors = []

            def show_message(self, message):
                self.messages.append(message)

            def show_error(self, message):
                self.errors.append(message)

        class _Win:
            pass

        class _Selection:
            pair = None

        win = _Win()
        win._statusbar = _Bar()
        win.selection = _Selection()
        win._selected_face_identifier = 'Plate.top'
        win._selected_edge_identifier = 'Plate.top.edge_9'
        win._multi_edge_gesture = False
        # Main's _on_face_selected checks the sketch-plane pick before
        # the identifier report. The stub has no session.
        win._sketch_plane_pick_active = lambda: False
        win._sketch_on_plane = None
        return win

    def test_one_edge_sets_the_handle_and_clears_the_face(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._win()
        KenformaMainWindow._show_edge_gesture(
            win, [('Plate', 'Plate.top.edge_0')])
        assert win._selected_edge_identifier == 'Plate.top.edge_0'
        assert win._selected_face_identifier == ''
        assert win._statusbar.messages[-1] == 'Selected 1 edge: Plate.top.edge_0'

    def test_two_edges_leave_the_handle_empty(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._win()
        KenformaMainWindow._show_edge_gesture(win, [
            ('Plate', 'Plate.top.edge_0'),
            ('Plate', 'Plate.side.edge_1'),
        ])
        assert win._selected_edge_identifier == ''
        assert win._selected_face_identifier == ''
        assert win._statusbar.messages[-1] == (
            'Selected 2 edges: Plate.top.edge_0, Plate.side.edge_1')

    def test_six_edges_use_the_plus_form(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._win()
        edges = [('Plate', f'Plate.top.edge_{i}') for i in range(6)]
        KenformaMainWindow._show_edge_gesture(win, edges)
        assert win._statusbar.messages[-1] == (
            'Selected 6 edges: Plate.top.edge_0, Plate.top.edge_1, '
            'Plate.top.edge_2, Plate.top.edge_3 (+2)')

    def test_fillet_after_two_edges_refuses_and_writes_nothing(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._win()
        KenformaMainWindow._show_edge_gesture(win, [
            ('Plate', 'Plate.top.edge_0'),
            ('Plate', 'Plate.side.edge_1'),
        ])
        wrote = []

        class _Editor:
            def text(self):
                return 'part = box()'

            def setText(self, text):
                wrote.append(text)

        win._editor = _Editor()
        win._mate_result = type('M', (), {'assembly': None})()
        win._rounding_selector = (
            lambda: KenformaMainWindow._rounding_selector(win))
        win._place_fillet_on_edge = (
            lambda identifier='': KenformaMainWindow._place_fillet_on_edge(
                win, identifier))
        win._place_chamfer_on_edge = (
            lambda identifier='': KenformaMainWindow._place_chamfer_on_edge(
                win, identifier))
        win._place_rounding_on_edge = (
            lambda identifier, *, kind: KenformaMainWindow._place_rounding_on_edge(
                win, identifier, kind=kind))
        KenformaMainWindow._place_fillet_from_menu(win)
        KenformaMainWindow._place_chamfer_from_menu(win)
        assert wrote == []
        assert win._statusbar.errors == [
            'Fillet and chamfer take one edge at a time. '
            'Click one edge, or box a single edge.',
            'Fillet and chamfer take one edge at a time. '
            'Click one edge, or box a single edge.',
        ]

    def _two_edge_box(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._win()
        KenformaMainWindow._show_edge_gesture(win, [
            ('Plate', 'Plate.top.edge_0'),
            ('Plate', 'Plate.side.edge_1'),
        ])
        return win

    def _bind_fillet_ask(self, win):
        """Fillet that records the ask and writes nothing."""
        from kenforma.ui.mainwindow import KenformaMainWindow

        asked = []

        def ask(identifier):
            asked.append(identifier)
            return None

        win._ask_fillet_place = ask
        win._mate_result = type('M', (), {'assembly': None})()
        win._rounding_selector = (
            lambda: KenformaMainWindow._rounding_selector(win))
        win._place_fillet_on_edge = (
            lambda identifier='': KenformaMainWindow._place_fillet_on_edge(
                win, identifier))
        win._place_rounding_on_edge = (
            lambda identifier, *, kind: KenformaMainWindow._place_rounding_on_edge(
                win, identifier, kind=kind))
        return asked

    def test_edge_click_after_two_edges_reaches_the_fillet_ask(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._two_edge_box()
        assert win._multi_edge_gesture is True
        asked = self._bind_fillet_ask(win)

        class _Mate:
            active = False

        class _Viewport:
            sketch_draw_mode = False

        class _Payload:
            instance_name = 'Plate'
            face_identifier = 'Plate.top'
            edge = 'Plate.top.edge_0'

        win._mate = _Mate()
        win._viewport = _Viewport()
        win._named_face_row = None
        win._show_faces_of = lambda _name: None
        win._select_picked_face = lambda _instance, _identifier: None
        win._selection_suffix = lambda: ''
        win._resolve_face_payload = (
            lambda payload: KenformaMainWindow._resolve_face_payload(
                win, payload))
        win._report_face_identifier = (
            lambda payload: KenformaMainWindow._report_face_identifier(
                win, payload))
        KenformaMainWindow._on_face_selected(win, _Payload())
        assert win._multi_edge_gesture is False
        assert win._selected_edge_identifier == 'Plate.top.edge_0'
        win._place_fillet_on_edge()
        assert asked == ['Plate.top.edge_0']
        assert win._statusbar.errors == []

    def _bind_face_click(self, win):
        from kenforma.ui.mainwindow import KenformaMainWindow

        class _Mate:
            active = False

        class _Viewport:
            sketch_draw_mode = False

        win._mate = _Mate()
        win._viewport = _Viewport()
        win._named_face_row = None
        win._show_faces_of = lambda _name: None
        win._select_picked_face = lambda _instance, _identifier: None
        win._selection_suffix = lambda: ''
        win._resolve_face_payload = (
            lambda payload: KenformaMainWindow._resolve_face_payload(
                win, payload))
        win._report_face_identifier = (
            lambda payload: KenformaMainWindow._report_face_identifier(
                win, payload))

    def test_idle_edge_click_never_calls_new_part_host_pick(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._two_edge_box()
        asked = self._bind_fillet_ask(win)
        called = []

        def spy(_payload):
            called.append(True)
            raise AssertionError('idle path must not touch host pick')

        win._on_new_part_host_pick = spy
        self._bind_face_click(win)

        class _Payload:
            instance_name = 'Plate'
            face_identifier = 'Plate.top'
            edge = 'Plate.top.edge_0'

        KenformaMainWindow._on_face_selected(win, _Payload())
        assert called == []
        assert win._multi_edge_gesture is False
        assert win._selected_edge_identifier == 'Plate.top.edge_0'
        win._place_fillet_on_edge()
        assert asked == ['Plate.top.edge_0']
        assert win._statusbar.errors == []

    def test_armed_face_click_goes_to_new_part_host_pick(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._two_edge_box()
        asked = self._bind_fillet_ask(win)
        called = []

        def spy(payload):
            called.append(payload)
            return True

        win._on_new_part_host_pick = spy
        win._new_part_picking = True
        self._bind_face_click(win)

        class _Payload:
            instance_name = 'Plate'
            face_identifier = 'Plate.top'
            edge = None

        KenformaMainWindow._on_face_selected(win, _Payload())
        assert len(called) == 1
        assert called[0].face_identifier == 'Plate.top'
        assert asked == []
        assert win._multi_edge_gesture is True
        assert win._statusbar.errors == []

    def test_face_row_after_two_edges_reaches_the_fillet_ask(self):
        from kenforma.ui.mainwindow import KenformaMainWindow

        win = self._two_edge_box()
        assert win._multi_edge_gesture is True
        asked = self._bind_fillet_ask(win)
        win._refresh_section_actions = lambda: None
        win._refresh_sketch_on_plane_actions = lambda: None
        win._highlight_face = lambda _instance, _identifier: None
        win._note_drawing_hit_changed = lambda: None
        KenformaMainWindow._highlight_selected_row(win, 'Plate.top')
        assert win._multi_edge_gesture is False
        assert win._selected_face_identifier == 'Plate.top'
        assert win._selected_edge_identifier == ''
        win._place_fillet_on_edge()
        assert asked == ['Plate.top']
        assert win._statusbar.errors == []

    def test_explicit_fillet_after_two_edges_reaches_the_ask(self):
        win = self._two_edge_box()
        assert win._multi_edge_gesture is True
        asked = self._bind_fillet_ask(win)
        win._place_fillet_on_edge('Plate.top.edge_0')
        assert asked == ['Plate.top.edge_0']
        assert win._statusbar.errors == []
        assert win._multi_edge_gesture is False
        assert win._selected_edge_identifier == 'Plate.top.edge_0'
