"""
tests/test_drawing_bracket_gdt.py
=================================
Phase D5.8 — ``drawings/bracket_gdt.kendraw``.

QA's ``test_drawings_sweep.py`` already renders every shipped drawing
to every backend and fails if any annotation was dropped, so this file
does not repeat that. What it adds is the half a sweep cannot check:
that the drawing says the *right things*.

Why a drawing is worth testing at all
-------------------------------------
This one is the worked example of the entire D5 chain, and every link
in it is load-bearing:

  * The datums are declared in ``examples/bracket.kenforma``, on the
    part. The drawing reads a table it did not write — which is the
    whole of D5-3, and which means a symbol naming the wrong face
    would be refused at render rather than quietly drawn.

  * **B and C need D5.3's NamedEdge fallback.** Both flanks go edge-on
    in the top view, so neither has projected polylines there and both
    would have been dropped before D5.3. ``Boss1.bottom`` needed it too
    while it was identified in the top view — measured, not assumed:
    since moving to the front view it resolves through real projected
    geometry instead, which is the gain beyond correctness and why the
    front view is the right one rather than merely a different one.

  * **Datum A is identified on the front view, and that is the
    correction of 2026-09-08.** It used to be identified on the top
    view, where its surface faces away from the camera and has no edge
    of its own: the fallback landed A's triangle on the plate outline,
    at y 225.8 — *the same drawn line as datum C's*, whose flank is
    genuinely edge-on there. Two datum features identified on one line.
    Nothing was wrong with the resolver; the surface was being
    identified in a view that cannot show it. A now anchors at
    y 74.825, the front view's lower edge, which is ``Boss1.bottom``
    itself. ``TestDatumAIsIdentifiedWhereItsSurfaceIsAnEdge`` is the
    guard; `docs/STATUS.md` §4 item 21 left this open when PR #195
    closed the anchor half, calling it an authoring change. It was.

  * The position tolerance carries no ``pos``, so it inherits the
    diametral callout's — Y14.5 form 1, and the thing that makes the
    frame follow if that dimension is ever moved.

So the assertions below are about the standard's content, not about
pixels: which frames are on the sheet, in what form, resolved through
which path.

Marked ``occ``: rendering a .kendraw runs the part build and HLR.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required to render')

from kenforma.drawing._runner import draw_kendraw_file          # noqa: E402
from kenforma.drawing.backend import _BACKENDS                  # noqa: E402
from kenforma.drawing.document import DRAFT_GDT_MARKING         # noqa: E402
from kenforma.drawing.view.orthographic import (                # noqa: E402
    FACE_REGION_FROM_EDGES,
)

DRAWING = Path(__file__).parent.parent / 'drawings' / 'bracket_gdt.kendraw'

#: The reference frame the design doc settles in §10 answer 1.
DATUMS = (('A', 'Boss1.bottom'), ('B', 'Boss1.side_3'), ('C', 'Boss1.side_0'))


@pytest.fixture(scope='module')
def part():
    """The bracket, built once. Module-scoped and a plain function
    rather than a class method: pytest 10 drops class-scoped fixtures
    defined as instance methods."""
    import runpy
    return runpy.run_path(
        str(DRAWING.parent.parent / 'examples' / 'bracket.kenforma')
    )['part']


@pytest.fixture(scope='module')
def top_view(part):
    """The same top view the drawing uses."""
    from kenforma.drawing import OrthographicView
    return OrthographicView(part=part, projection='top', pos=(216, 175))


@pytest.fixture(scope='module')
def front_view(part):
    """The same front view the drawing uses — where Boss1.bottom is an
    edge rather than a surface facing away."""
    from kenforma.drawing import OrthographicView
    return OrthographicView(part=part, projection='front', pos=(216, 78))


@pytest.fixture(scope='module')
def rendered(tmp_path_factory):
    """Render once; every assertion reads the same SVG."""
    out = tmp_path_factory.mktemp('bracket_gdt') / 'bracket_gdt.svg'
    result = draw_kendraw_file(DRAWING, out=out, backend='svg')
    assert result.success, f'render failed: {result.errors} {result.exception}'
    return result, out.read_text(encoding='utf-8')


def _descs(svg: str) -> list:
    return re.findall(r'<desc>(.*?)</desc>', svg)


# ── It exists and renders clean ───────────────────────────────────────────────

def test_the_drawing_is_shipped():
    assert DRAWING.is_file()


def test_renders_with_nothing_dropped(rendered):
    # The sweep asserts this too, for every backend. Repeated here so a
    # failure in this file reads as "the GD&T drawing broke" rather
    # than as a sweep parametrization.
    result, svg = rendered
    assert result.warnings == []
    assert '<!-- skipped' not in svg


@pytest.mark.parametrize('backend', sorted(_BACKENDS))
def test_renders_through_every_registered_backend(backend, tmp_path):
    """Not "svg and pdf" — whatever ``get_backend`` currently knows.

    D5.5 is what made the PDF half possible; before it, every frame and
    symbol on this sheet was a recorded skip on that backend. The
    parametrization is over the registry rather than a literal so that
    D5.7's ``'latex'`` is covered by this file the moment it is
    registered, instead of the moment someone remembers to come back
    here. ``tests/test_drawing_backend_registry.py`` does the same for
    QA's two sweeps.
    """
    pytest.importorskip('reportlab')
    result = draw_kendraw_file(
        DRAWING, out=tmp_path / f'b.{backend}', backend=backend)
    assert result.success, result.errors
    assert result.warnings == []


# ── It says the right things ──────────────────────────────────────────────────

class TestTheSheetCarriesTheReferenceFrame:

    @pytest.mark.parametrize('letter,_face', DATUMS)
    def test_each_datum_has_a_symbol(self, letter, _face, rendered):
        _, svg = rendered
        assert f'[{letter}]' in _descs(svg)

    def test_three_symbols_and_no_more(self, rendered):
        _, svg = rendered
        assert svg.count('class="datum-feature-symbol"') == 3

    def test_the_position_tolerance_is_the_worked_example(self, rendered):
        # |⌖|⌀0.100 Ⓜ|A|BⓂ|C| — the frame the design doc uses as its
        # example from §4 onward, asserted in its ASCII reading so the
        # test is legible in a terminal and a diff.
        _, svg = rendered
        assert '|POS|D0.100(M)|A|B(M)|C|' in _descs(svg)

    def test_the_flatness_tolerance_takes_no_datums(self, rendered):
        # A form tolerance constrains the feature against itself. The
        # empty trailing cell is the assertion: |FLT|0.050| and nothing
        # after it.
        _, svg = rendered
        assert '|FLT|0.050|' in _descs(svg)

    def test_two_frames_and_no_more(self, rendered):
        _, svg = rendered
        assert svg.count('class="feature-control-frame"') == 2


class TestTheDatumsComeFromThePart:
    """D5-3: the sheet reads a table it did not write."""

    @pytest.mark.parametrize('letter,face_id', DATUMS)
    def test_the_part_declares_it(self, letter, face_id, part):
        assert part.datum(letter).face_id == face_id

    def test_the_part_declares_exactly_these_three(self, part):
        assert sorted(part.datums) == ['A', 'B', 'C']

    def test_a_symbol_naming_the_wrong_face_would_be_refused(self, part,
                                                             top_view):
        # Not hypothetical: this is the check that makes declaring on
        # the part worth anything. If the drawing put A on Boss1.top,
        # the render would refuse rather than draw a sheet that
        # contradicts the model.
        from kenforma.drawing import Drawing, Sheet
        from kenforma.drawing.annotation import DatumFeatureSymbol
        from kenforma.drawing.annotation.datum_symbol import (
            compute_datum_symbol_geometry,
        )
        from kenforma.drawing.backend._backend_base import AnchorUnresolved

        d = Drawing(sheet=Sheet.B())
        d.views.append(top_view)
        wrong = DatumFeatureSymbol(
            datum='A',
            applies_to=top_view.face(part.named_face('Boss1.top')),
            pos=(120.0, 105.0),
        )
        with pytest.raises(AnchorUnresolved, match='disagree'):
            compute_datum_symbol_geometry(wrong, d)


class TestEveryDatumFaceNeedsTheFallback:
    """The claim the drawing's header makes, checked rather than
    asserted in a comment."""

    #: B and C, the two the top view identifies. A moved to the front
    #: view on 2026-09-08 and no longer needs the fallback at all —
    #: see the class below, which is the stronger claim.
    FALLBACK_DATUMS = tuple(d for d in DATUMS if d[0] != 'A')

    @pytest.mark.parametrize('letter,face_id', FALLBACK_DATUMS)
    def test_the_face_has_no_projected_polylines(self, letter, face_id,
                                                 part, top_view):
        face = part.named_face(face_id)
        assert face not in top_view.hidden_line_data().face_to_polylines, (
            f'datum {letter} ({face_id}) now projects polylines in the top '
            f'view. That is not a failure — but this drawing was the '
            f'regression test for the NamedEdge fallback, so if the '
            f'projection changed, find another face that goes edge-on and '
            f'keep one here.'
        )

    @pytest.mark.parametrize('letter,face_id', FALLBACK_DATUMS)
    def test_it_resolves_through_its_edges_instead(self, letter, face_id,
                                                   part, top_view):
        region = top_view.face(part.named_face(face_id)).resolve()
        assert region.source == FACE_REGION_FROM_EDGES


class TestDatumAIsIdentifiedWhereItsSurfaceIsAnEdge:
    """The 2026-09-08 correction, and the guard against it coming back.

    A planar datum feature is identified on the edge view of its
    surface (Y14.5). ``Boss1.bottom`` has an edge view in the front
    view and none in the top view, where it is the far side of the
    plate — so identifying it there put its triangle on the outline,
    which is the boundary of the *near* face just as much as the far
    one, and which datum C's flank genuinely owns.

    The assertions are about which line each triangle lands on, not
    about coordinates for their own sake: two datum features on one
    line is the failure, and it is invisible to every other test in
    this file because the sheet renders, resolves and releases exactly
    the same either way.
    """

    @staticmethod
    def _anchors(drawing) -> dict:
        from kenforma.drawing.annotation.datum_symbol import (
            DatumFeatureSymbol, _resolve_attachment,
        )
        found = {}
        for annotation in drawing.annotations:
            if isinstance(annotation, DatumFeatureSymbol):
                anchor, _leader = _resolve_attachment(
                    annotation, drawing, default_offset=(0.0, 0.0),
                    needs='a datum symbol attaches to its face')
                found[annotation.datum] = anchor
        return found

    def test_the_sheet_carries_a_front_view(self, rendered):
        result, _svg = rendered
        assert [v.projection for v in result.drawing.views] == ['top',
                                                                'front']

    def test_a_and_c_no_longer_land_on_one_line(self, rendered):
        """The defect itself. Before the correction both anchored at
        y 225.8, the top view's upper outline."""
        result, _svg = rendered
        anchors = self._anchors(result.drawing)

        assert anchors['A'][1] != pytest.approx(anchors['C'][1])

    def test_every_datum_lands_on_a_line_of_its_own(self, rendered):
        result, _svg = rendered
        anchors = self._anchors(result.drawing)

        assert len({(round(x, 6), round(y, 6))
                    for x, y in anchors.values()}) == 3

    def test_a_is_on_the_lower_of_the_front_views_two_lines(self, rendered):
        """Not merely 'on the front view': on the *lower* of its two
        horizontal lines. The upper one is Boss1.top, and a symbol
        there would name the wrong surface while looking right.

        Half the plate's 6.35 mm thickness below the view centre is
        that lower line exactly — 'in the lower half' would pass with
        the triangle floating in the middle of the strip."""
        result, _svg = rendered
        anchor_a = self._anchors(result.drawing)['A']
        front = result.drawing.views[1]

        assert front.pos[1] - anchor_a[1] == pytest.approx(6.35 / 2.0)

    def test_a_no_longer_needs_the_edge_fallback_at_all(self, part,
                                                        front_view):
        """The gain beyond correctness, and worth pinning because it is
        the reason this is the right view rather than merely a different
        one: in the front view Boss1.bottom is genuinely drawn, so its
        region comes from real projected geometry. In the top view it
        had none and was reconstructed from its edges."""
        face = part.named_face('Boss1.bottom')

        assert face in front_view.hidden_line_data().face_to_polylines
        assert front_view.face(face).resolve().source != FACE_REGION_FROM_EDGES

    def test_a_is_nowhere_near_the_top_view(self, rendered):
        result, _svg = rendered
        anchors = self._anchors(result.drawing)
        top = result.drawing.views[0]

        assert anchors['A'][1] < top.pos[1] - 50.0


# ── It is a draft, and says so ────────────────────────────────────────────────

class TestItCannotPassForReleaseOutput:

    def test_the_svg_carries_the_draft_marking(self, rendered):
        # Design doc §6. Asserted on the &-free tail because the
        # backend correctly XML-escapes "GD&T" in the slot value.
        _, svg = rendered
        head, tail = DRAFT_GDT_MARKING.split('GD&T')
        assert head.strip() in svg
        # Issue #2619. The revision cell ellipsizes the tail to
        # ``NOT TYPES...``. A shorter clip fails. The full tail
        # passes, which is what that issue is for.
        if tail.strip() not in svg:
            assert 'NOT TYPES...' in svg

    def test_release_refuses_this_drawing_on_svg_and_pdf(self, tmp_path):
        import runpy

        from kenforma.drawing.document import ReleaseRefused

        d = runpy.run_path(str(DRAWING))['d']
        assert d.has_gdt() is True
        for backend in ('svg', 'pdf'):
            with pytest.raises(ReleaseRefused):
                d.release(tmp_path / f'r.{backend}', backend=backend)
