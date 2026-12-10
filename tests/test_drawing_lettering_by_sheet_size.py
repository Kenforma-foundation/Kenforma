"""
tests/test_drawing_lettering_by_sheet_size.py
==============================================
Y14.2 dimension lettering, sized by the sheet — Andrew, 2026-09-09.

**3.0 mm on A and A4, 3.5 mm on B, A3 and larger.**

Why this file exists rather than an assertion on a shipped sheet
---------------------------------------------------------------
**No shipped sheet exercises the small-sheet case.** Six of the eight
in ``drawings/`` are ``Sheet.B`` and the other two —
``starfighter_wing`` and its detail sheet — are ``Sheet.C``, so every
one of them letters at 3.5 mm before this change and after it. Measured
by rendering all four backends either side: byte-identical. (That render
covered the seven sheets that existed when this landed;
``starfighter_wing_detail`` arrived afterwards and is C, so it joins the
same side of the rule rather than changing the finding.)

That is a good outcome for a standards change and a bad one for
coverage. A rule whose *other* branch nothing reaches is a rule that
can be deleted without a test failing, so the sheets below are built
here at A and A4 and the height is read off what each backend actually
emitted.

What is measured, per backend
-----------------------------
The emitted number, not the constant — a test that imported
``dim_text_height_for`` and asserted it returns 3.0 would pass with
every emitter still hard-coding 3.5. SVG carries ``font-size`` in the
text element (the em ``lettering_em_size`` converts the capital-height
nominal to), DXF carries group 40 on the ``TEXT`` entity (already a
capital height), and TikZ carries a ``\\fontsize`` (the same converted
em). The PDF backend writes no height a reader can recover without
rasterising, so its case measures rendered ink instead — the same
technique ``test_drawing_lettering_height.py`` uses, and for the same
reason: reportlab's font metrics report the ascender where a cap
height is wanted.

The other half of the decision — title-block 5.0 mm
---------------------------------------------------
Andrew's decision also says **"title block always 5.0 mm"**. Y14.2's
own table names the drawing's identifying fields. Those three —
title, drawing number, customer — letter at 5.0 mm capitals (#593).
The block is 180 × 92 mm so the secondary values (author, date,
scale, projection), leftover-7 DRAWING NO. / sheet_size, and
leftover-4 NOTES / notes_* can letter at the same capital height
without dropping a field or a note line.

The leftover captions that pack at 5.0 mm (CUSTOMER, TITLE, DRAWN,
DATE, SHEET SIZE, SCALE, PROJECTION, DRAWING NO., NOTES) now
letter at 5.0 mm capitals too, as do sheet_size and the note
lines. REV wrap stays em-relative so the 34-character cell still
holds the draft marking. Named leftover collisions are measured
in ``TestFiveMillimetreCapitalsOnTheOtherRowsStillCollide``.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from kenforma.drawing import (
    BilateralTol,
    Drawing,
    DrawingMetadata,
    HiddenLineData,
    LinearDimension,
    OrthographicView,
    Sheet,
)
from kenforma.drawing.backend._styles import (
    DIM_TEXT_HEIGHT,
    DIM_TEXT_HEIGHT_SMALL_SHEET,
    DIM_TEXT_SHEET_AREA_THRESHOLD_MM2,
    dim_text_height_for,
    fmt,
    lettering_em_size,
)

#: The four sizes Andrew's decision names, and what each must letter at.
NAMED_SIZES = (
    ('A',  DIM_TEXT_HEIGHT_SMALL_SHEET),
    ('A4', DIM_TEXT_HEIGHT_SMALL_SHEET),
    ('B',  DIM_TEXT_HEIGHT),
    ('A3', DIM_TEXT_HEIGHT),
)

#: Everything above A3, which the decision covers with "and larger".
LARGER_SIZES = ('C', 'D', 'E', 'A2', 'A1', 'A0')


class _Part:
    name = 'lettering'


class _Face:
    identifier = 'edge'


def _sheet_with_one_dimension(sheet):
    """A drawing carrying exactly one linear dimension, no OCC.

    One dimension because the question is what height it letters at,
    and a second would only give the same answer twice.
    """
    drawing = Drawing(
        sheet=sheet,
        metadata=DrawingMetadata(title='Lettering', drawing_number='LTR-1',
                                 author='test', date=date(2026, 9, 9)),
    )
    face = _Face()
    # High on the sheet, deliberately. The title block is 180 mm wide
    # and 50 mm tall in the bottom-right corner, and an A sheet is only
    # 215.9 mm across — so a dimension placed mid-sheet lands *inside*
    # the block on A and beside it on B, and the PDF crop below would
    # measure title-block lettering on one sheet and dimension text on
    # the other. It did, on the first draft of this file: A came out at
    # 7.497 mm against B's 2.646.
    # 1.5 puts the 40 mm edge on 60 mm of paper. "40.000 ±0.130"
    # is about 36 mm wide at 3.5 mm capitals. The outside form
    # starts when the text is wider than the paper span, with no
    # arrowhead reserve, so 60 mm keeps the value inside the
    # y = 200 crop. The printed length stays 40.000.
    view = OrthographicView(part=_Part(), projection='front',
                            pos=(60.0, 220.0), scale=1.5)
    data = HiddenLineData()
    run = [(0.0, 0.0), (40.0, 0.0)]
    data.face_to_polylines[face] = [run]
    data.visible_sharp.append(run)
    data.recompute_bbox()
    view._hidden_line_data = data
    drawing.views.append(view)
    drawing.annotate(LinearDimension(
        from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_1'),
        pos=(60.0, 200.0),
        tolerance=BilateralTol(0.130),
    ))
    return drawing


# ── The rule itself ──────────────────────────────────────────────────────────

class TestTheRule:

    @pytest.mark.parametrize('size,expected', NAMED_SIZES)
    def test_each_named_size_gets_its_height(self, size, expected):
        assert dim_text_height_for(getattr(Sheet, size)()) == expected

    @pytest.mark.parametrize('size', LARGER_SIZES)
    def test_and_larger_means_larger(self, size):
        """"B, A3 and larger" — the decision names two sizes and a
        direction, so every size above them is asserted rather than
        assumed to follow."""
        assert dim_text_height_for(getattr(Sheet, size)()) == DIM_TEXT_HEIGHT

    def test_the_threshold_is_not_near_any_named_size(self):
        """A boundary a millimetre of paper could cross would make the
        lettering on a sheet depend on rounding. The nearest named size
        sits 29% away."""
        areas = {size: getattr(Sheet, size)().width_mm
                 * getattr(Sheet, size)().height_mm
                 for size, _ in NAMED_SIZES}
        for size, area in areas.items():
            ratio = area / DIM_TEXT_SHEET_AREA_THRESHOLD_MM2
            assert not 0.9 < ratio < 1.1, (
                f'{size} sits within 10% of the threshold at {ratio:.2f}x')

    def test_a_custom_sheet_is_sized_by_area_not_by_name(self):
        """``Sheet.custom`` has no name to switch on, which is why the
        rule reads area at all."""
        assert dim_text_height_for(
            Sheet.custom(200.0, 200.0)) == DIM_TEXT_HEIGHT_SMALL_SHEET
        assert dim_text_height_for(
            Sheet.custom(500.0, 400.0)) == DIM_TEXT_HEIGHT

    def test_no_sheet_answers_with_the_large_height(self):
        """An emitter reached without a backend — a geometry test
        calling one directly — keeps the height it always had, rather
        than silently shrinking to the small-sheet value."""
        assert dim_text_height_for(None) == DIM_TEXT_HEIGHT


# ── What each backend actually emits ─────────────────────────────────────────

class TestTheEmittedHeight:
    """The constant is not the deliverable; the number in the file is.

    **Each assertion is keyed to the dimension's own value string**, not
    to "some text on the sheet at this height". That is not fastidious:
    ``TITLE_BLOCK_LABELS`` letters five of its rows at 3.0 mm, so a test
    asserting `3.0 in emitted_sizes` passes on an A sheet whose
    dimension still letters at 3.5 — which is exactly what a mutation
    run found this file doing. The value text is ``40.000`` here, and
    only the dimension draws it.
    """

    #: The nominal the fixture's 40 mm run prints, before its tolerance.
    VALUE = '40.000'

    @pytest.mark.parametrize('size,expected', NAMED_SIZES)
    def test_svg_font_size(self, size, expected, tmp_path):
        out = _sheet_with_one_dimension(getattr(Sheet, size)()).export(
            tmp_path / 'a.svg', backend='svg')
        found = [float(m.group(1)) for m in re.finditer(
            r'<text[^>]*font-size="([0-9.]+)"[^>]*>([^<]*)</text>',
            out.read_text(encoding='utf-8')) if self.VALUE in m.group(2)]
        wanted = float(fmt(lettering_em_size(expected)))
        assert found, f'{size}: no text element carries {self.VALUE!r}'
        assert found == [wanted], (
            f'{size}: the dimension letters at {found}, wanted {wanted} '
            f'(em for {expected} mm capitals)')

    @pytest.mark.parametrize('size,expected', NAMED_SIZES)
    def test_dxf_group_40(self, size, expected, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        out = _sheet_with_one_dimension(getattr(Sheet, size)()).export(
            tmp_path / 'a.dxf', backend='dxf')
        found = [round(t.dxf.height, 4)
                 for t in ezdxf.readfile(out).modelspace().query('TEXT')
                 if self.VALUE in t.dxf.text]
        assert found, f'{size}: no TEXT entity carries {self.VALUE!r}'
        assert found == [expected], (
            f'{size}: the dimension letters at {found}, wanted {expected}')

    @pytest.mark.parametrize('size,expected', NAMED_SIZES)
    def test_latex_fontsize(self, size, expected, tmp_path):
        out = _sheet_with_one_dimension(getattr(Sheet, size)()).export(
            tmp_path / 'a.tex', backend='latex')
        found = [float(m) for line in out.read_text(encoding='utf-8').splitlines()
                 if self.VALUE in line
                 for m in re.findall(r'\\fontsize\{([0-9.]+)mm\}', line)]
        wanted = float(fmt(lettering_em_size(expected)))
        assert found, f'{size}: no node carries {self.VALUE!r}'
        assert found == [wanted], (
            f'{size}: the dimension letters at {found}, wanted {wanted} '
            f'(em for {expected} mm capitals)')

    def test_pdf_letters_the_small_sheet_smaller(self, tmp_path):
        """Rasterised, and asserted as a **ratio** between the two sheet
        classes rather than as an absolute cap height.

        A PDF from this backend carries no recoverable height — checked,
        not assumed: reportlab draws the value text as outlines and the
        content stream holds no ``Tf`` operator to read a size off. So
        ink is the only measurement available, and reportlab draws a
        capital at about 0.7 of the nominal em with the face depending
        on what is installed (``docs/phase-d6-dxf-design.md`` §8). An
        absolute assertion would pin the font; the ratio 3.0/3.5 does
        not move with it.

        **The crop is between the two extension lines**, x 46–74 mm
        against endpoints at x = 30 and 90, so the only ink in frame is
        the dimension line and the value text above it. Two earlier
        drafts of this measurement were wrong and both passed something:
        a mid-sheet crop measured *title-block* text on the A sheet,
        which is only 215.9 mm wide so the 180 mm block reaches across
        it (A read 7.497 mm against B's 2.646); and a full-width crop
        caught the extension lines and read the crop height on both.
        """
        pytest.importorskip('reportlab')
        pdfium = pytest.importorskip('pypdfium2')
        import numpy as np

        SCALE = 12          # px per pt; a 3 mm cap lands at ~100 px

        def text_band_mm(size):
            out = _sheet_with_one_dimension(getattr(Sheet, size)()).export(
                tmp_path / f'{size}.pdf', backend='pdf')
            page = pdfium.PdfDocument(out)[0]
            grey = np.asarray(page.render(scale=SCALE).to_pil().convert('L'))
            px_per_mm = SCALE * 72.0 / 25.4
            window = grey[:, int(46 * px_per_mm):int(74 * px_per_mm)]
            rows = np.where((window < 40).any(axis=1))[0]
            assert rows.size, f'{size}: nothing inked in the crop'

            # The band containing the dimension line and its text: the
            # one straddling y = 200 mm, measured from the bottom-left.
            height_px = grey.shape[0]
            for start in range(len(rows)):
                if start and rows[start] - rows[start - 1] <= 2:
                    continue
                stop = start
                while stop + 1 < len(rows) and rows[stop + 1] - rows[stop] <= 2:
                    stop += 1
                top_mm = (height_px - rows[start]) / px_per_mm
                bottom_mm = (height_px - rows[stop]) / px_per_mm
                if bottom_mm <= 200.0 <= top_mm:
                    return top_mm - bottom_mm
            raise AssertionError(f'{size}: no inked band spans y = 200 mm')

        small, large = text_band_mm('A'), text_band_mm('B')

        assert small < large, (
            f'the A sheet letters at {small:.3f} mm and the B sheet at '
            f'{large:.3f} mm; the small sheet must be smaller')
        assert small / large == pytest.approx(
            DIM_TEXT_HEIGHT_SMALL_SHEET / DIM_TEXT_HEIGHT, rel=0.04), (
            f'measured ratio {small / large:.4f} against the nominal '
            f'{DIM_TEXT_HEIGHT_SMALL_SHEET / DIM_TEXT_HEIGHT:.4f}')


# ── Nothing that shipped moves ───────────────────────────────────────────────

@pytest.mark.occ
class TestNoShippedSheetChangesSize:
    """Every sheet in ``drawings/`` is B or larger, so all of them
    letter at 3.5 mm before this change and after it.

    Asserted rather than left to the PR body, because the day someone
    adds an A4 sheet this stops being true and the reader of that PR
    should be told by a failure rather than by a rendered picture.
    """

    def test_every_shipped_sheet_is_b_or_larger(self):
        # The marker selects; the guard skips. `pytest.ini` says so
        # outright — "marking a test does not change how it behaves when
        # its dependency is missing" — and this test shipped with the
        # marker and no guard, so a no-OCC run got an
        # `HLRUnavailableError` dressed as an assertion failure rather
        # than a skip. Found by the GPU seat's no-OCC run, not by this
        # seat, whose every environment has OCC and could not have seen
        # it. The other OCC-marked tests in `drawing/` guard at the call
        # site the same way (`test_drawing_dxf_release_gate.py:76`,
        # `test_drawing_radial_on_fillet.py:63`); it goes here rather
        # than at module level because 26 of this file's 27 tests need
        # no kernel and would all skip with it.
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

        import tempfile
        from pathlib import Path

        # The marker selects the tier; it does not skip. Rendering a
        # `.kendraw` goes through HLR projection, which raises
        # `HLRUnavailableError` without pythonocc-core — so on a full
        # run with no marker filter this failed rather than skipping.
        # The file's other three `importorskip` calls cover ezdxf,
        # reportlab and pypdfium2; this is the fourth optional
        # dependency it reaches.
        pytest.importorskip('OCC.Core',
                            reason='rendering a sheet needs HLR projection')

        from kenforma.drawing._runner import draw_kendraw_file

        # Globbed, not counted: this test was named for seven sheets
        # and an eighth arrived the same day. The assertion was always
        # over the glob, so it kept working while its own name went
        # stale — which is the failure mode a count in a name has.
        drawings = Path(__file__).parent.parent / 'drawings'
        for path in sorted(
                path for path in drawings.glob('*.kendraw')
                if not path.name.startswith('.')):
            result = draw_kendraw_file(
                path, out=Path(tempfile.mkdtemp()) / 'p.svg', backend='svg')
            assert result.success, result.errors
            sheet = result.drawing.sheet
            assert dim_text_height_for(sheet) == DIM_TEXT_HEIGHT, (
                f'{path.stem} now letters at the small-sheet height; the '
                f'PR that changed its size owes the four-backend render')
