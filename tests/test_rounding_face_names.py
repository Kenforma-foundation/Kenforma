"""
tests/test_rounding_face_names.py
=================================
K1 step 4b — the faces a whole-face rounding creates, named
``<face>.side_<i>.fillet`` / ``.chamfer``.

Andrew's decision on the naming question step 4a raised. ``i`` is the
index of the ``side_<i>`` on the far side of the edge, and it comes from
the *profile* (``_resolve_sketch_n_sides``) — the same source
``side_<i>`` itself comes from. The rejected alternative was the
outline's ``<face>.edge_<N>.fillet``: ``NamedEdge``'s ``edge_<N>`` is
ordered lexicographically by 3D start point, an OCC walk, and this
registry is built pure-Python on a tier with no OpenCASCADE, so those
names would have meant one face on CI and a different one on a laptop.

**That is the property this file exists to prove.** The names are
produced without OpenCASCADE and then matched against faces OCC built,
so the test is a claim about two tiers agreeing — not merely that a
dictionary has the right keys. A scheme that named the right *number* of
faces but paired them with the wrong edges would pass any count-based
test and fail this one.

Run with:
    pytest tests/test_rounding_face_names.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'


def _box():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='rounding', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 2 * inch),
            (0 * inch, 2 * inch),
        ])
        return sk
    part.extrude(box_sk, depth=1.0 * inch, name='Box')
    return part


def _bracket_with_rounded_boss():
    result = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma'))
    assert result.errors == [], result.errors
    part = result.part
    part.fillet(part.named_face('Boss1.top'), radius=1.0 * mm,
                name='BossRound')
    return part


def _bind(part):
    """``(bound, unbound, predictable, n_occ_faces)``.

    ``predictable`` excludes faces ``expected_attrs`` calls
    ``nonexistent`` — a through-cut's ``.bottom`` names no OCC face by
    design, and counting it as a miss would blame this change for a
    pre-existing and deliberate one.

    It also excludes ``unknown``, and the distinction is the point:
    ``unbound`` means *the matcher was given a description and found no
    face for it*, which is a binding failure. A face the predictor
    cannot describe at all was never a candidate, and folding the two
    together would report a missing predictor as a mis-binding. The
    ``unknown`` set is not thereby hidden — ``_unpredictable`` returns
    it and the tests below pin exactly which names are in it, so a new
    one fails just as loudly.
    """
    from kenforma.drawing.binding import assign_matches_multi, expected_attrs
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    shape, _ = FeatureEvaluator(part).evaluate()
    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    named = part.named_faces()
    predicted = {nf: expected_attrs(nf, part) for nf in named}
    matched = assign_matches_multi(
        list(predicted.items()),
        [(f, occ_face_attrs(f)) for f in faces],
        groups=seam_split_groups(faces),
    )
    predictable = [nf for nf in named
                   if predicted[nf].get('kind') not in
                   ('nonexistent', 'unknown')]
    bound = sorted(nf.identifier for nf in matched)
    unbound = sorted(nf.identifier for nf in predictable if nf not in matched)
    return bound, unbound, predictable, len(faces)


def _unpredictable(part):
    """Identifiers ``expected_attrs`` answers ``unknown`` for, sorted."""
    from kenforma.drawing.binding import expected_attrs

    return sorted(nf.identifier for nf in part.named_faces()
                  if expected_attrs(nf, part).get('kind') == 'unknown')


def _rounding_names(part):
    return sorted(f.identifier for f in part.named_faces()
                  if f.identifier.endswith(('.fillet', '.chamfer')))


class TestTheNamesAreAndrewsScheme:

    @pytest.mark.parametrize('kind,kwargs', [
        ('fillet', {'radius': 3.0 * mm}),
        ('chamfer', {'distance': 3.0 * mm}),
    ])
    def test_one_name_per_side_under_the_rounded_face(self, kind, kwargs):
        part = _box()
        getattr(part, kind)(part.named_face('Box.top'), name='R1', **kwargs)
        assert _rounding_names(part) == [
            f'Box.top.side_{i}.{kind}' for i in range(4)]

    def test_the_name_is_not_the_outlines_edge_form(self):
        """The alternative Andrew rejected must not survive anywhere."""
        part = _box()
        part.fillet(part.named_face('Box.top'), radius=3.0 * mm, name='R1')
        assert not [f for f in part.named_faces()
                    if '.edge_' in f.identifier]

    def test_named_edges_name_only_the_selected_sides(self):
        """A subset of edges must not emit the whole-face name set."""
        part = _box()
        part.fillet(['Box.top.edge_0', 'Box.top.edge_2'],
                    radius=3.0 * mm, name='Two')
        names = _rounding_names(part)
        assert len(names) == 2
        assert all(n.startswith('Box.top.side_') and n.endswith('.fillet')
                   for n in names)
        assert not [f for f in part.named_faces()
                    if '.edge_' in f.identifier and f.identifier.endswith(
                        '.fillet')]

    def test_a_second_rounding_of_another_face_gets_its_own_names(self):
        part = _box()
        part.fillet(part.named_face('Box.top'), radius=2.0 * mm, name='R1')
        part.chamfer(part.named_face('Box.bottom'), distance=2.0 * mm,
                     name='C1')
        names = _rounding_names(part)
        assert sum(n.startswith('Box.top.') for n in names) == 4
        assert sum(n.startswith('Box.bottom.') for n in names) == 4


class TestThePureTierNamesBindToTheOccFaces:
    """The point of the scheme, on the two parts the lead named.

    The names are derived without OpenCASCADE; the faces are built by
    it. One-to-one here is two tiers agreeing about which face is which.
    """

    @pytest.mark.parametrize('kind,kwargs', [
        ('fillet', {'radius': 3.0 * mm}),
        ('chamfer', {'distance': 3.0 * mm}),
    ])
    def test_the_box_binds_one_to_one(self, kind, kwargs):
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        part = _box()
        getattr(part, kind)(part.named_face('Box.top'), name='R1', **kwargs)
        bound, unbound, predictable, faces = _bind(part)

        assert unbound == []
        assert faces == 10
        assert len(bound) == len(predictable) == 10

    def test_the_bracket_boss_binds_one_to_one(self):
        """A real shipped part, with a cut and a pattern around it.

        Through-cut ``Cut1.bottom`` names (and the three pattern
        clones) are ``nonexistent`` — they name no OCC face, so they
        are not in ``faces`` and not in ``bound``. The four hole-rim
        tori *are* on the solid and now bind, so bound equals the
        OCC face count. The old ``faces - 4`` was those rims sitting
        unpredicted.
        """
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        part = _bracket_with_rounded_boss()
        bound, unbound, predictable, faces = _bind(part)

        assert unbound == []
        assert len(bound) == len(predictable)
        assert len(bound) == faces

    def test_every_rounding_name_on_the_bracket_binds(self):
        """Every rounding name is predicted, including the four rims."""
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        part = _bracket_with_rounded_boss()
        bound, _, _, _ = _bind(part)
        unpredictable = set(_unpredictable(part))
        for name in _rounding_names(part):
            assert name in bound or name in unpredictable, name

    def test_the_rim_names_are_predicted_as_tori(self):
        """The gap ``test_the_rim_names_are_the_only_thing_it_cannot_predict``
        used to pin is closed. Whole-face rounding names the hole rims;
        ``expected_attrs`` now emits the torus those names mean. A new
        unknown name still fails via ``_unpredictable == []``.
        """
        part = _bracket_with_rounded_boss()
        rims = (
            ['Boss1.top.Cut1.rim.fillet']
            + [f'Boss1.top.HolePattern.instance_{i}.Cut1.rim.fillet'
               for i in (1, 2, 3)]
        )
        assert _unpredictable(part) == []
        from kenforma.drawing.binding import expected_attrs
        for name in rims:
            attrs = expected_attrs(part.named_face(name), part)
            assert attrs['kind'] == 'torus', (name, attrs.get('reason'))

    def test_the_index_agrees_with_the_side_it_names(self):
        """The assertion a count-based test would miss.

        ``side_<i>.fillet`` must be the rounding along the edge shared
        with ``side_<i>`` — so its axis lies in that side's plane. Pair
        the names wrongly and the count is still four.
        """
        pytest.importorskip('OCC.Core', reason='needs the built solid')
        from kenforma.drawing.binding import expected_attrs

        part = _box()
        part.fillet(part.named_face('Box.top'), radius=3.0 * mm, name='R1')
        for i in range(4):
            side = expected_attrs(part.named_face(f'Box.side_{i}'), part)
            rounding = expected_attrs(
                part.named_face(f'Box.top.side_{i}.fillet'), part)
            assert rounding['kind'] == 'cylinder', i
            assert rounding['radius'] == pytest.approx(3.0), i
            dot = sum(a * b for a, b in zip(rounding['axis'], side['normal']))
            assert dot == pytest.approx(0.0, abs=1e-9), i


class TestARoundingFaceCarriesPmi:
    """What the naming was asked for."""

    def test_it_takes_a_datum(self):
        part = _box()
        part.fillet(part.named_face('Box.top'), radius=3.0 * mm, name='R1')
        face = part.named_face('Box.top.side_0.fillet')
        face.as_datum('D')
        assert face.datum is not None and face.datum.letter == 'D'

    def test_it_takes_a_tolerance(self):
        from kenforma.drawing.annotation import Characteristic, ToleranceZone

        part = _box()
        part.fillet(part.named_face('Box.top'), radius=3.0 * mm, name='R1')
        face = part.named_face('Box.top.side_0.fillet')
        face.tolerance(Characteristic.CIRCULAR_RUNOUT,
                       ToleranceZone(0.02), datums=('A',))
        assert len(face.tolerances) == 1


class TestOnlyDerivableRoundingsAreNamed:
    """Where the edge set cannot be counted, nothing is named.

    A guessed name binds to whatever scores best, and a datum anchored
    to a guess points at the wrong surface.
    """

    def test_a_rounded_lateral_face_gets_no_names(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='round_boss', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc_sk')
        def disc_sk(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), radius=1.0 * inch)
            return sk
        part.extrude(disc_sk, depth=1.0 * inch, name='Disc')
        part.fillet(part.named_face('Disc.lateral'), radius=1.0 * mm,
                    name='R1')

        assert _rounding_names(part) == []
