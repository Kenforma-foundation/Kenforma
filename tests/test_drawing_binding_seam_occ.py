"""
tests/test_drawing_binding_seam_occ.py
========================================
Detecting a seam split in real geometry.

``tests/test_drawing_binding_seam.py`` tests what the matcher does once
it is told two faces are one surface. This file tests the deciding: the
two re-authored keyways each split their bore, and three shapes that a
looser rule would swallow are left alone.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parent.parent

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required for seam detection')


from kenforma.drawing.binding import (                             # noqa: E402
    assign_matches_multi,
    expected_attrs,
)
from kenforma.drawing.binding.occ_attrs import (                   # noqa: E402
    occ_face_attrs,
    seam_split_groups,
)
from kenforma.export.step import FeatureEvaluator                  # noqa: E402
from kenforma.units import execute_kenforma_source                 # noqa: E402


def _faces(part_name: str) -> list:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()
    out = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        out.append(topods.Face(explorer.Current()))
        explorer.Next()
    return part, out


def _bound_multi(part_name: str) -> dict:
    part, faces = _faces(part_name)
    named = list(part._face_registry.active_faces())
    got = assign_matches_multi(
        [(nf, expected_attrs(nf, part)) for nf in named],
        [(f, occ_face_attrs(f)) for f in faces],
        groups=seam_split_groups(faces))
    return {nf.identifier: tuple(got[nf]) for nf in got}


class TestSeamSplitSurfaces:
    """The two re-authored keyways, and what each one's bore does."""

    @pytest.mark.parametrize('part_name,radius', [
        ('gearbox_flange', 38.1),
        ('spur_gear', 7.0),
    ])
    def test_the_keyway_splits_the_bore_in_two(self, part_name, radius):
        _, faces = _faces(part_name)
        groups = seam_split_groups(faces)
        bores = [g for g in groups
                 if abs(occ_face_attrs(faces[g[0]]).get('radius', 0)
                        - radius) < 1e-6]
        assert len(bores) == 1, groups
        assert len(bores[0]) == 2

    @pytest.mark.parametrize('part_name,name,radius', [
        ('gearbox_flange', 'FlangeBody.lateral_inner', 38.1),
        ('spur_gear', 'BoreCut.wall', 7.0),
    ])
    def test_the_bore_s_name_owns_both_pieces(self, part_name, name, radius):
        bound = _bound_multi(part_name)
        assert name in bound, sorted(bound)
        assert len(bound[name]) == 2
        for face in bound[name]:
            assert occ_face_attrs(face)['radius'] == pytest.approx(radius)

    def test_both_pieces_are_the_same_cylinder(self):
        _, faces = _faces('gearbox_flange')
        group = [g for g in seam_split_groups(faces) if len(g) == 2][0]
        a, b = (occ_face_attrs(faces[i]) for i in group)
        assert a['radius'] == pytest.approx(b['radius'])
        assert a['point'] == pytest.approx(b['point'])
        dot = sum(x * y for x, y in zip(a['axis'], b['axis']))
        assert abs(dot) == pytest.approx(1.0)

    def test_the_two_pieces_together_span_the_whole_cylinder(self):
        from OCC.Core.BRepTools import breptools

        _, faces = _faces('gearbox_flange')
        group = [g for g in seam_split_groups(faces) if len(g) == 2][0]
        spans = []
        for i in group:
            u0, u1, _, _ = breptools.UVBounds(faces[i])
            spans.append(u1 - u0)
        assert sum(spans) == pytest.approx(2.0 * math.pi, abs=1e-6)

    def test_the_representative_is_the_bigger_piece(self):
        from OCC.Core.BRepTools import breptools

        bound = _bound_multi('gearbox_flange')
        pieces = bound['FlangeBody.lateral_inner']
        spans = [breptools.UVBounds(f)[1] - breptools.UVBounds(f)[0]
                 for f in pieces]
        assert spans[0] == max(spans)


class TestSweptEllipsesSplitToo:
    """spur_gear's 24 tooth gaps, which are the same phenomenon.

    An ellipse swept along a line closes on itself exactly as a circle
    does, so it has a seam. Each gap cut breaks through the tip circle,
    which exposes that seam, and the gap's one ``GapCut.wall`` name then
    had two candidates it could not choose between — 48 faces, 0 bound.
    """

    def test_the_gaps_arrive_as_48_elliptical_faces(self):
        _, faces = _faces('spur_gear')
        ellipses = [i for i, f in enumerate(faces)
                    if occ_face_attrs(f)['kind'] == 'extruded_ellipse']
        assert len(ellipses) == 48

    def test_those_48_faces_are_24_surfaces(self):
        _, faces = _faces('spur_gear')
        groups = [g for g in seam_split_groups(faces)
                  if occ_face_attrs(faces[g[0]])['kind'] == 'extruded_ellipse']
        assert len(groups) == 24
        assert all(len(g) == 2 for g in groups)

    def test_every_elliptical_face_is_in_exactly_one_group(self):
        _, faces = _faces('spur_gear')
        ellipses = {i for i, f in enumerate(faces)
                    if occ_face_attrs(f)['kind'] == 'extruded_ellipse'}
        grouped = [i for g in seam_split_groups(faces) for i in g
                   if i in ellipses]
        assert sorted(grouped) == sorted(ellipses)
        assert len(grouped) == len(set(grouped))

    def test_all_24_gap_walls_bind(self):
        bound = _bound_multi('spur_gear')
        walls = [name for name in bound if name.endswith('GapCut.wall')]
        assert len(walls) == 24

    def test_each_gap_wall_owns_both_of_its_pieces(self):
        bound = _bound_multi('spur_gear')
        for name, pieces in bound.items():
            if name.endswith('GapCut.wall'):
                assert len(pieces) == 2, name

    def test_no_two_gap_walls_claim_the_same_face(self):
        bound = _bound_multi('spur_gear')
        claimed = [id(f) for name, pieces in bound.items()
                   for f in pieces if name.endswith('GapCut.wall')]
        assert len(claimed) == len(set(claimed)) == 48

    def test_a_gap_wall_binds_to_the_ellipse_the_predictor_asked_for(self):
        """Both pieces carry the semi-axes the prediction named.

        Asserted against ``expected_attrs`` rather than against literal
        millimetres, because the gap's ellipse is derived from the
        gear's module and tooth count — a literal here would be a
        second, silently drifting copy of that arithmetic.
        """
        source = (REPO_ROOT / 'examples' / 'spur_gear.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        by_id = {nf.identifier: nf
                 for nf in part._face_registry.active_faces()}

        bound = _bound_multi('spur_gear')
        name = next(n for n in bound if n.endswith('GapCut.wall'))
        predicted = expected_attrs(by_id[name], part)
        assert predicted['kind'] == 'extruded_ellipse'

        for face in bound[name]:
            attrs = occ_face_attrs(face)
            assert attrs['major'] == pytest.approx(predicted['major'],
                                                   rel=1e-6)
            assert attrs['minor'] == pytest.approx(predicted['minor'],
                                                   rel=1e-6)

    def test_both_pieces_of_a_wall_report_the_same_ellipse(self):
        """The property the grouping rests on, stated directly."""
        bound = _bound_multi('spur_gear')
        name = next(n for n in bound if n.endswith('GapCut.wall'))
        a, b = (occ_face_attrs(f) for f in bound[name])
        assert a['major'] == pytest.approx(b['major'])
        assert a['minor'] == pytest.approx(b['minor'])
        assert a['center'] == pytest.approx(b['center'])


class TestTheGapCutFloorsDoNotExist:
    """The other half of what was unbound on this part.

    The floors were reported as unpredictable. They are not: the cut
    goes clean through the blank, so there is no floor to predict. The
    old code asked for a readable profile before it asked whether the
    cut went through, which put an 'unknown' in front of the real
    answer.
    """

    def test_every_gap_cut_floor_is_classified_nonexistent(self):
        source = (REPO_ROOT / 'examples' / 'spur_gear.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        floors = [nf for nf in part._face_registry.active_faces()
                  if nf.identifier.endswith('GapCut.bottom')]
        assert len(floors) == 24
        for named_face in floors:
            attrs = expected_attrs(named_face, part)
            assert attrs['kind'] == 'nonexistent', named_face.identifier
            assert 'through-cut' in attrs['reason']


class TestWhatIsNotASeamSplit:
    """Three shapes the rule must leave alone. Each would be swallowed
    by a looser rule, and each is a real part."""

    def test_the_gear_s_24_tooth_arcs_stay_24_surfaces(self):
        # One cylinder, one axial band, 24 arcs differing only in u —
        # everything a same-surface test would call a match. Tooth
        # material separates them, so no two share an edge.
        _, faces = _faces('spur_gear')
        tip_arcs = [i for i, f in enumerate(faces)
                    if occ_face_attrs(f).get('kind') == 'cylinder'
                    and abs(occ_face_attrs(f)['radius'] - 26.0) < 1e-6]
        assert len(tip_arcs) == 24
        grouped = {i for g in seam_split_groups(faces) for i in g}
        assert not (set(tip_arcs) & grouped)

    def test_the_piston_s_three_bands_stay_three_surfaces(self):
        # An *axial* split: three coaxial bands of one radius with
        # grooves between them. Where they do meet it is along a
        # circle, not a generatrix, so the rule declines.
        _, faces = _faces('oring_piston')
        bands = [i for i, f in enumerate(faces)
                 if occ_face_attrs(f).get('kind') == 'cylinder'
                 and abs(occ_face_attrs(f)['radius'] - 25.4) < 1e-6]
        assert len(bands) == 3
        grouped = {i for g in seam_split_groups(faces) for i in g}
        assert not (set(bands) & grouped)

    def test_coplanar_faces_are_never_grouped(self):
        # The rule is about a *seam*, which only a periodic surface has.
        # transparency_inner has four coplanar copies of one face.
        _, faces = _faces('transparency_inner')
        groups = seam_split_groups(faces)
        for group in groups:
            assert occ_face_attrs(faces[group[0]])['kind'] in ('cylinder',
                                                               'cone')

    def test_a_part_with_no_split_surface_reports_none(self):
        _, faces = _faces('bracket')
        assert seam_split_groups(faces) == []
