"""
tests/test_drawing_section_hatching_backends.py
================================================
A section view has to look like a section in every backend.

``SectionView`` has existed since D3 and until now only the SVG and
LaTeX backends drew the hatching on its cut faces. The PDF and DXF ones
projected the clipped solid and stopped, so a section exported to either
came out as an ordinary view: correct outlines, hidden lines, and no way
for a reader to tell that the material had been cut. Nothing shipped was
affected — no ``.kendraw`` in ``drawings/`` carries a ``SectionView`` —
which is exactly why it went unnoticed.

The gap was invisible to the suite because every test asked a backend
about its own output. Nothing asked the four whether they agreed, and
two of them silently drew a different picture.

What these pin
--------------
Not "hatching happens" — that is satisfied by one stray line. Each
backend is asked for the *same number of segments the shared generator
produced*, because all four call ``generate_hatch_segments`` with the
same polygon and the same scale-corrected spacing, so any disagreement
is a backend inventing or dropping geometry. Counting also survives the
one thing a coordinate assertion would not: DXF places its own points
(no transform stack), so its segments are the same lines in different
numbers only if something is wrong.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view._hatching import (
    HATCH_LINE_WIDTH_MM,
    generate_hatch_segments,
)
from kenforma.drawing.view.section import SectionView

EXAMPLES = Path(__file__).parent.parent / 'examples'


def _section_drawing(hatch_enabled: bool = True):
    """A section of the shipped bracket — a convex cut face.

    Deliberately not the mug: its cut face is a boolean union whose
    outer wire exercises a separate defect in the section-cut walk,
    fixed on its own branch, and a test for hatching should fail for
    hatching reasons only.
    """
    example = EXAMPLES / 'bracket.kenforma'
    drawing = Drawing(sheet=Sheet.B(scale='1:1'))
    part = drawing.load_part(str(example), str(example))
    drawing.view(SectionView(
        part=part, projection='front',
        cutting_plane_point=(0.0, 25.0, 0.0),
        cutting_plane_normal=(0.0, 1.0, 0.0),
        hatch_enabled=hatch_enabled,
        pos=(216.0, 150.0),
    ))
    return drawing


def _expected_segment_count(drawing) -> int:
    """What the shared generator produces for this view — the number
    every backend has to draw."""
    view = drawing.views[0]
    scale = view.effective_scale
    total = 0
    for polygon, holes in view.cut_face_regions_2d():
        total += len(generate_hatch_segments(
            polygon,
            holes=holes,
            angle_deg=view.hatch_angle_deg,
            spacing_mm=view.hatch_spacing_mm / scale,
        ))
    return total


class TestEveryBackendHatchesASection:

    def test_the_generator_produces_something_to_draw(self):
        """Guards the two tests below: if the bracket's cut face ever
        stopped producing segments they would pass on nothing."""
        assert _expected_segment_count(_section_drawing()) > 10

    def test_dxf_draws_every_segment(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        drawing = _section_drawing()
        expected = _expected_segment_count(drawing)
        out = tmp_path / 'section.dxf'
        drawing.export(str(out), backend='dxf')

        def _thin_segments(path):
            doc = ezdxf.readfile(str(path))
            return [
                e for e in doc.modelspace().query('POLYLINE')
                if len(list(e.vertices)) == 2
                and abs(getattr(e.dxf, 'default_start_width', 0.0)
                        - HATCH_LINE_WIDTH_MM) < 1e-9
            ]

        # Hatching is the thin weight, and so are the format rules,
        # the title-block dividers and the cutting plane. A bare count
        # of that width includes all of them. The difference against
        # the same sheet with hatching off is the cut lining.
        with_hatching = len(_thin_segments(out))
        plain = tmp_path / 'plain.dxf'
        _section_drawing(hatch_enabled=False).export(str(plain), backend='dxf')
        without_hatching = len(_thin_segments(plain))
        assert with_hatching - without_hatching == expected

    def test_pdf_draws_every_segment(self, tmp_path, monkeypatch):
        pytest.importorskip('reportlab')
        from reportlab.pdfgen.canvas import Canvas

        drawing = _section_drawing()
        expected = _expected_segment_count(drawing)

        calls = []
        original = Canvas.line

        def counting_line(self, x0, y0, x1, y1):
            calls.append(1)
            return original(self, x0, y0, x1, y1)

        monkeypatch.setattr(Canvas, 'line', counting_line)

        # Measured as a difference rather than a total: the title block
        # and sheet furniture draw through ``Canvas.line`` too — five of
        # them on a B sheet — so a bare count would be five over and the
        # number would have to be re-derived every time that furniture
        # changed. The delta is the hatching and nothing else.
        drawing.export(str(tmp_path / 'section.pdf'), backend='pdf')
        with_hatching = len(calls)

        calls.clear()
        _section_drawing(hatch_enabled=False).export(
            str(tmp_path / 'plain.pdf'), backend='pdf')
        without_hatching = len(calls)

        assert with_hatching - without_hatching == expected

    @pytest.mark.parametrize('backend', ('pdf', 'dxf'))
    def test_hatching_off_draws_none_of_them(self, backend, tmp_path):
        """``hatch_enabled=False`` is the documented escape for a cutting
        plane that lands on a pre-existing face. It has to reach the two
        backends that previously ignored hatching entirely, or they would
        pass the tests above by accident of always drawing."""
        hatched = tmp_path / f'on.{backend}'
        plain = tmp_path / f'off.{backend}'
        _section_drawing(hatch_enabled=True).export(str(hatched),
                                                    backend=backend)
        _section_drawing(hatch_enabled=False).export(str(plain),
                                                     backend=backend)
        assert plain.stat().st_size < hatched.stat().st_size


class TestEveryBackendCaptionsTheSection:
    """``SECTION A-A`` has to land in every backend, not just SVG.

    Hatching already taught this lesson: two of four backends projected
    the cut and stopped. A caption that exists only in SVG is the same
    shape of bug. The letter is assigned at ``Drawing.view()`` (A for
    the first unset section), and each backend emits ``view.caption()``.
    """

    def test_the_drawing_assigns_a(self):
        drawing = _section_drawing()
        assert drawing.views[0].label == 'A'
        assert drawing.views[0].caption() == 'SECTION A-A'

    def test_dxf_writes_the_caption(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')
        out = tmp_path / 'section.dxf'
        _section_drawing().export(str(out), backend='dxf')
        texts = [e.dxf.text for e in ezdxf.readfile(str(out)).modelspace()
                 if e.dxftype() == 'TEXT']
        assert 'SECTION A-A' in texts

    def test_latex_writes_the_caption(self, tmp_path):
        out = tmp_path / 'section.tex'
        _section_drawing().export(str(out), backend='latex')
        assert 'SECTION A-A' in out.read_text(encoding='utf-8')

    def test_pdf_writes_the_caption(self, tmp_path):
        pdfium = pytest.importorskip('pypdfium2')
        out = tmp_path / 'section.pdf'
        _section_drawing().export(str(out), backend='pdf')
        page = pdfium.PdfDocument(str(out))[0]
        text = page.get_textpage().get_text_bounded()
        assert 'SECTION A-A' in text


def test_the_hatch_line_weight_has_one_definition():
    """Y14.2 §6.3.4's thin line, and it was written out as ``0.25`` in
    three backends before the fourth needed it. Four copies of a number
    is three chances to change one."""
    import inspect

    from kenforma.drawing.backend import dxf, latex, pdf, svg

    for module in (svg, pdf, latex, dxf):
        source = inspect.getsource(module._render_section_hatching
                                   if hasattr(module, '_render_section_hatching')
                                   else module)
        assert 'HATCH_LINE_WIDTH_MM' in source, module.__name__
