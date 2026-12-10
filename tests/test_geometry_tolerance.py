"""
tests/test_geometry_tolerance.py
=================================
Phase D7.1 — declaring geometric tolerances on a part.

``kenforma/geometry/tolerance.py``, ``NamedFace.tolerance``,
``Part.tolerances``, ``FeatureControlFrame.of``, and the check that runs
after every registry rebuild. Pure Python: part building and face
propagation need no OCC.

This is ``test_geometry_datum.py``'s twin, deliberately, because the
module is ``datum.py``'s twin. The two rules it exists for are the same
two, one object later:

  1. **A tolerance is a property of the geometry, not of a sheet.**
     Andrew's D7 answer to Q2, on D5-3's argument: a flatness callout is
     a fact about the part, and two sheets that disagree about it are
     two sheets one of which is wrong. So the table is part-scoped and a
     frame on a sheet becomes a *view* of it rather than the definition.

  2. **A tolerance whose face goes away is an error, never a silent
     drop.** With one thing added to the datum version of the argument:
     a drawing missing a datum symbol is visibly missing one, while a
     part whose position tolerance quietly stopped applying to a hole
     looks exactly like a part that never had one.

What is deliberately *not* re-tested here
-----------------------------------------
The Y14.5 semantics — a form tolerance takes no datums, a diametral zone
suits only some characteristics, three datum references at most, no
letter twice in one frame. Every one of those rules lives in
``gdt.FeatureControlFrame.__post_init__``, is tested in
``test_drawing_annotation_gdt.py``, and ``Tolerance`` validates by
*building that frame* rather than by restating them. What is tested here
is that it does — ``TestTheFrameIsTheValidator`` — because a second copy
of those rules is exactly what this arrangement exists to avoid, and a
future refactor that quietly stopped consulting the frame would pass
every other test in this file.

On SPLIT — retired
------------------
As in the datum tests, and for the same reason: the SPLIT branch and
its ``ToleranceFaceSplitError`` guarded a status nothing ever assigned,
and both went with the SPLIT/MERGED model on 2026-09-09. A tolerance on
a face a later feature consumes still refuses, through the consumed
error, which is reachable and tested.
"""

from __future__ import annotations

import warnings

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation.gdt import (
    Characteristic,
    CompositeFrame,
    DatumReference,
    FeatureControlFrame,
    Modifier,
    ToleranceZone,
)
from kenforma.geometry import FaceStatus
from kenforma.geometry.tolerance import (
    Tolerance,
    ToleranceAlreadyDeclaredError,
    ToleranceError,
    ToleranceFaceConsumedError,
    ToleranceNotDeclaredError,
    validate_tolerance_table,
)
from kenforma.geometry._suspension import SuspendedAnnotationWarning
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _plate(name='plate') -> Part:
    """A 40×40×5 mm plate. Six named faces, no OCC needed.

    ``test_geometry_datum.py``'s fixture, kept identical so the two
    files' failures read against the same part.
    """
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _drill(part: Part, name='Cut1') -> Part:
    """Add a through-hole — a second feature, so there is one to
    suppress that is *not* the one carrying the declaration.
    ``test_geometry_datum.py``'s fixture, kept identical."""
    top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

    @part.sketch(top)
    def hole(sk):
        c = sk.point(20.0 * mm, 20.0 * mm)
        sk.circle(c, radius=3.0 * mm, name='h')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(hole, depth=5.0 * mm, name=name)
    return part


FLAT = (Characteristic.FLATNESS, ToleranceZone(0.05))
PERP = (Characteristic.PERPENDICULARITY, ToleranceZone(0.1))


# ── Rule 1: the tolerance belongs to the part ────────────────────────────────

class TestItLivesOnThePart:

    def test_declaring_puts_it_in_the_parts_table(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)

        declared, = part.tolerances
        assert declared.face_id == 'Boss1.top'
        assert declared.characteristic is Characteristic.FLATNESS
        assert declared.zone.value == 0.05

    def test_two_faces_of_one_part_read_the_same_table(self):
        """The whole point of Q2's answer: a drawing reads the part's
        table rather than carrying its own."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)

        assert part.named_face('Boss1.top').tolerances == part.tolerances

    def test_it_returns_the_face_for_chaining(self):
        part = _plate()
        face = part.named_face('Boss1.top')

        assert face.tolerance(*FLAT) is face

    def test_the_table_is_a_copy(self):
        """As ``datums`` is, so the one-per-characteristic rule cannot
        be bypassed by writing into it."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)

        part.tolerances[0].face_id  # readable
        assert isinstance(part.tolerances, tuple)
        assert part.tolerances is not part._tolerances

    def test_a_face_with_no_part_refuses(self):
        """A face from a standalone FaceRegistry. Part-scoped by design
        means there is nowhere to put it."""
        from kenforma.geometry import FaceRegistry, NamedFace

        registry = FaceRegistry()
        face = registry.add(NamedFace(identifier='loose.top',
                                      status=FaceStatus.ACTIVE,
                                      created_by='x'))

        with pytest.raises(ToleranceError, match='no owning Part'):
            face.tolerance(*FLAT)

    def test_and_reading_one_off_it_is_empty_rather_than_an_error(self):
        """Asking is not declaring, so the read side stands down."""
        from kenforma.geometry import FaceRegistry, NamedFace

        face = FaceRegistry().add(NamedFace(identifier='loose.top',
                                            status=FaceStatus.ACTIVE,
                                            created_by='x'))

        assert face.tolerances == ()


class TestOneFaceManyTolerances:
    """Where this differs from a datum, and why."""

    def test_a_located_hole_carries_position_and_perpendicularity(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(*PERP, datums=('A',))
        face.tolerance(Characteristic.POSITION,
                       ToleranceZone(0.2, diametral=True), datums=('A',))

        assert len(face.tolerances) == 2

    def test_but_not_the_same_characteristic_twice(self):
        """Two flatness callouts on one surface are two requirements and
        one of them is wrong — ``DatumLetterInUseError``'s argument."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)

        with pytest.raises(ToleranceAlreadyDeclaredError) as exc:
            part.named_face('Boss1.top').tolerance(
                Characteristic.FLATNESS, ToleranceZone(0.02))

        message = str(exc.value)
        assert 'Boss1.top' in message
        assert 'FLATNESS' in message
        assert '0.050' in message, 'the message says what is already there'
        assert 'clear_tolerance' in message, 'and how to get out'

    def test_the_same_characteristic_on_two_faces_is_fine(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)
        part.named_face('Boss1.bottom').tolerance(*FLAT)

        assert len(part.tolerances) == 2

    def test_they_keep_declaration_order(self):
        """So a part whose features break two at once always reports the
        same one, which is ``validate_datum_table``'s determinism."""
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(*PERP, datums=('A',))
        face.tolerance(Characteristic.PARALLELISM, ToleranceZone(0.3),
                       datums=('A',))

        assert [t.characteristic for t in part.tolerances] == [
            Characteristic.PERPENDICULARITY, Characteristic.PARALLELISM]


class TestClearing:

    def test_clearing_one_characteristic_leaves_the_others(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(*PERP, datums=('A',))
        face.tolerance(Characteristic.PARALLELISM, ToleranceZone(0.3),
                       datums=('A',))

        part.clear_tolerance('Boss1.side_0', Characteristic.PERPENDICULARITY)

        assert [t.characteristic for t in part.tolerances] == [
            Characteristic.PARALLELISM]

    def test_clearing_without_one_clears_the_face(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(*PERP, datums=('A',))
        face.tolerance(Characteristic.PARALLELISM, ToleranceZone(0.3),
                       datums=('A',))

        part.clear_tolerance('Boss1.side_0')

        assert part.tolerances == ()

    def test_it_takes_a_face_as_well_as_an_identifier(self):
        """The errors that send you here quote an identifier; the code
        that calls you usually holds a face."""
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(*FLAT)

        part.clear_tolerance(face)

        assert part.tolerances == ()

    def test_it_is_idempotent(self):
        part = _plate()
        part.clear_tolerance('Boss1.top')
        part.clear_tolerance('Boss1.top', Characteristic.FLATNESS)

        assert part.tolerances == ()

    def test_it_unwedges_a_part(self):
        # Not through suppression any more — that suspends rather than
        # wedging (2026-09-08). A face welded INTERIOR still wedges the
        # part, and clearing is still the way out.
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)
        part._face_registry.transition('Boss1.bottom',
                                       FaceStatus.INTERIOR, 'later')
        with pytest.raises(ToleranceFaceConsumedError):
            validate_tolerance_table(part)

        part.clear_tolerance('Boss1.bottom')
        validate_tolerance_table(part)

        assert part.tolerances == ()


# ── Rule 2: a consumed face is a hard error ──────────────────────────────────

class TestConsumedFaceRefuses:

    def test_a_face_whose_feature_has_gone_raises_on_the_next_rebuild(self):
        # The datum file's case, one object later: the feature that
        # created the face is not in the tree at all. Written against
        # the table because there is no public way to delete a feature,
        # which is the point — this is a restored or hand-edited state,
        # not one a normal edit produces.
        part = _plate()
        part._tolerances.append(
            Tolerance(face_id='Ghost1.top', characteristic=FLAT[0],
                      zone=FLAT[1], created_by='Ghost1'))

        with pytest.raises(ToleranceFaceConsumedError) as exc:
            validate_tolerance_table(part)

        message = str(exc.value)
        assert 'FLATNESS' in message
        assert 'Ghost1.top' in message

    def test_the_error_names_both_ways_out(self):
        part = _plate()
        part._tolerances.append(
            Tolerance(face_id='Ghost1.top', characteristic=FLAT[0],
                      zone=FLAT[1], created_by='Ghost1'))

        with pytest.raises(ToleranceFaceConsumedError) as exc:
            validate_tolerance_table(part)

        message = str(exc.value)
        assert 'part.undo()' in message
        assert 'clear_tolerance' in message

    def test_a_suppressed_feature_elsewhere_does_not_excuse_it(self):
        # The 2026-09-08 exception is about *this* tolerance's feature.
        # Asserted so a later simplification cannot widen it into
        # "something is suppressed, so nothing is wrong".
        part = _plate()
        _drill(part)
        part.named_face('Boss1.bottom').tolerance(*FLAT)
        part._face_registry.transition('Boss1.bottom',
                                       FaceStatus.INTERIOR, 'later')
        part._features[-1].suppressed = True

        with pytest.raises(ToleranceFaceConsumedError):
            validate_tolerance_table(part)

    def test_an_undeclared_face_going_away_is_still_fine(self):
        part = _plate()
        part.suppress(part.get_feature('Boss1'))

        assert part.named_faces() == []

    @pytest.mark.parametrize('status', [
        FaceStatus.INTERIOR, FaceStatus.REMOVED,
    ])
    def test_every_off_boundary_status_refuses(self, status):
        """Folded into one error rather than given three, for the datum
        module's reason: to a reader they are one situation, and the
        message names the actual status."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)
        part._face_registry.find('Boss1.top').status = status

        with pytest.raises(ToleranceFaceConsumedError) as exc:
            validate_tolerance_table(part)

        assert status.value in str(exc.value)

    def test_the_check_is_a_no_op_without_tolerances(self):
        """Every part that predates D7 pays nothing."""
        part = _plate()

        assert part.tolerances == ()
        validate_tolerance_table(part)


# ── Suppression suspends rather than raising (Andrew, 2026-09-08) ────────────

class TestSuppressionSuspends:
    """``test_geometry_datum.py``'s class, one object later.

    The twinning is the point: a tolerance and a datum on the faces of
    one suppressed feature must behave identically, or an author who
    learns the rule from one is surprised by the other.
    """

    def test_suppressing_warns_instead_of_raising(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)

        with pytest.warns(SuspendedAnnotationWarning) as record:
            part.suppress(part.get_feature('Boss1'))

        message = str(record[0].message)
        assert 'FLATNESS' in message
        assert 'Boss1.bottom' in message
        assert "'Boss1'" in message

    def test_the_declaration_survives_and_is_recorded(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)

        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        assert part.tolerances[0].face_id == 'Boss1.bottom'
        suspension = part.suspended_tolerances[0]
        assert (suspension.label, suspension.face_id, suspension.feature) == (
            'FLATNESS', 'Boss1.bottom', 'Boss1')

    def test_unsuppressing_brings_it_back(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        part.unsuppress(part.get_feature('Boss1'))

        assert part.suspended_annotations == ()
        assert part.has_named_face('Boss1.bottom')

    def test_every_tolerance_on_the_feature_is_suspended(self):
        # A face carries several; suspending one and not the others
        # would leave the part half-describing itself.
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)
        part.named_face('Boss1.top').tolerance(*PERP, datums=('A',))

        with pytest.warns(SuspendedAnnotationWarning) as record:
            part.suppress(part.get_feature('Boss1'))

        assert len(record) == 2
        assert {s.face_id for s in part.suspended_tolerances} == {
            'Boss1.bottom', 'Boss1.top'}

    def test_it_warns_once_rather_than_on_every_rebuild(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        with warnings.catch_warnings(record=True) as later:
            warnings.simplefilter('always')
            part._rebuild_face_registry()

        assert [w for w in later
                if issubclass(w.category, SuspendedAnnotationWarning)] == []

    def test_clearing_the_tolerance_drops_the_suspension(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(*FLAT)
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        part.clear_tolerance('Boss1.bottom')
        part._rebuild_face_registry()

        assert part.suspended_annotations == ()

    def test_a_record_without_created_by_falls_back_to_the_prefix(self):
        part = _plate()
        part._tolerances.append(
            Tolerance(face_id='Boss1.bottom', characteristic=FLAT[0],
                      zone=FLAT[1]))

        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        assert part.suspended_tolerances[0].feature == 'Boss1'

    def test_a_datum_and_a_tolerance_suspend_together(self):
        # The pair an author actually has: datum A and a flatness
        # callout on faces of one feature. Both suspend, both come
        # back, and ``suspended_annotations`` lists datums first.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(*FLAT)

        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        assert [s.kind for s in part.suspended_annotations] == ['datum',
                                                                'tolerance']
        part.unsuppress(part.get_feature('Boss1'))
        assert part.suspended_annotations == ()


# ── The frame is the validator ───────────────────────────────────────────────

class TestTheFrameIsTheValidator:
    """``Tolerance`` checks itself by building the
    ``FeatureControlFrame`` a sheet would draw and letting *its* rules
    refuse. These say it does, because a second copy of the Y14.5
    semantics is exactly what that arrangement avoids — and a refactor
    that quietly stopped consulting the frame would pass every other
    test in this file."""

    def test_a_form_tolerance_citing_datums_is_refused(self):
        part = _plate()

        with pytest.raises(ValueError, match='form tolerance'):
            part.named_face('Boss1.top').tolerance(*FLAT, datums=('A',))

    def test_a_diametral_zone_on_flatness_is_refused(self):
        part = _plate()

        with pytest.raises(ValueError, match='diametral'):
            part.named_face('Boss1.top').tolerance(
                Characteristic.FLATNESS, ToleranceZone(0.05, diametral=True))

    def test_a_fourth_datum_reference_is_refused(self):
        part = _plate()

        with pytest.raises(ValueError):
            part.named_face('Boss1.side_0').tolerance(
                Characteristic.POSITION, ToleranceZone(0.2),
                datums=('A', 'B', 'C', 'D'))

    def test_a_repeated_letter_in_one_frame_is_refused(self):
        part = _plate()

        with pytest.raises(ValueError, match='distinct'):
            part.named_face('Boss1.side_0').tolerance(
                Characteristic.POSITION, ToleranceZone(0.2),
                datums=('A', 'A'))

    def test_nothing_is_left_behind_by_a_refusal(self):
        """The frame is built before the table is touched, so a refused
        declaration does not half-land."""
        part = _plate()
        with pytest.raises(ValueError):
            part.named_face('Boss1.top').tolerance(*FLAT, datums=('A',))

        assert part.tolerances == ()

    def test_a_bare_letter_is_wrapped(self):
        """The frame refuses one, telling you to wrap it — right for an
        annotation typed by hand. On the part side the letters come from
        a tuple beside the datum declarations, and writing
        DatumReference three times to say ('A', 'B', 'C') buys nothing.
        """
        part = _plate()
        part.named_face('Boss1.side_0').tolerance(
            Characteristic.POSITION, ToleranceZone(0.2), datums=('A', 'B'))

        declared, = part.tolerances
        assert all(isinstance(d, DatumReference) for d in declared.datums)
        assert [d.letter for d in declared.datums] == ['A', 'B']

    def test_a_wrapped_one_keeps_its_modifier(self):
        part = _plate()
        part.named_face('Boss1.side_0').tolerance(
            Characteristic.POSITION, ToleranceZone(0.2),
            datums=('A', DatumReference('B', Modifier.MMC)))

        declared, = part.tolerances
        assert declared.datums[1].modifier is Modifier.MMC

    def test_datum_mmc_marks_the_named_letter(self):
        part = _plate()
        part.named_face('Boss1.side_0').tolerance(
            Characteristic.POSITION, ToleranceZone(0.2),
            datums=('A', 'B', 'C'), datum_mmc='B')

        declared, = part.tolerances
        assert [d.mmc for d in declared.datums] == [False, True, False]
        assert declared.datums[1].as_text() == 'BⓂ'
        assert 'BⓂ' in str(declared)

    def test_datum_lmc_marks_the_named_letter(self):
        part = _plate()
        part.named_face('Boss1.side_0').tolerance(
            Characteristic.POSITION, ToleranceZone(0.2),
            datums=('A', 'B'), datum_lmc=('B',))

        declared, = part.tolerances
        assert declared.datums[1].lmc is True
        assert declared.datums[1].as_text() == 'BⓁ'

    def test_datum_mmc_on_an_unknown_letter_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not in datums'):
            part.named_face('Boss1.side_0').tolerance(
                Characteristic.POSITION, ToleranceZone(0.2),
                datums=('A', 'B'), datum_mmc='C')
        assert part.tolerances == ()

    def test_datum_mmc_and_lmc_on_the_same_letter_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='MMC and LMC'):
            part.named_face('Boss1.side_0').tolerance(
                Characteristic.POSITION, ToleranceZone(0.2),
                datums=('A', 'B'), datum_mmc='B', datum_lmc='B')
        assert part.tolerances == ()

    def test_the_face_id_must_be_a_real_identifier(self):
        with pytest.raises(ValueError, match='face_id'):
            Tolerance(face_id='', characteristic=Characteristic.FLATNESS,
                      zone=ToleranceZone(0.05))


# ── The drawing reads it ─────────────────────────────────────────────────────

class TestFeatureControlFrameOf:

    def test_it_draws_what_the_part_declares(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(*FLAT)

        frame = FeatureControlFrame.of(face, pos=(100.0, 100.0))

        assert frame.characteristic is Characteristic.FLATNESS
        assert frame.zone.value == 0.05
        assert frame.as_text() == '|⏥|0.050|'

    def test_the_datums_come_across_with_their_modifiers(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(Characteristic.POSITION,
                       ToleranceZone(0.2, diametral=True, modifier=Modifier.MMC),
                       datums=('A', DatumReference('B', Modifier.MMC), 'C'))

        frame = FeatureControlFrame.of(face, pos=(1.0, 1.0))

        assert frame.as_text() == '|⌖|⌀0.200 Ⓜ|A|BⓂ|C|'

    def test_the_datums_come_across_with_leftover_mmc(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.2, diametral=True),
            datums=('A', 'B', 'C'),
            datum_mmc='B')

        frame = FeatureControlFrame.of(face, pos=(1.0, 1.0))

        assert frame.datums[1].mmc is True
        assert frame.as_text() == '|⌖|⌀0.200|A|BⓂ|C|'
        assert frame.as_text(ascii_only=True) == '|POS|D0.200|A|B(M)|C|'

    def test_where_it_is_drawn_is_still_the_sheets_business(self):
        """Where a tolerance is *declared* is a fact about the part;
        where it is *drawn* is a fact about the sheet."""
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(*FLAT)
        anchor = object()

        frame = FeatureControlFrame.of(face, applies_to=anchor, pos=(7.0, 8.0))

        assert frame.applies_to is anchor
        assert frame.pos == (7.0, 8.0)

    def test_a_face_declaring_nothing_is_refused(self):
        """A frame that silently drew a tolerance nobody declared would
        be a requirement invented by the drawing."""
        part = _plate()

        with pytest.raises(ToleranceNotDeclaredError) as exc:
            FeatureControlFrame.of(part.named_face('Boss1.top'))

        assert 'declares no geometric tolerance' in str(exc.value)

    def test_two_declared_and_no_characteristic_is_refused(self):
        """Guessing which of a hole's two tolerances a bare call meant
        is the silent wrongness a released drawing cannot carry."""
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(*PERP, datums=('A',))
        face.tolerance(Characteristic.POSITION, ToleranceZone(0.2),
                       datums=('A',))

        with pytest.raises(ToleranceNotDeclaredError) as exc:
            FeatureControlFrame.of(face)

        message = str(exc.value)
        assert 'PERPENDICULARITY' in message and 'POSITION' in message

    def test_naming_the_characteristic_picks_one(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(*PERP, datums=('A',))
        face.tolerance(Characteristic.POSITION, ToleranceZone(0.2),
                       datums=('A',))

        frame = FeatureControlFrame.of(face, Characteristic.POSITION)

        assert frame.characteristic is Characteristic.POSITION

    def test_asking_for_one_that_is_not_there_lists_what_is(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(*FLAT)

        with pytest.raises(ToleranceNotDeclaredError) as exc:
            FeatureControlFrame.of(face, Characteristic.CYLINDRICITY)

        message = str(exc.value)
        assert 'CYLINDRICITY' in message
        assert 'FLATNESS' in message, 'and says what it does declare'

    def test_the_refusal_is_a_value_error_too(self):
        """It is raised while *building* a frame, and every other
        refusal at that moment is a ValueError."""
        part = _plate()

        with pytest.raises(ValueError):
            FeatureControlFrame.of(part.named_face('Boss1.top'))

    def test_building_a_frame_directly_still_works(self):
        """A part that declares nothing is not a wrong part; it is a
        part nobody has done MBD for."""
        frame = FeatureControlFrame(characteristic=Characteristic.FLATNESS,
                                    zone=ToleranceZone(0.05),
                                    pos=(10.0, 10.0))

        assert frame.as_text() == '|⏥|0.050|'


# ── Y14.5 composite (Wave 162) ───────────────────────────────────────────────

class TestCompositeTolerance:
    """Part-scoped Y14.5 composite FCF. Not full D7.

    One characteristic, two segments, one table row. Overlay
    stacked box stays #1029. ``FeatureControlFrame.of`` stays
    the upper segment. ``CompositeFrame.of`` is the Wave 227
    leftover that consumes the stacked box.
    """

    def test_a_composite_is_one_declaration(self):
        from kenforma.drawing.annotation.gdt import CompositeFrame
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        face = part.named_face('Boss1.top').tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A', 'B', 'C'),
            composite=ToleranceZone(0.1, diametral=True),
            composite_datums=('A',),
        )
        declared, = part.tolerances
        assert declared.is_composite is True
        assert declared.composite.value == pytest.approx(0.1)
        assert [d.letter for d in declared.composite_datums] == ['A']
        assert face.tolerances == (declared,)
        frame = frame_for_tolerance(declared)
        assert isinstance(frame, CompositeFrame)
        assert frame.as_text(ascii_only=True) == (
            '|POS|D0.500|A|B|C| // |POS|D0.100|A|')

    def test_of_stays_the_upper_segment(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A', 'B', 'C'),
            composite=ToleranceZone(0.1, diametral=True),
            composite_datums=('A',),
        )
        frame = FeatureControlFrame.of(face)
        assert isinstance(frame, FeatureControlFrame)
        assert frame.as_text(ascii_only=True) == '|POS|D0.500|A|B|C|'

    def test_composite_of_consumes_both_segments(self):
        """Wave 227 leftover: the shop-sheet stacked box."""
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A', 'B', 'C'),
            composite=ToleranceZone(0.1, diametral=True),
            composite_datums=('A',),
        )
        frame = CompositeFrame.of(face, pos=(100.0, 80.0))
        assert isinstance(frame, CompositeFrame)
        assert frame.pos == (100.0, 80.0)
        assert frame.as_text(ascii_only=True) == (
            '|POS|D0.500|A|B|C| // |POS|D0.100|A|')
        assert frame.upper.zone.value == pytest.approx(0.5)
        assert frame.lower.zone.value == pytest.approx(0.1)
        assert [d.letter for d in frame.lower.datums] == ['A']

    def test_composite_of_where_it_is_drawn_is_the_sheets_business(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A',),
            composite=ToleranceZone(0.1, diametral=True),
        )
        anchor = object()
        frame = CompositeFrame.of(face, applies_to=anchor, pos=(7.0, 8.0))
        assert frame.applies_to is anchor
        assert frame.pos == (7.0, 8.0)

    def test_composite_of_a_single_row_is_refused(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(*FLAT)
        with pytest.raises(ToleranceNotDeclaredError, match='no composite'):
            CompositeFrame.of(face)

    def test_composite_of_nothing_declared_is_refused(self):
        part = _plate()
        with pytest.raises(ToleranceNotDeclaredError,
                           match='declares no geometric tolerance'):
            CompositeFrame.of(part.named_face('Boss1.top'))

    def test_composite_of_two_declared_and_no_characteristic_is_refused(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A',),
            composite=ToleranceZone(0.1, diametral=True),
        )
        face.tolerance(
            Characteristic.PERPENDICULARITY,
            ToleranceZone(0.2),
            datums=('A',),
            composite=ToleranceZone(0.05),
        )
        with pytest.raises(ToleranceNotDeclaredError) as exc:
            CompositeFrame.of(face)
        message = str(exc.value)
        assert 'POSITION' in message and 'PERPENDICULARITY' in message

    def test_composite_of_naming_the_characteristic_picks_one(self):
        part = _plate()
        face = part.named_face('Boss1.side_0')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A',),
            composite=ToleranceZone(0.1, diametral=True),
        )
        face.tolerance(
            Characteristic.PERPENDICULARITY,
            ToleranceZone(0.2),
            datums=('A',),
            composite=ToleranceZone(0.05),
        )
        frame = CompositeFrame.of(face, Characteristic.POSITION)
        assert frame.characteristic is Characteristic.POSITION
        assert frame.lower.zone.value == pytest.approx(0.1)

    def test_composite_of_asking_for_one_that_is_not_there_lists_what_is(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A',),
            composite=ToleranceZone(0.1, diametral=True),
        )
        with pytest.raises(ToleranceNotDeclaredError) as exc:
            CompositeFrame.of(face, Characteristic.PERPENDICULARITY)
        message = str(exc.value)
        assert 'PERPENDICULARITY' in message
        assert 'POSITION' in message

    def test_composite_of_the_refusal_is_a_value_error_too(self):
        part = _plate()
        with pytest.raises(ValueError):
            CompositeFrame.of(part.named_face('Boss1.top'))

    def test_a_looser_lower_segment_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='tighter'):
            part.named_face('Boss1.top').tolerance(
                Characteristic.POSITION,
                ToleranceZone(0.1, diametral=True),
                datums=('A',),
                composite=ToleranceZone(0.5, diametral=True),
            )

    def test_composite_datums_need_the_lower_zone(self):
        part = _plate()
        with pytest.raises(ValueError, match='composite='):
            part.named_face('Boss1.top').tolerance(
                Characteristic.POSITION,
                ToleranceZone(0.5, diametral=True),
                datums=('A', 'B'),
                composite_datums=('A',),
            )

    def test_a_single_frame_is_not_composite(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)
        declared, = part.tolerances
        assert declared.is_composite is False
        assert declared.composite is None

    def test_same_characteristic_twice_is_still_refused(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A',),
            composite=ToleranceZone(0.1, diametral=True),
        )
        with pytest.raises(ToleranceAlreadyDeclaredError, match='POSITION'):
            part.named_face('Boss1.top').tolerance(
                Characteristic.POSITION, ToleranceZone(0.2, diametral=True),
                datums=('A',))
