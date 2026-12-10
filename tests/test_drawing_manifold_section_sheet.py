"""
tests/test_drawing_manifold_section_sheet.py
============================================
The first shipped sheet to carry a ``SectionView``.

``SectionView`` shipped in D3 and no drawing used one. Three defects in
that path were found and fixed on 2026-09-09 — #349 the cut face's wire
order, #354 hatching missing from the PDF and DXF backends, #363 holes
in a cut face — every one found by rendering a section and looking at
it, none by the suite. ``drawings/sae_manifold_section.kendraw`` closes
that gap the way ``gusset_weldment`` closed it for weld symbols and
``sae_manifold`` for radii: a feature whose only coverage is a test
module is a feature nobody has looked at.

``tests/test_drawings_sweep.py`` already renders every shipped
``.kendraw`` to every backend and fails on a skipped annotation, so this
file does not repeat that. What it pins is what would regress
*silently*: the four numbers on the sheet are the part's, the section
is hatched, and the top view — which sheet 1 could not have — shows the
port. The two port depths live here only (Y14.5 §1.4(f));
``tests/test_drawing_manifold_depth_split.py`` is the cross-sheet pin.

Why the top view exists here and not on sheet 1
-----------------------------------------------
Sheet 1 says in its own comment that it takes no top view because "the
SAE-08 port in ``Block.top`` projects as *hidden* lines in a top view".
It did, and so did every near-side feature in every canonical view,
until the projector's frame was fixed — see
``docs/drawings-view-convention.md`` §"Which side each view shows" and
``tests/test_drawing_view_side.py``. This sheet's two diametral
callouts exist only on the fixed tree, and
``test_the_port_reads_visible_from_above`` is the assertion that says
so in the place a reader of this sheet will look.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing._runner import draw_kendraw_file      # noqa: E402
from kenforma.drawing.view._hidden_line import (            # noqa: E402
    approximated_polylines,
)
from kenforma.sae_port import sae_port_spec                 # noqa: E402

SHEET = Path(__file__).parent.parent / 'drawings' / 'sae_manifold_section.kendraw'

#: The spec the part is built from, so a change to either side is caught
#: rather than a literal being kept in step by hand.
_SPEC = sae_port_spec('SAE-08')
COUNTERBORE_DIA_MM = _SPEC.counterbore_dia * 25.4
TAP_DRILL_DIA_MM = _SPEC.tap_drill_dia * 25.4
COUNTERBORE_DEPTH_MM = _SPEC.counterbore_depth * 25.4


@pytest.fixture(scope='module')
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp('sec') / 'sae_manifold_section.svg'
    result = draw_kendraw_file(SHEET, out=out, backend='svg')
    assert result.success, result.errors
    return result, out.read_text(encoding='utf-8')


def _numbers(svg: str) -> list:
    """Every number the sheet actually prints, as floats.

    Read out of the rendered SVG rather than off the annotation
    objects: a dimension that resolves and then renders as nothing is
    the failure this file exists for, and only the output can tell the
    difference. ``coffee_mug`` shipped a sheet whose one dimension was
    silently absent, and ``sae_manifold``'s first draft had a
    zero-length dimension that drew nothing and reported neither a skip
    nor an error.
    """
    return [float(m) for m in re.findall(r'>\s*(?:⌀\s*)?(\d+\.\d+)\s*±', svg)]


def test_the_sheet_renders_with_nothing_skipped(rendered):
    result, _svg = rendered
    assert list(result.drawing.last_export_skips) == []


class TestTheFourNumbersAreThePart_s:
    """Each is derived from the part or its port spec, never typed in."""

    def test_the_counterbore_diameter_is_printed(self, rendered):
        _result, svg = rendered
        assert any(abs(n - COUNTERBORE_DIA_MM) < 5e-4 for n in _numbers(svg)), (
            f'⌀{COUNTERBORE_DIA_MM:.3f} is not on the sheet; it prints '
            f'{_numbers(svg)}')

    def test_the_tap_drill_diameter_is_printed(self, rendered):
        _result, svg = rendered
        assert any(abs(n - TAP_DRILL_DIA_MM) < 5e-4 for n in _numbers(svg)), (
            f'⌀{TAP_DRILL_DIA_MM:.3f} is not on the sheet; it prints '
            f'{_numbers(svg)}')

    def test_the_counterbore_depth_is_printed(self, rendered):
        """2.540 — the spec's own counterbore depth, and the one number
        on this sheet that a reader could get from a catalogue. The
        other depth cannot be: see below.

        Lives here only. VAS-0005-01 used to print it from the same
        cut; Y14.5 §1.4(f) moved the sectioned depths onto this
        sheet."""
        _result, svg = rendered
        assert any(abs(n - COUNTERBORE_DEPTH_MM) < 5e-4
                   for n in _numbers(svg)), (
            f'{COUNTERBORE_DEPTH_MM:.3f} is not on the sheet; it prints '
            f'{_numbers(svg)}')

    def test_the_bore_depth_is_the_one_measured_on_the_solid(self, rendered):
        """17.475, and it is **not** ``counterbore_depth +
        thread_depth`` (2.540 + 14.275 = 16.815).

        ``sae_port`` drills past the thread, and by how much is a fact
        about the built solid rather than about the spec — which is
        exactly why a section is the only place this number can be read
        off a drawing. Taken from the part here, so a change to the
        drill goes through this test rather than round it.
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

        assert set(z) == {'Block.top', 'InletPort.bottom'}, (
            f'the faces this depth spans did not bind: {sorted(z)}')
        depth = z['Block.top'] - z['InletPort.bottom']

        assert depth > COUNTERBORE_DEPTH_MM + _SPEC.thread_depth * 25.4, (
            'the drill no longer goes past the thread, so this test has '
            'lost the point it was making')
        printed = _numbers(rendered[1])
        assert any(abs(n - depth) < 5e-4 for n in printed), (
            f'{depth:.3f} is not on the sheet; it prints {printed}')


class TestTheSectionIsASection:

    def test_the_cut_face_is_hatched(self, rendered):
        """The hatching is why a section reads as a section. It was
        absent from two of the four backends until #354 and from the
        cut face's holes until #363, and no shipped sheet was watching.

        Counted, not grepped. A hatching group can be emitted empty,
        and searching the file for the word "hatch" says nothing about
        whether a line was drawn — the LaTeX backend draws 47 of them
        and does not use the word anywhere, which is how a check like
        that reads a working backend as a broken one.
        """
        result, svg = rendered
        section = [v for v in result.drawing.views
                   if type(v).__name__ == 'SectionView']
        assert len(section) == 1, 'the sheet is meant to carry one section'
        assert section[0].cut_face_regions_2d(), (
            'the section produced no cut face to hatch')

        strokes = 0
        for group in re.findall(
                r'<g class="hatching".*?</g>', svg, flags=re.S):
            strokes += len(re.findall(r'<line\b', group))
        assert strokes >= 20, (
            f'the cut face carries {strokes} hatch strokes; a 76 mm '
            f'face at the default spacing needs tens of them')

    def test_the_section_is_captioned_aa(self, tmp_path):
        """``label='A'`` names the same plane sheet 1 names. The
        caption is on the view, not only in the notes.

        Drawn without the module fixture: the caption is a view
        title, not an annotation, and must land even if a diameter
        on the top view skips (a binder issue, not a label one).
        """
        out = tmp_path / 'caption.svg'
        result = draw_kendraw_file(SHEET, out=out, backend='svg')
        section = [v for v in result.drawing.views
                   if type(v).__name__ == 'SectionView']
        assert len(section) == 1
        assert section[0].label == 'A'
        assert section[0].caption() == 'SECTION A-A'
        svg = out.read_text(encoding='utf-8')
        assert 'class="section-label"' in svg
        texts = re.findall(r'<text[^>]*>([^<]*)</text>', svg)
        assert 'SECTION A-A' in texts

    def test_the_section_shows_the_two_bores_at_their_own_widths(self, rendered):
        """What the sheet is for. From outside, the counterbore and the
        tap drill are concentric circles or hidden lines; the section is
        the only place one sits above the other.

        The port opens to the top face, so it does **not** punch a hole
        through the cut face — the face is one loop with the port
        notched into it, and an assertion written for an inner loop
        would have found nothing and said the port was missing. The
        notch is read off the loop's vertical runs instead.
        """
        result, _svg = rendered
        section = [v for v in result.drawing.views
                   if type(v).__name__ == 'SectionView'][0]
        regions = section.cut_face_regions_2d()
        assert len(regions) == 1 and regions[0][1] == [], (
            'the cut face is expected as one loop with no inner holes; '
            f'got {len(regions)} region(s) with '
            f'{[len(h) for _o, h in regions]} hole(s)')

        outer = regions[0][0]
        xs = [x for x, _y in outer]
        assert max(xs) - min(xs) == pytest.approx(76.2, abs=0.05), (
            'the cut face is not the width of the block')

        # Every x at which the loop runs vertically for a while. The
        # block's own two sides, plus the two walls of each bore.
        # Accumulated over consecutive segments, not tested one at a
        # time: the outline is sampled at about 0.08 mm, so no single
        # segment is long and a per-segment test finds nothing at all.
        travelled: dict = {}
        for (x0, y0), (x1, y1) in zip(outer, outer[1:]):
            if abs(x1 - x0) < 1e-6:
                key = round(x0, 2)
                travelled[key] = travelled.get(key, 0.0) + abs(y1 - y0)
        walls = {x for x, dy in travelled.items() if dy > 0.5}
        sides = {round(min(xs), 2), round(max(xs), 2)}
        bore_walls = sorted(walls - sides)
        assert len(bore_walls) == 4, (
            f'expected two walls per bore, got {bore_walls}')

        widths = sorted((bore_walls[3] - bore_walls[0],
                         bore_walls[2] - bore_walls[1]))
        assert widths[1] == pytest.approx(COUNTERBORE_DIA_MM, abs=0.02)
        assert widths[0] == pytest.approx(TAP_DRILL_DIA_MM, abs=0.02)


class TestWhyThisSheetIsPossible:

    def test_the_port_reads_visible_from_above(self, rendered):
        """Both port circles solid in the top view.

        Before the 2026-09-09 view-side fix both came back
        ``hidden_sharp``, which is what sheet 1's comment recorded and
        why it took no top view. A regression there would put this
        sheet's two diameters behind dashed lines without failing
        anything else here.
        """
        result, _svg = rendered
        top = [v for v in result.drawing.views
               if getattr(v, 'projection', None) == 'top'][0]
        data = top.hidden_line_data()

        def radii(categories):
            return {round(pl.curve.radius, 4)
                    for cat in categories
                    for pl in (getattr(data, cat, None) or ())
                    if getattr(pl, 'curve', None) is not None
                    and pl.curve.kind == 'circle'}

        want = {round(COUNTERBORE_DIA_MM / 2, 4),
                round(TAP_DRILL_DIA_MM / 2, 4)}
        assert radii(('visible_sharp', 'visible_smooth',
                      'visible_outline')) == want
        assert radii(('hidden_sharp', 'hidden_smooth')) & want == set()


class TestTheDxfIsExactEnoughToRelease:
    """The second shipped sheet whose DXF ``Drawing.release`` accepts,
    after ``bracket``, and the first carrying a section or a filleted
    part.

    ``sae_manifold`` — the same part — puts approximated curves on the
    sheet, the bottom fillets seen at an angle. On this sheet the top
    view still contributes none: the port circles carry exact circle
    identities. The section view contributes one 33-point polygon, the
    corner round that stays sampled once the camera stands on the
    removed side of the cut (normal (0, −1, 0), eye at −Y). Asserted
    because it is a property of *these views* that a changed view or
    position would quietly lose.

    **The contrast used to be a refusal and is now a count.** Andrew's
    2026-09-09 decision made the DXF gate scale with the tightest
    tolerance on the sheet, and sheet one's fillets are 0.002184 mm
    against a 0.013 mm limit — so both sheets release now. What
    separates them is still real and still worth pinning: sheet one
    releases *carrying* six approximations that happen to be small
    enough, and this sheet's section carries none (seven and one
    before #2777 emptied section hidden lists).
    """

    def test_only_the_section_contributes_approximated_curves(self, rendered):
        """Top view: none. Section: none either since #2777.

        #2777 empties a section's hidden lists (``_clear_hidden_edges``),
        and the one 33-point corner round below was a hidden run, so
        ``hidden_line_data()`` no longer carries it. The backends never
        drew hidden strokes in a section, so 0 is the true count
        (OCC review 5334922791, B2).

        Before 2026-09-27 the section camera was on the side where those
        rounds arrived as exact arcs. The named-view turn put the eye
        at −Y while the normal stayed +Y, so the camera stood on the
        kept side and both rounds came back as polygons. The normal is
        now (0, −1, 0): the eye stands on the removed side, and one of
        the two is an arc again.
        """
        result, _svg = rendered
        for view in result.drawing.views:
            approximated = approximated_polylines(view.hidden_line_data())
            key = type(view).__name__
            if key == 'SectionView':
                assert len(approximated) == 0, (
                    f'section puts {len(approximated)} polygon(s)')
                assert all(len(list(curve)) == 33 for curve in approximated)
            else:
                assert approximated == [], (
                    f'{key} {getattr(view, "projection", "")} puts '
                    f'{len(approximated)} polygon(s) where a curve belongs')

    def test_release_accepts_the_dxf(self, rendered, tmp_path):
        result, _svg = rendered
        result.drawing.release(tmp_path / 'released.dxf', backend='dxf')

    def test_the_dxf_carries_section_aa(self, tmp_path):
        """The caption is not an SVG-only group. R12 TEXT, same string."""
        ezdxf = pytest.importorskip('ezdxf')
        out = tmp_path / 'caption.dxf'
        result = draw_kendraw_file(SHEET, out=out, backend='dxf')
        assert result.drawing is not None
        texts = [e.dxf.text for e in ezdxf.readfile(out).modelspace()
                 if e.dxftype() == 'TEXT']
        assert 'SECTION A-A' in texts

    def test_sheet_one_releases_only_because_its_error_is_small(self,
                                                                tmp_path):
        """The contrast is the point, and it keeps this from reading as
        a claim about the part.

        Sheet one has six approximated curves (seven before #2777 emptied
        the section's hidden lists; OCC review 5334922791, B2) and this
        sheet's section has none. Before 2026-09-09 the difference was a refusal; under
        the scaled gate it is a margin. Pinned as the count and the
        margin rather than as an exception, because the exception is
        what the decision removed and asserting it again would
        re-introduce the blanket rule through the test suite.
        """
        sheet_one = draw_kendraw_file(
            SHEET.parent / 'sae_manifold.kendraw',
            out=tmp_path / 'one.svg', backend='svg')
        assert sheet_one.success, sheet_one.errors
        drawing = sheet_one.drawing

        assert len(drawing.approximated_curves()) == 6
        assert drawing.curves_outside_release_tolerance() == []
        drawing.release(tmp_path / 'one.dxf', backend='dxf')


class TestTheNotesFitTheirCell:
    """The DXF backend wraps the notes to a budget wider than the lines
    it draws, so a note that looks wrapped runs through the notes
    cell's right rule.

    ``sae_manifold`` ships overrunning it by 3.37 mm — this is a live
    backend defect and not something this sheet introduced. **#337
    recorded it and fixed neither half**: that PR added
    ``docs/phase-d6-dxf-design.md`` §8 and
    ``tests/test_drawing_lettering_height.py`` and changed no code,
    because whether Y14.2's 2.5 mm minimum is a capital height is
    Andrew's call and the cap-height fix resolves the width too. What
    this test holds is that *this* sheet's note is inside the rule, so
    the dodge the sheet's comment records ("Al", not "Aluminium") is
    not undone by a later edit that looks harmless.
    """

    def test_no_note_line_crosses_the_cell_rule(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')
        from ezdxf.fonts import fonts

        out = tmp_path / 'notes.dxf'
        assert draw_kendraw_file(SHEET, out=out, backend='dxf').success
        msp = ezdxf.readfile(out).modelspace()

        rules = set()
        for entity in msp:
            if entity.dxftype() != 'POLYLINE':
                continue
            points = [v.dxf.location for v in entity.vertices]
            for a, b in zip(points, points[1:]):
                if abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) > 3 and a.x > 380:
                    rules.add(round(a.x, 2))
        assert rules, 'no vertical rule found on the title block right'
        rule = min(rules)

        overruns = []
        for text in [e for e in msp if e.dxftype() == 'TEXT']:
            # Notes sit in the title block, above the margin. The
            # bottom margin's drawing number is end-aligned
            # (halign 2): its insert is the right edge, and adding
            # the width again reports a crossing that is not there.
            if text.dxf.insert.y < 12.0 or text.dxf.insert.y > 40:
                continue
            if text.dxf.insert.x < 100 or getattr(text.dxf, 'halign', 0):
                continue
            if text.dxf.text in ('NOTES', 'SHEET SIZE', 'B'):
                continue
            width = fonts.make_font('DejaVuSans.ttf',
                                    text.dxf.height).text_width(text.dxf.text)
            if text.dxf.insert.x + width > rule:
                overruns.append(
                    (text.dxf.text, text.dxf.insert.x + width - rule))
        # Issue #2619 (Drawings, HIGH). A NOTES line that overruns
        # the rule is recorded here. The overrun may only shrink.
        # After the #2718 view turn the previous line no longer
        # overruns, so the row is empty.
        recorded = {}
        problems = []
        for note, overrun in overruns:
            allowed = recorded.get(note)
            if allowed is None:
                problems.append(f'new overrun {note!r} by {overrun:.3f} mm')
            elif overrun > allowed + 0.02:
                problems.append(
                    f'{note!r} grew to {overrun:.3f} mm from {allowed}')
            elif overrun < allowed - 0.05:
                problems.append(
                    f'{note!r} is {overrun:.3f} mm; lower the recorded '
                    f'{allowed}')
        for note in recorded:
            if note not in {item[0] for item in overruns}:
                problems.append(
                    f'{note!r} no longer overruns; drop it from the baseline')
        assert problems == [], (
            f'note text crosses the cell rule at x={rule}: {problems}')
