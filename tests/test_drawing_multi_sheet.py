"""Multi-sheet container and the Y14.1 ``SHEET n OF m`` field.

Backlog 11a. A drawing holds ``drawing.sheets``. Sheet 1 is the
drawing itself, so a one-sheet drawing is unchanged apart from the
new title-block line. Continuation sheets use the full block unless
the reduced template is selected. ``export()`` writes every sheet:
one page per sheet in a PDF and in one multi-page LaTeX file, and
one file per sheet for SVG, DXF and DWG. ``release()`` checks every
sheet and then writes those same files. A drawing's own sheets
count as coverage.
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import re
import shutil
import subprocess
import warnings
import zlib
from datetime import date
from pathlib import Path

import pytest

from kenforma.drawing.backend import get_backend
from kenforma.drawing.document import (
    Drawing,
    DrawingMetadata,
    DrawingSheet,
    PartGeometryChangedError,
    PartRef,
    ReleaseRefused,
    _DRAWINGSHEET_FORWARDED,
)
from kenforma.drawing.layout.title_block import (
    CONTINUATION_BLOCK_LABELS,
    SHEET_FIELD_BASELINE_MM,
    SHEET_FIELD_CAPITAL_MM,
    TITLE_BLOCK_HEIGHT_MM,
    TITLE_BLOCK_LABELS,
    TITLE_BLOCK_WIDTH_MM,
    format_sheet_field,
    slots_for_drawing,
    title_block_em_size,
    title_block_spec,
    uses_continuation_title_block,
)
from kenforma.drawing.sheet import CONTINUATION_TITLE_BLOCK, Sheet
from kenforma.drawing._abc import View
from tests._stable_export import stable_export_bytes as _stable_export_bytes


class _Mark(View):
    """A view with nothing to project. Enough to see which sheet owns it."""

    def __init__(self):
        self.part = None
        self.pos = (10.0, 10.0)
        self.scale = None

    def endpoint(self, geom_ref, at='center'):
        return None


def _drawing(**metadata) -> Drawing:
    fields = dict(title='Bracket', drawing_number='VAS-0001',
                  author='A. Duggleby', date=date(2026, 9, 24))
    fields.update(metadata)
    return Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(**fields))


def _svg(face, tmp_path, name='sheet.svg') -> str:
    out = tmp_path / name
    get_backend('svg').render(face, out)
    return out.read_text(encoding='utf-8')


class TestOneSheetIsUnchanged:
    def test_sheets_is_the_drawing_itself(self):
        drawing = Drawing(sheet=Sheet.B())
        assert drawing.sheets == (drawing,)
        assert drawing.sheets[0] is drawing

    def test_the_slot_reads_sheet_one_of_one(self):
        assert slots_for_drawing(Drawing(sheet=Sheet.B()))['sheet'] == (
            'SHEET 1 OF 1')

    def test_svg_prints_sheet_one_of_one(self, tmp_path):
        text = _svg(Drawing(sheet=Sheet.B()), tmp_path)
        assert 'SHEET 1 OF 1' in text
        # The full block is still the full block.
        assert 'CUSTOMER' in text
        assert 'NOTES' in text
        assert 'height="92"' in text

    def test_the_new_row_is_the_shared_table(self):
        rows = [row for row in TITLE_BLOCK_LABELS if row[2] == 'sheet']
        assert rows == [(124.0, SHEET_FIELD_BASELINE_MM, 'sheet',
                         SHEET_FIELD_CAPITAL_MM, False, None)]

    def test_the_phrase_fits_the_column_at_three_millimetre_capitals(self):
        """3.0 mm capital. Width is the DejaVu advance, not ``em * 0.6``.

        See ``LEAD_Y14_1_READING``. Text starts at x=124. The inset
        of the 190 mm frame is the right edge. Baseline stays 37 mm,
        cap top 40 mm, size-value baseline 44 mm.
        """
        from kenforma.drawing.backend._styles import lettering_em_size
        from kenforma.drawing.layout.title_block import (
            title_block_ink_right,
            title_block_text_width_mm,
        )

        assert SHEET_FIELD_CAPITAL_MM == 3.0
        em = lettering_em_size(SHEET_FIELD_CAPITAL_MM)
        assert em == pytest.approx(4.10, abs=0.01)
        budget = title_block_ink_right(TITLE_BLOCK_WIDTH_MM) - 124.0
        assert budget == 62.0
        width_99 = title_block_text_width_mm(
            'SHEET 99 OF 99', SHEET_FIELD_CAPITAL_MM,
            capital=True, bold=False)
        width_999 = title_block_text_width_mm(
            'SHEET 999 OF 999', SHEET_FIELD_CAPITAL_MM,
            capital=True, bold=False)
        assert len('SHEET 99 OF 99') == 14
        assert len('SHEET 999 OF 999') == 16
        assert width_99 == pytest.approx(33.333, abs=0.01)
        assert width_999 == pytest.approx(38.555, abs=0.01)
        assert width_99 <= budget
        assert width_999 <= budget
        assert SHEET_FIELD_BASELINE_MM == 37.0
        assert SHEET_FIELD_BASELINE_MM + SHEET_FIELD_CAPITAL_MM == 40.0
        size_y = next(y for _x, y, key, *_rest in TITLE_BLOCK_LABELS
                      if key == 'sheet_size')
        assert size_y == 44.0
        assert TITLE_BLOCK_WIDTH_MM == 190.0
        assert TITLE_BLOCK_HEIGHT_MM == 92.0
        assert len('SHEET 1 OF 1') == len('SHEET 2 OF 2')


class TestAddingSheets:
    def test_add_sheet_appends_and_keeps_sheet_one(self):
        drawing = _drawing()
        original = drawing.sheet
        second = drawing.add_sheet()

        assert isinstance(second, DrawingSheet)
        assert drawing.sheets == (drawing, second)
        assert second.owner is drawing
        assert drawing.sheet is original
        assert second.sheet is not original
        assert second.sheet.width_mm == original.width_mm
        assert second.sheet.scale == original.scale
        # Full block, not the reduced one.
        assert second.sheet.title_block == original.title_block
        assert not uses_continuation_title_block(second.sheet)

    def test_a_copied_override_dict_is_not_shared(self):
        drawing = Drawing(sheet=Sheet.B(
            title_block_slot_overrides={'notes': 'from sheet 1'}))
        second = drawing.add_sheet()
        second.sheet.title_block_slot_overrides['notes'] = 'from sheet 2'
        assert drawing.sheet.title_block_slot_overrides['notes'] == (
            'from sheet 1')

    def test_views_stay_on_the_sheet_they_were_added_to(self):
        drawing = Drawing(sheet=Sheet.B(scale='1:2'))
        second = drawing.add_sheet(Sheet.B(scale='2:1'))
        on_first = drawing.view(_Mark())
        on_second = second.view(_Mark())

        assert drawing.views == [on_first]
        assert second.views == [on_second]
        assert on_first._sheet_scale == pytest.approx(0.5)
        assert on_second._sheet_scale == pytest.approx(2.0)

    def test_a_non_sheet_is_refused(self):
        drawing = Drawing(sheet=Sheet.B())
        with pytest.raises(TypeError, match='add_sheet'):
            drawing.add_sheet('B')

    def test_numbers_follow_order(self):
        drawing = _drawing()
        second = drawing.add_sheet()
        third = drawing.add_sheet()
        assert slots_for_drawing(drawing)['sheet'] == 'SHEET 1 OF 3'
        assert slots_for_drawing(second)['sheet'] == 'SHEET 2 OF 3'
        assert slots_for_drawing(third)['sheet'] == 'SHEET 3 OF 3'
        assert format_sheet_field(2, 3) == 'SHEET 2 OF 3'

    def test_an_override_still_wins(self):
        drawing = Drawing(sheet=Sheet.B(
            title_block_slot_overrides={'sheet': 'SHEET A'}))
        assert slots_for_drawing(drawing)['sheet'] == 'SHEET A'


class TestTwoSheetSvg:
    def test_each_title_block_reads_its_own_count(self, tmp_path):
        drawing = _drawing()
        second = drawing.add_sheet()

        first = _svg(drawing, tmp_path, 'sheet1.svg')
        other = _svg(second, tmp_path, 'sheet2.svg')

        assert 'SHEET 1 OF 2' in first
        assert 'SHEET 2 OF 2' not in first
        assert 'SHEET 2 OF 2' in other
        assert 'SHEET 1 OF 2' not in other
        # Default continuation is the full block.
        assert 'CUSTOMER' in other
        assert 'NOTES' in other
        assert 'DRAWN' in other
        assert 'VAS-0001' in other

    def test_export_writes_both_sheets(self, tmp_path):
        drawing = _drawing()
        drawing.add_sheet()
        drawing.export(tmp_path / 'out.svg', backend='svg')
        names = sorted(p.name for p in tmp_path.iterdir())
        assert names == ['out-sh1.svg', 'out-sh2.svg']
        assert 'SHEET 1 OF 2' in (tmp_path / 'out-sh1.svg').read_text(
            encoding='utf-8')
        assert 'SHEET 2 OF 2' in (tmp_path / 'out-sh2.svg').read_text(
            encoding='utf-8')
        assert [p.name for p in drawing.last_export_paths] == names


class TestTheReducedContinuationBlock:
    def test_the_flag_selects_the_template(self):
        drawing = _drawing()
        second = drawing.add_sheet(continuation_block=True)
        assert second.sheet.title_block == CONTINUATION_TITLE_BLOCK
        assert uses_continuation_title_block(second.sheet)
        assert title_block_spec(second.sheet)[3] is CONTINUATION_BLOCK_LABELS
        # Sheet 1 is untouched.
        assert not uses_continuation_title_block(drawing.sheet)

    def test_passing_the_template_selects_it_without_the_flag(self):
        drawing = _drawing()
        second = drawing.add_sheet(
            Sheet.C(title_block=CONTINUATION_TITLE_BLOCK))
        assert second.sheet.width_mm == Sheet.C().width_mm
        assert uses_continuation_title_block(second.sheet)

    def test_svg_renders_the_reduced_block(self, tmp_path):
        drawing = _drawing()
        second = drawing.add_sheet(continuation_block=True)
        text = _svg(second, tmp_path)
        assert 'SHEET 2 OF 2' in text
        assert 'VAS-0001' in text
        assert 'REV -' in text
        assert 'height="36"' in text
        assert 'height="92"' not in text
        # SIZE and SCALE caption + value in the bottom band.
        assert re.search(r'<text[^>]*>SIZE</text>', text)
        assert re.search(r'<text[^>]*>B</text>', text)
        assert re.search(r'<text[^>]*>SCALE</text>', text)
        assert re.search(r'<text[^>]*>1:1</text>', text)
        assert re.search(
            r'<text[^>]*font-size="4\.104"[^>]*>SHEET 2 OF 2</text>', text)
        # The fields the reduced block drops. The CAGE caption stays.
        # An unset code is omitted, not an empty text node.
        assert 'CUSTOMER' not in text
        assert 'NOTES' not in text
        assert 'SHEET SIZE' not in text
        # The reduced block drops DRAWN. The format sign-off still
        # prints the word, at the 3 mm note em, not the 5 mm caption.
        for match in re.finditer(r'<text[^>]*>DRAWN</text>', text):
            tag = match.group(0)
            assert 'font-size="6.84"' not in tag
            assert 'font-size="4.104"' in tag
        assert re.search(r'<text[^>]*>CAGE CODE</text>', text)
        # #2697 leaves the CAGE value node empty when the code is unset.
        assert 'None' not in text

    def test_latex_renders_the_reduced_block(self, tmp_path):
        drawing = _drawing()
        second = drawing.add_sheet(continuation_block=True)
        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(second, out)
        text = out.read_text(encoding='utf-8')
        assert '{SHEET 2 OF 2}' in text
        assert '{VAS-0001}' in text
        assert '{SIZE}' in text
        assert '{B}' in text
        assert '{SCALE}' in text
        assert '{1:1}' in text
        assert '{REV -}' in text
        assert '{CUSTOMER}' not in text
        assert '{NOTES}' not in text
        assert '{CAGE CODE}' in text
        # Sign-off repeats DRAWN at note height. The reduced block
        # does not letter it at the 5 mm caption em.
        for line in text.splitlines():
            if '{DRAWN}' in line:
                assert '6.84' not in line
                assert '4.104' in line
        assert '{None}' not in text

    def test_the_template_rows_match_the_table(self):
        """The continuation template is a text file. Pin it to the table
        the other backends loop, the way the full block is pinned."""
        group = re.compile(
            r'<g transform="translate\((-?[\d.]+), *(-?[\d.]+)\) '
            r'scale\(1, *-1\)">(.*?)</g>', re.DOTALL)
        text_row = re.compile(
            r'<text x="0" y="(-?[\d.]+)" font-size="([\d.]+)"[^>]*>')
        body = Path(CONTINUATION_TITLE_BLOCK).read_text(encoding='utf-8')
        found = set()
        for x, top, inner in group.findall(body):
            for y, size in text_row.findall(inner):
                found.add((float(x), round(float(top) - float(y), 3),
                           float(size)))
        from kenforma.drawing.backend._styles import fmt
        table = {
            (float(x), round(float(y), 3),
             float(fmt(title_block_em_size(key, size, literal))))
            for x, y, key, size, _bold, literal in CONTINUATION_BLOCK_LABELS
        }
        assert found == table
        assert len(found) == len(CONTINUATION_BLOCK_LABELS)


class TestTheForwardList:
    def test_release_is_not_forwarded(self):
        drawing = _drawing()
        second = drawing.add_sheet()
        with pytest.raises(AttributeError):
            second.release

    def test_stale_part_refs_is_not_forwarded(self):
        drawing = _drawing()
        second = drawing.add_sheet()
        with pytest.raises(AttributeError):
            second.stale_part_refs

    def test_an_unset_sheet_raises_instead_of_recursing(self):
        bare = object.__new__(DrawingSheet)
        for name in ('views', 'owner', 'part_refs'):
            with pytest.raises(AttributeError):
                getattr(bare, name)

    def test_copy_keeps_the_owner(self):
        drawing = _drawing()
        second = drawing.add_sheet()
        clone = copy.copy(second)
        assert clone.owner is drawing

    def test_forwarded_names_match_the_drawing(self):
        drawing = _drawing()
        second = drawing.add_sheet()
        assert _DRAWINGSHEET_FORWARDED
        for name in _DRAWINGSHEET_FORWARDED:
            assert getattr(second, name) == getattr(drawing, name)

    def test_sheet_two_reads_its_own_part_not_sheet_one(self):
        """Sheet 1 views part A; sheet 2 views part B. The continuation
        lists B's tolerances and datum targets, not A's."""
        from tests.test_drawing_document_mbd import FLAT, _View, _plate
        from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone

        part_a = _plate('plate-a')
        part_a.named_face('Boss1.top').tolerance(*FLAT)
        part_a.named_face('Boss1.top').as_datum('A')
        part_a.named_face('Boss1.top').datum_target(1, area=6.0)

        part_b = _plate('plate-b')
        part_b.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.10))
        part_b.named_face('Boss1.top').as_datum('B')
        part_b.named_face('Boss1.top').datum_target(2, area=8.0)

        drawing = Drawing(sheet=Sheet.B())
        second = drawing.add_sheet()
        drawing.view(_View(part=part_a))
        second.view(_View(part=part_b))

        assert second.declared_tolerances() == part_b.tolerances
        assert part_a.tolerances[0] not in second.declared_tolerances()
        assert second.declared_datum_targets() == part_b.datum_targets
        assert part_a.datum_targets[0] not in second.declared_datum_targets()

    def test_an_invented_frame_and_target_are_skipped_on_sheet_two(
            self, tmp_path):
        """Same skip the sheet-1 tests record: an invented frame
        (``test_export_skips_the_invented_frame_and_keeps_the_view``)
        and an invented datum target
        (``test_an_invented_target_is_a_recorded_skip``)."""
        from tests.test_drawing_document_mbd import FLAT, _plate
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.drawing.annotation.gdt import (
            Characteristic,
            FeatureControlFrame,
            ToleranceZone,
        )
        from kenforma.drawing.document import PartRef

        part_b = _plate('plate-b')
        part_b.named_face('Boss1.top').tolerance(*FLAT)
        part_b.named_face('Boss1.top').as_datum('A')
        part_b.named_face('Boss1.top').datum_target(1, area=6.0)

        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate-b.kenforma'), part=part_b))
        second = drawing.add_sheet()
        second.annotate(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.08),
            pos=(240.0, 160.0),
        ))
        second.annotate(DatumTarget(
            datum='A', index=1, pos=(100.0, 100.0)))

        backend = get_backend('svg')
        out = backend.render(second, tmp_path / 'sheet2.svg')

        assert out.is_file()
        by_type = {skip.annotation_type: skip for skip in backend.skipped}
        assert set(by_type) == {'FeatureControlFrame', 'DatumTarget'}
        assert '0.080' in by_type['FeatureControlFrame'].reason
        svg = out.read_text(encoding='utf-8')
        assert '<!-- skipped FeatureControlFrame' in svg
        assert '<!-- skipped DatumTarget' in svg

    def test_a_continuation_renders_on_svg_pdf_dxf_and_latex(self, tmp_path):
        drawing = _drawing()
        second = drawing.add_sheet()
        for backend, suffix in (
            ('svg', '.svg'),
            ('pdf', '.pdf'),
            ('dxf', '.dxf'),
            ('latex', '.tex'),
        ):
            written = get_backend(backend).render(
                second, tmp_path / f'sheet{suffix}')
            assert written.is_file()
            assert written.stat().st_size > 0


class TestReleaseAndExportAreUnchanged:
    def test_release_still_takes_coverage_and_not_a_sheet_list(self):
        params = inspect.signature(Drawing.release).parameters
        assert 'coverage' in params
        assert 'backend' in params
        assert 'path' in params

    def test_export_still_takes_one_path(self):
        params = inspect.signature(Drawing.export).parameters
        assert 'path' in params
        assert 'backend' in params
        assert 'sheet' not in params
        assert 'sheets' not in params


def _pdf_page_count(path: Path) -> int:
    """Page count from the PDF page tree.

    pdfTeX 1.40 stores ``/Count`` inside a Flate-compressed object
    stream, so a regex over the file bytes cannot see it. ``pdfinfo``
    (poppler) is used when it is on PATH. A MacTeX laptop often has
    ``latexmk`` and not poppler, so the fallback reads the tree with
    the stdlib: inflate FlateDecode streams, including ``/ObjStm``,
    and read ``/Count`` on the root ``/Pages`` dictionary.
    """
    pdfinfo = shutil.which('pdfinfo')
    if pdfinfo is not None:
        return _pdf_page_count_pdfinfo(path, pdfinfo)
    return _pdf_page_count_from_bytes(Path(path).read_bytes())


def _pdf_page_count_pdfinfo(path: Path, pdfinfo: str) -> int:
    proc = subprocess.run(
        [pdfinfo, str(path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or '').strip()
        raise AssertionError(f'pdfinfo failed on {path.name}: {detail}')
    counted = re.search(r'^Pages:\s+(\d+)\s*$', proc.stdout, re.MULTILINE)
    assert counted is not None, (
        f'pdfinfo did not report a page count:\n{proc.stdout}')
    return int(counted.group(1))


def _skip_ws(data: bytes, index: int) -> int:
    while index < len(data) and data[index] in b' \t\r\n':
        index += 1
    return index


def _skip_literal(data: bytes, index: int) -> int:
    """index points at the opening ``(`` of a PDF literal string."""
    depth = 0
    while index < len(data):
        byte = data[index]
        if byte == 0x5C:  # backslash
            index += 2
            continue
        index += 1
        if byte == 0x28:  # (
            depth += 1
        elif byte == 0x29:  # )
            depth -= 1
            if depth == 0:
                return index
    raise AssertionError('PDF literal string was not closed')


def _balanced_dict(data: bytes, index: int) -> tuple[bytes, int]:
    """data[index:index+2] is ``<<``. Return the dict and the index after it."""
    if data[index:index + 2] != b'<<':
        raise AssertionError('PDF dictionary did not start with <<')
    start = index
    depth = 0
    while index < len(data):
        if data[index:index + 2] == b'<<':
            depth += 1
            index += 2
            continue
        if data[index:index + 2] == b'>>':
            depth -= 1
            index += 2
            if depth == 0:
                return data[start:index], index
            continue
        byte = data[index]
        if byte == 0x28:  # (
            index = _skip_literal(data, index)
            continue
        if byte == 0x3C:  # < hex string, not a dict
            end = data.find(b'>', index + 1)
            if end < 0:
                break
            index = end + 1
            continue
        if byte == 0x25:  # %
            end = data.find(b'\n', index)
            index = len(data) if end < 0 else end + 1
            continue
        index += 1
    raise AssertionError('PDF dictionary was not closed')


def _stream_length(dict_bytes: bytes, data: bytes) -> int:
    match = re.search(rb'/Length\s+(\d+)(?:\s+(\d+)\s+R\b)?', dict_bytes)
    if match is None:
        raise AssertionError('PDF stream has no /Length')
    if match.group(2) is not None:
        number = int(match.group(1))
        # ``(?<!\d)`` so object 4 is not the trailing digit of ``14 0 obj``.
        found = re.search(
            rb'(?<!\d)%d\s+\d+\s+obj\s+([+-]?\d+)\s+endobj' % number,
            data,
        )
        if found is None:
            raise AssertionError(
                f'/Length {number} 0 R was not an integer object')
        return int(found.group(1))
    return int(match.group(1))


def _take_stream(data: bytes, index: int, length: int) -> tuple[bytes, int]:
    """index points at ``stream``. Return the bytes and the index after endobj."""
    if not data.startswith(b'stream', index):
        raise AssertionError('PDF stream keyword missing')
    index += len(b'stream')
    if data.startswith(b'\r\n', index):
        index += 2
    elif index < len(data) and data[index] in b'\r\n':
        index += 1
    blob = data[index:index + length]
    if len(blob) != length:
        raise AssertionError('PDF stream is shorter than /Length')
    index = _skip_ws(data, index + length)
    if not data.startswith(b'endstream', index):
        raise AssertionError('PDF stream /Length did not land on endstream')
    index = _skip_ws(data, index + len(b'endstream'))
    if not data.startswith(b'endobj', index):
        raise AssertionError('endstream was not followed by endobj')
    return blob, index + len(b'endobj')


def _top_level_objects(data: bytes) -> dict[int, tuple[bytes, bytes | None]]:
    """Object number to ``(dictionary, stream bytes or None)``."""
    found: dict[int, tuple[bytes, bytes | None]] = {}
    pattern = re.compile(rb'(\d+)\s+\d+\s+obj\b')
    pos = 0
    while True:
        match = pattern.search(data, pos)
        if match is None:
            return found
        number = int(match.group(1))
        index = _skip_ws(data, match.end())
        if data.startswith(b'<<', index):
            dict_bytes, index = _balanced_dict(data, index)
            index = _skip_ws(data, index)
            if data.startswith(b'stream', index):
                blob, pos = _take_stream(
                    data, index, _stream_length(dict_bytes, data))
                found[number] = (dict_bytes, blob)
                continue
            body = dict_bytes
        else:
            end = data.find(b'endobj', index)
            if end < 0:
                raise AssertionError(f'object {number} has no endobj')
            body = data[index:end]
            pos = end + len(b'endobj')
            found[number] = (body, None)
            continue
        end = data.find(b'endobj', index)
        if end < 0:
            raise AssertionError(f'object {number} has no endobj')
        pos = end + len(b'endobj')
        found[number] = (body, None)


def _decode_flate(dict_bytes: bytes, stream: bytes) -> bytes:
    filters = re.search(
        rb'/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)', dict_bytes)
    names = []
    if filters is not None:
        names = [
            name.decode('ascii')
            for name in re.findall(rb'/([A-Za-z0-9]+)', filters.group(1))
        ]
    data = stream
    for name in names:
        if name == 'FlateDecode':
            data = zlib.decompress(data)
        else:
            raise AssertionError(
                f'object stream filter {name} is not FlateDecode')
    if 'FlateDecode' not in names:
        raise AssertionError('object stream is not FlateDecode')
    return data


def _objects_in_objstm(decoded: bytes, count: int, first: int) -> dict[int, bytes]:
    header = decoded[:first]
    numbers = [int(token) for token in header.split()]
    if len(numbers) != count * 2:
        raise AssertionError(
            f'object stream header has {len(numbers)} ints, expected {count * 2}')
    pairs = list(zip(numbers[0::2], numbers[1::2]))
    inner: dict[int, bytes] = {}
    for index, (objnum, offset) in enumerate(pairs):
        start = first + offset
        end = first + pairs[index + 1][1] if index + 1 < len(pairs) else len(decoded)
        inner[objnum] = decoded[start:end]
    return inner


def _pdf_object_texts(data: bytes) -> dict[int, bytes]:
    texts: dict[int, bytes] = {}
    for number, (body, stream) in _top_level_objects(data).items():
        texts[number] = body
        if stream is None or re.search(rb'/Type\s*/ObjStm\b', body) is None:
            continue
        count = re.search(rb'/N\s+(\d+)', body)
        first = re.search(rb'/First\s+(\d+)', body)
        if count is None or first is None:
            raise AssertionError('object stream is missing /N or /First')
        decoded = _decode_flate(body, stream)
        texts.update(_objects_in_objstm(
            decoded, int(count.group(1)), int(first.group(1))))
    return texts


def _count_on_root_pages(objects: dict[int, bytes]) -> int:
    pages_num = None
    for body in objects.values():
        if re.search(rb'/Type\s*/Catalog\b', body) is None:
            continue
        referred = re.search(rb'/Pages\s+(\d+)\s+\d+\s+R', body)
        if referred is not None:
            pages_num = int(referred.group(1))
            break
    if pages_num is None:
        for number, body in objects.items():
            if (re.search(rb'/Type\s*/Pages\b', body) is not None
                    and re.search(rb'/Parent\b', body) is None):
                pages_num = number
                break
    if pages_num is None or pages_num not in objects:
        raise AssertionError('PDF has no root /Pages dictionary')
    body = objects[pages_num]
    indirect = re.search(rb'/Count\s+(\d+)\s+\d+\s+R\b', body)
    if indirect is not None:
        target = objects.get(int(indirect.group(1)), b'')
        match = re.search(rb'([+-]?\d+)', target)
        if match is None:
            raise AssertionError('root /Pages /Count does not resolve')
        return int(match.group(1))
    match = re.search(rb'/Count\s+(\d+)\b', body)
    if match is None:
        raise AssertionError('root /Pages dictionary has no /Count')
    return int(match.group(1))


def _pdf_page_count_from_bytes(data: bytes) -> int:
    return _count_on_root_pages(_pdf_object_texts(data))


def _pdf_with_compressed_page_tree(page_count: int) -> bytes:
    """A PDF 1.5 whose page tree lives in one Flate object stream.

    ``/Count`` and each ``/Type /Page`` are inside the stream, which is
    the shape pdfTeX 1.40 writes and a byte regex misses. Built in
    memory so the test does not commit a binary.
    """
    if page_count < 1:
        raise ValueError(f'page_count must be >= 1, got {page_count}')
    pages_obj = 3
    first_page = 4
    page_nums = list(range(first_page, first_page + page_count))
    objstm_num = first_page + page_count
    xref_num = objstm_num + 1
    size = xref_num + 1

    kids = ' '.join(f'{n} 0 R' for n in page_nums)
    pages_dict = (
        f'<< /Type /Pages /Count {page_count} /Kids [{kids}] >>'
    ).encode()
    page_dicts = [
        (
            f'<< /Type /Page /Parent {pages_obj} 0 R '
            f'/MediaBox [0 0 200 200] /Contents 2 0 R >>'
        ).encode()
        for _ in page_nums
    ]
    objects = [(pages_obj, pages_dict), *zip(page_nums, page_dicts)]
    body_offsets: list[int] = []
    cursor = 0
    bodies: list[bytes] = []
    for _, body in objects:
        body_offsets.append(cursor)
        bodies.append(body)
        cursor += len(body)
    header = (
        ' '.join(
            f'{num} {off}'
            for (num, _), off in zip(objects, body_offsets)
        ) + '\n'
    ).encode()
    compressed = zlib.compress(header + b''.join(bodies))

    content = b'BT ET'
    buf = bytearray()
    offsets: dict[int, int] = {}

    def add(data: bytes) -> int:
        off = len(buf)
        buf.extend(data)
        return off

    add(b'%PDF-1.5\n%\xe2\xe3\xcf\xd3\n')
    offsets[1] = add(
        (
            f'1 0 obj\n<< /Type /Catalog /Pages {pages_obj} 0 R >>\n'
            'endobj\n'
        ).encode()
    )
    offsets[2] = add(
        f'2 0 obj\n<< /Length {len(content)} >>\nstream\n'.encode()
        + content
        + b'\nendstream\nendobj\n'
    )
    stream_dict = (
        f'<< /Type /ObjStm /N {len(objects)} /First {len(header)} '
        f'/Filter /FlateDecode /Length {len(compressed)} >>\n'
    )
    offsets[objstm_num] = add(
        f'{objstm_num} 0 obj\n'.encode()
        + stream_dict.encode()
        + b'stream\n'
        + compressed
        + b'\nendstream\nendobj\n'
    )

    def entry(typ: int, field2: int, field3: int) -> bytes:
        return (
            bytes([typ])
            + int(field2).to_bytes(4, 'big')
            + int(field3).to_bytes(2, 'big')
        )

    xref_at = len(buf)
    entries = bytearray()
    entries += entry(0, 0, 65535)
    entries += entry(1, offsets[1], 0)
    entries += entry(1, offsets[2], 0)
    inside = {num: index for index, (num, _) in enumerate(objects)}
    for num in range(pages_obj, objstm_num):
        entries += entry(2, objstm_num, inside[num])
    entries += entry(1, offsets[objstm_num], 0)
    entries += entry(1, xref_at, 0)
    xref_dict = (
        f'<< /Type /XRef /Size {size} /W [1 4 2] /Index [0 {size}] '
        f'/Root 1 0 R /Length {len(entries)} >>\n'
    )
    add(
        f'{xref_num} 0 obj\n'.encode()
        + xref_dict.encode()
        + b'stream\n'
        + bytes(entries)
        + b'\nendstream\nendobj\n'
    )
    add(f'startxref\n{xref_at}\n%%EOF\n'.encode())
    return bytes(buf)


def _assemble_pdf(
    file_objects: list[tuple[int, bytes]],
    inside: dict[int, tuple[int, int]],
) -> bytes:
    """PDF 1.5 with a cross-reference stream.

    ``file_objects`` are ``(number, interior)`` in file order. ``inside``
    maps an object number to ``(object stream number, index)`` for
    objects that live only in an object stream.
    """
    buf = bytearray()

    def add(data: bytes) -> int:
        offset = len(buf)
        buf.extend(data)
        return offset

    add(b'%PDF-1.5\n%\xe2\xe3\xcf\xd3\n')
    offsets: dict[int, int] = {}
    for number, interior in file_objects:
        offsets[number] = add(f'{number} 0 obj\n'.encode() + interior)
        if not interior.endswith(b'\n'):
            add(b'\n')
        add(b'endobj\n')

    numbers = [number for number, _ in file_objects]
    numbers.extend(inside)
    xref_num = max(numbers) + 1
    size = xref_num + 1
    xref_at = len(buf)

    def entry(typ: int, field2: int, field3: int) -> bytes:
        return (
            bytes([typ])
            + int(field2).to_bytes(4, 'big')
            + int(field3).to_bytes(2, 'big')
        )

    entries = bytearray()
    for number in range(size):
        if number == 0:
            entries += entry(0, 0, 65535)
        elif number == xref_num:
            entries += entry(1, xref_at, 0)
        elif number in offsets:
            entries += entry(1, offsets[number], 0)
        elif number in inside:
            stream_num, index = inside[number]
            entries += entry(2, stream_num, index)
        else:
            entries += entry(0, 0, 0)
    xref_dict = (
        f'<< /Type /XRef /Size {size} /W [1 4 2] /Index [0 {size}] '
        f'/Root 1 0 R /Length {len(entries)} >>\n'
    )
    add(
        f'{xref_num} 0 obj\n'.encode()
        + xref_dict.encode()
        + b'stream\n'
        + bytes(entries)
        + b'\nendstream\nendobj\n'
    )
    add(f'startxref\n{xref_at}\n%%EOF\n'.encode())
    return bytes(buf)


def _objstm_interior(items: list[tuple[int, bytes]]) -> bytes:
    """One Flate ``/ObjStm``. ``items`` is the order pdfTeX would emit."""
    body_offsets: list[int] = []
    cursor = 0
    bodies: list[bytes] = []
    for _, body in items:
        body_offsets.append(cursor)
        bodies.append(body)
        cursor += len(body)
    header = (
        ' '.join(
            f'{num} {off}'
            for (num, _), off in zip(items, body_offsets)
        ) + '\n'
    ).encode()
    compressed = zlib.compress(header + b''.join(bodies))
    return (
        f'<< /Type /ObjStm /N {len(items)} /First {len(header)} '
        f'/Filter /FlateDecode /Length {len(compressed)} >>\n'
        f'stream\n'.encode()
        + compressed
        + b'\nendstream'
    )


def _page(parent: int) -> bytes:
    return (
        f'<< /Type /Page /Parent {parent} 0 R '
        f'/MediaBox [0 0 200 200] /Contents 2 0 R >>'
    ).encode()


def _pdf_with_nested_pages_before_root() -> bytes:
    """Intermediate ``/Pages`` nodes, then the root, in pdfTeX's order.

    pdfTeX writes the leaf-side nodes first. ``/Count 2`` and
    ``/Count 1`` (each with ``/Parent``) come before the root
    ``/Count 3 /Kids`` of length 2. The catalog points at the root.
    """
    items = [
        (11, _page(12)),
        (13, _page(12)),
        (15, _page(14)),
        (12, (
            b'<< /Type /Pages /Count 2 /Parent 10 0 R '
            b'/Kids [11 0 R 13 0 R] >>'
        )),
        (14, (
            b'<< /Type /Pages /Count 1 /Parent 10 0 R '
            b'/Kids [15 0 R] >>'
        )),
        (10, b'<< /Type /Pages /Count 3 /Kids [12 0 R 14 0 R] >>'),
    ]
    inside = {num: (20, index) for index, (num, _) in enumerate(items)}
    return _assemble_pdf(
        [
            (1, b'<< /Type /Catalog /Pages 10 0 R >>'),
            (2, b'<< /Length 5 >>\nstream\nBT ET\nendstream'),
            (20, _objstm_interior(items)),
        ],
        inside,
    )


def _pdf_with_page_tree_in_two_object_streams() -> bytes:
    """The root ``/Pages`` is only in the first object stream.

    A reader that keeps the last object stream and drops the earlier
    one never sees ``/Count 3``.
    """
    root = [(10, b'<< /Type /Pages /Count 3 /Kids [12 0 R 14 0 R] >>')]
    later = [
        (11, _page(12)),
        (13, _page(12)),
        (15, _page(14)),
        (12, (
            b'<< /Type /Pages /Count 2 /Parent 10 0 R '
            b'/Kids [11 0 R 13 0 R] >>'
        )),
        (14, (
            b'<< /Type /Pages /Count 1 /Parent 10 0 R '
            b'/Kids [15 0 R] >>'
        )),
    ]
    inside = {num: (30, index) for index, (num, _) in enumerate(root)}
    inside.update(
        {num: (31, index) for index, (num, _) in enumerate(later)})
    return _assemble_pdf(
        [
            (1, b'<< /Type /Catalog /Pages 10 0 R >>'),
            (2, b'<< /Length 5 >>\nstream\nBT ET\nendstream'),
            (30, _objstm_interior(root)),
            (31, _objstm_interior(later)),
        ],
        inside,
    )


def _pdf_with_length_objects_4_and_14() -> bytes:
    """``/Length 4 0 R``, with ``14 0 obj`` earlier in the file.

    Object 14 holds 99. Object 4 holds 5, the real stream length.
    """
    return _assemble_pdf(
        [
            (14, b'99'),
            (1, b'<< /Type /Catalog /Pages 2 0 R >>'),
            (2, b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>'),
            (3, (
                b'<< /Type /Page /Parent 2 0 R '
                b'/MediaBox [0 0 200 200] /Contents 5 0 R >>'
            )),
            (4, b'5'),
            (5, b'<< /Length 4 0 R >>\nstream\nBT ET\nendstream'),
        ],
        {},
    )


def _pdf_with_length_inside_object_stream() -> bytes:
    """Ghostscript stores the ``/Length`` integer inside an object stream.

    There is no ``6 0 obj <int> endobj`` in the file. The fallback
    raises instead of guessing a length.
    """
    items = [(6, b'5')]
    inside = {6: (7, 0)}
    return _assemble_pdf(
        [
            (1, b'<< /Type /Catalog /Pages 2 0 R >>'),
            (2, b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>'),
            (3, (
                b'<< /Type /Page /Parent 2 0 R '
                b'/MediaBox [0 0 200 200] /Contents 5 0 R >>'
            )),
            (5, b'<< /Length 6 0 R >>\nstream\nBT ET\nendstream'),
            (7, _objstm_interior(items)),
        ],
        inside,
    )


def _compressed_page_tree_pdf(tmp_path: Path, page_count: int = 3) -> Path:
    """A PDF whose ``/Count`` is only inside a compressed object stream."""
    pdf = tmp_path / 'pages.pdf'
    raw = _pdf_with_compressed_page_tree(page_count)
    pdf.write_bytes(raw)
    assert re.search(br'/Count\s+\d+', raw) is None
    assert b'/Type /Page' not in raw
    return pdf


def _which_hiding_pdfinfo(real_which):
    def which(cmd, *args, **kwargs):
        if cmd == 'pdfinfo':
            return None
        return real_which(cmd, *args, **kwargs)
    return which


def _hide_pdfinfo(monkeypatch) -> None:
    """Force ``_pdf_page_count`` onto the stdlib parser."""
    monkeypatch.setattr(shutil, 'which', _which_hiding_pdfinfo(shutil.which))
    real_run = subprocess.run

    def run(args, **kwargs):
        if args and Path(args[0]).name == 'pdfinfo':
            raise AssertionError('page count used pdfinfo')
        return real_run(args, **kwargs)

    monkeypatch.setattr(subprocess, 'run', run)


def _pages_counts(data: bytes) -> list[int]:
    """``/Count`` of each ``/Type /Pages`` object, in object-stream order."""
    counts = []
    for body in _pdf_object_texts(data).values():
        if re.search(rb'/Type\s*/Pages\b', body) is None:
            continue
        match = re.search(rb'/Count\s+(\d+)\b', body)
        assert match is not None
        counts.append(int(match.group(1)))
    return counts


class TestPdfPageCountReadsCompressedObjectStreams:
    """The pure-tier page counter. No LaTeX toolchain.

    The fixture is generated here. ``/Count`` is not in the clear, so
    the old regex would fail the way pdfTeX 1.40.25 failed on the
    laptop. The fallback path does not need poppler.
    """

    def test_a_three_page_tree_inside_an_object_stream(self, tmp_path):
        assert _pdf_page_count(_compressed_page_tree_pdf(tmp_path)) == 3

    def test_fallback_reads_count_when_pdfinfo_is_absent(
            self, tmp_path, monkeypatch):
        """CI always takes the stdlib path, even when poppler is installed."""
        _hide_pdfinfo(monkeypatch)
        assert _pdf_page_count(_compressed_page_tree_pdf(tmp_path)) == 3

    def test_fallback_reads_the_root_count_when_earlier_nodes_disagree(
            self, tmp_path, monkeypatch):
        """Intermediate ``/Pages`` nodes are written before the root.

        pdfTeX's order in the object stream is ``/Count 2``, then
        ``/Count 1`` (each with ``/Parent``), then the root
        ``/Count 3`` whose ``/Kids`` array has length 2. The first
        ``/Count``, the first ``/Pages`` node, and ``len(/Kids)`` are
        all 2. The catalog names the root, so the count is 3.
        """
        _hide_pdfinfo(monkeypatch)
        raw = _pdf_with_nested_pages_before_root()
        assert re.search(br'/Count\s+\d+', raw) is None
        pages = [
            body for body in _pdf_object_texts(raw).values()
            if re.search(rb'/Type\s*/Pages\b', body)
        ]
        assert _pages_counts(raw) == [2, 1, 3]
        assert b'/Parent' in pages[0] and b'/Parent' in pages[1]
        assert b'/Parent' not in pages[2]
        kids = re.search(rb'/Kids\s*\[([^\]]*)\]', pages[2])
        assert kids is not None and kids.group(1).count(b'R') == 2
        path = tmp_path / 'nested.pdf'
        path.write_bytes(raw)
        assert _pdf_page_count(path) == 3

    def test_fallback_reads_a_root_that_lives_in_an_earlier_object_stream(
            self, tmp_path, monkeypatch):
        """The root ``/Pages`` is only in the first of two object streams."""
        _hide_pdfinfo(monkeypatch)
        raw = _pdf_with_page_tree_in_two_object_streams()
        assert re.search(br'/Count\s+\d+', raw) is None
        path = tmp_path / 'split.pdf'
        path.write_bytes(raw)
        assert _pdf_page_count(path) == 3

    def test_an_indirect_length_is_not_the_tail_of_a_longer_object_number(self):
        """``/Length 4 0 R`` must not read the integer in ``14 0 obj``."""
        raw = _pdf_with_length_objects_4_and_14()
        unanchored = re.search(
            rb'4\s+\d+\s+obj\s+([+-]?\d+)\s+endobj', raw)
        assert unanchored is not None
        assert int(unanchored.group(1)) == 99
        assert _stream_length(b'<< /Length 4 0 R >>', raw) == 5
        assert _pdf_page_count_from_bytes(raw) == 1

    def test_a_length_stored_in_an_object_stream_fails_loudly(self):
        """Ghostscript keeps the ``/Length`` integer inside an ObjStm.

        The fallback does not resolve that reference. It raises
        instead of guessing a length.
        """
        raw = _pdf_with_length_inside_object_stream()
        with pytest.raises(
                AssertionError,
                match=r'/Length 6 0 R was not an integer object'):
            _pdf_page_count_from_bytes(raw)

    def test_pdfinfo_agrees_on_the_nested_and_split_trees(self, tmp_path):
        if shutil.which('pdfinfo') is None:
            pytest.skip('pdfinfo (poppler-utils) is not on PATH')
        cases = (
            (_pdf_with_nested_pages_before_root, 3),
            (_pdf_with_page_tree_in_two_object_streams, 3),
            (_pdf_with_length_objects_4_and_14, 1),
        )
        for builder, count in cases:
            path = tmp_path / f'{builder.__name__}.pdf'
            path.write_bytes(builder())
            assert _pdf_page_count(path) == count

    def test_pdfinfo_reads_the_same_compressed_tree(self, tmp_path, monkeypatch):
        if shutil.which('pdfinfo') is None:
            pytest.skip('pdfinfo (poppler-utils) is not on PATH')
        seen = []
        real_which = shutil.which
        real_run = subprocess.run

        def which(cmd, *args, **kwargs):
            found = real_which(cmd, *args, **kwargs)
            if cmd == 'pdfinfo':
                seen.append(found)
            return found

        def run(args, **kwargs):
            seen.append(tuple(args))
            return real_run(args, **kwargs)

        monkeypatch.setattr(shutil, 'which', which)
        monkeypatch.setattr(subprocess, 'run', run)
        assert _pdf_page_count(_compressed_page_tree_pdf(tmp_path)) == 3
        assert seen and seen[0], 'pdfinfo was not used'
        assert Path(seen[-1][0]).name == 'pdfinfo'


class TestExportWritesEverySheet:
    """Backlog 11b-3. Export covers every sheet, in sheet order."""

    def _three(self) -> Drawing:
        drawing = _drawing()
        drawing.add_sheet()
        drawing.add_sheet()
        return drawing

    def test_a_three_sheet_pdf_has_three_pages(self, tmp_path):
        pytest.importorskip('reportlab')
        drawing = self._three()
        out = drawing.export(tmp_path / 'bracket.pdf', backend='pdf')
        assert out.name == 'bracket.pdf'
        assert _pdf_page_count(out) == 3
        assert drawing.last_export_paths == (out,)
        assert sorted(p.name for p in tmp_path.iterdir()) == ['bracket.pdf']

    def _assert_per_sheet_files(self, drawing, tmp_path, suffix, backend):
        out = drawing.export(tmp_path / f'bracket{suffix}', backend=backend)
        expected = [
            (tmp_path / f'bracket-sh{n}{suffix}').resolve()
            for n in (1, 2, 3)
        ]
        assert drawing.last_export_paths == tuple(expected)
        assert out == expected[0]
        assert not (tmp_path / f'bracket{suffix}').exists()
        for n, path in enumerate(expected, start=1):
            text = path.read_text(encoding='latin-1')
            assert f'SHEET {n} OF 3' in text
            for other in (1, 2, 3):
                if other != n:
                    assert f'SHEET {other} OF 3' not in text

    def test_svg_names_each_sheet_and_records_the_paths(self, tmp_path):
        self._assert_per_sheet_files(self._three(), tmp_path, '.svg', 'svg')

    def test_dxf_names_each_sheet_and_records_the_paths(self, tmp_path):
        pytest.importorskip('ezdxf')
        self._assert_per_sheet_files(self._three(), tmp_path, '.dxf', 'dxf')

    def test_latex_writes_one_multipage_file(self, tmp_path):
        """One ``.tex``, one page per sheet, in sheet order. No ``-sh``."""
        drawing = self._three()
        out = drawing.export(tmp_path / 'bracket.tex', backend='latex')
        assert out == (tmp_path / 'bracket.tex').resolve()
        assert drawing.last_export_paths == (out,)
        assert drawing.sheets[1].last_export_paths == (out,)
        assert drawing.sheets[2].last_export_paths == (out,)
        assert not list(tmp_path.glob('bracket-sh*.tex'))
        text = out.read_text(encoding='utf-8')
        assert text.count(r'\begin{tikzpicture}') == 3
        assert text.count(r'\clearpage') == 2
        first = text.index('{SHEET 1 OF 3}')
        second = text.index('{SHEET 2 OF 3}')
        third = text.index('{SHEET 3 OF 3}')
        assert first < second < third
        assert text.index('% sheet 1 of 3') < text.index('% sheet 2 of 3')
        assert text.index('% sheet 2 of 3') < text.index('% sheet 3 of 3')

    def test_one_sheet_latex_keeps_the_filename_and_the_bytes(self, tmp_path):
        """A one-sheet LaTeX export is the direct render, byte for byte.

        The multi-page writer is not on this path. The compile comment
        names the file, so both renders use the same filename. That is
        the one-sheet ``.tex`` this backend writes on main.
        """
        drawing = _drawing()
        direct_dir = tmp_path / 'direct'
        export_dir = tmp_path / 'export'
        direct_dir.mkdir()
        export_dir.mkdir()
        direct = get_backend('latex').render(
            drawing, direct_dir / 'bracket.tex')
        out = drawing.export(export_dir / 'bracket.tex', backend='latex')
        assert out.name == 'bracket.tex'
        assert '-sh' not in out.name
        assert out.read_bytes() == direct.read_bytes()
        # Pinned against this branch's LaTeXBackend.render of this sheet.
        # A one-sheet file does not go through render_pages. The pin
        # is the bytes after the real-ink fit (190 mm frame, REV at
        # the 3 mm floor) and after the shipped organisation default
        # became Kenforma (customer node at (4,80)). An unset CAGE
        # code draws no value. The drawing date is the metadata date;
        # this .tex has no header timestamp. Sheet format from this
        # branch is also in the same .tex, so the digest is re-pinned
        # after the merge if those strokes change the bytes.
        assert hashlib.sha256(out.read_bytes()).hexdigest() == (
            'abcba6b8f397ad48ae30fe9f6ce0f152f1a7075452dbcf62b57c3734a71dc23e')
        assert drawing.last_export_paths == (out,)
        assert not list(export_dir.glob('bracket-sh*.tex'))

    def test_dwg_writes_one_file_per_sheet(self, tmp_path):
        pytest.importorskip('ezdxf')
        drawing = self._three()
        drawing.export(tmp_path / 'bracket.kf1dwg', backend='kf1dwg')
        dwg = [tmp_path / f'bracket-sh{n}.kf1dwg' for n in (1, 2, 3)]
        assert drawing.last_export_paths == tuple(p.resolve() for p in dwg)
        for path in dwg:
            assert path.is_file()
            assert path.stat().st_size > 0

    def test_one_sheet_svg_keeps_the_filename_and_the_bytes(self, tmp_path):
        """A one-sheet SVG export is the direct render, byte for byte."""
        drawing = _drawing()
        direct = get_backend('svg').render(drawing, tmp_path / 'direct.svg')
        out = drawing.export(tmp_path / 'bracket.svg', backend='svg')
        assert out.name == 'bracket.svg'
        assert '-sh' not in out.name
        assert out.read_bytes() == direct.read_bytes()
        assert drawing.last_export_paths == (out,)
        assert not list(tmp_path.glob('bracket-sh*.svg'))

    def _assert_one_sheet_matches_direct_render(self, tmp_path, backend, suffix):
        """Same filename and the same bytes as rendering the sheet directly.

        The document id, the PDF creation clocks and the ezdxf clock
        are the only bytes a second render of the same sheet rewrites.
        """
        fresh = _drawing()
        direct = get_backend(backend).render(
            fresh, tmp_path / f'direct{suffix}')
        out = fresh.export(tmp_path / f'bracket{suffix}', backend=backend)
        assert out.name == f'bracket{suffix}'
        assert '-sh' not in out.name
        assert _stable_export_bytes(out.read_bytes()) == (
            _stable_export_bytes(direct.read_bytes()))
        assert fresh.last_export_paths == (out,)
        assert not list(tmp_path.glob(f'bracket-sh*{suffix}'))

    def test_one_sheet_dxf_keeps_the_filename_and_the_bytes(self, tmp_path):
        pytest.importorskip('ezdxf')
        self._assert_one_sheet_matches_direct_render(tmp_path, 'dxf', '.dxf')

    def test_one_sheet_pdf_keeps_the_filename_and_the_bytes(self, tmp_path):
        pytest.importorskip('reportlab')
        self._assert_one_sheet_matches_direct_render(tmp_path, 'pdf', '.pdf')

    def test_reduced_block_pdf_has_two_pages(self, tmp_path):
        """Sheet 2 uses the reduced continuation block. The PDF has 2 pages."""
        pytest.importorskip('reportlab')
        drawing = _drawing()
        drawing.add_sheet(continuation_block=True)
        pdf = drawing.export(tmp_path / 'sheet.pdf', backend='pdf')
        assert pdf.name == 'sheet.pdf'
        assert _pdf_page_count(pdf) == 2
        assert drawing.last_export_paths == (pdf,)

    def test_reduced_block_sheet_two_dxf_names_the_sheet(self, tmp_path):
        """The sheet-2 DXF exists and carries the sheet line and the number."""
        pytest.importorskip('ezdxf')
        drawing = _drawing()
        drawing.add_sheet(continuation_block=True)
        drawing.export(tmp_path / 'sheet.dxf', backend='dxf')
        sheet2 = tmp_path / 'sheet-sh2.dxf'
        assert sheet2.is_file()
        text = sheet2.read_text(encoding='latin-1')
        assert 'SHEET 2 OF 2' in text
        assert 'VAS-0001' in text
        assert [p.name for p in drawing.last_export_paths] == [
            'sheet-sh1.dxf', 'sheet-sh2.dxf',
        ]
        assert drawing.sheets[1].last_export_paths == (
            drawing.last_export_paths[1],)

    def test_a_pdf_export_records_the_file_on_each_sheet(self, tmp_path):
        pytest.importorskip('reportlab')
        drawing = _drawing()
        second = drawing.add_sheet()
        pdf = drawing.export(tmp_path / 'sheet.pdf', backend='pdf')
        assert drawing.last_export_paths == (pdf,)
        assert second.last_export_paths == (pdf,)

    def test_a_two_sheet_release_writes_every_sheet(self, tmp_path):
        """Release checks the sheets, then writes every one of them."""
        drawing = _drawing()
        second = drawing.add_sheet()
        out = drawing.release(tmp_path / 'released.tex', backend='latex')
        assert out.name == 'released.tex'
        assert out.is_file()
        text = out.read_text(encoding='utf-8')
        assert '{SHEET 1 OF 2}' in text
        assert '{SHEET 2 OF 2}' in text
        assert text.index('{SHEET 1 OF 2}') < text.index('{SHEET 2 OF 2}')
        assert drawing.last_export_paths == (out,)
        assert second.last_export_paths == (out,)
        assert drawing.release_info is not None
        assert not list(tmp_path.glob('released-sh*.tex'))


def _flatness_frame():
    from kenforma.drawing.annotation.gdt import (
        Characteristic, FeatureControlFrame, ToleranceZone,
    )
    return FeatureControlFrame(
        characteristic=Characteristic.FLATNESS,
        zone=ToleranceZone(0.05),
        pos=(120.0, 80.0),
    )


class TestReleaseWalksEverySheet:
    """Backlog 11b-4. Gates name the sheet. LaTeX release is one file."""

    def _three(self) -> Drawing:
        drawing = _drawing()
        drawing.add_sheet()
        drawing.add_sheet()
        return drawing

    def test_gdt_only_on_sheet_three_releases_through_latex(self, tmp_path):
        """Sheet 3 holds the only GD&T. Latex release writes one .tex."""
        drawing = self._three()
        drawing.sheets[2].annotate(_flatness_frame())
        out = drawing.release(tmp_path / 'bracket.tex', backend='latex')
        assert out == (tmp_path / 'bracket.tex').resolve()
        text = out.read_text(encoding='utf-8')
        assert text.count(r'\begin{tikzpicture}') == 3
        assert text.count(r'\clearpage') == 2
        assert text.index('{SHEET 1 OF 3}') < text.index('{SHEET 2 OF 3}')
        assert text.index('{SHEET 2 OF 3}') < text.index('{SHEET 3 OF 3}')
        assert drawing.last_export_paths == (out,)
        for face in drawing.sheets[1:]:
            assert face.last_export_paths == (out,)
        assert not list(tmp_path.glob('bracket-sh*.tex'))
        assert drawing.release_info is not None

    def test_gdt_only_on_sheet_three_refuses_pdf_and_names_the_sheet(
            self, tmp_path):
        drawing = self._three()
        drawing.sheets[2].annotate(_flatness_frame())
        with pytest.raises(ReleaseRefused, match=r'sheet 3 of 3') as exc:
            drawing.release(tmp_path / 'bracket.pdf', backend='pdf')
        message = str(exc.value)
        assert 'GD&T' in message
        assert 'latex' in message
        assert not (tmp_path / 'bracket.pdf').exists()
        assert drawing.release_info is None

    def test_a_suspended_annotation_on_sheet_two_names_the_sheet(
            self, tmp_path):
        from tests.test_drawing_coverage_release_gate import _View
        from tests.test_drawing_suspended_release import _suspended_part

        part = _suspended_part()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.sheets[1].view(_View(part=part))
        with pytest.raises(ReleaseRefused, match=r'sheet 2 of 3') as exc:
            drawing.release(tmp_path / 'bracket.tex', backend='latex')
        message = str(exc.value)
        assert 'suspended' in message.lower() or 'Suspended' in message
        assert 'Boss1' in message
        assert 'sheet 1 of 3' not in message
        assert not (tmp_path / 'bracket.tex').exists()
        assert drawing.release_info is None

    def test_an_uncovered_feature_on_sheet_two_names_the_sheet(
            self, tmp_path):
        from tests.test_drawing_coverage_release_gate import (
            _frame_of, _plate_with_two_flats,
        )

        part = _plate_with_two_flats()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.sheets[1].annotate(_frame_of(part, 'Boss1.top'))
        with pytest.raises(ReleaseRefused, match=r'sheet 2 of 3') as exc:
            drawing.release(tmp_path / 'bracket.tex', backend='latex')
        message = str(exc.value)
        assert 'Boss1.bottom' in message
        assert 'another drawing' in message
        assert 'sibling sheets' not in message
        assert 'sheet 1 of 3' not in message
        assert not (tmp_path / 'bracket.tex').exists()

    def test_a_feature_covered_on_another_sheet_does_not_block(
            self, tmp_path):
        """A view of the leftover on sheet 2 covers sheet 1."""
        from tests.test_drawing_coverage_release_gate import (
            _frame_of, _plate_with_two_flats,
        )

        part = _plate_with_two_flats()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.annotate(_frame_of(part, 'Boss1.top'))
        drawing.sheets[1].annotate(_frame_of(part, 'Boss1.bottom'))
        out = drawing.release(tmp_path / 'bracket.tex', backend='latex')
        assert out.is_file()
        text = out.read_text(encoding='utf-8')
        assert '{SHEET 1 OF 3}' in text
        assert '{SHEET 2 OF 3}' in text
        assert '{SHEET 3 OF 3}' in text
        assert drawing.release_info is not None

    def test_passing_an_own_sheet_as_coverage_warns_and_still_works(
            self, tmp_path):
        from tests.test_drawing_coverage_release_gate import (
            _frame_of, _plate_with_two_flats,
        )

        part = _plate_with_two_flats()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.annotate(_frame_of(part, 'Boss1.top'))
        sheet2 = drawing.sheets[1]
        sheet2.annotate(_frame_of(part, 'Boss1.bottom'))
        with pytest.warns(DeprecationWarning, match='same drawing'):
            out = drawing.release(
                tmp_path / 'bracket.tex', backend='latex', coverage=sheet2)
        assert out.is_file()

    def test_coverage_of_another_drawing_still_covers_without_a_warning(
            self, tmp_path):
        from tests.test_drawing_coverage_release_gate import (
            _frame_of, _plate_with_two_flats,
        )

        part = _plate_with_two_flats()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.annotate(_frame_of(part, 'Boss1.top'))
        other = Drawing(sheet=drawing.sheet)
        other.add_part_ref(PartRef(path=Path('other.kenforma'), part=part))
        other.annotate(_frame_of(part, 'Boss1.bottom'))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            out = drawing.release(
                tmp_path / 'bracket.tex', backend='latex', coverage=other)
        assert out.is_file()
        assert not any(issubclass(item.category, DeprecationWarning)
                       for item in caught)

    def test_a_stale_pin_on_sheet_two_blocks_release(self, tmp_path):
        """part_refs stay drawing-wide. The error names the sheet that
        shows the pin."""
        from tests.test_drawing_coverage_release_gate import _View
        from tests.test_drawing_suspended_release import _plate

        part = _plate()
        drawing = self._three()
        drawing.part_refs.append(PartRef(
            path=Path('plate.kenforma'),
            part=part,
            geometry_hash='sha256:' + 'b' * 64,
            pinned_geometry_hash='sha256:' + 'a' * 64,
            geometry_changed=True,
        ))
        drawing.sheets[1].view(_View(part=part))
        with pytest.raises(PartGeometryChangedError, match=r'sheet 2 of 3') as exc:
            drawing.release(tmp_path / 'bracket.tex', backend='latex')
        message = str(exc.value)
        assert 'plate.kenforma' in message
        assert 'sheet 1 of 3' not in message
        assert not (tmp_path / 'bracket.tex').exists()
        assert drawing.release_info is None

    def test_explicit_coverage_names_the_sheet_that_started(self, tmp_path):
        """coverage=() is drawing-wide. Name the sheet that drew, not sheet 1."""
        from tests.test_drawing_coverage_release_gate import (
            _frame_of, _plate_with_two_flats,
        )

        part = _plate_with_two_flats()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.sheets[1].annotate(_frame_of(part, 'Boss1.top'))
        with pytest.raises(ReleaseRefused, match=r'sheet 2 of 3') as exc:
            drawing.release(
                tmp_path / 'bracket.tex', backend='latex', coverage=())
        message = str(exc.value)
        assert 'Boss1.bottom' in message
        assert 'sheet 1 of 3' not in message
        assert 'another drawing' in message

    def test_explicit_coverage_with_nothing_drawn_names_no_sheet(
            self, tmp_path):
        """A completeness claim that no sheet started is not sheet 1's."""
        from tests.test_drawing_coverage_release_gate import (
            _plate_with_two_flats,
        )

        part = _plate_with_two_flats()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        with pytest.raises(ReleaseRefused, match='Boss1.top') as exc:
            drawing.release(
                tmp_path / 'bracket.tex', backend='latex', coverage=())
        message = str(exc.value)
        assert not message.startswith('sheet ')
        assert 'sheet 1 of 3' not in message

    def test_a_suspended_annotation_with_no_sheet_has_no_prefix(
            self, tmp_path):
        """No view means no sheet, same as a stale pin with no view."""
        from tests.test_drawing_suspended_release import _suspended_part

        part = _suspended_part()
        drawing = self._three()
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        with pytest.raises(ReleaseRefused, match='Boss1') as exc:
            drawing.release(tmp_path / 'bracket.tex', backend='latex')
        message = str(exc.value)
        assert not message.startswith('sheet ')
        assert 'sheet 1' not in message
        assert not (tmp_path / 'bracket.tex').exists()

    @pytest.mark.latex
    def test_a_three_sheet_latex_compiles_to_one_pdf_when_latexmk_exists(
            self, tmp_path):
        """``compile=True`` runs latexmk. This is the latex tier."""
        from tests._latex import require_latex

        require_latex(allow_module_level=False)
        drawing = self._three()
        drawing.export(tmp_path / 'bracket.tex', backend='latex',
                       compile=True)
        pdf = tmp_path / 'bracket.pdf'
        assert pdf.is_file()
        assert _pdf_page_count(pdf) == 3
        assert not list(tmp_path.glob('bracket-sh*.pdf'))


class TestLatexNeedsOnePaperSize:
    """geometry cannot change the paper size mid-document."""

    def test_mixed_sizes_raise_and_write_nothing(self, tmp_path):
        drawing = _drawing()
        drawing.add_sheet(sheet=Sheet.D())
        out = tmp_path / 'bracket.tex'
        with pytest.raises(ValueError, match=r'sheet 1 of 2 is ANSI B') as exc:
            get_backend('latex').render_pages(drawing.sheets, out)
        message = str(exc.value)
        assert message == (
            'sheet 1 of 2 is ANSI B, sheet 2 of 2 is ANSI D: '
            'the latex backend needs one paper size per document; '
            'export a draft with backend="pdf"'
        )
        assert not out.exists()
        assert not (tmp_path / '_tikz_y14_5.tex').exists()
        assert list(tmp_path.iterdir()) == []

        with pytest.raises(ValueError, match='ANSI D'):
            drawing.export(out, backend='latex')
        assert not out.exists()
        assert drawing.last_export_paths == ()
        assert list(tmp_path.iterdir()) == []

        with pytest.raises(ValueError, match='sheet 2 of 2 is ANSI D'):
            drawing.release(tmp_path / 'released.tex', backend='latex')
        assert not (tmp_path / 'released.tex').exists()
        assert not (tmp_path / '_tikz_y14_5.tex').exists()
        assert list(tmp_path.iterdir()) == []
        assert drawing.release_info is None

    def test_same_size_sheets_still_share_one_file(self, tmp_path):
        drawing = _drawing()
        second = drawing.add_sheet()
        out = drawing.export(tmp_path / 'bracket.tex', backend='latex')
        text = out.read_text(encoding='utf-8')
        assert r'\newgeometry' not in text
        assert text.count(r'\usepackage[papersize=') == 1
        assert text.count(r'\clearpage') == 1
        assert '{SHEET 1 OF 2}' in text and '{SHEET 2 OF 2}' in text
        released = drawing.release(tmp_path / 'released.tex', backend='latex')
        released_text = released.read_text(encoding='utf-8')
        assert r'\newgeometry' not in released_text
        assert released_text.count(r'\clearpage') == 1
        assert second.last_export_paths == (released,)
        assert drawing.release_info is not None


def _pdf_page_texts(path: Path) -> list:
    """Decoded page content streams, in the order reportlab wrote them."""
    import base64
    import zlib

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
    assert pages, 'PDF has no ASCII85/Flate page streams'
    return pages


class TestCageCodeOnEverySheet:
    """Backlog 11b-6. One CAGE code, every sheet, SVG and PDF.

    The two-sheet drawing is built here with ``add_sheet``. The SAE
    manifold set lives in ``drawings/sae_manifold_set.py`` and is not
    a package module.
    """

    CODE = '9KEN1'

    def test_svg_and_pdf_show_the_code_on_both_sheets(self, tmp_path):
        pytest.importorskip('reportlab')
        drawing = _drawing(cage=self.CODE)
        drawing.add_sheet()
        assert len(drawing.sheets) == 2
        assert slots_for_drawing(drawing)['cage'] == self.CODE
        assert slots_for_drawing(drawing.sheets[1])['cage'] == self.CODE

        drawing.export(tmp_path / 'set.svg', backend='svg')
        svg = [
            (tmp_path / f'set-sh{n}.svg').read_text(encoding='utf-8')
            for n in (1, 2)
        ]
        for text in svg:
            assert re.search(
                rf'<text[^>]*>CAGE CODE</text>\s*'
                rf'<text[^>]*>{self.CODE}</text>',
                text)
            assert 'None' not in text

        pdf = drawing.export(tmp_path / 'set.pdf', backend='pdf')
        pages = _pdf_page_texts(pdf)
        assert len(pages) == 2
        for page in pages:
            assert 'CAGE CODE' in page
            assert self.CODE in page
            assert 'None' not in page

        tex = drawing.export(tmp_path / 'set.tex', backend='latex')
        body = tex.read_text(encoding='utf-8')
        assert body.count('{CAGE CODE}') == 2
        assert body.count(f'{{{self.CODE}}}') == 2
        assert '{None}' not in body

    def test_dxf_shows_the_code_on_both_sheets(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')
        drawing = _drawing(cage=self.CODE)
        drawing.add_sheet()
        drawing.export(tmp_path / 'set.dxf', backend='dxf')
        for n in (1, 2):
            path = tmp_path / f'set-sh{n}.dxf'
            texts = {
                entity.dxf.text
                for entity in ezdxf.readfile(path).modelspace().query('TEXT')
            }
            assert 'CAGE CODE' in texts
            assert self.CODE in texts
