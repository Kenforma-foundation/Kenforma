"""
tests/test_drawing_manifold_depth_split.py
==========================================
Y14.5 §1.4(f): a feature of size is specified once.

``sae_manifold`` (VAS-0005-01) and ``sae_manifold_section``
(VAS-0005-02) used to print the same two port depths — 2.540
counterbore, 17.475 tap-drill — from the same cut. A revision on one
drawing number left the other stating the old value, and nothing in
the tree compared them. That is the defect the 2026-09-09b drawings
handoff measured and left for the lead.

The split
---------
*Sectioned* depths (floors hidden from every outside view) live on
VAS-0005-02, next to the diameters of the same port:

    2.540   InletPort_counterbore.bottom ← Block.top
    17.475  InletPort.bottom             ← Block.top

*Unsectioned* depth (visible outline on the right view) stays on
VAS-0005-01:

    38.100  Block.top ← Block.bottom

Both sheets still carry the same ``SectionView`` (same plane, same
letter when #549 lands). The A-A path is not this change.

``tests/test_drawing_sae_manifold_sheet.py`` and
``tests/test_drawing_manifold_section_sheet.py`` each pin their own
sheet. This file is the comparison neither can make alone: a depth
that returned to both would pass each file and still violate §1.4(f).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.sae_port import sae_port_spec

DRAWINGS = Path(__file__).parent.parent / 'drawings'
SHEET_1 = DRAWINGS / 'sae_manifold.kendraw'
SHEET_2 = DRAWINGS / 'sae_manifold_section.kendraw'

_SPEC = sae_port_spec('SAE-08')
COUNTERBORE_DEPTH_MM = _SPEC.counterbore_depth * 25.4
BLOCK_HEIGHT_MM = 1.5 * 25.4


def _dimension_values(svg: str) -> list[float]:
    """Numbers the sheet prints as dimension values, not title-block
    furniture.

    Same extractor ``test_drawing_manifold_section_sheet`` uses: a
    number followed by a tolerance. A dimension that resolves and then
    renders as nothing is the failure this file exists for.
    """
    return [float(m) for m in re.findall(r'>\s*(?:⌀\s*)?(\d+\.\d+)\s*±', svg)]


def _render(sheet: Path, tmp_path: Path):
    from kenforma.drawing._runner import draw_kendraw_file

    out = tmp_path / (sheet.stem + '.svg')
    result = draw_kendraw_file(sheet, out=out, backend='svg')
    assert result.success, result.errors
    return result, out.read_text(encoding='utf-8')


def _has(values: list[float], want: float) -> bool:
    return any(abs(n - want) < 5e-4 for n in values)


class TestTheSourcesSplitTheAnchors:
    """No OCC. A depth that returned as an annotation on sheet 1
    would re-duplicate the feature even if a render test were skipped.
    """

    def test_sheet_one_no_longer_anchors_either_port_floor(self):
        text = SHEET_1.read_text(encoding='utf-8')
        assert 'InletPort_counterbore.bottom' not in text
        assert "named_face('InletPort.bottom')" not in text

    def test_sheet_two_still_anchors_both_port_floors(self):
        text = SHEET_2.read_text(encoding='utf-8')
        assert 'InletPort_counterbore.bottom' in text
        assert "named_face('InletPort.bottom')" in text

    def test_sheet_one_still_anchors_the_unsectioned_block_height(self):
        text = SHEET_1.read_text(encoding='utf-8')
        assert "named_face('Block.bottom')" in text
        assert "named_face('Block.top')" in text

    def test_both_sheets_still_cut_the_same_plane(self):
        """A-A letter path is not this change. Same point, same normal.

        #549 (still open at writing) stamps the letter; this only
        checks the plane the letter would name did not move.
        """
        # (0, −1, 0): the camera stands on the removed side; see
        # docs/drawings-view-convention.md.
        plane = (
            'cutting_plane_point  = (38.1, 25.4, 19.05)',
            'cutting_plane_normal = (0.0, -1.0, 0.0)',
        )
        one = SHEET_1.read_text(encoding='utf-8')
        two = SHEET_2.read_text(encoding='utf-8')
        for line in plane:
            assert line in one
            assert line in two


@pytest.fixture(scope='module')
def both(tmp_path_factory):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    root = tmp_path_factory.mktemp('depth_split')
    one = _render(SHEET_1, root)
    two = _render(SHEET_2, root)
    return one, two


@pytest.mark.occ
class TestSectionedDepthsLiveOnSheetTwoOnly:

    def test_counterbore_depth_is_on_the_section_sheet_only(self, both):
        (_r1, svg1), (_r2, svg2) = both
        assert not _has(_dimension_values(svg1), COUNTERBORE_DEPTH_MM), (
            f'VAS-0005-01 still prints {COUNTERBORE_DEPTH_MM:.3f}; '
            f'§1.4(f) moved it to VAS-0005-02')
        assert _has(_dimension_values(svg2), COUNTERBORE_DEPTH_MM), (
            f'VAS-0005-02 lost {COUNTERBORE_DEPTH_MM:.3f}; it prints '
            f'{_dimension_values(svg2)}')

    def test_tap_drill_depth_is_on_the_section_sheet_only(self, both):
        """17.475 is measured on the solid, not taken from the spec.

        Same measurement ``test_the_bore_depth_is_the_one_measured_on_the_solid``
        already owns; this only asks *which sheet* prints it.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.units import execute_kenforma_source
        from kenforma.drawing.view._hidden_line import _build_face_index
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        source = (Path(__file__).parent.parent / 'examples'
                  / 'sae_manifold.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        compound, _ = FeatureEvaluator(part).evaluate()

        z = {}
        for occ_face, named in _build_face_index(part, compound):
            if named is None or named.identifier not in (
                    'Block.top', 'InletPort.bottom'):
                continue
            box = Bnd_Box()
            brepbndlib.Add(occ_face, box)
            z[named.identifier] = box.Get()[2]

        depth = z['Block.top'] - z['InletPort.bottom']
        (_r1, svg1), (_r2, svg2) = both
        assert not _has(_dimension_values(svg1), depth), (
            f'VAS-0005-01 still prints {depth:.3f}; §1.4(f) moved it '
            f'to VAS-0005-02')
        assert _has(_dimension_values(svg2), depth), (
            f'VAS-0005-02 lost {depth:.3f}; it prints '
            f'{_dimension_values(svg2)}')


@pytest.mark.occ
class TestUnsectionedDepthStaysOnSheetOne:

    def test_block_height_stays_on_the_envelope_sheet(self, both):
        """38.1 — visible outline on the right view, not a cut.

        The port floors are hidden from that view. Putting 38.1 on
        the section sheet as well would be the same §1.4(f) defect
        in the other direction.
        """
        (_r1, svg1), (_r2, svg2) = both
        assert _has(_dimension_values(svg1), BLOCK_HEIGHT_MM), (
            f'VAS-0005-01 lost the unsectioned block height '
            f'{BLOCK_HEIGHT_MM:.3f}; it prints {_dimension_values(svg1)}')
        assert not _has(_dimension_values(svg2), BLOCK_HEIGHT_MM), (
            f'VAS-0005-02 now prints {BLOCK_HEIGHT_MM:.3f}; the '
            f'unsectioned envelope stays on VAS-0005-01')


@pytest.mark.occ
class TestNeitherSheetRepeatsTheOthersDepths:

    def test_no_toleranced_value_is_shared(self, both):
        """Any number both sheets print as a dimension is a
        re-duplication, not only the two that used to be shared.

        Title-block text is excluded: the extractor only keeps values
        that carry a ± tolerance, which the title block does not.
        """
        (_r1, svg1), (_r2, svg2) = both
        one = {round(n, 3) for n in _dimension_values(svg1)}
        two = {round(n, 3) for n in _dimension_values(svg2)}
        shared = sorted(one & two)
        assert shared == [], (
            f'both sheets print {shared}; §1.4(f) wants each feature '
            f'of size on one drawing number')
