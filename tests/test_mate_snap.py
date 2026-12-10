"""
tests/test_mate_snap.py
=======================
B2 rematch — gap scrubber: pointer onto the corridor axis / plane
in world, live gap, ghost of the moving face, no fake origin
guides, no remaining-DOF claim.

No Qt. Decisions live in ``kenforma.ui.mate_snap``; the window
feeds a world ray and paints what this module names.
Decision 5 pins the behaviour strings.
"""

from kenforma.ui.mate_chrome import FOCUS_HINT, MATE_AGAIN, SHEET_SNAP
from kenforma.ui.mate_controller import KIND_COINCIDENT, KIND_DISTANCE
from kenforma.ui.mate_mode import MateMode
from kenforma.ui.mate_snap import (
    CORRIDOR_AXIS,
    CORRIDOR_FACE,
    CORRIDOR_GAP,
    CORRIDOR_GHOST,
    CORRIDOR_AXIS_LABEL,
    CORRIDOR_FACE_LABEL,
    GAP_AXIS,
    GAP_FACE,
    FLUSH_MM,
    PAIR_CLEARED,
    SNAP_COMMIT_DRAG_PX,
    SNAP_KIND_STARTED,
    SNAP_NEEDS_WORLD,
    SNAP_STARTED,
    Corridor,
    MateSnapSession,
    closest_axis_t,
    drag_past_commit_threshold,
    extent_from_bbox,
    gap_ends,
    gap_is_flush,
    gap_literal,
    infer_kind,
)
from kenforma.ui.picking import FacePick


_WORLD = (
    ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    ((0.0, 0.0, 0.00635), (0.0, 0.0, 1.0)),
)


def test_decision5_names_the_scrubber_and_refuses_dof_claims():
    assert 'Gap scrubber' in SNAP_STARTED
    assert 'corridor' in SNAP_STARTED
    assert 'Enter' in SNAP_STARTED
    assert 'Commit' in SNAP_STARTED
    assert 'Esc' in SNAP_STARTED
    assert 'DOF' not in SNAP_STARTED
    assert 'kinesthetic' not in SNAP_STARTED.lower()
    assert 'drag to snap' not in SNAP_STARTED.lower()
    assert 'Gap scrubber' in SNAP_KIND_STARTED
    assert 'DOF' not in SNAP_KIND_STARTED
    assert CORRIDOR_AXIS_LABEL == 'axis corridor'
    assert CORRIDOR_FACE_LABEL == 'face corridor'
    assert 'DOF' not in GAP_FACE
    assert 'DOF' not in GAP_AXIS
    assert SHEET_SNAP == 'Gap scrubber'
    assert FOCUS_HINT == 'click the 3D view'
    assert 'Mate again' in MATE_AGAIN
    assert 'nothing written' in SNAP_NEEDS_WORLD
    assert 'world' in SNAP_NEEDS_WORLD


def test_flush_is_coincident_and_a_gap_is_distance():
    assert infer_kind(0.0) == KIND_COINCIDENT
    assert infer_kind(FLUSH_MM) == KIND_COINCIDENT
    assert infer_kind(1.0) == KIND_DISTANCE
    assert infer_kind(0.0, pinned=KIND_DISTANCE) == KIND_DISTANCE
    assert infer_kind(4.0, pinned=KIND_COINCIDENT) == KIND_COINCIDENT


def test_gap_literal_uses_the_file_unit():
    assert gap_literal(6.35, 'inch') == '0.25 * inch'
    assert gap_literal(6.35, 'mm') == '6.35 * mm'


def test_no_world_anchors_refuse_origin_guides():
    snap = MateSnapSession()
    assert snap.begin() == SNAP_STARTED
    assert snap.active
    assert not snap.has_world
    assert snap.corridors() == ()


def test_two_faces_open_axis_face_ghost_and_gap():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD)
    kinds = [c.kind for c in snap.corridors()]
    assert CORRIDOR_AXIS in kinds
    assert CORRIDOR_FACE in kinds
    assert CORRIDOR_GHOST in kinds
    assert CORRIDOR_GAP in kinds
    assert snap.has_world
    ghost = next(c for c in snap.corridors() if c.kind == CORRIDOR_GHOST)
    assert abs(ghost.origin[2] - 0.00635) < 1e-9


def test_extent_comes_from_the_face_bbox():
    bbox = ((-0.04, -0.02, 0.0), (0.04, 0.02, 0.0))
    extent = extent_from_bbox(bbox, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    assert extent is not None
    assert abs(extent - 0.04) < 1e-9
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD, bbox=bbox)
    axis = next(c for c in snap.corridors() if c.kind == CORRIDOR_AXIS)
    assert abs(axis.extent_m - 0.04) < 1e-9


def test_a_pointer_on_the_axis_sets_the_live_gap():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD, length_unit='inch')
    # Ray aimed at (0, 0, 0.0127) along +X — closest axis point is z=12.7 mm.
    preview = snap.map_ray((1.0, 0.0, 0.0127), (-1.0, 0.0, 0.0))
    assert preview.kind == KIND_DISTANCE
    assert preview.corridor == CORRIDOR_AXIS
    assert abs(preview.gap_mm - 12.7) < 1e-6
    assert preview.value == '0.5 * inch'
    assert 'DOF' not in preview.banner
    assert preview.ghost_origin[2] == preview.gap_mm / 1000.0
    axis = next(c for c in snap.corridors() if c.kind == CORRIDOR_AXIS)
    assert axis.active


def test_a_pointer_on_the_face_square_goes_flush():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD)
    preview = snap.map_ray((0.0, 0.0, 1.0), (0.0, 0.0, -1.0))
    assert preview.kind == KIND_COINCIDENT
    assert preview.corridor == CORRIDOR_FACE
    assert preview.gap_mm == 0.0
    assert preview.banner == GAP_FACE
    face = next(c for c in snap.corridors() if c.kind == CORRIDOR_FACE)
    assert face.active


def test_ghost_moves_the_second_face_along_the_axis():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD)
    snap.map_ray((1.0, 0.0, 0.02), (-1.0, 0.0, 0.0))
    ghost = next(c for c in snap.corridors() if c.kind == CORRIDOR_GHOST)
    assert abs(ghost.origin[2] - 0.02) < 1e-9
    gap = next(c for c in snap.corridors() if c.kind == CORRIDOR_GAP)
    a, b = gap_ends(gap)
    assert a[2] == 0.0
    assert abs(b[2] - 0.02) < 1e-9
    assert gap.tip == ghost.origin
    assert abs(gap.extent_m - 0.02) < 1e-9


def test_flush_omits_gap_ink():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD)
    snap.map_ray((0.0, 0.0, 1.0), (0.0, 0.0, -1.0))
    kinds = [c.kind for c in snap.corridors()]
    assert CORRIDOR_GAP not in kinds
    assert CORRIDOR_GHOST in kinds


def test_negative_gap_goes_the_other_way():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD)
    snap.map_ray((1.0, 0.0, -0.01), (-1.0, 0.0, 0.0))
    gap = next(c for c in snap.corridors() if c.kind == CORRIDOR_GAP)
    a, b = gap_ends(gap)
    assert a[2] == 0.0
    assert b[2] < 0.0
    assert gap.extent_m < 0.0
    assert abs(gap.extent_m + 0.01) < 1e-9


def test_gap_ends_reads_the_mark_not_a_blank_session():
    """Overlay must not construct MateSnapSession() and fall through."""
    mark = Corridor(
        kind=CORRIDOR_GAP,
        origin=(0.0, 0.0, 0.0),
        direction=(0.0, 0.0, 1.0),
        label='gap',
        extent_m=-0.0127,
        tip=(0.0, 0.0, -0.0127),
    )
    a, b = gap_ends(mark)
    assert a == (0.0, 0.0, 0.0)
    assert b == (0.0, 0.0, -0.0127)
    assert not gap_is_flush(mark)
    unsigned = Corridor(
        kind=CORRIDOR_GAP,
        origin=(0.0, 0.0, 0.0),
        direction=(0.0, 0.0, 1.0),
        label='gap',
        extent_m=0.0,
        tip=(0.0, 0.0, 0.0),
    )
    assert gap_is_flush(unsigned)
    blank = MateSnapSession()
    assert blank.gap_ends(mark) == (a, b)


def test_closest_axis_t_is_world_not_screen_y():
    t = closest_axis_t((1.0, 0.0, 0.01), (-1.0, 0.0, 0.0),
                       (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    assert t is not None
    assert abs(t - 0.01) < 1e-9


def test_click_wobble_is_not_a_commit_drag():
    assert not drag_past_commit_threshold(2.0, 2.0)
    assert drag_past_commit_threshold(SNAP_COMMIT_DRAG_PX, 0.0)
    assert drag_past_commit_threshold(0.0, SNAP_COMMIT_DRAG_PX + 1.0)


def test_a_numeric_drag_along_the_normal_is_still_distance():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD, length_unit='inch')
    preview = snap.drag(6.35)
    assert preview.kind == KIND_DISTANCE
    assert preview.corridor == CORRIDOR_AXIS
    assert preview.snapped
    assert GAP_AXIS in preview.banner
    assert preview.value == '0.5 * inch'


def test_a_flush_drag_snaps_to_the_face_corridor():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD)
    snap.drag(6.35)
    preview = snap.drag(-12.7)
    assert preview.kind == KIND_COINCIDENT
    assert preview.corridor == CORRIDOR_FACE
    assert preview.banner == GAP_FACE
    face = next(c for c in snap.corridors() if c.kind == CORRIDOR_FACE)
    assert face.active


def test_pinning_coincident_stays_flush():
    snap = MateSnapSession()
    snap.begin(kind=KIND_COINCIDENT, anchors=_WORLD)
    preview = snap.drag(10.0)
    assert preview.kind == KIND_COINCIDENT
    assert preview.gap_mm == 0.0


def test_pinning_distance_keeps_a_zero_gap_as_distance():
    snap = MateSnapSession()
    assert snap.begin(kind=KIND_DISTANCE, anchors=_WORLD) == SNAP_KIND_STARTED
    preview = snap.preview()
    assert preview.kind == KIND_DISTANCE
    assert preview.corridor == CORRIDOR_AXIS


def test_anchors_seed_the_gap_from_the_two_faces():
    snap = MateSnapSession()
    snap.begin(anchors=_WORLD, length_unit='inch')
    assert abs(snap.gap_mm - 6.35) < 1e-9
    assert snap.preview().kind == KIND_DISTANCE


def test_mode_enters_snap_after_two_planar_faces():
    mode = MateMode()
    mode.start()
    mode.pick(FacePick('plate_bottom', 'Plate.top'))
    mode.pick(FacePick('plate_top', 'Plate.bottom'))
    assert mode.can_snap()
    assert mode.begin_snap(anchors=_WORLD) == SNAP_STARTED
    assert mode.snapping
    assert mode.can_commit_snap()
    preview = mode.aim_snap((1.0, 0.0, 0.0127), (-1.0, 0.0, 0.0))
    assert preview.kind == KIND_DISTANCE


def test_mode_cannot_commit_without_world_anchors():
    mode = MateMode()
    mode.start()
    mode.pick(FacePick('plate_bottom', 'Plate.top'))
    mode.pick(FacePick('plate_top', 'Plate.bottom'))
    mode.begin_snap()
    assert mode.snapping
    assert not mode.snap.has_world
    assert not mode.can_commit_snap()


def test_esc_while_snapping_clears_the_pair_and_keeps_the_latch():
    mode = MateMode()
    mode.start()
    mode.pick(FacePick('plate_bottom', 'Plate.top'))
    mode.pick(FacePick('plate_top', 'Plate.bottom'))
    mode.begin_snap(anchors=_WORLD)
    assert mode.snapping
    assert mode.cancel_pair() == PAIR_CLEARED
    assert mode.active
    assert not mode.snapping
    assert mode.session.state == 'empty'


def test_a_mixed_pair_does_not_steal_the_palette():
    from kenforma.ui.named_face_model import FaceRow

    def lookup(instance, identifier):
        if identifier == 'Plate.top':
            return FaceRow('Plate.top', kind='planar')
        if identifier == 'Shank.wall':
            return FaceRow('Shank.wall', kind='cylindrical', radius_mm=6.35)
        return None

    mode = MateMode(face_lookup=lookup)
    mode.start()
    mode.pick(FacePick('plate', 'Plate.top'))
    mode.pick(FacePick('shaft', 'Shank.wall'))
    assert mode.ready
    assert not mode.can_snap()
    assert not mode.snapping
