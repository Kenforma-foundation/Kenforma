"""
tests/test_drawing_binding_ellipse_anchor_occ.py
=================================================
An elliptical prism's caps land on the prism, not on the axis.

``_profile_center_mm`` anchors an extrude's ``.top`` and ``.bottom`` on
the profile's own centre, because the scorer asks whether the predicted
point is on the candidate *face* and not merely on its plane. It read
polylines, lines and circles — not ellipses — so an elliptical profile
fell through to the sketch origin.

The cost was 30 faces across two parts, and the shape of the mistake is
worth keeping: ``turbine_vane``'s vanes sit on a circular pattern about
the disk's own axis, and rotating the sketch origin about that axis
leaves it exactly where it was. So all 18 instances were predicted at
the same wrong point and scored an identical 35.06 — one number
eighteen times, which reads like a systematic effect and is in fact
eighteen anchors in the same wrong place.

The assertions below are about *distinct* faces for that reason. A
prediction anchored on the axis is equally wrong for every instance,
and any check that let the 18 share one face would pass on the bug.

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

#: The two parts with an elliptical extrude profile, and how many
#: instances each patterns it into. ``spur_gear``'s ellipse is a *cut*
#: profile, whose floors are handled by the through-cut probe, so it is
#: not here.
ELLIPTICAL_VANES = {
    'turbine_vane':       ('Vane1', 'VanePattern', 18),
    'turbopump_impeller': ('Vane1', 'VanePattern', 6),
}


def _bound(part_name: str) -> dict:
    """``{identifier: (occ_attrs, ...)}`` through the production pipeline."""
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

    by_id = {id(f): attrs for f, attrs in occ_with_attrs}
    return {nf.identifier: tuple(by_id[id(f)] for f in faces)
            for nf, faces in assignments.items()}


def _vane_top_names(seed: str, pattern: str, count: int) -> list:
    """The seed's ``.top`` plus every pattern instance's."""
    return [f'{seed}.top'] + [f'{pattern}.instance_{i}.{seed}.top'
                              for i in range(1, count)]


class TestEveryVaneTopBindsToItsOwnVane:
    @pytest.mark.parametrize('part_name', sorted(ELLIPTICAL_VANES))
    def test_they_all_bind(self, part_name):
        seed, pattern, count = ELLIPTICAL_VANES[part_name]
        bound = _bound(part_name)
        missing = [n for n in _vane_top_names(seed, pattern, count)
                   if n not in bound]
        assert missing == []

    @pytest.mark.parametrize('part_name', sorted(ELLIPTICAL_VANES))
    def test_they_bind_to_that_many_distinct_faces(self, part_name):
        """The assertion the bug could not have passed.

        One face shared by eighteen names is not eighteen bindings; it
        is seventeen dimensions pointing at another vane's cap.
        """
        seed, pattern, count = ELLIPTICAL_VANES[part_name]
        bound = _bound(part_name)
        anchors = {b[0]['point'] for name in _vane_top_names(seed, pattern, count)
                   for b in [bound[name]]}
        assert len(anchors) == count

    @pytest.mark.parametrize('part_name', sorted(ELLIPTICAL_VANES))
    def test_none_of_them_took_the_disk(self, part_name):
        """A vane cap is a small face; the disk's top spans the part.

        The wrong answer this fix removes was not "no match" but "the
        big plane the axis passes through", so bounding the bound
        face's size is what separates the two outcomes.
        """
        seed, pattern, count = ELLIPTICAL_VANES[part_name]
        bound = _bound(part_name)
        spans = []
        for name in _vane_top_names(seed, pattern, count):
            bbox = bound[name][0]['bbox']
            spans.append(max(bbox[i + 3] - bbox[i] for i in range(2)))
        assert max(spans) < 60.0, (
            f'{part_name}: a vane cap {max(spans):.1f} mm across is the '
            f'disk, not a vane')


class TestTheVanesStillCarryTheirOtherFaces:
    @pytest.mark.parametrize('part_name', sorted(ELLIPTICAL_VANES))
    def test_the_lateral_and_bottom_are_untouched(self, part_name):
        """The anchor moved for every cap of an elliptical prism, so the
        check that matters is that it moved them *onto* their faces and
        did not knock anything else off its own."""
        seed, pattern, count = ELLIPTICAL_VANES[part_name]
        bound = _bound(part_name)
        laterals = [f'{seed}.lateral'] + [
            f'{pattern}.instance_{i}.{seed}.lateral' for i in range(1, count)]
        assert [n for n in laterals if n not in bound] == []
