"""
tests/test_drawing_binding_segment_placement_occ.py
====================================================
The revolved stacks that ``outer_radius`` and ``axial_center`` unlocked.

``tests/test_drawing_binding_segment_placement.py`` tests the terms on
synthetic candidates. This is the other half: the shipped parts whose
profiles actually revisit a radius or a station, where before this the
scorer saw a row of identical 0.0 scores and the ambiguity gate refused
every one of them.

Every assertion here is about **distinct** faces. A name-count check
would pass on the bug it was written for — the whole failure was that
several names could not be told apart, and a fix that bound them all to
one face would be worse than leaving them unbound, because a dimension
anchored to the wrong band of a hub is a dimension nobody notices is
wrong until a part is machined.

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


def _bound(part_name: str) -> dict:
    """``{identifier: (occ_face, ...)}`` through the production pipeline.

    Faces, not their attrs, because distinctness here is counted by
    object identity: a seam-split surface is several faces with
    attributes identical to the last digit, so counting attrs would
    collapse exactly the cases the seam rule exists to keep apart.
    """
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

    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    predictions = refine_cut_floors(
        [(nf, expected_attrs(nf, part)) for nf in named], compound)
    assignments = assign_matches_multi(
        predictions, occ_with_attrs, groups=seam_split_groups(occ_faces))

    return {nf.identifier: tuple(faces) for nf, faces in assignments.items()}


def _covered(bound: dict) -> set:
    """Every distinct OCC face any name owns.

    Counts each *piece* of a seam-split surface, which is what
    ``DISTINCT_FACE_FLOOR`` counts and what the status doc's per-part
    numbers mean. Taking a name's representative alone would report
    spur_gear as 30 rather than 55.
    """
    return {id(f) for faces in bound.values() for f in faces}


def _surfaces(bound: dict, identifiers) -> set:
    """One entry per name's winning *surface*, for distinctness checks.

    The representative is the right handle here: the question these
    assertions ask is whether two names took the same surface, and a
    surface is what the matcher awards.
    """
    return {id(bound[i][0]) for i in identifiers if i in bound}


class TestTheImpellerBindsEveryFaceItHas:
    def test_all_seventy_eight(self):
        """``turbopump_impeller`` was 45 four PRs ago and 57 before this
        one. Its solid has 78 faces and it now claims all of them, which
        makes it the second part after ``nozzle`` to be complete."""
        assert len(_covered(_bound('turbopump_impeller'))) == 78

    def test_the_coplanar_back_rings_take_seven_different_faces(self):
        """``ImpellerBody.lateral_24``…``30`` are annuli at one station,
        differing only in how far out they reach. Identical on every
        other term the scorer has."""
        bound = _bound('turbopump_impeller')
        rings = [f'ImpellerBody.lateral_{n}' for n in range(24, 31)]
        assert [r for r in rings if r not in bound] == []
        assert len(_surfaces(bound, rings)) == len(rings)

    def test_the_equal_radius_hub_bands_take_different_faces(self):
        """``lateral_32``…``42``: same radius, same axis, same extent.
        Only their position along the axis differs, and before this
        nothing in the prediction carried it."""
        bound = _bound('turbopump_impeller')
        bands = [f'ImpellerBody.lateral_{n}' for n in range(32, 43)]
        assert [b for b in bands if b not in bound] == []
        assert len(_surfaces(bound, bands)) == len(bands)


class TestTheOtherPartsThatMoved:
    @pytest.mark.parametrize('part_name,floor', [
        ('b165_rtj_flange', 19),
        ('oring_piston', 9),
        ('transparency_shell', 5),
    ])
    def test_they_cover_their_new_floor_in_distinct_faces(self, part_name,
                                                          floor):
        """Three parts whose revolved profiles double back: the RTJ
        flange's ring groove, the piston's two seal grooves, the shell's
        wall. Each gained faces from the same terms, and the floors in
        ``test_drawing_binding_occ.py`` were raised to match."""
        assert len(_covered(_bound(part_name))) >= floor

    def test_the_piston_seal_grooves_do_not_share_a_face(self):
        """``SealGroove1`` and ``SealGroove2`` are the same groove cut
        twice at different stations, so every face of one has an exact
        twin in the other. This is the case where binding by radius
        alone would silently cross-wire two features."""
        bound = _bound('oring_piston')
        first = [i for i in bound if i.startswith('SealGroove1.')]
        second = [i for i in bound if i.startswith('SealGroove2.')]
        assert first and second
        assert not (_surfaces(bound, first) & _surfaces(bound, second))


class TestNothingElseMoved:
    @pytest.mark.parametrize('part_name,floor', [
        ('bracket', 10), ('coffee_mug', 11), ('nozzle', 130),
        ('turbine_vane', 58), ('volute_casing', 151), ('spur_gear', 55),
    ])
    def test_the_parts_these_terms_should_not_touch(self, part_name, floor):
        """The terms engage only on a prediction that carries them, and
        only ``_frustum_lateral`` emits them. These six span every other
        derivation — extrudes, cuts, patterns, swept ellipses, and
        ``nozzle``'s 130 revolve segments, which were already complete
        and had the most to lose from a new term scoring against them.
        """
        assert len(_covered(_bound(part_name))) >= floor


class TestTheExtrudeRingsThatMovedNext:
    """``volute_casing``, whose rings are extrudes rather than revolves.

    Same failure, one derivation over: BackRing and FrontRing share both
    radii and differ only in station, and their caps are coplanar rings
    differing only in how far they reach out. The revolve terms did not
    reach them because ``_frustum_lateral`` is not what builds them.
    """

    def test_the_casing_covers_its_new_floor(self):
        assert len(_covered(_bound('volute_casing'))) >= 159

    def test_the_two_rings_do_not_share_a_face(self):
        """The case that makes this worth doing rather than tolerable.
        Binding by radius alone cannot tell BackRing from FrontRing, and
        getting it wrong cross-wires two features rather than merely
        failing to bind one."""
        bound = _bound('volute_casing')
        back = [i for i in bound if i.startswith('BackRing.')]
        front = [i for i in bound if i.startswith('FrontRing.')]
        assert back and front
        assert not (_surfaces(bound, back) & _surfaces(bound, front))

    @pytest.mark.parametrize('identifier', [
        'BackRing.lateral_inner', 'BackRing.lateral_outer',
        'FrontRing.lateral_inner', 'FrontRing.lateral_outer',
    ])
    def test_each_ring_wall_binds(self, identifier):
        assert identifier in _bound('volute_casing')

    def test_the_ring_walls_take_four_different_faces(self):
        bound = _bound('volute_casing')
        walls = ['BackRing.lateral_inner', 'BackRing.lateral_outer',
                 'FrontRing.lateral_inner', 'FrontRing.lateral_outer']
        assert len(_surfaces(bound, walls)) == 4

    def test_oring_endcap_moved_too_and_nothing_else_did(self):
        """The only other part these terms reached. Naming it keeps the
        change's blast radius in the test rather than only in the PR."""
        assert len(_covered(_bound('oring_endcap'))) >= 6
