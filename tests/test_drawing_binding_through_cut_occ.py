"""
tests/test_drawing_binding_through_cut_occ.py
==============================================
Cut floors that do not exist, and the ones that do.

``expected._cut_extrude_attrs`` calls a cut a through-cut when its depth
equals some prior extrude's depth, when a prior revolve's profile at
the cut's own radius is fully covered by the cut, or when a symmetric
cut covers every extrude host under its footprint. Those are
sufficient conditions and not a complete one. ``solid_probe.refine_cut_floors``
asks the solid for whatever the tree cannot prove.

Every count below was measured on OCC 7.9.0, part by part, and each one
was checked against the part's own source before being written down —
a probe that says "no floor here" is only worth having if it is right,
and "the numbers moved" is not evidence of that.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for face binding')


from kenforma.drawing.binding import (
    assign_matches_multi,
    expected_attrs,
    refine_cut_floors,
)
from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
from kenforma.export.step import FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent

#: Cut floors the depth heuristic predicts as real planes and the solid
#: says are not there, per part. Verified individually against the part
#: source, not merely observed:
#:
#: - **b165_flange / b165_rtj_flange, ~~9~~ 0 each.** Eight bolt holes
#:   cut ``disc_thickness + BOUNDARY_EPS_LARGE`` (2.54 mm of overshoot)
#:   through a disc the ``revolve`` built, plus the central bore. The
#:   tree now proves those through: ``_cut_covers_revolve_hosts``
#:   evaluates the profile at the cut's radius, so the floors arrive
#:   here already ``nonexistent`` and the probe has nothing to move.
#: - **coffee_mug, ~~1~~ 0.** ``FingerHole`` is cut symmetrically clean
#:   through the handle. The tree now proves that: the symmetric span
#:   covers the handle slab under the hole, and the mug body does not
#:   meet the footprint, so the floor arrives here already
#:   ``nonexistent``.
#: - **tapped_flange, ~~4~~ 0.** ``thread_hole``'s bore is a 15 mm cut
#:   through an 8 mm disc — the 6 mm in the example is the *functional
#:   thread* depth, which is metadata, not the modelled cut. This is the
#:   one entry the propagator's through test reached: the four floors
#:   are no longer **named**, so there is nothing left for the solid
#:   probe to reclassify.
#:
#: Parts absent from this table predict no cut floor the solid denies.
#: The dict is exhaustive, and a test below asserts that. It is empty
#: because every shipped cut floor the solid denies is now classified
#: by the tree.
PHANTOM_FLOORS = {}

#: The floors that survive the probe, and must. Both are
#: ``sae_manifold``'s and both bind, so getting either wrong costs a
#: real binding rather than a phantom one.
#:
#: ``InletPort_counterbore.bottom`` is why the probe samples a ring and
#: not just the anchor: a counterbore floor is an annular shoulder with
#: the port bored down the middle of it, so its anchor — the profile's
#: centre — has air behind it while the floor itself is right there.
REAL_FLOORS = {
    'sae_manifold': {'InletPort.bottom', 'InletPort_counterbore.bottom'},
}

BUILDING_EXAMPLES = sorted([
    'b165_flange', 'b165_rtj_flange', 'bolt', 'bracket', 'coffee_mug',
    'gearbox_flange', 'm8_hex_bolt', 'mount_plate', 'nozzle',
    'oring_endcap', 'oring_housing', 'oring_piston', 'pipe_reducer',
    'sae_manifold', 'spur_gear', 'tapped_flange', 'transparency_inner',
    'transparency_shell', 'turbine_vane', 'turbopump_impeller',
    'volute_casing',
])


def _predictions(part_name: str):
    """``(raw, refined, occ_with_attrs, groups)`` for one shipped part."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()

    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    named = list(part._face_registry.active_faces())
    raw = [(nf, expected_attrs(nf, part)) for nf in named]
    refined = refine_cut_floors(raw, compound)
    return (raw, refined,
            [(f, occ_face_attrs(f)) for f in occ_faces],
            seam_split_groups(occ_faces))


def _reclassified(raw, refined) -> set:
    was = {nf: attrs['kind'] for nf, attrs in raw}
    return {nf.identifier for nf, attrs in refined
            if attrs['kind'] != was[nf]}


class TestThePhantomFloorsAreFound:
    @pytest.mark.parametrize('part_name', BUILDING_EXAMPLES)
    def test_the_count_matches_what_the_part_source_says(self, part_name):
        raw, refined, _, _ = _predictions(part_name)
        found = _reclassified(raw, refined)
        assert len(found) == PHANTOM_FLOORS.get(part_name, 0), sorted(found)

    def test_every_reclassified_name_is_a_cut_floor(self):
        """Not merely that the right *number* moved. A refinement that
        reclassified a lateral or a cap would keep the count and be a
        different, worse change. The table is empty today — the tree
        now proves every shipped phantom floor — but this still walks
        every building example so a new one cannot hide as a lateral."""
        for part_name in BUILDING_EXAMPLES:
            raw, refined, _, _ = _predictions(part_name)
            for identifier in _reclassified(raw, refined):
                assert identifier.endswith('.bottom'), identifier

    def test_the_eight_bolt_holes_of_a_flange_are_already_nonexistent(self):
        """The seed and its seven pattern instances, together.

        The tree now proves the through-cut — the probe does not have
        to. Pattern instances inherit the seed's ``nonexistent``, so
        eight agreeing is the check that the transform and the
        radius-local test still talk about the same hole.
        """
        raw, _, _, _ = _predictions('b165_flange')
        kinds = {nf.identifier: attrs['kind'] for nf, attrs in raw}
        bolts = [i for i in kinds if 'bolt' in i and i.endswith('.bottom')]
        assert len(bolts) == 8
        assert all(kinds[i] == 'nonexistent' for i in bolts)
        assert kinds['Flange_bore.bottom'] == 'nonexistent'

    def test_the_finger_hole_is_already_nonexistent(self):
        """The tree now proves the symmetric through-cut — the probe
        does not have to."""
        raw, _, _, _ = _predictions('coffee_mug')
        kinds = {nf.identifier: attrs['kind'] for nf, attrs in raw}
        assert kinds['FingerHole.bottom'] == 'nonexistent'


class TestTheRealFloorsSurvive:
    @pytest.mark.parametrize('part_name,identifiers',
                             sorted(REAL_FLOORS.items()))
    def test_they_are_still_predicted_as_planes(self, part_name, identifiers):
        _, refined, _, _ = _predictions(part_name)
        kinds = {nf.identifier: attrs['kind'] for nf, attrs in refined}
        for identifier in identifiers:
            assert kinds[identifier] == 'plane', identifier

    @pytest.mark.parametrize('part_name,identifiers',
                             sorted(REAL_FLOORS.items()))
    def test_they_still_bind(self, part_name, identifiers):
        """The assertion that actually protects the part. Predicting the
        floor and then failing to bind it would cost the same binding
        the probe was supposed to leave alone."""
        _, refined, occ_with_attrs, groups = _predictions(part_name)
        bound = {nf.identifier for nf in assign_matches_multi(
            refined, occ_with_attrs, groups=groups)}
        assert identifiers <= bound


class TestRefinementOnlyEverRemoves:
    @pytest.mark.parametrize('part_name', BUILDING_EXAMPLES)
    def test_it_never_invents_a_face_and_never_touches_anything_else(
            self, part_name):
        """The one-directional property the design rests on.

        ``refine_cut_floors`` may turn a predicted floor into
        ``nonexistent``; it may not do the reverse, and it may not touch
        a prediction that is not a cut floor. That is what lets the
        cheap depth test and this one coexist without being two
        definitions of the same thing that drift apart — the cheap one
        is a sufficient condition, this one completes it, and neither
        can contradict the other in the direction that matters.
        """
        raw, refined, _, _ = _predictions(part_name)
        was = {nf: attrs for nf, attrs in raw}
        for named_face, attrs in refined:
            before = was[named_face]
            if attrs['kind'] == before['kind']:
                assert attrs == before, named_face.identifier
                continue
            assert before.get('cut_floor') is True, named_face.identifier
            assert before['kind'] == 'plane', named_face.identifier
            assert attrs['kind'] == 'nonexistent', named_face.identifier

    @pytest.mark.parametrize('part_name', BUILDING_EXAMPLES)
    def test_no_part_binds_fewer_faces_than_before(self, part_name):
        """A phantom floor rarely wins a face, but it can, and dropping
        one that did would be a regression the floor tables would catch
        a round later. Catch it here instead, per part, in the same
        run that removes them."""
        raw, refined, occ_with_attrs, groups = _predictions(part_name)

        def distinct(predictions):
            return len({id(f) for faces in assign_matches_multi(
                predictions, occ_with_attrs, groups=groups).values()
                for f in faces})

        assert distinct(refined) >= distinct(raw)
