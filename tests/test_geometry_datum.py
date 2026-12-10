"""
tests/test_geometry_datum.py
============================
Phase D5.1 — declaring datums on a part.

``kenforma/geometry/datum.py``, ``NamedFace.as_datum``, ``Part.datums``,
and the check that runs after every registry rebuild. Pure Python: part
building and face propagation need no OCC, and the one thing that does
— deriving a datum's kind from the surface — is covered in
``test_geometry_datum_occ.py``.

What this is really testing
---------------------------
Not "does the dict work". Two rules that the design doc argues for at
length, because getting either wrong ships a wrong drawing that looks
right:

  1. **A datum is a property of the geometry, not of a sheet** (D5-3).
     Two drawings of one part must not be able to disagree about which
     face is datum A, so the table is part-scoped, one letter names one
     face, and one face carries one letter.

  2. **A datum whose face goes away is an error, never a silent drop**
     (D5-4, D5-5). ``Part._rebuild_face_registry`` throws the registry
     away on every feature registration and re-applies aliases
     afterwards, dropping any that no longer resolve. That is right for
     a display name. For a datum it would leave a released drawing
     citing a reference frame that points at nothing — the shape of
     failure that cost ``coffee_mug.kendraw`` its only dimension for
     months (PR #29). So the table is not rebuilt at all; it is
     re-checked, and it raises.

On SPLIT — retired
------------------
There was a class here driving ``validate_datum_table`` against a
registry transitioned to SPLIT by hand, because no propagator produced
that status. It never did: SPLIT
and MERGED were retired with the rest of that model on 2026-09-09,
having been unassignable since D1 replaced them with "one name owns
several OCC faces". A cut that divides a datum surface leaves the datum
ACTIVE and still citable, which is the behaviour that model was chosen
for. The INTERIOR and gone-away paths are exercised end to end through
real part edits, and they are the ones that can happen.
"""

from __future__ import annotations

import warnings

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import FaceStatus, FaceRegistry, NamedFace
from kenforma.geometry.datum import (
    DATUM_KIND_AXIS,
    DATUM_KIND_PLANE,
    DATUM_KIND_POINT,
    DATUM_KINDS,
    Datum,
    DatumError,
    DatumFaceConsumedError,
    DatumLetterInUseError,
    DatumTargetNotDeclaredError,
    DatumTargetNotOnDatumError,
    DeclaredDatumTarget,
    FaceAlreadyDatumError,
    declared_datum_target_for,
    target_is_view_of,
    validate_datum_table,
)
from kenforma.geometry._suspension import SuspendedAnnotationWarning
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _plate(name='plate') -> Part:
    """A 40×40×5 mm plate. Six named faces, no OCC needed."""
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
    """Add a through-hole. A second feature, so the registry rebuilds
    and the undo stack gains an entry."""
    top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

    @part.sketch(top)
    def hole(sk):
        c = sk.point(20.0 * mm, 20.0 * mm)
        sk.circle(c, radius=3.0 * mm, name='h')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(hole, depth=5.0 * mm, name=name)
    return part


# ── The Datum value ───────────────────────────────────────────────────────────

class TestDatumValue:

    def test_holds_letter_face_and_kind(self):
        d = Datum(letter='A', face_id='Boss1.bottom')
        assert (d.letter, d.face_id, d.kind) == ('A', 'Boss1.bottom',
                                                 DATUM_KIND_PLANE)

    def test_letter_is_normalised_by_the_shared_rule(self):
        # The same validate_datum_letter D5.2 shipped, so a letter that
        # is legal to declare is legal to reference and vice versa.
        assert Datum(letter=' b ', face_id='f').letter == 'B'

    @pytest.mark.parametrize('letter', ['I', 'O', 'Q', 'i', 'o', 'q'])
    def test_reserved_letters_are_refused(self, letter):
        # Y14.5 excludes I, O and Q because they read as 1 and 0.
        with pytest.raises(ValueError, match='reserved'):
            Datum(letter=letter, face_id='f')

    @pytest.mark.parametrize('letter', ['AB', '', '1', '?'])
    def test_non_letters_are_refused(self, letter):
        with pytest.raises(ValueError, match='single letter'):
            Datum(letter=letter, face_id='f')

    def test_face_id_is_required(self):
        with pytest.raises(ValueError, match='face_id'):
            Datum(letter='A', face_id='')

    def test_kind_must_be_one_of_three(self):
        with pytest.raises(ValueError, match='kind'):
            Datum(letter='A', face_id='f', kind='surface')

    def test_the_three_kinds(self):
        # A cylindrical datum feature establishes an axis, not a
        # surface — which is why kind is carried rather than assumed.
        assert DATUM_KINDS == {DATUM_KIND_PLANE, DATUM_KIND_AXIS,
                               DATUM_KIND_POINT}

    def test_is_frozen(self):
        d = Datum(letter='A', face_id='f')
        with pytest.raises(Exception):
            d.letter = 'B'

    def test_str_reads_as_a_declaration(self):
        assert str(Datum('A', 'Boss1.bottom')) == 'A → Boss1.bottom (plane)'

    def test_holds_a_face_identifier_not_a_face(self):
        # The registry is rebuilt from scratch on every feature
        # registration, so a held NamedFace would go stale. The
        # identifier is the stable reference.
        d = _plate().named_face('Boss1.bottom').as_datum('A').datum
        assert isinstance(d.face_id, str)


# ── Declaring ─────────────────────────────────────────────────────────────────

class TestAsDatum:

    def test_declares_and_returns_the_face_for_chaining(self):
        part = _plate()
        face = part.named_face('Boss1.bottom')
        assert face.as_datum('A') is face
        assert part.datums['A'].face_id == 'Boss1.bottom'

    def test_the_face_reads_its_own_datum_back(self):
        part = _plate()
        face = part.named_face('Boss1.bottom')
        face.as_datum('A')
        assert part.named_face('Boss1.bottom').datum.letter == 'A'

    def test_a_face_with_no_datum_reads_none(self):
        assert _plate().named_face('Boss1.top').datum is None

    def test_a_full_three_datum_reference_frame(self):
        # The bracket's, per design doc §10 answer 1.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.side_3').as_datum('B')
        part.named_face('Boss1.side_0').as_datum('C')
        assert sorted(part.datums) == ['A', 'B', 'C']

    def test_the_letter_is_normalised(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('a')
        assert 'A' in part.datums

    def test_an_explicit_kind_wins_over_derivation(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A', kind=DATUM_KIND_AXIS)
        assert part.datums['A'].kind == DATUM_KIND_AXIS

    def test_kind_falls_back_to_plane_without_occ(self):
        # Derivation reads the matched OCC surface; with no OCC it
        # cannot, and a plane is both the common datum feature and the
        # safer reading to be wrong about — it measures from the
        # surface rather than from a derived axis.
        assert _plate().named_face('Boss1.bottom').as_datum('A') \
            .datum.kind == DATUM_KIND_PLANE

    def test_redeclaring_the_same_letter_on_the_same_face_is_a_no_op(self):
        part = _plate()
        face = part.named_face('Boss1.bottom')
        face.as_datum('A')
        face.as_datum('A')
        assert list(part.datums) == ['A']

    def test_one_letter_names_one_face(self):
        # A reference frame is only unambiguous if each letter names one
        # feature.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.raises(DatumLetterInUseError) as exc:
            part.named_face('Boss1.top').as_datum('A')
        assert 'Boss1.bottom' in str(exc.value)

    def test_one_face_carries_one_letter(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.raises(FaceAlreadyDatumError, match='one letter'):
            part.named_face('Boss1.bottom').as_datum('B')

    def test_reserved_letters_are_refused_at_declaration(self):
        with pytest.raises(ValueError, match='reserved'):
            _plate().named_face('Boss1.bottom').as_datum('O')

    def test_a_face_with_no_part_cannot_carry_a_datum(self):
        # A datum is part-scoped by design; a face from a standalone
        # registry has no table to write into, and saying so beats an
        # AttributeError.
        reg = FaceRegistry()
        face = reg.add(NamedFace(identifier='x.top',
                                 status=FaceStatus.ACTIVE, created_by='x'))
        with pytest.raises(DatumError, match='part-scoped'):
            face.as_datum('A')
        assert face.datum is None


# ── Reading back ──────────────────────────────────────────────────────────────

class TestPartDatumAPI:

    def test_datums_is_empty_on_a_fresh_part(self):
        assert _plate().datums == {}

    def test_datums_returns_a_copy(self):
        # The letter rules and the one-letter-per-face rule cannot be
        # bypassed by writing into the table.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.datums['Z'] = 'nonsense'
        assert list(part.datums) == ['A']

    def test_lookup_by_letter(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        assert part.datum('a').face_id == 'Boss1.bottom'

    def test_lookup_names_what_is_declared(self):
        # A typo should read as a typo, not as a missing feature.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.raises(KeyError) as exc:
            part.datum('B')
        assert 'Declared: A' in str(exc.value)

    def test_clear_datum_is_idempotent(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.clear_datum('A')
        part.clear_datum('A')
        assert part.datums == {}

    def test_clearing_frees_the_letter_and_the_face(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.clear_datum('A')
        part.named_face('Boss1.top').as_datum('A')
        assert part.datums['A'].face_id == 'Boss1.top'


# ── D5-4: surviving the registry rebuild ──────────────────────────────────────

class TestDatumsSurviveTheRebuild:
    """``_rebuild_face_registry`` runs on every feature registration."""

    def test_a_datum_survives_a_later_feature(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        _drill(part)
        assert part.datums['A'].face_id == 'Boss1.bottom'

    def test_a_datum_survives_undo_and_redo_of_a_later_feature(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').as_datum('B')
        _drill(part)                    # a feature op, so undoable

        assert part.undo() is True
        assert sorted(part.datums) == ['A', 'B']
        assert part.redo() is True
        assert sorted(part.datums) == ['A', 'B']

    def test_as_datum_is_not_itself_undoable(self):
        # Undo in this codebase is feature-tree-scoped: ``rename_face``
        # does not push an undo entry either, so undoing after setting
        # an alias rolls back to the last *feature* operation and the
        # alias goes with it. Datums follow the same rule rather than
        # inventing a second one — asserted here because it is a real
        # semantic a caller can be surprised by, not an accident.
        part = _plate()
        part.rename_face('Boss1.side_0', 'flank')
        part.named_face('Boss1.bottom').as_datum('A')

        assert part.undo() is True      # back past the extrude
        assert part.datums == {}
        assert part.aliases() == {}

    def test_the_check_is_a_no_op_without_datums(self):
        # Every part that predates D5.1 pays nothing.
        part = _plate()
        assert part.datums == {}
        validate_datum_table(part)


# ── D5-5: a consumed face is a hard error ─────────────────────────────────────

class TestConsumedFaceRefuses:

    def test_a_face_whose_feature_has_gone_raises_on_the_next_rebuild(self):
        # The message's own case: the feature that created the face is
        # not in the tree at all. An alias in this position is dropped
        # silently; a datum must not be, or the drawing goes on citing
        # a reference frame that points at nothing.
        #
        # Written against the table directly because there is no public
        # way to delete a feature — which is the point: this is the
        # state a restored or hand-edited part can be in, not one a
        # normal edit produces.
        part = _plate()
        part._datums['A'] = Datum(letter='A', face_id='Ghost1.top',
                                  created_by='Ghost1')
        with pytest.raises(DatumFaceConsumedError) as exc:
            validate_datum_table(part)
        message = str(exc.value)
        assert 'Datum A' in message
        assert 'Ghost1.top' in message

    def test_the_error_names_both_ways_out(self):
        # Raising leaves the feature applied and the datum dangling, so
        # every later rebuild raises again. That is deliberate, and the
        # message has to say how to get unstuck.
        part = _plate()
        part._datums['A'] = Datum(letter='A', face_id='Ghost1.top',
                                  created_by='Ghost1')
        with pytest.raises(DatumFaceConsumedError) as exc:
            validate_datum_table(part)
        message = str(exc.value)
        assert 'part.undo()' in message
        assert 'clear_datum' in message

    def test_a_suppressed_feature_elsewhere_does_not_excuse_it(self):
        # The narrow shape of the 2026-09-08 exception, asserted so a
        # later simplification cannot widen it to "something is
        # suppressed, so nothing is wrong". The datum's own feature is
        # active; another one being off is beside the point.
        part = _plate()
        _drill(part)
        part.named_face('Boss1.bottom').as_datum('A')
        part._face_registry.transition('Boss1.bottom',
                                       FaceStatus.INTERIOR, 'later')
        part._features[-1].suppressed = True
        with pytest.raises(DatumFaceConsumedError):
            validate_datum_table(part)

    def test_an_undeclared_face_going_away_is_still_fine(self):
        # The check only speaks about faces someone declared. Everything
        # else keeps the pre-D5.1 behaviour.
        part = _plate()
        part.suppress(part.get_feature('Boss1'))
        assert part.named_faces() == []

    @pytest.mark.parametrize('status', [
        FaceStatus.INTERIOR, FaceStatus.REMOVED,
    ])
    def test_every_off_boundary_status_refuses(self, status):
        # D5-5 names INTERIOR. REMOVED and MERGED are folded in rather
        # than given their own error: to the reader they are one
        # situation — the face you declared is not there any more — and
        # the message names the actual status.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part._face_registry.transition('Boss1.bottom', status, 'later_feature')
        with pytest.raises(DatumFaceConsumedError) as exc:
            validate_datum_table(part)
        assert status.value in str(exc.value)

    def test_checks_in_letter_order(self):
        # Two broken datums must always report the same one, or the
        # error a user sees depends on dict ordering.
        part = _plate()
        part.named_face('Boss1.top').as_datum('B')
        part.named_face('Boss1.bottom').as_datum('A')
        part._face_registry.transition('Boss1.top', FaceStatus.REMOVED, 'f')
        part._face_registry.transition('Boss1.bottom', FaceStatus.REMOVED, 'f')
        with pytest.raises(DatumFaceConsumedError, match='Datum A'):
            validate_datum_table(part)


# ── Suppression suspends rather than raising (Andrew, 2026-09-08) ─────────────

class TestSuppressionSuspends:
    """The one exception to the rule above, and the reason it is safe.

    Suppressing a feature is a normal, reversible edit. Making it an
    error the author can only escape by clearing the declaration was
    too strict — the datum is not dangling, it is waiting for a toggle.
    So the declaration stays, it warns naming the face *and* the
    feature, and ``unsuppress`` puts it back. What keeps that honest is
    the export/release asymmetry, tested in
    ``tests/test_drawing_suspended_release.py``: a draft renders, a
    release refuses.
    """

    def test_suppressing_warns_instead_of_raising(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.warns(SuspendedAnnotationWarning) as record:
            part.suppress(part.get_feature('Boss1'))
        message = str(record[0].message)
        # Both, because "datum A is suspended" without the feature
        # leaves the author hunting for the toggle that did it.
        assert 'Boss1.bottom' in message
        assert "'Boss1'" in message

    def test_the_declaration_survives(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        assert part.datums['A'].face_id == 'Boss1.bottom'

    def test_the_part_records_what_is_suspended(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        suspension = part.suspended_datums['A']
        assert (suspension.face_id, suspension.feature) == ('Boss1.bottom',
                                                            'Boss1')
        assert part.suspended_annotations == (suspension,)

    def test_unsuppressing_brings_it_back(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        part.unsuppress(part.get_feature('Boss1'))
        assert part.suspended_annotations == ()
        assert part.has_named_face('Boss1.bottom')
        assert part.datums['A'].face_id == 'Boss1.bottom'

    def test_it_warns_once_rather_than_on_every_rebuild(self):
        # The state is recomputed on every rebuild; the *warning* is
        # the transition into it. Otherwise every subsequent feature
        # registration would re-announce a suppression the author made
        # deliberately half an hour ago.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        with warnings.catch_warnings(record=True) as later:
            warnings.simplefilter('always')
            part._rebuild_face_registry()
        assert [w for w in later
                if issubclass(w.category, SuspendedAnnotationWarning)] == []

    def test_clearing_the_datum_drops_the_suspension(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        part.clear_datum('A')
        part._rebuild_face_registry()
        assert part.suspended_annotations == ()

    def test_a_record_without_created_by_falls_back_to_the_prefix(self):
        # A datum restored from a state that predates the field. The
        # identifier's own prefix is the feature by convention, which
        # is why it is the fallback and not the primary.
        part = _plate()
        part._datums['A'] = Datum(letter='A', face_id='Boss1.bottom')
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        assert part.suspended_datums['A'].feature == 'Boss1'

    def test_the_rollback_bar_is_not_suppression_and_leaves_faces_alone(self):
        # Checked rather than assumed, because the decision speaks only
        # about suppression and the obvious worry is that the rollback
        # bar is the same situation under another name. It is not:
        # propagation honours ``suppressed`` and ignores the bar
        # (``_propagation.propagate_all``), so a rolled-back part keeps
        # every named face and there is nothing to suspend.
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.rollback_to('base')
        assert part.active_features == [part.get_feature('base')]
        assert part.has_named_face('Boss1.bottom')
        assert part.suspended_annotations == ()


# ── D5-5: a split face is an error, never a migration ─────────────────────────

# ── The D5.3 render-time check goes live ──────────────────────────────────────

def test_a_declared_table_activates_the_frame_datum_check():
    """D5.3 shipped a render-time check that stands down when no part
    can answer "which letters are declared". D5.1 is what makes a part
    able to answer, so the check must now fire — this is the seam
    between the two commits, and neither test file alone covers it."""
    from kenforma.drawing import Drawing, OrthographicView, Sheet
    from kenforma.drawing.annotation.gdt import (
        Characteristic, DatumReference, FeatureControlFrame, ToleranceZone,
        _anchor_frame, _declared_datum_letters,
    )
    from kenforma.drawing.backend._backend_base import AnchorUnresolved

    part = _plate()
    part.named_face('Boss1.bottom').as_datum('A')
    part.named_face('Boss1.side_3').as_datum('B')

    drawing = Drawing(sheet=Sheet.B())
    drawing.views.append(
        OrthographicView(part=part, projection='top', pos=(150.0, 150.0)))

    # Before D5.1 this returned None — "no part in this drawing knows
    # about datums" — and the check stood down.
    assert _declared_datum_letters(drawing) == frozenset({'A', 'B'})

    # The anchoring pass rather than a full render: resolving the frame
    # is what runs the check, and rendering the view would need OCC.
    ok = FeatureControlFrame(
        characteristic=Characteristic.POSITION,
        zone=ToleranceZone(0.1, diametral=True),
        datums=(DatumReference('A'), DatumReference('B')),
        pos=(120.0, 120.0),
    )
    _anchor_frame(ok, drawing, ascii_only=False)

    undeclared = FeatureControlFrame(
        characteristic=Characteristic.POSITION,
        zone=ToleranceZone(0.1, diametral=True),
        datums=(DatumReference('A'), DatumReference('C')),
        pos=(120.0, 120.0),
    )
    with pytest.raises(AnchorUnresolved, match='datum C'):
        _anchor_frame(undeclared, drawing, ascii_only=False)


class TestDeclaredDatumTarget:
    """Y14.5 §4.24 part-scoped datum target. Not full D7."""

    def test_a_point_target_needs_the_letter_first(self):
        part = _plate()
        with pytest.raises(DatumTargetNotOnDatumError, match='as_datum'):
            part.named_face('Boss1.top').datum_target(1)
        part.named_face('Boss1.top').as_datum('A')
        face = part.named_face('Boss1.top').datum_target(1)
        (target,) = part.datum_targets
        assert target.letter == 'A'
        assert target.index == 1
        assert target.is_point is True
        assert target.label == 'A1'
        assert target.as_text() == 'A1'
        assert target.face_id == 'Boss1.top'
        assert face.datum_targets == (target,)

    def test_an_area_target_letters_the_diameter(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(2, area=6.0)
        (target,) = part.datum_targets
        assert target.is_point is False
        assert target.area == pytest.approx(6.0)
        assert target.as_text() == 'A2 ⌀6.000'
        assert target.as_text(ascii_only=True) == 'A2 D6.000'

    def test_index_is_one_based(self):
        with pytest.raises(ValueError, match='one-based'):
            DeclaredDatumTarget(letter='A', index=0, face_id='Boss1.top')

    def test_two_indexes_on_one_letter(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1)
        part.named_face('Boss1.top').datum_target(2, area=6.0)
        assert [t.label for t in part.datum_targets] == ['A1', 'A2']

    def test_clear_datum_drops_its_targets(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1)
        part.named_face('Boss1.top').datum_target(2, area=6.0)
        assert len(part.datum_targets) == 2
        part.clear_datum_target('A', 1)
        assert [t.label for t in part.datum_targets] == ['A2']
        part.clear_datum('A')
        assert part.datum_targets == ()

    def test_redeclare_same_target_is_a_noop(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1)
        part.named_face('Boss1.top').datum_target(1)
        assert len(part.datum_targets) == 1

    def test_a_movable_target_is_the_leader_triangle(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1, movable=True)
        (target,) = part.datum_targets
        assert target.movable is True
        assert target.is_point is True
        assert target.label == 'A1'
        assert target.as_text() == 'A1'

    def test_a_fixed_target_is_not_movable(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1)
        (target,) = part.datum_targets
        assert target.movable is False

    def test_redeclare_can_mark_the_target_movable(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1)
        part.named_face('Boss1.top').datum_target(1, movable=True)
        (target,) = part.datum_targets
        assert len(part.datum_targets) == 1
        assert target.movable is True


class TestDatumTargetSheetConsume:
    """Wave 224 leftover: ``DatumTarget.of`` is a view of the part table.

    Overlay divided circle stays #1023. Wave 225 leftover consumes
    ``movable`` on that same view. Overlay movable stays #1034.
    Not a redo of translation / unequally_disposed_offset /
    unequally_disposed / independency / projected / free_state /
    envelope / datum_target sheet consume.
    """

    def test_of_draws_what_the_part_declares(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1, area=6.0)
        target = DatumTarget.of(face)
        assert target.datum == 'A'
        assert target.index == 1
        assert target.area == pytest.approx(6.0)
        assert target.label == 'A1'
        assert target.as_text() == '(A1 ⌀6.000)'
        assert target_is_view_of(target, part.datum_targets[0]) is True

    def test_of_a_point_target_omits_area(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        target = DatumTarget.of(face)
        assert target.is_point is True
        assert target.area is None
        assert target.as_text() == '(A1)'

    def test_of_consumes_movable(self):
        """Wave 225 leftover: the shop-sheet triangle is this consume."""
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1, movable=True)
        target = DatumTarget.of(face)
        assert target.movable is True
        assert target.label == 'A1'
        assert target.as_text() == '(A1)'
        assert target_is_view_of(target, part.datum_targets[0]) is True

    def test_of_a_fixed_target_is_not_movable(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        target = DatumTarget.of(face)
        assert target.movable is False
        assert target_is_view_of(target, part.datum_targets[0]) is True

    def test_a_sheet_that_drops_movable_is_not_a_view(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1, movable=True)
        glyph_only = DatumTarget(datum='A', index=1)
        assert glyph_only.movable is False
        assert target_is_view_of(glyph_only, part.datum_targets[0]) is False

    def test_a_sheet_that_invents_movable_is_not_a_view(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        invented = DatumTarget(datum='A', index=1, movable=True)
        assert target_is_view_of(invented, part.datum_targets[0]) is False

    def test_a_face_declaring_nothing_is_refused(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        with pytest.raises(DatumTargetNotDeclaredError, match='no datum target'):
            DatumTarget.of(part.named_face('Boss1.top'))

    def test_two_declared_and_no_index_is_refused(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        face.datum_target(2, area=6.0)
        with pytest.raises(DatumTargetNotDeclaredError, match='index='):
            DatumTarget.of(face)

    def test_naming_the_index_picks_one(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        face.datum_target(2, area=6.0)
        target = DatumTarget.of(face, index=2)
        assert target.label == 'A2'
        assert target.area == pytest.approx(6.0)

    def test_a_wrong_index_is_refused(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        with pytest.raises(DatumTargetNotDeclaredError, match='no datum target 3'):
            DatumTarget.of(face, index=3)

    def test_where_it_is_drawn_is_still_the_sheets_business(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1)
        anchor = object()
        target = DatumTarget.of(face, applies_to=anchor, pos=(7.0, 8.0))
        assert target.applies_to is anchor
        assert target.pos == (7.0, 8.0)

    def test_a_sheet_that_drops_area_is_not_a_view(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1, area=6.0)
        glyph_only = DatumTarget(datum='A', index=1)
        assert target_is_view_of(glyph_only, part.datum_targets[0]) is False

    def test_declared_datum_target_for_walks_the_drawing(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate()
        face = part.named_face('Boss1.top').as_datum('A')
        face.datum_target(1, area=6.0)
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        target = DatumTarget.of(face, pos=(100.0, 100.0))
        drawing.annotate(target)
        assert declared_datum_target_for(target, drawing) is True
        assert declared_datum_target_for(
            DatumTarget(datum='A', index=1), drawing) is False
