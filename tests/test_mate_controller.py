"""The two-click mate state machine — kenforma.ui.mate_controller.

Pure Python, no Qt: every one of these runs on the cloud tier, which is
the point of building the state machine against a stub picker before
the GPU seat's face-level picking exists.
"""

from dataclasses import dataclass
from kenforma.ui.mate_controller import (
    KIND_ALIGNED,
    KIND_ANGLE,
    KIND_COINCIDENT,
    KIND_CONCENTRIC,
    KIND_DISTANCE,
    KIND_FIXED,
    KIND_HINGE,
    KIND_MIDPLANE,
    KIND_PARALLEL,
    KIND_PERPENDICULAR,
    KIND_TANGENT,
    ORIGINAL_SIX,
    PALETTE,
    MateRequest,
    MateSession,
    default_constant_name,
    default_mate_name,
)
from kenforma.ui.named_face_model import UNKNOWN_KIND, FaceRow
from kenforma.ui.picking import FaceCandidate, FacePick, Refusal, SurfacePick


PLANAR_ROWS = {
    ('plate_bottom', 'Plate.top'):  FaceRow('Plate.top', kind='planar'),
    ('plate_top', 'Plate.bottom'):  FaceRow('Plate.bottom', kind='planar'),
    ('bolt', 'Shank.wall'):         FaceRow('Shank.wall', kind='cylindrical',
                                            radius_mm=6.35),
    ('plate_bottom', 'Hole1.wall'): FaceRow('Hole1.wall', kind='cylindrical',
                                            radius_mm=4.0),
    ('pin', 'Wall.side'):           FaceRow('Wall.side', kind='cylindrical'),
    ('plate_bottom', 'Cut1.gone'):  FaceRow('Cut1.gone', kind='planar',
                                            status='removed'),
    ('plate_bottom', 'Rev1.side'):  FaceRow('Rev1.side', kind=UNKNOWN_KIND),
}


def lookup(instance, identifier):
    return PLANAR_ROWS.get((instance, identifier))


def session(**kw):
    return MateSession(face_lookup=lookup, **kw)


def two_planes(s=None):
    s = s or session()
    assert s.pick(FacePick('plate_bottom', 'Plate.top')) is None
    assert s.pick(FacePick('plate_top', 'Plate.bottom')) is None
    return s


def two_cylinders():
    s = session()
    assert s.pick(FacePick('plate_bottom', 'Hole1.wall')) is None
    assert s.pick(FacePick('bolt', 'Shank.wall')) is None
    return s


def plane_and_cylinder(s=None):
    s = s or session()
    assert s.pick(FacePick('plate_bottom', 'Plate.top')) is None
    assert s.pick(FacePick('bolt', 'Shank.wall')) is None
    return s


# ── Picking ───────────────────────────────────────────────────────────────────

def test_two_picks_on_two_instances_make_a_ready_session():
    s = two_planes()
    assert s.state == 'ready'
    assert [p.label for p in s.picks] == ['plate_bottom.Plate.top',
                                          'plate_top.Plate.bottom']


def test_the_prompt_says_what_the_next_click_does():
    s = session()
    assert 'first face' in s.prompt()
    s.pick(FacePick('plate_bottom', 'Plate.top'))
    assert 'second face' in s.prompt()
    s.pick(FacePick('plate_top', 'Plate.bottom'))
    assert 'mate kind' in s.prompt()


def test_a_missed_click_is_refused_and_keeps_the_picks():
    s = session()
    s.pick(FacePick('plate_bottom', 'Plate.top'))
    got = s.pick(None)
    assert isinstance(got, Refusal) and 'missed' in got.message
    assert s.state == 'one'


def test_two_faces_on_one_instance_are_refused():
    s = session()
    s.pick(FacePick('plate_bottom', 'Plate.top'))
    got = s.pick(FacePick('plate_bottom', 'Hole1.wall'))
    assert isinstance(got, Refusal)
    assert 'Both faces are on plate_bottom' in got.message
    assert s.state == 'one'          # the refusal cost the click, not the pick


def test_an_unnamed_face_is_refused_with_the_rename_call():
    from kenforma.ui.named_face_hud import UNNAMED_FACE_CODE

    got = session().pick(FacePick('plate_bottom', ''))
    assert isinstance(got, Refusal)
    assert 'rename_face' in got.fix
    assert got.error_code == UNNAMED_FACE_CODE


def test_a_face_the_part_does_not_have_is_refused():
    got = session().pick(FacePick('plate_bottom', 'Nope.top'))
    assert isinstance(got, Refusal)
    assert 'no named face Nope.top' in got.message


def test_a_face_that_is_not_active_is_refused_with_its_status():
    got = session().pick(FacePick('plate_bottom', 'Cut1.gone'))
    assert isinstance(got, Refusal)
    assert 'removed, not active' in got.message


def test_a_lookup_that_raises_is_a_refusal_not_a_crash():
    def boom(instance, identifier):
        raise RuntimeError('kernel went away')
    got = MateSession(face_lookup=boom).pick(FacePick('a', 'F.top'))
    assert isinstance(got, Refusal) and 'kernel went away' in got.message


def test_a_third_click_starts_a_new_pair():
    s = two_planes()
    assert s.pick(FacePick('bolt', 'Shank.wall')) is None
    assert s.state == 'one'
    assert [p.label for p in s.picks] == ['bolt.Shank.wall']


def test_reset_forgets_the_picks():
    s = two_planes()
    s.reset()
    assert s.state == 'empty' and s.picks == []


def test_a_surface_pick_is_resolved_before_it_is_accepted():
    s = session(candidates=[
        FaceCandidate('plate_bottom', 'Plate.top', 'plane', (0., 0., 0.01),
                      normal=(0., 0., 1.))])
    assert s.pick(SurfacePick('plate_bottom', (0., 0., 0.01),
                              (0., 0., 1.))) is None
    assert s.picks[0].identifier == 'Plate.top'


def test_a_surface_pick_that_resolves_to_nothing_is_refused():
    s = session(candidates=[])
    got = s.pick(SurfacePick('plate_bottom', (0., 0., 0.01), (0., 0., 1.)))
    assert isinstance(got, Refusal)
    assert s.state == 'empty'


def test_stale_candidates_can_be_replaced_after_a_run():
    s = session(candidates=[])
    s.set_candidates([FaceCandidate('plate_bottom', 'Plate.top', 'plane',
                                    (0., 0., 0.01), normal=(0., 0., 1.))])
    assert s.pick(SurfacePick('plate_bottom', (0., 0., 0.01),
                              (0., 0., 1.))) is None


def test_something_that_is_not_a_pick_is_refused():
    got = session().pick('plate_bottom')
    assert isinstance(got, Refusal) and 'not a pick' in got.message


# ── The palette ───────────────────────────────────────────────────────────────

def test_all_ten_kinds_are_always_listed():
    """A disabled entry says why it is dead rather than vanishing."""
    for s in (session(), two_planes(), two_cylinders(), plane_and_cylinder()):
        assert [e.key for e in s.palette()] == [k.key for k in PALETTE]
        assert len(s.palette()) == 11


def test_the_first_six_ring_directions_do_not_move():
    """Parallel, perpendicular, tangent, midplane and Inside append.
    Inserting them would move Aligned / Concentric / Fixed on the
    wheel the hand already knows. Eleven no longer fits a ring; the
    window falls back to a list. Inside is two-arg mate_hinge."""
    assert tuple(k.key for k in PALETTE[:6]) == ORIGINAL_SIX
    assert [k.key for k in PALETTE[6:]] == [
        KIND_PARALLEL, KIND_PERPENDICULAR, KIND_TANGENT, KIND_MIDPLANE,
        KIND_HINGE]


def entry(s, key):
    return next(e for e in s.palette() if e.key == key)


def test_nothing_but_fixed_needs_fewer_than_two_picks():
    s = session()
    for e in s.palette():
        assert not e.enabled
    s.pick(FacePick('plate_bottom', 'Plate.top'))
    assert entry(s, KIND_FIXED).enabled
    assert not entry(s, KIND_COINCIDENT).enabled


def test_fixed_says_it_uses_only_the_first_pick():
    s = two_planes()
    assert 'first pick only' in entry(s, KIND_FIXED).tooltip


def test_two_planes_offer_the_face_mates_and_not_the_axis_mates():
    s = two_planes()
    for key in (KIND_COINCIDENT, KIND_DISTANCE, KIND_ANGLE,
                KIND_PARALLEL, KIND_PERPENDICULAR):
        assert entry(s, key).enabled, key
    for key in (KIND_ALIGNED, KIND_CONCENTRIC, KIND_TANGENT):
        e = entry(s, key)
        assert not e.enabled
        if key == KIND_TANGENT:
            assert 'cylindrical' in e.tooltip and 'planar' in e.tooltip
        else:
            assert 'cylindrical' in e.tooltip and 'is planar' in e.tooltip
    assert not entry(s, KIND_MIDPLANE).enabled


def test_two_cylinders_offer_the_axis_mates_and_not_the_face_mates():
    s = two_cylinders()
    for key in (KIND_ALIGNED, KIND_CONCENTRIC):
        assert entry(s, key).enabled, key
    for key in (KIND_COINCIDENT, KIND_PARALLEL, KIND_PERPENDICULAR,
                KIND_TANGENT, KIND_MIDPLANE):
        assert not entry(s, key).enabled, key


def test_a_plane_and_a_cylinder_offer_tangent_and_nothing_else_two_sided():
    """The U2 table: plane+cylinder is Tangent, not Coincident."""
    s = plane_and_cylinder()
    assert entry(s, KIND_TANGENT).enabled
    assert 'radius' in entry(s, KIND_TANGENT).tooltip
    for key in (KIND_COINCIDENT, KIND_PARALLEL, KIND_PERPENDICULAR,
                KIND_ALIGNED, KIND_CONCENTRIC, KIND_MIDPLANE):
        assert not entry(s, key).enabled, key


def test_an_unpredicted_kind_is_offered_with_the_caveat_said_out_loud():
    s = session()
    s.pick(FacePick('plate_bottom', 'Rev1.side'))
    s.pick(FacePick('plate_top', 'Plate.bottom'))
    e = entry(s, KIND_COINCIDENT)
    assert e.enabled
    assert 'could not predict' in e.tooltip


def test_without_a_lookup_every_kind_is_offered_with_the_caveat():
    """The stub-picker path: no part to check against, so nothing is
    claimed about the surface kinds."""
    s = MateSession()
    s.pick(FacePick('a', 'F.top'))
    s.pick(FacePick('b', 'G.top'))
    assert entry(s, KIND_COINCIDENT).enabled
    assert entry(s, KIND_CONCENTRIC).enabled
    assert entry(s, KIND_TANGENT).enabled


# ── Choosing ──────────────────────────────────────────────────────────────────

def test_coincident_makes_a_request_naming_both_faces():
    got = two_planes().choose(KIND_COINCIDENT)
    assert isinstance(got, MateRequest)
    assert got.method == 'mate_coincident'
    assert got.entity == 'face'
    assert got.entity_a.identifier == 'Plate.top'
    assert got.entity_b.identifier == 'Plate.bottom'
    assert got.name == 'plate_bottom_plate_top'
    assert got.constant_name == '' and got.constant_value == ''


def test_parallel_makes_a_request_with_no_parameter():
    """Orientation only — the kernel leaves the gap free. No constant."""
    got = two_planes().choose(KIND_PARALLEL)
    assert isinstance(got, MateRequest)
    assert got.method == 'mate_parallel'
    assert got.entity == 'face'
    assert got.constant_name == '' and got.constant_value == ''


def test_perpendicular_makes_a_request_with_no_parameter():
    got = two_planes().choose(KIND_PERPENDICULAR)
    assert isinstance(got, MateRequest)
    assert got.method == 'mate_perpendicular'
    assert got.entity == 'face'
    assert got.constant_name == '' and got.constant_value == ''


def test_tangent_fills_radius_from_the_picked_cylinder():
    """Not typed — the pick already names a wall whose radius the
    kernel predicted. Spelled in the file's length unit."""
    got = plane_and_cylinder().choose(KIND_TANGENT, length_unit='inch')
    assert isinstance(got, MateRequest)
    assert got.method == 'mate_tangent'
    assert got.entity == 'face' and got.entity_b_kind == 'axis'
    assert got.entity_a.identifier == 'Plate.top'
    assert got.entity_b.identifier == 'Shank.wall'
    assert got.constant_name == 'RADIUS'
    assert got.constant_value == '0.25 * inch'


def test_tangent_puts_the_plane_in_face_regardless_of_click_order():
    s = session()
    assert s.pick(FacePick('bolt', 'Shank.wall')) is None
    assert s.pick(FacePick('plate_bottom', 'Plate.top')) is None
    got = s.choose(KIND_TANGENT, length_unit='mm')
    assert got.entity_a.identifier == 'Plate.top'
    assert got.entity_b.identifier == 'Shank.wall'
    assert got.entity_kind('a') == 'face'
    assert got.entity_kind('b') == 'axis'


def test_tangent_without_a_predicted_radius_is_refused():
    s = session()
    assert s.pick(FacePick('plate_bottom', 'Plate.top')) is None
    assert s.pick(FacePick('pin', 'Wall.side')) is None
    got = s.choose(KIND_TANGENT)
    assert isinstance(got, Refusal)
    assert 'radius' in got.message


def test_tangent_accepts_a_typed_radius_when_the_kernel_has_none():
    """The stub-picker path, and the way out of a missing prediction."""
    s = MateSession()
    s.pick(FacePick('plate', 'Plate.top'))
    s.pick(FacePick('shaft', 'Shank.wall'))
    got = s.choose(KIND_TANGENT, value='4 * mm')
    assert isinstance(got, MateRequest)
    assert got.constant_value == '4 * mm'
    assert got.entity_a.identifier == 'Plate.top'
    assert got.entity_b.identifier == 'Shank.wall'


def test_the_axis_mates_ask_for_an_axis_not_a_face():
    got = two_cylinders().choose(KIND_ALIGNED)
    assert got.entity == 'axis' and got.method == 'mate_aligned'


def test_fixed_takes_one_instance_and_leaves_the_second_pick_alone():
    got = two_planes().choose(KIND_FIXED)
    assert got.entity == 'instance'
    assert got.entity_b is None
    assert got.name == 'plate_bottom_fixed'


def test_a_distance_mate_without_a_distance_is_refused():
    got = two_planes().choose(KIND_DISTANCE)
    assert isinstance(got, Refusal)
    assert 'needs a distance' in got.message
    assert 'inch' in got.fix


def test_a_distance_mate_puts_its_value_in_a_named_constant():
    """Never a literal at the call site — the next edit is a number in
    one place, which is the whole point of the text being source."""
    got = two_planes().choose(KIND_DISTANCE, value=' 0.25 * inch ')
    assert got.constant_name == 'GAP'
    assert got.constant_value == '0.25 * inch'


def test_an_angle_mate_names_its_constant_for_the_angle():
    got = two_planes().choose(KIND_ANGLE, value='90 * degree')
    assert got.constant_name == 'MATE_ANGLE'


def test_a_constant_name_already_in_the_file_is_not_reused():
    got = two_planes().choose(KIND_DISTANCE, value='1 * inch',
                              existing_constants=['GAP', 'GAP_2'])
    assert got.constant_name == 'GAP_3'


def test_a_mate_name_already_in_the_file_is_not_reused():
    got = two_planes().choose(
        KIND_COINCIDENT, existing_names=['plate_bottom_plate_top'])
    assert got.name == 'plate_bottom_plate_top_2'


def test_a_name_the_user_types_is_reduced_to_an_identifier():
    got = two_planes().choose(KIND_COINCIDENT, name='plate interface!')
    assert got.name == 'plate_interface'


def test_a_name_starting_with_a_digit_is_still_an_identifier():
    got = two_planes().choose(KIND_COINCIDENT, name='2nd joint')
    assert got.name.isidentifier()


def test_choosing_a_kind_that_is_not_available_repeats_the_tooltip():
    got = two_planes().choose(KIND_CONCENTRIC)
    assert isinstance(got, Refusal)
    assert 'Concentric is not available' in got.message
    assert 'cylindrical' in got.fix


def test_choosing_a_kind_that_does_not_exist_lists_the_ones_that_do():
    got = two_planes().choose('glue')
    assert isinstance(got, Refusal)
    assert KIND_COINCIDENT in got.fix


# ── Naming helpers ────────────────────────────────────────────────────────────

def test_default_names_are_stable_for_the_same_picks():
    s = two_planes()
    a, b = s.picks
    assert default_mate_name(KIND_COINCIDENT, a, b) == 'plate_bottom_plate_top'
    assert default_constant_name(KIND_DISTANCE) == 'GAP'


def test_an_instance_name_that_is_not_an_identifier_still_yields_one():
    s = MateSession()
    s.pick(FacePick('plate 1', 'F.top'))
    s.pick(FacePick('9-bolt', 'G.top'))
    got = s.choose(KIND_COINCIDENT)
    assert got.name.isidentifier()


# ── The dict the GL widget really emits ───────────────────────────────────────

def test_the_session_accepts_the_widgets_dict_directly():
    """The production path: kenforma.gpu.face_pick resolves the face in
    the widget and emits a dict, so the session must take one."""
    s = session()
    assert s.pick({'instance': 'plate_bottom', 'face': 'Plate.top',
                   'point': (0., 0., 0.01), 'reason': None}) is None
    assert s.pick({'instance': 'plate_top', 'face': 'Plate.bottom',
                   'point': (0., 0., 0.), 'reason': None}) is None
    assert s.state == 'ready'
    assert s.choose(KIND_COINCIDENT).name == 'plate_bottom_plate_top'


def test_a_dict_with_no_face_is_refused_with_the_producers_reason():
    got = session().pick({'instance': 'plate_bottom', 'face': None,
                          'point': (0., 0., 0.), 'reason': 'unnamed face'})
    assert isinstance(got, Refusal) and 'unnamed face' in got.message


def test_a_dict_whose_face_the_part_does_not_have_is_still_checked():
    """A resolved name is a shortcut past the geometry, not past the
    checking: the session still asks the part."""
    got = session().pick({'instance': 'plate_bottom', 'face': 'Cut1.gone'})
    assert isinstance(got, Refusal) and 'removed, not active' in got.message


# ── The payload the viewport really emits ─────────────────────────────────────

def test_the_gl_widget_now_emits_our_own_FacePick_class():
    """kenforma.gpu.face_pick used to declare its own FacePick with these
    two fields, with a docstring saying it should become an import of
    ours the moment kenforma/ui/picking.py existed. It has, so it is.
    """
    from kenforma.gpu.face_pick import FacePick as WidgetFacePick

    assert WidgetFacePick is FacePick
    s = session()
    assert s.pick(WidgetFacePick('plate_bottom', 'Plate.top')) is None
    assert s.pick(WidgetFacePick('plate_top', 'Plate.bottom')) is None
    assert s.state == 'ready'
    assert s.choose(KIND_COINCIDENT).name == 'plate_bottom_plate_top'


def test_a_foreign_class_with_the_right_shape_is_still_accepted():
    """The protection the test above used to provide, kept.

    It asserted that the widget's FacePick was *not* ours and was
    accepted anyway — which is what caught an isinstance check that
    refused every real click with "FacePick is not a pick", dead on
    arrival in the running app while every test here passed.

    Now that the widget imports ours, that assertion would pass for the
    wrong reason and an isinstance check could come back unnoticed. So
    the foreign class is declared here instead: the contract is the
    payload's shape, not its identity, and this is the test that says so.
    """
    @dataclass(frozen=True)
    class SomeOtherProducersFacePick:
        instance_name:   str
        face_identifier: str

    assert SomeOtherProducersFacePick is not FacePick
    s = session()
    assert s.pick(SomeOtherProducersFacePick('plate_bottom',
                                             'Plate.top')) is None
    assert s.pick(SomeOtherProducersFacePick('plate_top',
                                             'Plate.bottom')) is None
    assert s.state == 'ready'
    assert s.choose(KIND_COINCIDENT).name == 'plate_bottom_plate_top'


def test_a_look_alike_without_a_face_identifier_is_still_refused():
    """Duck typing must not become 'anything with a name'."""
    class InstanceOnly:
        instance_name = 'plate_bottom'

    got = session().pick(InstanceOnly())
    assert isinstance(got, Refusal) and 'not a pick' in got.message
