"""
The section view's plane — choosing it, moving it, describing it. Cloud tier.

No Qt. ``kenforma/ui/section_plane.py`` is the half of the section
gesture with no widget in it, and the half where a mistake is invisible:
a plane wrong by 1000x, or one placed where the part is not, both show
the same picture as no section at all — an uncut part — so nothing about
either would look like a bug. That is what most of this file is for.

The renderer's half is the GPU seat's (#332, ``set_clip_plane``); the
wiring and the drag are ``tests/test_ui_section_wiring.py``.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.section_plane import (
    MM_PER_METRE, OFFSET_MARGIN, ORTHOGONAL_PLANES, SectionPlane,
    bbox_centre, describe, eye_of, facing_camera, nudged, offset_span,
    plane_for_key, plane_from_frame, plane_through_point, unit,
)

#: A 100 × 60 × 20 mm plate sitting on z = 0, in metres — the shape the
#: backlog's "XY at z=0" would fail to cut.
PLATE = ((0.0, 0.0, 0.0), (0.1, 0.06, 0.02))


class FakeFrame:
    """What ``named_face_frame`` hands back, without the kernel."""

    def __init__(self, kind='plane', point=(0.0, 0.0, 0.02),
                 normal=(0.0, 0.0, 1.0), axis=None, radius=None):
        self.kind = kind
        self.point = point
        self.normal = normal
        self.axis = axis
        self.radius = radius


# ── unit ──────────────────────────────────────────────────────────────────────

def test_a_direction_comes_back_at_length_one():
    assert unit((0.0, 0.0, 3.0)) == (0.0, 0.0, 1.0)


def test_an_arbitrary_direction_is_normalised():
    n = unit((1.0, 1.0, 0.0))
    assert n[0] == pytest.approx(1.0 / math.sqrt(2.0))
    assert math.sqrt(sum(v * v for v in n)) == pytest.approx(1.0)


@pytest.mark.parametrize('bad', [
    None, (0.0, 0.0, 0.0), (1.0, 2.0), (1.0, 2.0, 3.0, 4.0),
    ('a', 'b', 'c'), (float('nan'), 0.0, 1.0), (float('inf'), 0.0, 1.0),
])
def test_what_has_no_direction_gets_none(bad):
    """None rather than a raise: a zero normal reaches here from a face
    whose frame could not be predicted, and the answer to that is a
    status line, not a traceback."""
    assert unit(bad) is None


# ── The three standard planes ─────────────────────────────────────────────────

def test_there_are_three_and_they_are_the_axes():
    assert [p.key for p in ORTHOGONAL_PLANES] == ['xy', 'xz', 'yz']
    assert [p.normal for p in ORTHOGONAL_PLANES] == [
        (0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)]


def test_a_standard_plane_cuts_through_the_middle_of_the_part():
    """The backlog wrote these down as "XY at z=0", and that is right
    for a part modelled around the origin and useless for one extruded
    upward from it: a z=0 cut through a plate on the build plate removes
    nothing, which the user reads as a broken feature."""
    plane = plane_for_key('xy', PLATE)
    assert plane.offset_m == pytest.approx(0.01)      # half of 20 mm


def test_each_standard_plane_cuts_through_its_own_middle():
    assert plane_for_key('xz', PLATE).offset_m == pytest.approx(0.03)
    assert plane_for_key('yz', PLATE).offset_m == pytest.approx(0.05)


def test_with_no_bounding_box_it_falls_back_to_the_origin():
    """A guess about where the part is would be worse than a plane the
    user can then drag."""
    assert plane_for_key('xy').offset_m == 0.0
    assert plane_for_key('xy', None).offset_m == 0.0


@pytest.mark.parametrize('bad', [
    ((0.0, 0.0), (1.0, 1.0, 1.0)),
    'not a bbox',
    ((0.0, 0.0, float('nan')), (1.0, 1.0, 1.0)),
    None,
])
def test_a_bounding_box_that_makes_no_sense_falls_back_too(bad):
    assert plane_for_key('xy', bad).offset_m == 0.0


def test_a_plane_carries_the_label_the_menu_shows():
    assert plane_for_key('xy', PLATE).label == ORTHOGONAL_PLANES[0].label


def test_an_unknown_key_is_not_a_plane():
    assert plane_for_key('diagonal', PLATE) is None


def test_the_centre_of_a_box_is_its_middle():
    assert bbox_centre(PLATE) == pytest.approx((0.05, 0.03, 0.01))


# ── A plane from a named face ─────────────────────────────────────────────────

def test_a_face_gives_the_plane_it_lies_in():
    """The cut lands exactly on the face — offset is the face's own
    point projected onto its normal."""
    plane = plane_from_frame(FakeFrame(), label='Boss1.top')
    assert plane.normal == (0.0, 0.0, 1.0)
    assert plane.offset_m == pytest.approx(0.02)
    assert plane.label == 'Boss1.top'


def test_the_half_kept_is_the_one_under_the_face():
    """The frame's normal points out of the material and the clip keeps
    ``dot(p, n) <= offset``, so a cut through ``Boss1.top`` opens the
    boss rather than hiding it."""
    plane = plane_from_frame(FakeFrame(point=(0.0, 0.0, 0.02)))
    below = (0.0, 0.0, 0.005)
    above = (0.0, 0.0, 0.05)
    assert sum(a * b for a, b in zip(below, plane.normal)) <= plane.offset_m
    assert sum(a * b for a, b in zip(above, plane.normal)) > plane.offset_m


def test_a_face_whose_normal_is_not_unit_is_normalised():
    plane = plane_from_frame(FakeFrame(normal=(0.0, 0.0, 5.0)))
    assert plane.normal == (0.0, 0.0, 1.0)
    assert plane.offset_m == pytest.approx(0.02)


def test_a_cylinder_is_refused():
    """An axis is not a plane, and the two planes you could build from
    one — through it, across it — are different sections. Picking either
    silently would be guessing at what the user meant."""
    assert plane_from_frame(FakeFrame(
        kind='cylinder', axis=(0.0, 0.0, 1.0), radius=0.003)) is None


@pytest.mark.parametrize('frame', [
    None,
    FakeFrame(normal=None),
    FakeFrame(point=None),
    FakeFrame(normal=(0.0, 0.0, 0.0)),
    FakeFrame(point=(0.0, 0.0)),
    FakeFrame(point=(0.0, 0.0, float('inf'))),
    FakeFrame(kind='unknown'),
])
def test_a_frame_with_no_plane_in_it_is_refused(frame):
    assert plane_from_frame(frame) is None


def test_a_plane_can_be_built_from_a_normal_and_a_point():
    plane = plane_through_point((0.0, 0.0, 2.0), (1.0, 1.0, 0.25), 'cut')
    assert plane.normal == (0.0, 0.0, 1.0)
    assert plane.offset_m == pytest.approx(0.25)
    assert plane.label == 'cut'


@pytest.mark.parametrize('normal,point', [
    ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
    ((0.0, 0.0, 1.0), None),
    ((0.0, 0.0, 1.0), (0.0, 0.0)),
    ((0.0, 0.0, 1.0), (0.0, 0.0, float('nan'))),
])
def test_a_point_or_normal_that_makes_no_sense_is_refused(normal, point):
    assert plane_through_point(normal, point) is None


# ── Flipping ──────────────────────────────────────────────────────────────────

def test_a_flip_keeps_the_other_half():
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    assert plane.flipped().normal == (0.0, 0.0, -1.0)


def test_a_flip_does_not_move_the_cut():
    """``dot(p, n) == w`` is ``dot(p, -n) == -w``. Negating the normal
    alone would move the surface, which is not what "flip" means to
    anybody looking at one."""
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    flipped = plane.flipped()
    on_the_cut = (0.5, 0.5, 0.01)
    assert sum(a * b for a, b in zip(on_the_cut, flipped.normal)) == \
        pytest.approx(flipped.offset_m)


def test_flipping_twice_is_where_it_started():
    plane = SectionPlane((0.0, 1.0, 0.0), -0.03, 'XZ')
    assert plane.flipped().flipped() == plane


def test_a_flip_keeps_the_label():
    assert SectionPlane((0.0, 0.0, 1.0), 0.0, 'Boss1.top') \
        .flipped().label == 'Boss1.top'


# ── Facing the camera ─────────────────────────────────────────────────────────

def test_front_eye_flips_xz_so_the_cut_faces_the_camera():
    """ViewCube Front sits on −Y. Default XZ keeps y <= centre, so the
    eye is on the kept side and would see the outside. Flip it."""
    plane = plane_for_key('xz', PLATE)
    facing = facing_camera(plane, (0.0, -1.0, 0.0))
    assert facing.normal == (0.0, -1.0, 0.0)
    assert facing.offset_m == pytest.approx(-0.03)
    assert facing.label == plane.label


def test_back_eye_keeps_the_default_xz():
    plane = plane_for_key('xz', PLATE)
    facing = facing_camera(plane, (0.0, 1.0, 0.0))
    assert facing.normal == (0.0, 1.0, 0.0)
    assert facing.offset_m == pytest.approx(0.03)
    assert facing.label == plane.label


def test_top_eye_keeps_the_default_xy():
    plane = plane_for_key('xy', PLATE)
    facing = facing_camera(plane, (0.0, 0.0, 1.0))
    assert facing.normal == (0.0, 0.0, 1.0)
    assert facing.offset_m == pytest.approx(0.01)


def test_right_eye_keeps_the_default_yz():
    plane = plane_for_key('yz', PLATE)
    facing = facing_camera(plane, (1.0, 0.0, 0.0))
    assert facing.normal == (1.0, 0.0, 0.0)
    assert facing.offset_m == pytest.approx(0.05)


def test_an_edge_on_camera_keeps_the_default_normal():
    """A camera sitting on the plane cannot say which half faces it.
    Keep the menu's default rather than flipping on a tie."""
    plane = plane_for_key('xz', PLATE)
    facing = facing_camera(plane, (0.0, 0.03, 0.0))
    assert facing.normal == (0.0, 1.0, 0.0)
    assert facing.offset_m == pytest.approx(0.03)
    assert facing is plane


def test_an_eye_a_nanometre_off_the_plane_is_still_a_tie():
    plane = plane_for_key('xz', PLATE)
    facing = facing_camera(plane, (0.0, 0.03 - 5e-10, 0.0))
    assert facing is plane


def test_a_large_coordinate_near_tie_keeps_the_default_half():
    """A micrometre off a 100 km plane is a float32 tie, not a flip.

    The old 1e-9 m band sat below one float32 ulp at that scale, so
    the same near-tie flipped. The relative band keeps the default.
    """
    far = (
        (1.0e5, 1.0e5, 1.0e5),
        (1.0e5 + 0.1, 1.0e5 + 0.06, 1.0e5 + 0.02),
    )
    plane = plane_for_key('xz', far)
    eye = (1.0e5, plane.offset_m - 1.0e-6, 1.0e5)
    facing = facing_camera(plane, eye)
    assert facing is plane
    assert facing.normal == (0.0, 1.0, 0.0)


def test_a_large_coordinate_eye_on_the_kept_side_still_flips():
    far = (
        (1.0e5, 1.0e5, 1.0e5),
        (1.0e5 + 0.1, 1.0e5 + 0.06, 1.0e5 + 0.02),
    )
    plane = plane_for_key('xz', far)
    facing = facing_camera(plane, (1.0e5, plane.offset_m - 1.0, 1.0e5))
    assert facing.normal == (0.0, -1.0, 0.0)


def test_eye_none_keeps_the_default():
    plane = plane_for_key('xz', PLATE)
    assert facing_camera(plane, None) is plane


def test_a_non_finite_eye_keeps_the_default():
    plane = plane_for_key('xz', PLATE)
    assert facing_camera(plane, (0.0, float('nan'), 0.0)) is plane


def test_eye_of_without_position_is_none():
    class Stub:
        pass

    assert eye_of(Stub()) is None
    assert eye_of(None) is None


def test_eye_of_when_position_raises_is_none():
    class Raises:
        def position(self):
            raise RuntimeError('no context')

    assert eye_of(Raises()) is None


def test_eye_of_nan_is_none():
    class NanCam:
        def position(self):
            return (0.0, float('nan'), 0.0)

    assert eye_of(NanCam()) is None


def test_eye_of_reads_a_finite_position():
    class Cam:
        def position(self):
            return (0.0, -0.35, 0.0)

    assert eye_of(Cam()) == (0.0, -0.35, 0.0)


# ── How far it may travel ─────────────────────────────────────────────────────

def test_the_span_is_the_part_plus_a_margin():
    """Some overshoot is wanted — a plane parked just clear of the
    material is how you check that the cut is off."""
    lo, hi = offset_span(PLATE, (0.0, 0.0, 1.0))
    assert lo == pytest.approx(-0.02 * OFFSET_MARGIN)
    assert hi == pytest.approx(0.02 * (1.0 + OFFSET_MARGIN))


def test_the_span_follows_the_normal_and_not_the_axes():
    """A diagonal cut through the plate spans the projection of all
    eight corners, not one edge of the box."""
    n = unit((1.0, 1.0, 0.0))
    lo, hi = offset_span(PLATE, n)
    assert hi - lo == pytest.approx(
        (0.1 + 0.06) / math.sqrt(2.0) * (1.0 + 2 * OFFSET_MARGIN))


def test_a_part_with_no_thickness_along_the_normal_has_no_span():
    """A clamp invented from nothing would pin the plane where the user
    could not move it."""
    flat = ((0.0, 0.0, 0.0), (0.1, 0.06, 0.0))
    assert offset_span(flat, (0.0, 0.0, 1.0)) is None


@pytest.mark.parametrize('bbox,normal', [
    (None, (0.0, 0.0, 1.0)),
    (PLATE, (0.0, 0.0, 0.0)),
    ('nonsense', (0.0, 0.0, 1.0)),
])
def test_no_span_from_what_cannot_give_one(bbox, normal):
    assert offset_span(bbox, normal) is None


# ── Dragging it ───────────────────────────────────────────────────────────────

def test_a_drag_moves_the_offset_by_millimetres():
    """Millimetres in, because that is what ``mm_per_pixel`` produces
    and what every other U1 gesture speaks; metres out, because that is
    what the clip plane takes."""
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    assert nudged(plane, 5.0).offset_m == pytest.approx(0.015)
    assert nudged(plane, 5.0).offset_mm == pytest.approx(15.0)


def test_the_conversion_is_the_one_documented():
    assert MM_PER_METRE == 1000.0


def test_a_drag_the_other_way_moves_it_back():
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    assert nudged(plane, -5.0).offset_m == pytest.approx(0.005)


def test_a_drag_does_not_turn_the_plane():
    plane = SectionPlane(unit((1.0, 1.0, 0.0)), 0.0, 'diagonal')
    assert nudged(plane, 12.0).normal == plane.normal
    assert nudged(plane, 12.0).label == 'diagonal'


def test_a_drag_stops_at_the_end_of_the_span():
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    span = offset_span(PLATE, plane.normal)
    assert nudged(plane, 1000.0, span).offset_m == pytest.approx(span[1])
    assert nudged(plane, -1000.0, span).offset_m == pytest.approx(span[0])


def test_without_a_span_a_drag_is_not_clamped():
    """A viewport that cannot say how big the part is should still move
    the plane: the user can see the result and the menu puts it back."""
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    assert nudged(plane, 1000.0).offset_m == pytest.approx(1.01)


@pytest.mark.parametrize('delta', [float('nan'), float('inf'), None, 'far'])
def test_a_delta_that_makes_no_sense_leaves_the_plane_alone(delta):
    plane = SectionPlane((0.0, 0.0, 1.0), 0.01, 'XY')
    assert nudged(plane, delta) == plane


# ── Saying what it is ─────────────────────────────────────────────────────────

def test_the_line_names_the_plane_and_gives_millimetres():
    line = describe(SectionPlane((0.0, 0.0, 1.0), 0.0125, 'Boss1.top'))
    assert 'Boss1.top' in line
    assert '12.50 mm' in line


def test_the_line_says_the_cut_is_view_only():
    """Andrew's decision of 2026-09-09: a section emits nothing into the
    file. This is where that gets said, because it is the one place the
    user is looking when the cut appears."""
    assert 'nothing is written' in describe(
        SectionPlane((0.0, 0.0, 1.0), 0.0, 'XY'))


def test_a_plane_with_no_label_is_still_described():
    assert 'Section' in describe(SectionPlane((0.0, 0.0, 1.0), 0.0))


def test_no_section_says_so():
    assert describe(None) == 'No section. The whole part is shown.'


def test_describe_does_not_print_negative_zero():
    """A flip at the origin used to print ``-0.00`` and ``(-0, -0, -1)``."""
    plane = SectionPlane(
        (0.0, 0.0, 1.0), 0.0, 'XY plane (look down Z)',
    ).flipped()
    line = describe(plane)
    assert line == (
        'XY plane (look down Z) at 0.00 mm along (0, 0, -1). '
        'View only — nothing is written to the file.'
    )
    assert '-0' not in line


def test_describe_rounds_minus_four_micrometres_to_unsigned_zero():
    """``-0.004`` mm formats as ``-0.00`` unless we normalise after format."""
    plane = SectionPlane(
        (0.0, 0.0, 1.0), -0.004e-3, 'XY plane (look down Z)',
    )
    line = describe(plane)
    assert line == (
        'XY plane (look down Z) at 0.00 mm along (0, 0, 1). '
        'View only — nothing is written to the file.'
    )
    assert '-0' not in line


def test_describe_rounds_femtometre_offset_to_unsigned_zero():
    plane = SectionPlane(
        (0.0, 0.0, 1.0), -1e-12, 'XY plane (look down Z)',
    )
    line = describe(plane)
    assert line == (
        'XY plane (look down Z) at 0.00 mm along (0, 0, 1). '
        'View only — nothing is written to the file.'
    )
    assert '-0' not in line
