"""
U1 item 2 — click a face, get its identifier.

Cloud tier: ``kenforma.ui.face_inspect`` is the decision half, so what a
click resolves to and what gets said about it are checkable here.

The shared dispatch is the part worth watching. ``as_face_pick`` now
serves both mate mode and this, because two ideas of what a pick is are
the same class of bug the duplicated ``FacePick`` cost this feature a
day for — so these tests feed it every shape the viewport has ever
emitted, and ``tests/test_mate_controller.py`` keeps proving the other
consumer still agrees.
"""

import pytest

from kenforma.ui.face_inspect import FaceReport, inspect
from kenforma.ui.named_face_model import UNKNOWN_KIND, FaceRow
from kenforma.ui.picking import (
    FaceCandidate,
    FacePick,
    Refusal,
    SurfacePick,
    as_face_pick,
    is_face_pick,
    is_surface_pick,
)

TOP = FaceRow(identifier='PlateBody.top', kind='planar', feature='PlateBody')
GONE = FaceRow(identifier='Cut1.bottom', kind='planar', feature='Cut1',
               status='removed')


def lookup(rows):
    """A face_lookup over a fixed table of (instance, identifier)."""
    def look(instance_name, identifier):
        return rows.get((instance_name, identifier))
    return look


PLATE = lookup({
    ('plate_top', 'PlateBody.top'): TOP,
    ('plate_top', 'Cut1.bottom'): GONE,
})


# ── The shared dispatch ───────────────────────────────────────────────────────

def test_a_face_pick_passes_straight_through():
    pick = FacePick('plate_top', 'PlateBody.top')
    assert as_face_pick(pick) is pick


def test_the_dict_the_signal_used_to_carry_still_reads():
    got = as_face_pick({'instance': 'plate_top', 'face': 'PlateBody.top'})
    assert got == FacePick('plate_top', 'PlateBody.top')


def test_a_surface_pick_is_resolved_against_the_candidates():
    candidate = FaceCandidate('plate_top', 'PlateBody.top', 'plane',
                              point=(0., 0., 0.), normal=(0., 0., 1.))
    got = as_face_pick(SurfacePick('plate_top', (0.01, 0.01, 0.),
                                   (0., 0., 1.)), [candidate])
    assert got == FacePick('plate_top', 'PlateBody.top')


def test_a_miss_is_a_refusal_that_says_so():
    got = as_face_pick(None)
    assert isinstance(got, Refusal) and 'missed the model' in got.message


def test_something_that_is_not_a_pick_is_refused_by_type_name():
    got = as_face_pick(42)
    assert isinstance(got, Refusal) and 'int is not a pick' in got.message


def test_an_unnamed_face_is_refused_with_the_rename_call():
    from kenforma.ui.named_face_hud import UNNAMED_FACE_CODE

    got = as_face_pick(FacePick('plate_top', ''))
    assert isinstance(got, Refusal)
    assert 'has no name' in got.message
    assert 'rename_face' in got.fix
    assert got.error_code == UNNAMED_FACE_CODE


def test_a_caller_can_add_why_it_matters_to_the_unnamed_refusal():
    """Mate mode has something to add; the inspector does not. The
    instruction to name the face is the same either way, which is why it
    lives in one place."""
    got = as_face_pick(FacePick('plate_top', ''),
                       unnamed_because='A mate would not survive a rebuild.')
    assert 'rename_face' in got.fix
    assert 'would not survive a rebuild' in got.fix


def test_the_shape_checks_are_shape_and_not_identity():
    """The guard the mate feature paid a day for, at its new address."""
    class SomeOtherProducersFacePick:
        instance_name = 'plate_top'
        face_identifier = 'PlateBody.top'

    assert SomeOtherProducersFacePick is not FacePick
    assert is_face_pick(SomeOtherProducersFacePick()) is True
    assert is_surface_pick(SomeOtherProducersFacePick()) is False


def test_duck_typing_does_not_become_anything_with_a_name():
    class InstanceOnly:
        instance_name = 'plate_top'

    assert is_face_pick(InstanceOnly()) is False


# ── Inspecting ────────────────────────────────────────────────────────────────

def test_a_click_with_no_lookup_reports_the_identifier_on_trust():
    got = inspect(FacePick('plate_top', 'PlateBody.top'))
    assert isinstance(got, FaceReport)
    assert got.identifier == 'PlateBody.top'
    assert got.row is None


def test_a_click_with_a_lookup_reports_the_row():
    got = inspect(FacePick('plate_top', 'PlateBody.top'), face_lookup=PLATE)
    assert got.row is TOP
    assert got.is_active is True


def test_a_face_the_run_does_not_have_is_refused_not_reported():
    """An identifier the part does not carry is not an answer."""
    got = inspect(FacePick('plate_top', 'Nope.top'), face_lookup=PLATE)
    assert isinstance(got, Refusal)
    assert 'has no named face' in got.message
    assert 'F5' in got.fix


def test_a_lookup_that_raises_is_a_refusal_not_a_crash():
    def boom(instance, identifier):
        raise RuntimeError('the registry exploded')

    got = inspect(FacePick('a', 'F.top'), face_lookup=boom)
    assert isinstance(got, Refusal)
    assert 'the registry exploded' in got.message


# ── What it says ──────────────────────────────────────────────────────────────

def test_the_label_names_the_instance_and_the_face():
    got = inspect(FacePick('plate_top', 'PlateBody.top'), face_lookup=PLATE)
    assert got.label == 'plate_top · PlateBody.top'


def test_an_active_face_reads_as_its_name_and_kind():
    message = inspect(FacePick('plate_top', 'PlateBody.top'),
                      face_lookup=PLATE).message()
    assert 'plate_top · PlateBody.top' in message
    assert 'planar' in message


def test_a_removed_face_is_reported_rather_than_refused():
    """Item 1 refuses it; an inspector telling you the face is gone is
    the most useful thing it can say, and refusing withholds exactly the
    fact the user is missing."""
    got = inspect(FacePick('plate_top', 'Cut1.bottom'), face_lookup=PLATE)
    assert isinstance(got, FaceReport)
    assert got.is_active is False
    assert 'REMOVED' in got.message()
    assert 'will not resolve' in got.message()


def test_an_unknown_kind_is_left_out_rather_than_printed_as_a_dash():
    row = FaceRow(identifier='X.top', kind=UNKNOWN_KIND)
    message = inspect(FacePick('a', 'X.top'),
                      face_lookup=lookup({('a', 'X.top'): row})).message()
    assert message == 'a · X.top'


def test_an_alias_is_named_because_that_is_what_the_user_sees_elsewhere():
    row = FaceRow(identifier='Boss1.top', alias='seat', kind='planar')
    message = inspect(FacePick('a', 'Boss1.top'),
                      face_lookup=lookup({('a', 'Boss1.top'): row})).message()
    assert 'alias seat' in message


def test_a_report_with_no_row_still_has_a_message():
    got = inspect(FacePick('plate_top', 'PlateBody.top'))
    assert got.message() == 'plate_top · PlateBody.top'
    assert got.status == ''
    assert got.alias == ''


@pytest.mark.parametrize('payload', [None, 42, FacePick('a', '')])
def test_nothing_that_refuses_produces_a_report(payload):
    assert isinstance(inspect(payload, face_lookup=PLATE), Refusal)
