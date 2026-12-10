"""
tests/test_drawing_manifold_two_sheet.py
========================================
Backlog 11b-5. The SAE manifold as one drawing with two sheets.

PR #562 split the port depths across two drawings because one drawing
could not hold both sheets. ``sae_manifold_two_sheet`` loads those two
``.kendraw`` files and joins them with ``add_sheet``. The sources stay
VAS-0005-01 and VAS-0005-02; the set is VAS-0005, SHEET 1 OF 2 and
SHEET 2 OF 2.

Y14.5 §1.4(f) inside that one drawing: 38.100 only on sheet 1, 2.540
and 17.475 only on sheet 2. Section letters are unique on VAS-0005:
sheet 1 is SECTION A-A, sheet 2 is SECTION B-B. ``release()`` passes
with no ``coverage=`` argument. A sheet-2 GD&T frame released as PDF
hits the 11b-4 backend
gate and writes nothing.
"""

from __future__ import annotations

import base64
import importlib.util
import re
import zlib
from pathlib import Path

import pytest

from kenforma.drawing.document import ReleaseRefused
from kenforma.drawing.view.section import SectionView
from tests.test_drawing_manifold_depth_split import (
    BLOCK_HEIGHT_MM,
    COUNTERBORE_DEPTH_MM,
    _dimension_values,
    _has,
)

_SET_PATH = (
    Path(__file__).resolve().parents[1] / 'drawings' / 'sae_manifold_set.py'
)


def _load_set():
    """Load ``drawings/sae_manifold_set.py`` by path.

    It is not a ``kenforma`` module: ``drawings/`` is not package data,
    and an installed wheel does not carry it.
    """
    spec = importlib.util.spec_from_file_location(
        'sae_manifold_set', _SET_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_SET = _load_set()
DRAWING_NUMBER = _SET.DRAWING_NUMBER
ENVELOPE_KENDRAW = _SET.ENVELOPE_KENDRAW
SECTION_KENDRAW = _SET.SECTION_KENDRAW
sae_manifold_two_sheet = _SET.sae_manifold_two_sheet

#: Tap-drill depth the section sheet prints, measured on the solid
#: (see ``test_drawing_manifold_depth_split``). Three-decimal form.
TAP_DRILL_DEPTH_MM = 17.475


def _pdf_page_count(path: Path) -> int:
    """Page count from the page tree. Same reading as the multi-sheet tests."""
    data = Path(path).read_bytes()
    counted = re.search(br'/Count\s+(\d+)\s*/Kids', data)
    pages = re.findall(br'/Type\s*/Page(?!s)', data)
    assert counted is not None, 'PDF page tree has no /Count'
    assert int(counted.group(1)) == len(pages)
    return len(pages)


def _pdf_page_streams(path: Path) -> list[str]:
    """Decoded content streams, in file order.

    reportlab writes each page as ASCII85 then Flate. The title-block
    line is the characters ``SHEET n OF m`` once both filters are
    undone. Order matches page order for this backend: page 1's stream
    is written before page 2's.
    """
    data = Path(path).read_bytes()
    pattern = re.compile(
        br'/Filter\s*\[\s*/ASCII85Decode\s*/FlateDecode\s*\]'
        br'\s*/Length\s+(\d+)\s*>>\s*stream\r?\n'
    )
    pages = []
    for match in pattern.finditer(data):
        raw = data[match.end():match.end() + int(match.group(1))]
        inflated = zlib.decompress(base64.a85decode(raw, adobe=True))
        pages.append(inflated.decode('latin-1'))
    return pages


class TestTheSourcesStaySeparateDrawings:
    """No OCC. 11b-5 does not edit, rename, or renumber the two files."""

    def test_envelope_is_still_vas_0005_01(self):
        text = ENVELOPE_KENDRAW.read_text(encoding='utf-8')
        assert "drawing_number = 'VAS-0005-01'" in text
        assert 'add_sheet' not in text

    def test_section_is_still_vas_0005_02(self):
        text = SECTION_KENDRAW.read_text(encoding='utf-8')
        assert "drawing_number = 'VAS-0005-02'" in text
        assert 'add_sheet' not in text


@pytest.fixture(scope='module')
def manifold(tmp_path_factory):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    drawing = sae_manifold_two_sheet()
    root = tmp_path_factory.mktemp('manifold_two_sheet')
    drawing.export(root / 'manifold.svg', backend='svg')
    svg1 = (root / 'manifold-sh1.svg').read_text(encoding='utf-8')
    svg2 = (root / 'manifold-sh2.svg').read_text(encoding='utf-8')
    return drawing, root, svg1, svg2


@pytest.mark.occ
class TestOneDrawingTwoSheets:

    def test_the_set_is_vas_0005_with_two_sheets(self, manifold):
        drawing, _root, svg1, svg2 = manifold
        assert len(drawing.sheets) == 2
        assert drawing.metadata.drawing_number == DRAWING_NUMBER
        assert drawing.sheets[1].metadata.drawing_number == DRAWING_NUMBER
        assert DRAWING_NUMBER in svg1 and DRAWING_NUMBER in svg2
        assert 'VAS-0005-01' not in svg1
        assert 'VAS-0005-02' not in svg2
        assert len(drawing.part_refs) == 1
        assert drawing.part_refs[0].path.name == 'sae_manifold.kenforma'

    def test_sheet_one_is_the_envelope_views(self, manifold):
        drawing, _root, _svg1, _svg2 = manifold
        assert [type(v).__name__ for v in drawing.views] == [
            'OrthographicView', 'OrthographicView', 'SectionView',
        ]
        assert [v.projection for v in drawing.views] == [
            'front', 'right', 'front',
        ]
        sections = [v for v in drawing.views if isinstance(v, SectionView)]
        assert [v.label for v in sections] == ['A']
        assert len(drawing.annotations) == 4

    def test_sheet_two_is_the_section_views(self, manifold):
        drawing, _root, _svg1, svg2 = manifold
        face = drawing.sheets[1]
        assert [type(v).__name__ for v in face.views] == [
            'OrthographicView', 'SectionView',
        ]
        assert [v.projection for v in face.views] == ['top', 'front']
        # Lead ruled: section letters are unique inside one drawing
        # number, so this sheet is B. VAS-0005-02 on its own stays A.
        sections = [v for v in face.views if isinstance(v, SectionView)]
        assert [v.label for v in sections] == ['B']
        assert 'SECTION B-B' in svg2
        assert 'SECTION A-A' not in svg2
        assert len(face.annotations) == 4


@pytest.mark.occ
class TestDepthsAreSplitInsideOneDrawing:
    """§1.4(f). A depth on both sheets would be the old defect, now
    inside one drawing number rather than across two files.
    """

    def test_sheet_one_prints_the_block_height_only(self, manifold):
        _drawing, _root, svg1, svg2 = manifold
        one = _dimension_values(svg1)
        two = _dimension_values(svg2)
        assert _has(one, BLOCK_HEIGHT_MM), (
            f'sheet 1 lost {BLOCK_HEIGHT_MM:.3f}; it prints {one}')
        assert not _has(one, COUNTERBORE_DEPTH_MM)
        assert not _has(one, TAP_DRILL_DEPTH_MM)
        assert not _has(two, BLOCK_HEIGHT_MM), (
            f'sheet 2 prints {BLOCK_HEIGHT_MM:.3f}; the unsectioned '
            f'height stays on sheet 1')

    def test_sheet_two_prints_both_sectioned_depths(self, manifold):
        _drawing, _root, svg1, svg2 = manifold
        one = _dimension_values(svg1)
        two = _dimension_values(svg2)
        assert _has(two, COUNTERBORE_DEPTH_MM), (
            f'sheet 2 lost {COUNTERBORE_DEPTH_MM:.3f}; it prints {two}')
        assert _has(two, TAP_DRILL_DEPTH_MM), (
            f'sheet 2 lost {TAP_DRILL_DEPTH_MM:.3f}; it prints {two}')
        assert not _has(one, COUNTERBORE_DEPTH_MM)
        assert not _has(one, TAP_DRILL_DEPTH_MM)

    def test_no_toleranced_value_is_on_both_sheets(self, manifold):
        _drawing, _root, svg1, svg2 = manifold
        one = {round(n, 3) for n in _dimension_values(svg1)}
        two = {round(n, 3) for n in _dimension_values(svg2)}
        shared = sorted(one & two)
        assert shared == [], (
            f'both sheets print {shared}; §1.4(f) wants each feature '
            f'of size once inside this drawing')


@pytest.mark.occ
class TestExportAndRelease:

    def test_svg_export_writes_both_sheets_with_sheet_lines(self, manifold):
        drawing, root, svg1, svg2 = manifold
        assert 'SHEET 1 OF 2' in svg1
        assert 'SHEET 2 OF 2' not in svg1
        assert 'SHEET 2 OF 2' in svg2
        assert 'SHEET 1 OF 2' not in svg2
        assert [p.name for p in drawing.last_export_paths] == [
            'manifold-sh1.svg', 'manifold-sh2.svg',
        ]
        assert not (root / 'manifold.svg').exists()

    def test_pdf_export_is_two_pages_with_both_sheet_lines(self, manifold, tmp_path):
        pytest.importorskip('reportlab')
        drawing, _root, _svg1, _svg2 = manifold
        pdf = drawing.export(tmp_path / 'manifold.pdf', backend='pdf')
        assert pdf.name == 'manifold.pdf'
        assert _pdf_page_count(pdf) == 2
        assert drawing.last_export_paths == (pdf,)
        pages = _pdf_page_streams(pdf)
        assert len(pages) == 2
        assert 'SHEET 1 OF 2' in pages[0]
        assert 'SHEET 2 OF 2' not in pages[0]
        assert 'SHEET 2 OF 2' in pages[1]
        assert 'SHEET 1 OF 2' not in pages[1]
        assert DRAWING_NUMBER in pages[0] and DRAWING_NUMBER in pages[1]
        assert not list(tmp_path.glob('manifold-sh*.pdf'))

    def test_release_passes_without_a_coverage_argument(self, manifold, tmp_path):
        """Own sheets are the coverage. No ``coverage=``."""
        drawing, _root, _svg1, _svg2 = manifold
        out = drawing.release(tmp_path / 'manifold.tex', backend='latex')
        assert out.is_file()
        text = out.read_text(encoding='utf-8')
        assert '{SHEET 1 OF 2}' in text
        assert '{SHEET 2 OF 2}' in text
        assert text.index('{SHEET 1 OF 2}') < text.index('{SHEET 2 OF 2}')
        assert DRAWING_NUMBER in text
        assert drawing.release_info is not None
        assert drawing.last_export_paths == (out,)
        assert not list(tmp_path.glob('manifold-sh*.tex'))

    def test_sheet_two_gdt_refuses_pdf_release_and_writes_nothing(
            self, manifold, tmp_path):
        """11b-4 GD&T backend gate. Not a new gate.

        A feature control frame on sheet 2 only, released as PDF, is
        the same refusal ``test_gdt_only_on_sheet_three_refuses_pdf``
        pins. The error names sheet 2. Nothing is written.
        """
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
        )

        drawing, _root, _svg1, _svg2 = manifold
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(120.0, 80.0),
        )
        drawing.sheets[1].annotate(frame)
        target = tmp_path / 'broken.pdf'
        info = drawing.release_info
        try:
            with pytest.raises(ReleaseRefused, match=r'sheet 2 of 2') as exc:
                drawing.release(target, backend='pdf')
            message = str(exc.value)
            assert 'GD&T' in message
            assert 'sheet 1 of 2' not in message
            assert not target.exists()
            assert list(tmp_path.iterdir()) == []
            assert drawing.release_info is info
        finally:
            drawing.sheets[1].annotations.remove(frame)
