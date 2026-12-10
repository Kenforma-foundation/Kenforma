"""
tests/test_drawing_lettering_height.py
=======================================
One nominal, four backends, one physical letter.

Every lettering height in this package is a shared constant.
``FCF_TEXT_HEIGHT_MM`` is 3.5 and it reaches the SVG, PDF, LaTeX and DXF
text paths as the same ``size`` argument. Decision 8 (2026-09-13) reads
Y14.2's minimum as a **capital-letter height**. DXF TEXT group 40 already
is that; SVG ``font-size``, reportlab ``setFont`` and TikZ ``\\fontsize``
are ems, so those three convert at the text path
(``lettering_em_size``). A 3.5 mm nominal is 3.5 mm of capital on every
sheet.

Identifying title-block fields (title, drawing number, customer) and
the secondary values (author, date, scale, projection) letter at
5.0 mm capitals. The leftover captions that pack at 5.0 mm
(CUSTOMER, TITLE, DRAWN, DATE, SHEET SIZE, SCALE, PROJECTION,
DRAWING NO., NOTES) do too, as do sheet_size and the note lines.
REV still sets an em: converting that wrap shrinks the
34-character cell below the draft marking. Annotation lettering
— dimensions, FCF, welds, datums, surface finish, balloons,
DETAIL captions — is capital height.

Measured rather than looked up
------------------------------
The PDF side is rendered and its ink measured. reportlab's TTF face
reports ``capHeight`` as the *ascender* — 759.77 for DejaVu Sans, whose
capitals are 729 — so a metric lookup there would be quietly wrong by
4%. The one number that is not a guess is ink on a page.

That costs an optional dependency, ``pypdfium2``, and the comparison is
``skipif``-ed rather than ``importorskip``-ed where it is missing: a
missing renderer must not masquerade as a pass. The mechanism tests
below need nothing optional and carry the pin where the comparison
cannot run.
"""

from __future__ import annotations

import re

import numpy as np
import pytest

ezdxf = pytest.importorskip('ezdxf', reason='ezdxf required for the DXF backend')

try:                                    # optional: only the PDF half needs it
    import pypdfium2 as _pdfium
except Exception:                       # pragma: no cover - environment-dependent
    _pdfium = None

from kenforma.drawing.annotation._dxf_helpers import dxf_draw_text
from kenforma.drawing.annotation._svg_helpers import svg_font_size
from kenforma.drawing.annotation.gdt import FCF_TEXT_HEIGHT_MM
from kenforma.drawing.backend._styles import fmt, lettering_em_size
from kenforma.drawing.layout.title_block import NOTES_TEXT_SIZE_MM

#: Flat-topped capitals only. A round glyph overshoots the cap line by a
#: fraction of a percent, which is enough to move a 2% comparison.
_FLAT_CAPS = 'HELIX'

#: Rasterising scale, px per point. High enough that one row of
#: antialiasing is a rounding error rather than a result.
_RENDER_SCALE = 40


def _dxf_cap_height_mm(size: float) -> float:
    """Height of a capital the DXF backend draws for ``size``.

    Read off the written entity rather than the helper's source: group
    40 *is* the capital height in R12, and ezdxf normalises to exactly
    that — ``make_font('txt', 1.0).measurements.cap_height`` is 1.0.
    """

    class _Stub:
        """The one attribute ``_dxf_helpers`` needs of a backend."""

        def __init__(self):
            self.doc = ezdxf.new('R12', setup=True)
            self.modelspace = self.doc.modelspace()

    backend = _Stub()
    dxf_draw_text(backend, 0.0, 0.0, _FLAT_CAPS, size=size, anchor='start')
    entity, = backend.modelspace.query('TEXT')
    return float(entity.dxf.height)


def _pdf_cap_height_mm(size: float, tmp_path) -> float:
    """Height of a capital the PDF backend draws for ``size``, rendered.

    Goes through ``pdf_draw_text`` — the helper every annotation uses —
    not a raw ``setFont``, so the capital-height conversion is what is
    measured. Uses the backend's own font and the same
    ``scale(MM_TO_PT, MM_TO_PT)`` transform as a real sheet.
    """
    from reportlab.pdfgen.canvas import Canvas

    from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text
    from kenforma.drawing.backend.pdf import MM_TO_PT

    path = tmp_path / 'cap.pdf'
    canvas = Canvas(str(path), pagesize=(50 * MM_TO_PT, 20 * MM_TO_PT))
    canvas.scale(MM_TO_PT, MM_TO_PT)
    pdf_draw_text(canvas, 5, 8, _FLAT_CAPS, size=size, anchor='start')
    canvas.showPage()
    canvas.save()

    page = _pdfium.PdfDocument(str(path))[0]
    grey = np.asarray(page.render(scale=_RENDER_SCALE).to_numpy())
    if grey.ndim == 3:
        grey = grey[..., :3].mean(axis=2)
    inked = np.where((grey < 40).any(axis=1))[0]
    assert inked.size, 'nothing was drawn — the measurement would be a lie'
    return (inked[-1] - inked[0] + 1) / (_RENDER_SCALE * MM_TO_PT)


def _latex_em_size_mm(size: float) -> float:
    """The ``\\fontsize`` the LaTeX backend writes for a capital height."""
    from kenforma.drawing.annotation._latex_helpers import tex_draw_text

    class _Stub:
        def __init__(self):
            self.lines = []

        def emit_line(self, line):
            self.lines.append(line)

    backend = _Stub()
    tex_draw_text(backend, 0.0, 0.0, _FLAT_CAPS, size=size, anchor='start')
    found = re.findall(r'\\fontsize\{([0-9.]+)mm\}', backend.lines[0])
    assert found, f'no fontsize in {backend.lines!r}'
    return float(found[0])


@pytest.mark.skipif(_pdfium is None,
                    reason='pypdfium2 required to measure the PDF half')
@pytest.mark.parametrize('nominal', (FCF_TEXT_HEIGHT_MM, NOTES_TEXT_SIZE_MM))
def test_backends_letter_at_the_same_height(nominal, tmp_path):
    """A nominal lettering height means one physical capital, everywhere.

    Decision 8: Y14.2 minima are capital-letter heights. DXF writes the
    nominal into group 40; PDF converts at ``pdf_draw_text`` and the
    ink is measured. They have to agree, and they have to agree with
    the nominal.
    """
    dxf = _dxf_cap_height_mm(nominal)
    pdf = _pdf_cap_height_mm(nominal, tmp_path)
    assert dxf == pytest.approx(nominal)
    assert pdf == pytest.approx(nominal, rel=0.02)
    assert dxf == pytest.approx(pdf, rel=0.02)


@pytest.mark.parametrize('nominal', (FCF_TEXT_HEIGHT_MM, NOTES_TEXT_SIZE_MM))
def test_svg_and_latex_ask_for_the_capital_em(nominal):
    """The two backends that write a recoverable size ask for the em.

    SVG ``font-size`` and TikZ ``\\fontsize`` are ems. The conversion
    is the same ``lettering_em_size`` PDF uses, so four backends share
    one meaning. Title-block REV still sets an em; identifying
    fields, leftover captions, and leftover-4 note lines convert
    at the text path like everything else.
    """
    expected = float(fmt(lettering_em_size(nominal)))
    assert float(svg_font_size(nominal)) == expected
    assert _latex_em_size_mm(nominal) == pytest.approx(expected, abs=0.001)


def test_dxf_writes_the_nominal_straight_into_group_40():
    """The mechanism, isolated from the comparison above.

    Named so a reader of a failure knows which half moved: this one
    fails when the DXF side changes, the physical test when PDF does.
    It needs no renderer, so it runs everywhere the suite does.
    """
    assert _dxf_cap_height_mm(FCF_TEXT_HEIGHT_MM) == pytest.approx(
        FCF_TEXT_HEIGHT_MM)
    assert _dxf_cap_height_mm(NOTES_TEXT_SIZE_MM) == pytest.approx(
        NOTES_TEXT_SIZE_MM)


def test_the_nominal_really_is_one_constant_for_all_four_backends():
    """The disagreement was one place, and this is why that is worth saying.

    If the weld, datum and surface-finish heights were independent
    literals, §8's fix would be four edits and four chances to miss one.
    They are not: they are ``FCF_TEXT_HEIGHT_MM``.
    """
    from kenforma.drawing.annotation.datum_symbol import DATUM_TEXT_HEIGHT_MM
    from kenforma.drawing.annotation.surface_finish import FINISH_TEXT_HEIGHT_MM
    from kenforma.drawing.annotation.weld import WELD_TEXT_HEIGHT_MM

    assert (DATUM_TEXT_HEIGHT_MM
            == FINISH_TEXT_HEIGHT_MM
            == WELD_TEXT_HEIGHT_MM
            == FCF_TEXT_HEIGHT_MM)
