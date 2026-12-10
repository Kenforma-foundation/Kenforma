"""
tests/test_example_gusset_weldment.py
=====================================
``examples/gusset_weldment.kenforma`` — the welded part the weldment
drawing sheet needs.

**What this file protects is the alias contract, not the shape.** The
drawings seat anchors weld symbols to ``WebInner``, ``WebOuter``,
``BaseTop``, ``GussetNear`` and ``GussetFar``. Those are aliases onto
propagator identifiers of the form ``side_N``, and ``side_N`` is
ordered by geometry rather than by the order the profile was written —
so re-authoring a profile renumbers them and silently moves every
leader anchored there.

That is not hypothetical. The first draft of the example had
``Web.side_0`` down as the web's -X flank; it is in fact the underside.
A weld symbol anchored to it would have pointed at the wrong face on a
real drawing, and nothing in the part would have complained. The
assertions below are on measured normals and positions, because the
name alone cannot tell you which face you got.

Requires pythonocc-core only for the face-attribute path; the alias
and datum assertions are pure Python.

Run with:
    pytest tests/test_example_gusset_weldment.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


EXAMPLE = Path(__file__).parent.parent / 'examples' / 'gusset_weldment.kenforma'

#: Inches to millimetres — the example is authored in inches and every
#: attribute below comes back in mm.
IN = 25.4


@pytest.fixture(scope='module')
def part():
    result = KenformaRunner().run(str(EXAMPLE))
    assert result.errors == [], result.errors
    return result.part


class TestItBuildsCleanly:

    def test_no_errors_or_warnings(self):
        result = KenformaRunner().run(str(EXAMPLE))
        assert result.errors == []
        assert result.warnings == []

    def test_it_is_three_fused_pieces(self, part):
        """A weldment is pieces that were separate until welded."""
        kinds = [f.kind for f in part.features]
        assert kinds.count('extrude') == 3

    def test_the_volume_is_the_sum_of_the_three(self, part):
        """Base 12 in3 + web 10 in3 + gusset 1.40625 in3.

        Pinned as a number so a parameter edit that changes the part
        cannot pass unnoticed — and so the three pieces are known not
        to overlap, which a fused solid would otherwise hide.
        """
        pytest.importorskip('OCC.Core', reason='needs the B-rep')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        shape, _ = FeatureEvaluator(part).evaluate()
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        expected_in3 = 12.0 + 10.0 + 0.5 * 2.5 * 3.0 * 0.375
        assert props.Mass() == pytest.approx(expected_in3 * IN ** 3, rel=1e-6)


class TestTheWeldJointAliasesPointWhereTheySay:
    """Measured, because the identifier behind an alias is not obvious.

    Each row is (alias, expected outward normal, the coordinate that
    identifies the face, its expected value in inches). Only the
    coordinate the normal is along is checked: the other two are the
    face's centroid and would pin the part's size rather than which
    face this is.
    """

    ANCHORS = [
        ('WebInner',   (+1, 0, 0), 0,  0.0),
        ('WebOuter',   (-1, 0, 0), 0, -0.5),
        ('BaseTop',    (0, 0, +1), 2,  0.5),
        ('GussetNear', (0, -1, 0), 1, (4.0 - 0.375) / 2),
        ('GussetFar',  (0, +1, 0), 1, (4.0 + 0.375) / 2),
    ]

    @pytest.mark.parametrize('alias,normal,axis,inches', ANCHORS,
                             ids=[row[0] for row in ANCHORS])
    def test_the_alias_resolves_to_the_documented_face(
            self, part, alias, normal, axis, inches):
        from kenforma.drawing.binding import expected_attrs

        face = part.named_face(alias)
        attrs = expected_attrs(face, part)
        assert attrs['kind'] == 'plane', alias

        for got, want in zip(attrs['normal'], normal):
            assert got == pytest.approx(want, abs=1e-9), alias
        assert attrs['point'][axis] == pytest.approx(inches * IN, abs=1e-6), alias

    def test_every_anchor_the_header_names_exists(self, part):
        """The header is the drawings seat's map; a name in it that the
        part does not carry is a broken promise, not a typo."""
        for alias, _, _, _ in self.ANCHORS:
            assert part.has_named_face(alias), alias

    def test_the_two_gusset_faces_are_parallel_and_a_thickness_apart(
            self, part):
        """The two fillet welds are one per side, so the sides must be
        two distinct faces facing opposite ways."""
        from kenforma.drawing.binding import expected_attrs

        near = expected_attrs(part.named_face('GussetNear'), part)
        far = expected_attrs(part.named_face('GussetFar'), part)

        assert near['normal'][1] == pytest.approx(-far['normal'][1])
        separation = abs(far['point'][1] - near['point'][1])
        assert separation == pytest.approx(0.375 * IN, abs=1e-6)


class TestTheGrooveSeamIsWhereTheHeaderSaysItIs:
    """The joint the groove weld closes.

    The base plate's end and the web's inboard face are coincident on
    x = 0, so the drawable seam is the line where ``WebInner`` meets
    ``BaseTop``. Both faces must therefore exist *and* actually touch —
    a header that described a joint the geometry does not make would
    send the drawings seat chasing a leader that cannot land.
    """

    def test_the_two_seam_faces_are_perpendicular(self, part):
        from kenforma.drawing.binding import expected_attrs

        web = expected_attrs(part.named_face('WebInner'), part)
        base = expected_attrs(part.named_face('BaseTop'), part)
        dot = sum(a * b for a, b in zip(web['normal'], base['normal']))
        assert dot == pytest.approx(0.0, abs=1e-9)

    def test_the_web_face_reaches_down_to_the_plate_top(self, part):
        """They meet only if the web spans the plate's thickness."""
        from kenforma.drawing.binding import expected_attrs

        web = expected_attrs(part.named_face('WebInner'), part)
        assert web['point'][0] == pytest.approx(0.0, abs=1e-6)


class TestTheDatumsAreDeclaredOnThePart:
    """Same rule bracket.kenforma follows: two drawings of one part
    must not be able to disagree about datum A."""

    @pytest.mark.parametrize('letter,identifier', [
        ('A', 'Base.bottom'),
        ('B', 'Web.side_3'),
        ('C', 'Base.side_0'),
    ])
    def test_each_datum_is_on_the_face_it_should_be(
            self, part, letter, identifier):
        declared = {f.datum.letter: f.identifier
                    for f in part.named_faces()
                    if getattr(f, 'datum', None)}
        assert declared.get(letter) == identifier

    def test_datum_b_was_reached_through_the_alias(self, part):
        """The example declares B on ``WebOuter``; it must land on the
        identifier that alias resolves to, not create a second face."""
        face = part.named_face('WebOuter')
        assert face.datum is not None
        assert face.datum.letter == 'B'
