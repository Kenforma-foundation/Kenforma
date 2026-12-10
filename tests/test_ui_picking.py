"""Resolving a geometric pick to a named face — kenforma.ui.picking.

Pure Python: no Qt, no OpenGL, no OpenCASCADE. The rule under test is
the one stated in docs/phase-u1-direct-manipulation-outline.md so that
the GPU seat and this seat do not each invent their own.
"""

import math

from kenforma.ui.picking import (
    FaceCandidate,
    FacePick,
    Refusal,
    SurfacePick,
    angle_between_deg,
    from_signal_payload,
    resolve_surface_pick,
)


def plate(instance='plate', z=0.01):
    """The two faces of a thin plate: same plane, opposite normals."""
    return [
        FaceCandidate(instance, 'Plate.top', 'plane', (0., 0., z),
                      normal=(0., 0., 1.)),
        FaceCandidate(instance, 'Plate.bottom', 'plane', (0., 0., z),
                      normal=(0., 0., -1.)),
    ]


# ── Planes ────────────────────────────────────────────────────────────────────

def test_a_pick_on_a_plate_resolves_to_the_face_it_faces():
    hit = SurfacePick('plate', (0.02, -0.03, 0.01), (0., 0., 1.))
    got = resolve_surface_pick(hit, plate())
    assert got == FacePick('plate', 'Plate.top')


def test_the_opposite_normal_picks_the_other_face_of_the_same_plane():
    """The two faces of a plate are told apart by sign and nothing else.

    Both satisfy the distance test exactly; if the normal test were
    parallel-not-co-directed this would be an ambiguity refusal, and
    every mate to a plate would need typing instead.
    """
    hit = SurfacePick('plate', (0.02, -0.03, 0.01), (0., 0., -1.))
    assert resolve_surface_pick(hit, plate()) == FacePick('plate', 'Plate.bottom')


def test_a_point_off_the_plane_resolves_to_nothing_and_says_how_to_fix_it():
    hit = SurfacePick('plate', (0., 0., 0.02), (0., 0., 1.))
    got = resolve_surface_pick(hit, plate())
    assert isinstance(got, Refusal)
    assert 'rename_face' in got.fix


def test_a_tilt_inside_five_degrees_still_resolves():
    tilt = math.radians(4.0)
    hit = SurfacePick('plate', (0., 0., 0.01),
                      (0., math.sin(tilt), math.cos(tilt)))
    assert resolve_surface_pick(hit, plate()) == FacePick('plate', 'Plate.top')


def test_a_tilt_outside_five_degrees_does_not():
    tilt = math.radians(6.0)
    hit = SurfacePick('plate', (0., 0., 0.01),
                      (0., math.sin(tilt), math.cos(tilt)))
    assert isinstance(resolve_surface_pick(hit, plate()), Refusal)


def test_two_matching_candidates_are_refused_by_name_not_guessed():
    """Naming the wrong face writes a mate that solves and is wrong."""
    both = plate() + [FaceCandidate('plate', 'Boss1.top', 'plane',
                                    (0., 0., 0.01), normal=(0., 0., 1.))]
    hit = SurfacePick('plate', (0., 0., 0.01), (0., 0., 1.))
    got = resolve_surface_pick(hit, both)
    assert isinstance(got, Refusal)
    assert 'Boss1.top' in got.message and 'Plate.top' in got.message


def test_candidates_on_other_instances_are_ignored_not_matched():
    """The caller may hand over the whole assembly's faces."""
    others = plate('bolt') + plate('plate')
    hit = SurfacePick('plate', (0., 0., 0.01), (0., 0., 1.))
    assert resolve_surface_pick(hit, others) == FacePick('plate', 'Plate.top')


def test_an_instance_with_no_named_faces_says_so():
    hit = SurfacePick('bolt', (0., 0., 0.01), (0., 0., 1.))
    got = resolve_surface_pick(hit, plate('plate'))
    assert isinstance(got, Refusal)
    assert 'bolt' in got.message and 'no named faces' in got.message


def test_an_unpredicted_surface_kind_never_matches():
    """'other' has no meaning for "the pick is on this surface"."""
    odd = [FaceCandidate('plate', 'Rev1.lateral', 'other', (0., 0., 0.01),
                         normal=(0., 0., 1.))]
    hit = SurfacePick('plate', (0., 0., 0.01), (0., 0., 1.))
    assert isinstance(resolve_surface_pick(hit, odd), Refusal)


def test_a_candidate_built_in_millimetres_does_not_resolve():
    """The 1000x trap, as a test rather than only a warning in the doc.

    ``expected_attrs`` returns millimetres; ``FaceRef.point_local`` is
    metres. A candidate built from the former without converting is
    10 mm off a 10 mm plate — a mate that would still solve, and put
    the part a metre away.
    """
    mm = [FaceCandidate('plate', 'Plate.top', 'plane', (0., 0., 10.0),
                        normal=(0., 0., 1.))]
    hit = SurfacePick('plate', (0., 0., 0.01), (0., 0., 1.))
    assert isinstance(resolve_surface_pick(hit, mm), Refusal)


# ── Cylinders ─────────────────────────────────────────────────────────────────

def bore(identifier='Hole1.wall', radius=0.003):
    return FaceCandidate('block', identifier, 'cylinder', (0., 0., 0.),
                         axis=(0., 0., 1.), radius=radius)


def test_a_click_on_a_bore_resolves_by_radius():
    hit = SurfacePick('block', (0.003, 0., 0.02), (-1., 0., 0.))
    assert resolve_surface_pick(hit, [bore()]) == FacePick('block', 'Hole1.wall')


def test_a_boss_normal_points_outward_and_still_resolves():
    """Inward and outward are both 'on this cylinder'; radius separates."""
    hit = SurfacePick('block', (0.003, 0., 0.02), (1., 0., 0.))
    assert resolve_surface_pick(hit, [bore()]) == FacePick('block', 'Hole1.wall')


def test_two_coaxial_cylinders_are_separated_by_radius():
    got = resolve_surface_pick(
        SurfacePick('block', (0.006, 0., 0.), (1., 0., 0.)),
        [bore('Hole1.wall', 0.003), bore('Counterbore1.wall', 0.006)])
    assert got == FacePick('block', 'Counterbore1.wall')


def test_a_cylinder_missing_its_axis_never_matches():
    broken = FaceCandidate('block', 'Hole1.wall', 'cylinder', (0., 0., 0.),
                           radius=0.003)
    hit = SurfacePick('block', (0.003, 0., 0.), (1., 0., 0.))
    assert isinstance(resolve_surface_pick(hit, [broken]), Refusal)


# ── The angle helper ──────────────────────────────────────────────────────────

def test_a_zero_vector_agrees_with_nothing():
    """No direction must fail every tolerance window, not pass them all."""
    assert angle_between_deg((0., 0., 0.), (0., 0., 1.)) == 180.0


def test_angle_between_is_degrees():
    assert angle_between_deg((1., 0., 0.), (0., 1., 0.)) == 90.0


def test_a_refusal_reads_as_one_sentence():
    got = Refusal('No.', 'Do this.')
    assert str(got) == 'No. Do this.'
    assert str(Refusal('No.')) == 'No.'


# ── The dict the GL widget really emits ───────────────────────────────────────

def test_the_widgets_dict_becomes_a_face_pick():
    """kenforma.gpu.face_pick.FacePick.as_signal_payload's shape."""
    got = from_signal_payload({'instance': 'plate_top', 'face': 'Plate.bottom',
                               'point': (0., 0., 0.01), 'reason': None})
    assert got == FacePick('plate_top', 'Plate.bottom')


def test_a_resolved_instance_with_no_face_carries_the_producers_reason():
    """The widget knows why it could not name the face; this side does not."""
    got = from_signal_payload({'instance': 'plate_top', 'face': None,
                               'point': (0., 0., 0.01),
                               'reason': 'hit beyond the encoded depth range'})
    assert isinstance(got, Refusal)
    assert 'hit beyond the encoded depth range' in got.message
    assert 'rename_face' in got.fix
    from kenforma.ui.named_face_hud import UNNAMED_FACE_CODE
    assert got.error_code == UNNAMED_FACE_CODE


def test_a_ray_that_hit_nothing_is_a_miss_not_a_naming_problem():
    got = from_signal_payload({'instance': None, 'face': None, 'point': None,
                               'reason': 'ray hit nothing'})
    assert isinstance(got, Refusal)
    assert 'missed the model' in got.message


def test_a_payload_with_only_the_keys_that_matter_still_reads():
    """A dict so a field can be added without breaking the connection —
    which cuts both ways: a missing field must not raise either."""
    assert from_signal_payload({'instance': 'a', 'face': 'F.top'}) == \
        FacePick('a', 'F.top')


def test_something_that_is_not_a_dict_is_refused_by_name():
    got = from_signal_payload(('plate_top', 'Plate.bottom'))
    assert isinstance(got, Refusal)
    assert 'instance' in got.fix
