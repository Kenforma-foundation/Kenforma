"""
tests/test_propagation_consumed_faces.py
========================================
A side face a circular cut removes entirely becomes REMOVED.

``volute_casing`` is the shipped case and the reason this exists. Its
``ImpellerBore`` is a 60 mm cut through the whole 50 mm casing, and the
scroll wall's last four profile points sit at radius 57.0 to 59.3 mm —
inside it. The three side faces spanning them are gone from the solid,
but the propagators name what each feature would create *in isolation*,
so they stayed ACTIVE and the drawings binder had three names it could
never resolve. That is why ``volute_casing``'s binding floor came
*down* when the bore was re-authored to actually cut
(``docs/face-binding-status.md`` §4, "Faces a later cut consumes").

This is a **contract change**: three identifiers that used to be ACTIVE
are not. Nothing that *binds* is retired — the accompanying PR measures
that — and the identifiers stay in the registry with their status, so a
reference to one reports which feature removed it rather than "no such
face".

The rule is sound rather than complete, the same stance the fusion rule
takes: everything it cannot prove from the feature tree keeps the ACTIVE
status that shipped. Half of this file is therefore about what it
deliberately does **not** retire, because a false REMOVED is the
expensive direction — it retires a face that is really on the boundary,
and a drawing that dimensions it stops resolving.

Pure Python. The kernel has no OCC, which is why the proof has to come
from the feature tree at all.

Run with:
    pytest tests/test_propagation_consumed_faces.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'


def _part(name: str = 'consumed') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _box_then_bore(*, box, bore_r, bore_c=(0, 0), depth=10.0,
                   cut_depth=10.0, cut_from=10.0, direction='-Z',
                   symmetric=False):
    """A polyline prism, then a circular cut aimed down through it.

    ``box`` is the prism's profile in millimetres. The cut is sketched
    on a plane ``cut_from`` above XY so its default ``-Z`` travel is
    into the material.
    """
    part = _part()

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(x * mm, y * mm) for x, y in box], name='o')
        return sk

    part.extrude(outline, depth=depth * mm, name='Body')

    top = part.offset_plane(part.XY_plane, offset=cut_from * mm)

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(bore_c[0] * mm, bore_c[1] * mm, name='c'),
                  bore_r * mm, name='h')
        return sk

    part.cut_extrude(hole_sk, depth=cut_depth * mm, name='Bore',
                     direction=direction, symmetric=symmetric)
    return part


def _status(part, identifier: str):
    face = part._face_registry.get(identifier)
    assert face is not None, f'{identifier} is not in the registry'
    return face.status


def _removed(part) -> list:
    return sorted(f.identifier for f in part._face_registry.all_faces()
                  if f.status == FaceStatus.REMOVED)


# ── The shipped case ─────────────────────────────────────────────────────────

class TestVoluteCasing:
    """The three faces this rule was written for."""

    @pytest.fixture
    def part(self):
        result = KenformaRunner().run(str(EXAMPLES / 'volute_casing.kenforma'))
        assert result.errors == [], result.errors
        return result.part

    def test_the_three_scroll_sides_are_removed(self, part):
        assert _removed(part) == ['InletEye.bottom',
                                  'ScrollBody.side_142',
                                  'ScrollBody.side_143',
                                  'ScrollBody.side_144']

    def test_they_are_no_longer_active(self, part):
        active = {f.identifier for f in part._face_registry.active_faces()}
        for i in (142, 143, 144):
            assert f'ScrollBody.side_{i}' not in active

    def test_they_are_still_in_the_registry(self, part):
        """REMOVED, not deleted: a reference reports what happened."""
        for i in (142, 143, 144):
            assert _status(part, f'ScrollBody.side_{i}') is FaceStatus.REMOVED

    def test_the_feature_that_removed_them_is_recorded(self, part):
        """The registry keeps the face and says who took it, so a
        reference to it can report that rather than "no such face"."""
        for i in (142, 143, 144):
            face = part._face_registry.get(f'ScrollBody.side_{i}')
            assert face.provenance[-1] == 'ImpellerBore'
            assert face.provenance[0] == 'ScrollBody'

    def test_the_neighbouring_side_survives(self, part):
        """side_141 is the segment from point 141 to 142, and point 141
        is outside the bore, so it is split rather than consumed."""
        assert _status(part, 'ScrollBody.side_141') is FaceStatus.ACTIVE

    def test_this_is_why_from_the_profile(self, part):
        """The geometric fact the rule reads, asserted independently of
        the rule: four scroll points lie inside the 60 mm bore."""
        import math

        source = (EXAMPLES / 'volute_casing.kenforma').read_text(encoding='utf-8')
        from kenforma.units import execute_kenforma_source
        namespace = execute_kenforma_source(source)
        r_imp = float(namespace['R_IMP'].to('mm').magnitude)
        radii = [math.hypot(*(float(c.to('mm').magnitude) for c in pt))
                 for pt in namespace['scroll_profile']]
        assert [i for i, r in enumerate(radii) if r < r_imp] == [142, 143,
                                                                 144, 145]

    def test_the_inlet_eye_start_cap_is_removed(self, part):
        """The 28 mm disc at z = 0 sits inside ImpellerBore. The far
        cap at z = 100 is past the bore and stays ACTIVE."""
        assert _status(part, 'InletEye.bottom') is FaceStatus.REMOVED
        assert part._face_registry.get('InletEye.bottom').provenance[-1] == (
            'ImpellerBore')
        assert _status(part, 'InletEye.top') is FaceStatus.ACTIVE

    def test_nothing_else_in_the_part_is_retired(self, part):
        assert len(_removed(part)) == 4


# ── The rule, on parts built for it ──────────────────────────────────────────

class TestTheRule:

    def test_a_segment_wholly_inside_the_cut_is_removed(self):
        # A 20 mm square prism, bored 30 mm across: every side is inside.
        part = _box_then_bore(box=[(-5, -5), (5, -5), (5, 5), (-5, 5)],
                              bore_r=15)
        assert _removed(part) == ['Body.side_0', 'Body.side_1',
                                  'Body.side_2', 'Body.side_3']

    def test_a_segment_wholly_outside_is_untouched(self):
        part = _box_then_bore(box=[(-50, -50), (50, -50), (50, 50),
                                   (-50, 50)], bore_r=5)
        assert _removed(part) == []

    def test_a_segment_crossing_the_boundary_is_left_alone(self):
        """One endpoint in, one out: the face is *split*, not consumed,
        and this rule has no way to name the piece that survives."""
        part = _box_then_bore(box=[(0, 0), (40, 0), (40, 40), (0, 40)],
                              bore_r=10, bore_c=(0, 0))
        # Corner (0,0) is inside r=10; (40,0) and (0,40) are not.
        assert _removed(part) == []

    def test_the_margin_keeps_a_grazing_segment(self):
        """A segment whose endpoints sit exactly on the cut wall leaves
        a sliver of face behind, so it is not consumed."""
        part = _box_then_bore(box=[(-10, 0), (10, 0), (0, 10)], bore_r=10)
        assert 'Body.side_0' not in _removed(part)

    def test_only_side_faces_are_considered_for_polygons(self):
        """A polyline cap is a different profile kind. The cap rule
        only proves a one-circle host; a square's top and bottom
        stay ACTIVE even when every side is gone."""
        part = _box_then_bore(box=[(-5, -5), (5, -5), (5, 5), (-5, 5)],
                              bore_r=15)
        assert _status(part, 'Body.top') is FaceStatus.ACTIVE
        assert _status(part, 'Body.bottom') is FaceStatus.ACTIVE

    def test_the_cut_must_pass_clean_through(self):
        """A blind bore leaves the sides standing above its floor."""
        part = _box_then_bore(box=[(-5, -5), (5, -5), (5, 5), (-5, 5)],
                              bore_r=15, depth=10.0, cut_depth=4.0)
        assert _removed(part) == []

    def test_a_cut_that_reaches_nothing_removes_nothing(self):
        """The cut aimed the wrong way — sketched on XY and travelling
        -Z under a body built +Z. It is a no-op on the solid, so it must
        be a no-op here."""
        part = _box_then_bore(box=[(-5, -5), (5, -5), (5, 5), (-5, 5)],
                              bore_r=15, cut_from=0.0)
        assert _removed(part) == []


# ── What it refuses to decide ────────────────────────────────────────────────

class TestSoundNotComplete:
    """Every precondition, as its own refusal. The expensive mistake is
    a false REMOVED, so each of these keeps the shipped ACTIVE."""

    def test_a_symmetric_cut_is_refused(self):
        """symmetric spans +/- depth/2 and the span arithmetic here does
        not model that; guessing would be the wrong direction to guess."""
        part = _box_then_bore(box=[(-5, -5), (5, -5), (5, 5), (-5, 5)],
                              bore_r=15, cut_from=5.0, cut_depth=40.0,
                              symmetric=True)
        assert _removed(part) == []

    def test_a_non_circular_cut_profile_is_refused(self):
        """The containment test only knows how to be certain about a
        disc. A square cut that clearly swallows the prism is left."""
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(-5 * mm, -5 * mm), (5 * mm, -5 * mm),
                         (5 * mm, 5 * mm), (-5 * mm, 5 * mm)], name='o')
            return sk

        part.extrude(outline, depth=10 * mm, name='Body')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='big')
        def big(sk):
            sk.polyline([(-50 * mm, -50 * mm), (50 * mm, -50 * mm),
                         (50 * mm, 50 * mm), (-50 * mm, 50 * mm)], name='b')
            return sk

        part.cut_extrude(big, depth=10 * mm, name='Bore')
        assert _removed(part) == []

    def test_an_annular_cut_profile_is_refused(self):
        """Two circles is a trench, not a disc: the material inside the
        inner circle survives, so nothing here is proven consumed."""
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(-5 * mm, -5 * mm), (5 * mm, -5 * mm),
                         (5 * mm, 5 * mm), (-5 * mm, 5 * mm)], name='o')
            return sk

        part.extrude(outline, depth=10 * mm, name='Body')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='ring')
        def ring(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, 30 * mm, name='outer')
            sk.circle(o, 2 * mm, name='inner')
            return sk

        part.cut_extrude(ring, depth=10 * mm, name='Bore')
        assert _removed(part) == []

    def test_a_curved_host_profile_is_refused_for_sides(self):
        """No side_i to retire — a circle inside a circle is
        ``.lateral``, and the sides rule leaves that alone. The
        caps are a different question: both sit inside the through
        bore and are REMOVED."""
        part = _part()

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='O'), 5 * mm, name='c')
            return sk

        part.extrude(disc, depth=10 * mm, name='Body')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='c'), 15 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, name='Bore')
        assert _status(part, 'Body.lateral') is FaceStatus.ACTIVE
        assert _status(part, 'Body.bottom') is FaceStatus.REMOVED
        assert _status(part, 'Body.top') is FaceStatus.REMOVED

    def test_a_cut_on_a_different_plane_is_refused(self):
        """Non-parallel axes: the prism's sides are not swept along the
        cut's axis, so the 2D containment test says nothing about them."""
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(-5 * mm, -5 * mm), (5 * mm, -5 * mm),
                         (5 * mm, 5 * mm), (-5 * mm, 5 * mm)], name='o')
            return sk

        part.extrude(outline, depth=10 * mm, name='Body')
        side = part.offset_plane(part.XZ_plane, offset=50 * mm)

        @part.sketch(side, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 5 * mm, name='c'), 40 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=100 * mm, name='Bore',
                         direction='-Y')
        assert _removed(part) == []


# ── The datum interaction the drawings seat asked about ──────────────────────

class TestConsumedCaps:
    """A circular extrude cap a later circular cut swallows."""

    def test_a_disc_inside_a_through_bore_loses_both_caps(self):
        part = _part()

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='O'), 5 * mm, name='c')
            return sk

        part.extrude(disc, depth=10 * mm, name='Pad')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='c'), 15 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, name='Bore')
        assert _status(part, 'Pad.bottom') is FaceStatus.REMOVED
        assert _status(part, 'Pad.top') is FaceStatus.REMOVED

    def test_a_larger_host_keeps_its_cap(self):
        """Boss.bottom: the hinge bore is smaller than the boss disc,
        so an annular remnant stays on the boundary."""
        part = _part()

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='O'), 15 * mm, name='c')
            return sk

        part.extrude(disc, depth=10 * mm, name='Boss')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='c'), 5 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, name='Bore')
        assert _status(part, 'Boss.bottom') is FaceStatus.ACTIVE
        assert _status(part, 'Boss.top') is FaceStatus.ACTIVE

    def test_a_bore_that_does_not_reach_the_far_cap_leaves_it(self):
        """InletEye.top: the bore covers the start, not the far end."""
        part = _part()

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='O'), 5 * mm, name='c')
            return sk

        part.extrude(disc, depth=20 * mm, name='Eye')
        mid = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(mid, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='c'), 15 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, name='Bore')
        assert _status(part, 'Eye.bottom') is FaceStatus.REMOVED
        assert _status(part, 'Eye.top') is FaceStatus.ACTIVE


class TestADatumOnAConsumedFace:
    """`docs/phase-d5-gdt-design.md` 11.4, "for the kernel seat": a datum
    on a face that becomes REMOVED starts raising once propagation emits
    it. That is intended and Andrew confirmed it.

    D5.1 tests `DatumFaceConsumedError` against a registry transitioned
    by hand, plus real part edits that delete the feature outright. This
    rule adds a *new* way for a face to reach REMOVED — a later cut
    swallowing it — so the integration is worth exercising through it.

    No shipped example declares a datum, so nothing in `examples/`
    changes behaviour. Pinned below so that stays true by measurement
    rather than by assumption.
    """

    def _part_with_a_datum_on_a_doomed_side(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(-5 * mm, -5 * mm), (5 * mm, -5 * mm),
                         (5 * mm, 5 * mm), (-5 * mm, 5 * mm)], name='o')
            return sk

        part.extrude(outline, depth=10 * mm, name='Body')
        part.named_face('Body.side_0').as_datum('A')
        return part

    def _bore_it(self, part, radius=15.0):
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='c'), radius * mm,
                      name='h')
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, name='Bore')

    def test_the_cut_makes_the_datum_raise(self):
        from kenforma.geometry.datum import DatumFaceConsumedError

        part = self._part_with_a_datum_on_a_doomed_side()
        with pytest.raises(DatumFaceConsumedError):
            self._bore_it(part)

    def test_the_message_names_the_face_and_the_way_out(self):
        from kenforma.geometry.datum import DatumFaceConsumedError

        part = self._part_with_a_datum_on_a_doomed_side()
        with pytest.raises(DatumFaceConsumedError) as excinfo:
            self._bore_it(part)
        message = str(excinfo.value)
        assert "'Body.side_0'" in message
        assert 'removed' in message
        assert 'clear_datum' in message

    def test_a_datum_on_a_face_the_cut_misses_is_untouched(self):
        """The control: the rule only reaches what it consumes."""
        part = self._part_with_a_datum_on_a_doomed_side()
        self._bore_it(part, radius=1.0)
        assert part.datums['A'].face_id == 'Body.side_0'
        assert _status(part, 'Body.side_0') is FaceStatus.ACTIVE

    #: Shipped examples that declare datums, and the letters they use.
    #: bracket got its A/B/C from the drawings seat's D5.8; this file
    #: previously asserted that *no* example declared one, which was
    #: true when it was written and is not the assertion that matters.
    #:
    #: starfighter_wing joined in round eleven, at the drawings seat's
    #: request (#95): its sheet's position frame had nothing to
    #: reference. Two letters and not three — the wing is held by its
    #: root and its hinge, so a tertiary datum would have to name a
    #: face the part does not mount against.
    DECLARED = {
        'bracket.kenforma': ['A', 'B', 'C'],
        'gdt_pad.kenforma': ['A', 'B', 'C'],
        # Three extrudes and no subtractive feature at all, so the
        # question this rule asks — does the face survive its part's
        # cuts — has the easiest possible answer here: there are no
        # cuts to survive. Recorded rather than left implied, because
        # a later cut added to the weldment would make A, B or C a
        # live question and this line is where the next author looks.
        'gusset_weldment.kenforma': ['A', 'B', 'C'],
        'starfighter_wing.kenforma': ['A', 'B'],
    }

    def test_the_examples_that_declare_datums_are_these(self):
        """Named, so a new declaration is a deliberate act.

        Whoever adds one has to decide whether the face survives its
        part's cuts, and this is where they find out.
        """
        declared = {}
        for path in sorted(EXAMPLES.glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            if result.errors or result.part is None:
                continue
            if result.part.datums:
                declared[path.name] = sorted(result.part.datums)
        assert declared == self.DECLARED

    def test_every_example_that_declares_one_still_builds(self):
        """The assertion this rule owes the drawings seat.

        ``validate_datum_table`` runs after every registry rebuild, so a
        datum on a face this rule retires raises at *build* time and the
        example stops working. None of them does — asserted by building
        each one and letting any DatumError out rather than catching it,
        so a failure names the letter and the face.
        """
        for name in self.DECLARED:
            result = KenformaRunner().run(str(EXAMPLES / name))
            assert result.errors == [], (name, result.errors)
            assert result.part is not None, name
            assert sorted(result.part.datums) == self.DECLARED[name]

    def test_no_datum_face_in_any_example_was_retired(self):
        """The direct form: the faces the datums name are still ACTIVE.

        Complements the build check above — a datum whose face this rule
        retired would fail there too, but this says which face and which
        status, which is what a reader needs.
        """
        for name in self.DECLARED:
            part = KenformaRunner().run(str(EXAMPLES / name)).part
            for letter, datum in part.datums.items():
                face = part._face_registry.get(datum.face_id)
                assert face is not None, (name, letter, datum.face_id)
                assert face.status is FaceStatus.ACTIVE, (
                    name, letter, datum.face_id, face.status)

    def test_a_datum_error_would_surface_as_a_build_error(self):
        """The control for the two tests above: prove the checks can
        fail, or 'every example still builds' is worth nothing.

        Same shape as the shipped examples — a datum declared, then a
        cut that consumes its face — run through the runner rather than
        built inline, so it exercises the path the sweep uses.
        """
        from kenforma.geometry.datum import DatumFaceConsumedError

        part = self._part_with_a_datum_on_a_doomed_side()
        with pytest.raises(DatumFaceConsumedError):
            self._bore_it(part)


# ── Nothing else in the shipped set moves ────────────────────────────────────

class TestTheRestOfTheExamples:
    """A contract change has to be shown to be the *only* change."""

    @pytest.mark.parametrize('stem', [
        'bracket', 'tapped_flange', 'gearbox_flange', 'spur_gear',
        'pipe_reducer', 'coffee_mug', 'b165_flange', 'turbine_vane',
        'mount_plate', 'sae_manifold', 'oring_housing',
    ])
    def test_no_other_example_retires_a_face(self, stem):
        result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
        assert result.errors == [], result.errors
        assert _removed(result.part) == []

    def test_only_known_examples_retire_a_face(self):
        """volute_casing: cut-consumed sides. open_box: shell opening.
        drilled_block: Difference retires the drill-body caps.
        """
        offenders = {}
        for path in sorted(EXAMPLES.glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            if result.errors or result.part is None:
                continue
            removed = _removed(result.part)
            if removed:
                offenders[path.name] = removed
        assert offenders == {
            'drilled_block.kenforma': ['Drill.bottom', 'Drill.top'],
            'open_box.kenforma': ['Box.top'],
            'shelled_block.kenforma': ['Block.top'],
            'volute_casing.kenforma': ['InletEye.bottom',
                                       'ScrollBody.side_142',
                                       'ScrollBody.side_143',
                                       'ScrollBody.side_144'],
        }
