"""
tests/test_drawing_backend_dxf.py
==================================
The DXF backend — Phase D6 item 3, and the fourth member of the render
family.

The number this exists for
--------------------------
``docs/phase-d6-dxf-design.md`` §4 measured what a shipped sheet loses
on the way to a CAM package: ``bracket.kendraw``'s ⌀9.525 hole arrived
as a regular 32-gon inscribed in the true circle, **0.02293 mm** of
chord sagitta against the ±0.025 the sheet dimensions it to — 92% of
the band, one-sided, before the machine moves.

The acceptance test is that number going to zero, asserted by reading
the written file back rather than by inspecting the document in memory:
four ``CIRCLE`` entities at exactly r = 4.762500, and no 33-vertex
polyline pretending to be one.

Andrew's three answers, each with a test
---------------------------------------
* **R12** — ``$ACADVER`` is ``AC1009``, and nothing R2000+ is emitted.
* **ASCII glyphs** — a feature control frame reads ``POS`` rather than
  ⌖. The three glyphs DXF has a *control code* for keep their meaning
  instead: ⌀ ° ± go out as ``%%c %%d %%p``, which is better than either
  the ``\\U+2300`` escape (correct R12, and drawn literally by a naive
  reader — measured) or a bare ASCII letter.
* **Draft-only** — the release gate is its own PR; nothing here claims
  a DXF is releasable.

And the one R12 cannot do
-------------------------
R12 has no lineweight attribute — group 370 is R2000+ and is dropped on
write. ``POLYLINE`` constant width is what survives, so every stroked
entity is a width-carrying polyline and a test asserts the widths
actually reached the file. Losing them would leave a Y14.2 sheet with
every line the same weight, which reads as a drawing and is not one.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

pytest.importorskip('ezdxf', reason='ezdxf required for the DXF backend')

DRAWINGS = Path(__file__).parent.parent / 'drawings'
SHEETS = ('bracket', 'bracket_gdt', 'coffee_mug', 'starfighter_wing')


def _render(name, tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing._runner import draw_kendraw_file

    out = tmp_path / f'{name}.dxf'
    result = draw_kendraw_file(DRAWINGS / f'{name}.kendraw', out=out,
                               backend='dxf')
    assert result.success, result.errors
    return result, out


def _read(path):
    import ezdxf
    return ezdxf.readfile(path)


def _entities(doc, dxftype):
    return [e for e in doc.modelspace() if e.dxftype() == dxftype]


def _vertices(polyline):
    return [(v.dxf.location.x, v.dxf.location.y) for v in polyline.vertices]


# ── The acceptance measurement ───────────────────────────────────────────────

@pytest.mark.occ
class TestTheHoleIsACircle:
    """The design section's 0.02293 mm, going to zero."""

    @staticmethod
    @pytest.fixture(scope='class')
    def bracket(tmp_path_factory):
        _result, out = _render('bracket',
                               tmp_path_factory.mktemp('dxf-bracket'))
        return _read(out)

    def test_the_four_holes_are_circle_entities(self, bracket):
        circles = _entities(bracket, 'CIRCLE')

        assert len(circles) == 4
        for circle in circles:
            assert circle.dxf.radius == pytest.approx(9.525 / 2, abs=1e-9), (
                'the entity carries the dimensioned radius, not a fit to '
                'the samples')

    def test_no_polyline_is_still_approximating_one(self, bracket):
        """A 33-vertex polyline is what a hole used to be. If one is
        still here the circle beside it is a duplicate, not a fix."""
        for polyline in _entities(bracket, 'POLYLINE'):
            assert len(_vertices(polyline)) <= 4

    def test_a_straight_edge_is_two_vertices_not_thirty_three(self, bracket):
        """HLR samples every edge at ``EDGE_SAMPLES`` whatever it is, so
        the plate's four sides arrived as 33 collinear points —
        invisible on a sheet, 32 moves to a CAM package.

        The whole-file vertex sum is no longer that plate. The format
        (zones, border, signature stack, revision block) and the
        projection symbol's rings are stroked as two-vertex chords, and
        those are not the edges a CAM package cuts. The four sides are
        the visible-weight runs between the short and the long side of
        the plate, and each one is still two vertices.
        """
        from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES

        polylines = _entities(bracket, 'POLYLINE')
        counts = [len(_vertices(p)) for p in polylines]

        assert counts, 'nothing was drawn'
        assert max(counts) <= 4
        sheet_w = max(x for p in polylines for x, _y in _vertices(p))
        sheet_h = max(y for p in polylines for _x, y in _vertices(p))
        visible = CENTRELINE_RULES.visible_width_mm
        # Inside the format. The revision block and the border are the
        # other visible-weight runs, and both sit on the margin.
        inset = 40.0
        sides = []
        for polyline in polylines:
            points = _vertices(polyline)
            if len(points) != 2:
                continue
            if abs(polyline.dxf.default_start_width - visible) > 1e-9:
                continue
            if any(x < inset or x > sheet_w - inset
                   or y < inset or y > sheet_h - inset
                   for x, y in points):
                continue
            (x0, y0), (x1, y1) = points
            length = math.hypot(x1 - x0, y1 - y0)
            # Longer than a centring mark, shorter than the format border.
            if 40.0 <= length <= 200.0:
                sides.append(length)
        assert len(sides) == 4, (
            f'{len(sides)} visible edges in the plate size range; '
            f'the four sides used to arrive as 33-point polylines')


@pytest.mark.occ
class TestCurvesThatCannotBeNamedStillDraw:

    def test_the_mugs_b_splines_fall_back_to_polylines(self, tmp_path):
        """``None`` is a real answer from the HLR seam, and the samples
        are what is left to draw. A DXF that dropped them would be
        missing the handle."""
        _result, out = _render('coffee_mug', tmp_path)
        doc = _read(out)

        long_ones = [p for p in _entities(doc, 'POLYLINE')
                     if len(_vertices(p)) > 4]
        assert long_ones, (
            'the mug is the sheet with un-nameable curves; if it stopped '
            'having them this test has lost its subject')

    def test_the_wings_boss_comes_out_as_arcs(self, tmp_path):
        """The boss reaches the file as ``ARC`` entities at the
        dimensioned radius.

        Counted over every category, visible and hidden, so the number
        is larger than the two visible pieces
        ``test_drawing_view_curves.py`` pins — the panel splits the boss
        and the far side of it is hidden geometry that still has to be
        an arc.
        """
        _result, out = _render('starfighter_wing', tmp_path)
        arcs = _entities(_read(out), 'ARC')

        assert arcs
        boss = [a for a in arcs
                if a.dxf.radius == pytest.approx(17.78 / 2, abs=1e-6)]
        assert len(boss) >= 2, 'the panel splits the boss into pieces'
        for arc in boss:
            span = (arc.dxf.end_angle - arc.dxf.start_angle) % 360.0
            assert 0.0 < span < 360.0, 'a full turn is a CIRCLE, not an ARC'


# ── R12, and what it costs ───────────────────────────────────────────────────

@pytest.mark.occ
class TestItIsR12:

    @staticmethod
    @pytest.fixture(scope='class')
    def wing(tmp_path_factory):
        _result, out = _render('starfighter_wing',
                               tmp_path_factory.mktemp('dxf-wing'))
        return _read(out), out

    def test_the_header_says_r12(self, wing):
        doc, _out = wing
        assert doc.dxfversion == 'AC1009'

    def test_nothing_r2000_or_later_is_emitted(self, wing):
        doc, _out = wing
        later = {'LWPOLYLINE', 'MTEXT', 'SPLINE', 'ELLIPSE', 'HATCH'}
        present = {e.dxftype() for e in doc.modelspace()}

        assert not (present & later), f'R2000+ entities in an R12 file: ' \
                                      f'{sorted(present & later)}'

    def test_every_stroked_polyline_carries_its_width(self, wing):
        """R12 drops the lineweight attribute (group 370 is R2000+), so
        width has to ride on the polyline or a Y14.2 sheet comes out
        with every line the same weight."""
        doc, _out = wing
        widths = {round(p.dxf.default_start_width, 3)
                  for p in _entities(doc, 'POLYLINE')}

        assert widths, 'nothing was stroked'
        assert 0.0 not in widths
        assert len(widths) > 1, (
            'a sheet whose every line is the same weight is not a Y14.2 '
            'sheet — the visible outline has to be heavier than a '
            'dimension line')

    def test_the_file_re_reads(self, wing):
        """Written by ezdxf and read by ezdxf is a weak round trip, and
        it is still the one that catches a malformed table."""
        _doc, out = wing
        assert _read(out) is not None


# ── Text: the control codes, and the ASCII ───────────────────────────────────

@pytest.mark.occ
class TestText:

    @staticmethod
    @pytest.fixture(scope='class')
    def gdt(tmp_path_factory):
        _result, out = _render('bracket_gdt',
                               tmp_path_factory.mktemp('dxf-gdt'))
        return _read(out), out

    def test_the_diameter_and_tolerance_use_control_codes(self, gdt):
        doc, _out = gdt
        texts = [e.dxf.text for e in _entities(doc, 'TEXT')]

        assert any('%%c' in t for t in texts), 'no ⌀ reached the sheet as %%c'
        assert any('%%p' in t for t in texts), 'no ± reached the sheet as %%p'

    def test_no_unicode_escape_survives(self, gdt):
        """``\\U+2300`` is correct R12 and a naive reader draws it
        literally — measured on ezdxf's own viewer. The control code
        means nothing has to decode anything."""
        _doc, out = gdt
        raw = Path(out).read_bytes()

        assert b'\\U+' not in raw
        assert '⌀'.encode('utf-8') not in raw

    def test_a_feature_control_frame_is_ascii(self, gdt):
        """Andrew's Q1. ⌖ has no control code and no SHX glyph, so it
        degrades to text rather than to a box."""
        doc, _out = gdt
        texts = [e.dxf.text for e in _entities(doc, 'TEXT')]

        assert any('POS' in t for t in texts)
        assert not any('⌖' in t for t in texts)


# ── The whole family ─────────────────────────────────────────────────────────

def test_every_annotation_class_can_draw_to_dxf():
    """A fourth backend means a fourth renderer on every annotation.

    Counted from the source rather than by rendering, so an annotation
    nothing on a shipped sheet uses is covered too — that is exactly
    the one that would ship a skip nobody noticed.
    """
    root = Path(__file__).parent.parent / 'kenforma' / 'drawing' / 'annotation'
    missing = []
    for path in sorted(root.glob('*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {i.name for i in node.body
                       if isinstance(i, ast.FunctionDef)}
            if 'render_latex' in methods and 'render_dxf' not in methods:
                missing.append(f'{path.name}::{node.name}')

    assert not missing, (
        f'these draw to TikZ but not to DXF, so a sheet using one comes '
        f'back missing it: {missing}')


@pytest.mark.occ
@pytest.mark.parametrize('name', SHEETS)
def test_every_shipped_sheet_renders_with_nothing_dropped(name, tmp_path):
    result, out = _render(name, tmp_path)

    assert result.warnings == [], result.warnings
    assert result.drawing.last_export_skips == (), [
        str(s) for s in result.drawing.last_export_skips]
    assert out.stat().st_size > 0


@pytest.mark.occ
def test_a_skipped_annotation_is_drawn_on_the_sheet(tmp_path):
    """A DXF has no comment a CAM package shows anyone, so the notice is
    drawn. Silent loss is the trap this package keeps closing."""
    from kenforma.drawing import Drawing, Sheet
    from kenforma.drawing._abc import Annotation
    from kenforma.drawing.backend import get_backend

    class _Undrawable(Annotation):
        def uses_default_tolerance(self):
            return False

    drawing = Drawing(sheet=Sheet.B())
    drawing.annotate(_Undrawable())

    backend = get_backend('dxf')
    out = tmp_path / 'skip.dxf'
    backend.render(drawing, out)

    assert len(backend.skipped) == 1
    texts = [e.dxf.text for e in _read(out).modelspace()
             if e.dxftype() == 'TEXT']
    assert any('NOT DRAWN' in t for t in texts)
    assert any('_Undrawable' in t for t in texts)


# ── Geometry, without a kernel ───────────────────────────────────────────────

class TestSolidsAreTrianglesOrQuads:
    """R12's ``SOLID`` holds three or four points and no more."""

    def _backend(self):
        import ezdxf
        from kenforma.drawing.backend.dxf import DXFBackend

        backend = DXFBackend()
        backend.doc = ezdxf.new('R12', setup=True)
        backend.modelspace = backend.doc.modelspace()
        return backend

    def test_a_triangle_is_one_solid(self):
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_solid

        backend = self._backend()
        dxf_draw_solid(backend, [(0, 0), (1, 0), (0, 1)])

        assert len(list(backend.modelspace)) == 1

    def test_a_convex_pentagon_is_fanned(self):
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_solid

        backend = self._backend()
        pentagon = [(math.cos(a), math.sin(a))
                    for a in (0.0, 1.2, 2.5, 3.8, 5.1)]
        dxf_draw_solid(backend, pentagon)

        assert len(list(backend.modelspace)) == 3

    def test_a_concave_outline_is_refused_rather_than_fanned(self):
        """Fanning a concave polygon from one vertex fills outside it —
        a wrong picture that looks right."""
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_solid

        backend = self._backend()
        arrow = [(0, 0), (4, 1), (8, 0), (4, 4), (4, 2)]

        with pytest.raises(ValueError, match='concave'):
            dxf_draw_solid(backend, arrow)


class TestControlCodes:

    def test_the_three_glyphs_that_have_one(self):
        from kenforma.drawing.annotation._dxf_helpers import dxf_text_encode

        assert dxf_text_encode('⌀9.525 ±0.025') == '%%c9.525 %%p0.025'
        assert dxf_text_encode('45°') == '45%%d'

    def test_everything_else_passes_through(self):
        from kenforma.drawing.annotation._dxf_helpers import dxf_text_encode

        # U+00D7 stays: the pinned R12 bracket sheet letters it.
        assert dxf_text_encode('4× M6 THRU') == '4× M6 THRU'

    def test_y14_5_hole_marks_map_to_lettered_abbreviations(self):
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf2013_text_encode,
            dxf_text_encode,
        )

        assert dxf_text_encode('⌀9.0 THRU ⌴ ⌀14.0 ↧ 8.6') == (
            '%%c9.0 THRU CBORE %%c14.0 DP 8.6')
        assert dxf_text_encode('⌀9.0 THRU ⌵ ⌀16.0 × 90°') == (
            '%%c9.0 THRU CSK %%c16.0 × 90%%d')
        assert dxf2013_text_encode('⌀9.0 THRU ⌵ ⌀16.0 × 90°') == (
            '%%c9.0 THRU CSK %%c16.0 X 90%%d')
        assert dxf2013_text_encode('REV A — DRAFT') == 'REV A - DRAFT'
        assert dxf_text_encode('REV A — DRAFT') == 'REV A — DRAFT'
        assert dxf_text_encode('⌲⌀9.0 THRU') == 'TPR%%c9.0 THRU'
        assert dxf2013_text_encode('⌲⌀9.0 THRU') == 'TPR%%c9.0 THRU'
