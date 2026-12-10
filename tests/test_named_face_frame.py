"""
tests/test_named_face_frame.py
==============================
Turning a picked face into a mate.

The UI seat's interface B, from PR #113. U1 item 1 is mating by
picking: a user clicks a face in the viewport and the editor writes
``assembly.mate_coincident(a.face('Boss1.bottom'), …)`` into the file.
Between the click and that line something has to turn a ``NamedFace``
into the normal and point a ``FaceRef`` carries, and nothing did.

It reuses ``drawing/binding/expected.py`` rather than deriving geometry
again. That module already predicts where a face will be, from the
feature tree and without OpenCASCADE, and it is tuned every round
against real OCC geometry — a second derivation would drift from it.

**The unit trap is the reason half of this file exists.** The UI seat's
note in #113:

    expected_attrs returns millimetres (radius_si * 1000.0,
    _profile_center_mm), while FaceRef.point_local is documented as SI
    metres. A helper that forwards the dict unchanged produces a mate
    wrong by 1000x, and a mate wrong by 1000x still solves — it just
    puts the part somewhere absurd.

That is the worst shape of bug available here: nothing raises, the
solver converges, and the only symptom is a picture. So the tests below
check metres against dimensions taken from the example's own source,
and one of them solves a real mate and measures where the part landed.

Pure Python — the prediction needs no B-rep, which is the point.

Run with:
    pytest tests/test_named_face_frame.py -v
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.geometry import FaceFrame, named_face_frame
from kenforma.geometry.registry import FaceNotActiveError
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, inch


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'

#: examples/bracket.kenforma, in its own units.
WIDTH_IN, HEIGHT_IN, THICK_IN = 6.0, 4.0, 0.25
HOLE_DIA_IN = 0.375

MM_PER_INCH = 25.4
M_PER_INCH = 0.0254


@pytest.fixture(scope='module')
def bracket():
    return KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part


@pytest.fixture
def instance():
    asm = Assembly(name='frame_probe', units=UnitSystem('inch', 'degree'),
                   base_path=EXAMPLES)
    return asm.insert('bracket.kenforma', name='b')


# ── The frame itself ─────────────────────────────────────────────────────────

class TestAPlanarFace:

    def test_it_has_a_frame(self, bracket):
        frame = named_face_frame(bracket, 'Boss1.top')
        assert isinstance(frame, FaceFrame)
        assert frame.kind == 'plane'
        assert frame.is_plane and not frame.is_cylinder

    def test_the_normal_points_out(self, bracket):
        assert named_face_frame(bracket, 'Boss1.top').normal == pytest.approx(
            (0.0, 0.0, 1.0))
        assert named_face_frame(
            bracket, 'Boss1.bottom').normal == pytest.approx((0.0, 0.0, -1.0))

    def test_a_cylinder_carries_no_normal(self, bracket):
        assert named_face_frame(bracket, 'Cut1.wall').normal is None

    def test_a_plane_carries_no_axis_or_radius(self, bracket):
        frame = named_face_frame(bracket, 'Boss1.top')
        assert frame.axis is None
        assert frame.radius is None


class TestACylindricalFace:

    def test_it_has_an_axis(self, bracket):
        frame = named_face_frame(bracket, 'Cut1.wall')
        assert frame.kind == 'cylinder'
        assert frame.axis == pytest.approx((0.0, 0.0, -1.0))

    def test_the_axis_is_a_unit_vector(self, bracket):
        axis = named_face_frame(bracket, 'Cut1.wall').axis
        assert math.hypot(*axis) == pytest.approx(1.0)


# ── Metres, not millimetres ──────────────────────────────────────────────────

class TestTheUnitsAreSI:
    """The trap #113 named. Every number here is checked against the
    example's own dimensions, so a 1000x error cannot pass."""

    def test_the_top_face_sits_at_the_parts_thickness(self, bracket):
        z = named_face_frame(bracket, 'Boss1.top').point[2]
        assert z == pytest.approx(THICK_IN * M_PER_INCH)      # 0.00635 m
        assert z < 0.01, 'looks like millimetres'

    def test_the_bottom_face_sits_at_zero(self, bracket):
        assert named_face_frame(
            bracket, 'Boss1.bottom').point[2] == pytest.approx(0.0)

    def test_the_top_face_is_centred_on_the_plate(self, bracket):
        x, y, _ = named_face_frame(bracket, 'Boss1.top').point
        assert x == pytest.approx(WIDTH_IN / 2 * M_PER_INCH)
        assert y == pytest.approx(HEIGHT_IN / 2 * M_PER_INCH)

    def test_the_hole_radius_is_in_metres(self, bracket):
        radius = named_face_frame(bracket, 'Cut1.wall').radius
        assert radius == pytest.approx(HOLE_DIA_IN / 2 * M_PER_INCH)
        assert radius < 0.01, 'looks like millimetres'

    def test_the_binder_really_does_speak_millimetres(self, bracket):
        """The premise, asserted rather than trusted. If expected_attrs
        ever switches to metres, the conversion in face_frame.py becomes
        a 1000x error in the other direction and this fires first."""
        from kenforma.drawing.binding import expected_attrs

        face = bracket._face_registry.get('Boss1.top')
        attrs = expected_attrs(face, bracket)
        assert attrs['point'][2] == pytest.approx(THICK_IN * MM_PER_INCH)

    def test_the_two_differ_by_exactly_a_thousand(self, bracket):
        from kenforma.drawing.binding import expected_attrs

        face = bracket._face_registry.get('Cut1.wall')
        assert (expected_attrs(face, bracket)['radius']
                == pytest.approx(
                    named_face_frame(bracket, 'Cut1.wall').radius * 1000.0))


# ── Refusals ─────────────────────────────────────────────────────────────────

class TestWhatItRefuses:

    def test_an_unknown_face_is_none(self, bracket):
        assert named_face_frame(bracket, 'NoSuchFace.top') is None

    def test_a_consumed_face_raises(self):
        """A different fact from "no such face", and one the user can act
        on — so it raises rather than returning None, and it raises the
        same error Part.named_face already raises for it."""
        part = KenformaRunner().run(
            str(EXAMPLES / 'volute_casing.kenforma')).part
        retired = next(f for f in part._face_registry.all_faces()
                       if f.status.name == 'REMOVED')
        with pytest.raises(FaceNotActiveError):
            named_face_frame(part, retired.identifier)

    def test_an_alias_resolves(self):
        """Whatever Part.named_face accepts, this accepts — and an alias
        is what a .kendraw and the assembly actually type. bracket
        aliases nothing, so this uses the wing, which aliases four.

        The identifier is read out of the alias table rather than written
        here. It was 'Panel.side_3' and is now 'Panel.side_4' after the
        planform gained a kink; which segment the root rib is is the
        wing file's business, and asserting it here only pinned a number
        this test does not care about. What it does care about is that
        the alias and the identifier reach the same face.
        """
        wing = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        identifier = wing.aliases()['WingRoot']
        assert identifier.startswith('Panel.side_')
        assert (named_face_frame(wing, 'WingRoot')
                == named_face_frame(wing, identifier))


# ── The mate overloads ───────────────────────────────────────────────────────

class TestFaceAndAxisTakeNamedFaces:

    def test_face_by_name(self, instance):
        ref = instance.face('Boss1.top')
        assert ref.normal_local == pytest.approx([0.0, 0.0, 1.0])
        assert ref.point_local[2] == pytest.approx(THICK_IN * M_PER_INCH)

    def test_axis_by_name(self, instance):
        ref = instance.axis('Cut1.wall')
        assert ref.direction_local == pytest.approx([0.0, 0.0, -1.0])

    def test_a_named_face_object_works_too(self, instance):
        face = instance.part.named_face('Boss1.top')
        assert instance.face(face).point_local == pytest.approx(
            instance.face('Boss1.top').point_local)

    def test_the_ref_is_named_for_the_face(self, instance):
        assert instance.face('Boss1.top').name == 'Boss1.top'

    def test_an_explicit_point_still_wins(self, instance):
        ref = instance.face('Boss1.top', point=np.array([1.0, 2.0, 3.0]))
        assert ref.point_local == pytest.approx([1.0, 2.0, 3.0])


class TestTheCanonicalNamesKeepTheirMeaning:
    """The precedence rule from #113: '+Z' has meant the bounding face
    since the mate API shipped, and a named-face lookup must not be able
    to take that over."""

    @pytest.mark.parametrize('name,expected', [
        ('+X', [1, 0, 0]), ('-X', [-1, 0, 0]),
        ('+Y', [0, 1, 0]), ('-Y', [0, -1, 0]),
        ('+Z', [0, 0, 1]), ('-Z', [0, 0, -1]),
    ])
    def test_face(self, instance, name, expected):
        ref = instance.face(name)
        assert ref.normal_local == pytest.approx(expected)
        lo, hi = instance.part.bbox_si()
        want = np.zeros(3)
        axis = {'X': 0, 'Y': 1, 'Z': 2}[name[1]]
        want[axis] = hi[axis] if name[0] == '+' else lo[axis]
        assert ref.point_local == pytest.approx(want)

    def test_a_canonical_face_is_not_the_origin_plane(self, instance):
        """STATUS item 13: face('+Z') without a point is the plate top."""
        z = instance.face('+Z').point_local[2]
        assert z == pytest.approx(THICK_IN * M_PER_INCH)
        assert z != pytest.approx(0.0)

    @pytest.mark.parametrize('name,expected', [
        ('X', [1, 0, 0]), ('Y', [0, 1, 0]), ('Z', [0, 0, 1]),
    ])
    def test_axis(self, instance, name, expected):
        assert instance.axis(name).direction_local == pytest.approx(expected)

    def test_an_explicit_normal_still_bypasses_everything(self, instance):
        ref = instance.face('anything at all', normal=np.array([0.0, 1.0, 0.0]))
        assert ref.normal_local == pytest.approx([0.0, 1.0, 0.0])


class TestTheWrongKindIsAnError:
    """A cylinder has no normal and a plane has no axis. Guessing would
    produce a mate that solves and means nothing."""

    def test_a_cylinder_given_to_face(self, instance):
        with pytest.raises(ValueError) as excinfo:
            instance.face('Cut1.wall')
        assert 'cylinder' in str(excinfo.value)
        assert 'axis(' in str(excinfo.value)

    def test_a_plane_given_to_axis(self, instance):
        with pytest.raises(ValueError) as excinfo:
            instance.axis('Boss1.top')
        assert 'plane' in str(excinfo.value)
        assert 'face(' in str(excinfo.value)

    def test_an_unknown_name_says_what_is_available(self, instance):
        with pytest.raises(ValueError) as excinfo:
            instance.face('Nonsense.face')
        message = str(excinfo.value)
        assert 'Nonsense.face' in message
        assert 'named_faces()' in message

    @staticmethod
    def _partless():
        from kenforma.assembly import PartInstance

        return PartInstance(name='x', source_path=Path('x.kenforma'),
                            part=None, units=UnitSystem('inch', 'degree'))

    def test_an_instance_with_no_part_says_so(self):
        with pytest.raises(ValueError, match='carries no'):
            self._partless().face('Boss1.top')

    def test_the_old_wording_survives_on_a_partless_instance(self):
        """The message an instance with no Part gave before this change.

        ``face('diagonal')`` on a Part-less instance used to say "Unknown
        face name", and two tests in tests/test_assembly.py read exactly
        that. Nothing about a named-face overload makes that message
        wrong — such an instance still resolves nothing but canonical
        names — so the missing Part is appended as the reason rather than
        replacing the headline. Asserted here as well as there because
        this is the change that could take it away.
        """
        inst = self._partless()
        with pytest.raises(ValueError) as excinfo:
            inst.face('diagonal')
        message = str(excinfo.value)
        assert 'Unknown face name' in message
        assert 'carries no Part' in message

        with pytest.raises(ValueError) as excinfo:
            inst.axis('diagonal')
        message = str(excinfo.value)
        assert 'Unknown axis name' in message
        assert 'carries no Part' in message


# ── End to end: a mate that lands where it should ────────────────────────────

class TestAMateBuiltThisWaySolvesToTheRightPlace:
    """The assertion the 1000x bug would survive every other test in
    this file to reach. A mate whose point is in millimetres still
    converges — it just puts the part a metre away instead of an inch,
    so only measuring *where it landed* catches it.

    Two mates, not one. A single coincident mate leaves the pose
    underdetermined — measured: the solver satisfies it at z = 19.03 mm
    by rotating, which is a correct answer to an under-constrained
    question and tells us nothing. Adding the bolt-hole concentric mate
    pins the translation, and the translation is what the unit bug
    corrupts.
    """

    @staticmethod
    def _stack(name, mate_faces):
        asm = Assembly(name=name, units=UnitSystem('inch', 'degree'),
                       base_path=EXAMPLES)
        lower = asm.insert('bracket.kenforma', name='lower')
        upper = asm.insert('bracket.kenforma', name='upper')
        lower.fixed()
        upper.translate(0 * inch, 0 * inch, 1.0 * inch)   # start apart
        mate_faces(asm, lower, upper)
        return asm.solve(backend='sparse'), upper

    def test_two_brackets_stack_one_thickness_apart(self):
        def mates(asm, lower, upper):
            asm.mate_coincident(lower.face('Boss1.top'),
                                upper.face('Boss1.bottom'), name='seated')
            asm.mate_concentric(lower.axis('Cut1.wall'),
                                upper.axis('Cut1.wall'), name='bolted')

        result, upper = self._stack('frame_stack', mates)
        assert result.converged, result.message
        assert upper.transform[:3, 3] == pytest.approx(
            [0.0, 0.0, THICK_IN * M_PER_INCH], abs=1e-9)

    def test_canonical_faces_without_a_point_stack_the_same_way(self):
        """The mate STATUS item 13 asked for: face('+Z') / face('-Z')
        with no explicit point is a bounding-face mate, so two plates
        stack one thickness apart rather than sharing an origin plane
        and interpenetrating.
        """
        def mates(asm, lower, upper):
            asm.mate_coincident(lower.face('+Z'),
                                upper.face('-Z'), name='seated')
            asm.mate_concentric(lower.axis('Z'),
                                upper.axis('Z'), name='bolted')

        result, upper = self._stack('frame_stack_canonical', mates)
        assert result.converged, result.message
        assert upper.transform[2, 3] == pytest.approx(
            THICK_IN * M_PER_INCH, abs=1e-9)
        assert upper.transform[2, 3] != pytest.approx(0.0, abs=1e-6)

    def test_the_same_stack_written_the_old_way_agrees(self):
        """The control: canonical names with explicit points, which is
        how this was written before named faces. Same answer, so the new
        form is a spelling and not a second behaviour."""
        thick = THICK_IN * M_PER_INCH
        hole = np.array([0.75 * M_PER_INCH, 0.75 * M_PER_INCH, thick])

        def mates(asm, lower, upper):
            asm.mate_coincident(
                lower.face('+Z', point=np.array([0.0, 0.0, thick])),
                upper.face('-Z', point=np.array([0.0, 0.0, 0.0])),
                name='seated')
            asm.mate_concentric(
                lower.axis('Z', point=hole),
                upper.axis('Z', point=hole),
                name='bolted')

        result, upper = self._stack('frame_stack_control', mates)
        assert result.converged, result.message
        assert upper.transform[2, 3] == pytest.approx(thick, abs=1e-9)

    def test_a_millimetre_frame_would_have_flown_the_part_away(self):
        """What the bug would have looked like, so the test above is
        known to be capable of catching it: the same mates with the
        frame left in millimetres put the part 6.35 metres up rather
        than 6.35 millimetres."""
        def mates(asm, lower, upper):
            mm = THICK_IN * MM_PER_INCH          # the unconverted value
            asm.mate_coincident(
                lower.face('+Z', point=np.array([0.0, 0.0, mm])),
                upper.face('-Z', point=np.array([0.0, 0.0, 0.0])),
                name='seated')
            asm.mate_concentric(
                lower.axis('Z'), upper.axis('Z'), name='bolted')

        result, upper = self._stack('frame_stack_mm', mates)
        assert result.converged                  # it solves happily
        assert upper.transform[2, 3] == pytest.approx(
            THICK_IN * MM_PER_INCH, abs=1e-9)    # and lands 1000x out
        assert upper.transform[2, 3] > 1.0       # metres above the part
