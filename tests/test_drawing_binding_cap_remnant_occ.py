"""
tests/test_drawing_binding_cap_remnant_occ.py
============================================
The shipped starfighter wing's hinge-boss start cap is two remnants.

``Boss`` is an XY cylinder centred in the panel thickness. The panel
occupies the middle of the disc, so OCC hands back the proud piece
below y = 0 and the proud piece above y = WING_THICK. They are the
same infinite plane, they do not share an edge (the panel separates
them), and the predicted centre sits in the gap. Before this slice
the gap gate refused both — five plane-phantoms (standalone + four
assembly copies). After, ``Boss.bottom`` binds both pieces.

``Boss.top`` already bound one remnant; the union may also pick up
the small above-panel sliver. That is extra faces, not a new name.

Does not claim INTERIOR. The end cap is on the boundary; a drawing
can dimension it. ``tests/test_propagation_held_false_interior.py``
still pins ACTIVE.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing.binding import assign_matches_multi, expected_attrs
from kenforma.drawing.binding.diagnose import classify_unbound
from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
from kenforma.export.step import FeatureEvaluator
from kenforma.runner import KenformaRunner
from kenforma.units import execute_kenforma_source


REPO = Path(__file__).parent.parent
EXAMPLES = REPO / 'examples'


def _bind_multi(part):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    shape, _ = FeatureEvaluator(part).evaluate()
    faces, walk = [], TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        faces.append(topods.Face(walk.Current()))
        walk.Next()
    occ_pairs = [(f, occ_face_attrs(f)) for f in faces]
    groups = seam_split_groups(faces)
    named = list(part.named_faces())
    predicted = [(nf, expected_attrs(nf, part)) for nf in named]
    assignments = assign_matches_multi(predicted, occ_pairs, groups=groups)
    unbound = classify_unbound(predicted, occ_pairs, groups=groups)
    return assignments, unbound, occ_pairs


class TestBossBottomBindsBothRemnants:
    def test_standalone_wing_binds_boss_bottom(self):
        part = execute_kenforma_source(
            (EXAMPLES / 'starfighter_wing.kenforma').read_text(encoding='utf-8'))['part']
        assignments, unbound, _ = _bind_multi(part)
        bound = {n.identifier: faces for n, faces in assignments.items()}
        assert 'Boss.bottom' in bound
        assert len(bound['Boss.bottom']) == 2
        assert all(u.identifier != 'Boss.bottom' for u in unbound)

    def test_the_two_pieces_sit_on_opposite_sides_of_the_panel(self):
        """One remnant is below y = 0, one is above y = WING_THICK."""
        part = execute_kenforma_source(
            (EXAMPLES / 'starfighter_wing.kenforma').read_text(encoding='utf-8'))['part']
        assignments, _, occ_pairs = _bind_multi(part)
        bound = {n.identifier: faces for n, faces in assignments.items()}
        attrs_of = {id(f): a for f, a in occ_pairs}
        boxes = [attrs_of[id(f)]['bbox'] for f in bound['Boss.bottom']]
        y_hi = [b[4] for b in boxes]
        y_lo = [b[1] for b in boxes]
        assert min(y_hi) <= 0.0 + 1e-3
        assert max(y_lo) >= 13.97 - 1e-3

    def test_four_assembly_wings_bind_boss_bottom(self):
        result = KenformaRunner().run(str(EXAMPLES / 'starfighter.kenforma'))
        wings = [i.part for i in result.assembly.instances
                 if i.name.startswith('wing_')]
        assert len(wings) == 4
        for wing in wings:
            assignments, _, _ = _bind_multi(wing)
            bound = {n.identifier: faces for n, faces in assignments.items()}
            assert 'Boss.bottom' in bound, wing
            assert len(bound['Boss.bottom']) == 2


class TestTheRuleDoesNotStealVoluteUndersides:
    def test_remnant_grouping_still_refuses_the_volute_pair(self):
        """Same-side fused undersides at z = 0. Not a split cap.
        Remnant grouping stays silent; ScrollBody binds via
        ``same_side_partner``, InletEye is REMOVED."""
        from kenforma.geometry.face import FaceStatus

        part = execute_kenforma_source(
            (EXAMPLES / 'volute_casing.kenforma').read_text(encoding='utf-8'))['part']
        assignments, unbound, _ = _bind_multi(part)
        bound = {n.identifier: faces for n, faces in assignments.items()}
        assert 'InletEye.bottom' not in bound
        assert part._face_registry.get('InletEye.bottom').status is (
            FaceStatus.REMOVED)
        assert 'ScrollBody.bottom' in bound
        assert 'FrontRing.bottom' in bound
        assert bound['ScrollBody.bottom'] == bound['FrontRing.bottom']
        ids = {u.identifier for u in unbound}
        assert 'InletEye.bottom' not in ids
        assert 'ScrollBody.bottom' not in ids
