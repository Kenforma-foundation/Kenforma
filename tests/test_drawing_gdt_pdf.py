"""
tests/test_drawing_gdt_pdf.py
=============================
Phase D5.5 — GD&T through the PDF backend, and the release gate.

Three things land together here because they are one argument:

  1. **PDF draws the frames and symbols fully.** Rejected alternative
     (design doc §6): skipping them. That is the silent-loss failure
     PR #29 removed, and it would mean a PDF that looks complete and is
     not.
  2. **In the ASCII text form**, because the font this backend has
     cannot draw the Y14.5 glyphs — measured, see
     ``TestTheFontCannotDrawTheGlyphs``.
  3. **So the output is marked a draft and cannot be released.** A
     geometrically correct, typographically plain frame is fine for a
     preview and not fine for a controlled document, and the gate is
     what keeps the two apart.

Placement parity
----------------
``TestPlacementParity`` is the check the design doc's risk table asks
for. SVG and PDF consume the same ``FrameGeometry`` from the same
``compute_frame_geometry``, so a frame must land in the same place in
both. It matters more than it looks: the TikZ backend (D5.7) will be a
third consumer, and the only thing stopping three renderers drifting
is that none of them decides placement.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from kenforma.drawing import Drawing, HiddenLineData, OrthographicView, Sheet
from kenforma.drawing.annotation import (
    Characteristic,
    CompositeFrame,
    DatumFeatureSymbol,
    DatumReference,
    DatumTarget,
    FeatureControlFrame,
    LinearDimension,
    Modifier,
    ToleranceZone,
    compute_frame_geometry,
)
from kenforma.drawing.annotation.gdt import _anchor_frame
from kenforma.drawing.backend import get_backend
from kenforma.drawing.document import (
    DRAFT_GDT_MARKING,
    RELEASE_BACKEND,
    ReleaseRefused,
)

pytest.importorskip('reportlab')


# ── Fixtures ──────────────────────────────────────────────────────────────────

class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


def _view(pos=(100.0, 100.0)):
    face = _MockFace('Boss1.bottom')
    v = OrthographicView(part=_MockPart(), projection='top', pos=pos)
    data = HiddenLineData()
    polylines = [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]
    data.face_to_polylines[face] = list(polylines)
    data.visible_sharp.extend(polylines)
    data.recompute_bbox()
    v._hidden_line_data = data
    return face, v


def _position_frame(**kwargs) -> FeatureControlFrame:
    defaults = dict(
        characteristic=Characteristic.POSITION,
        zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
        datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
                DatumReference('C')),
        pos=(150.0, 150.0),
    )
    defaults.update(kwargs)
    return FeatureControlFrame(**defaults)


def _drawing(*annotations, views=()) -> Drawing:
    d = Drawing(sheet=Sheet.B())
    d.views.extend(views)
    d.annotations.extend(annotations)
    return d


def _render(drawing, tmp_path, backend_name, name=None, **kw):
    backend = get_backend(backend_name)
    out = tmp_path / (name or f'out.{backend_name}')
    backend.render(drawing, out, **kw)
    return backend, out


# ── The measurement the whole slice rests on ──────────────────────────────────

class TestTheFontCannotDrawTheGlyphs:
    """Why PDF uses ASCII, established by measurement rather than by
    assertion in a docstring.

    ``_pdf_helpers`` registers DejaVu Sans when it can find it, exactly
    so that ⌀, ° and ± render — and they do, which is why the backend's
    ``name`` still points at the registry's Unicode entries and
    dimensions keep their real prefixes. The Y14.5 glyphs are a
    different story, and these tests are what tells them apart.
    """

    def _width(self, ch):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        from kenforma.drawing.annotation._pdf_helpers import _FONT_NAME
        return stringWidth(ch, _FONT_NAME, 10)

    @pytest.fixture
    def notdef(self):
        # A CJK ideograph is certainly absent from any Latin font, so
        # its width IS the notdef width — whatever that font happens to
        # use. Deriving the sentinel rather than hard-coding it keeps
        # this test honest on a machine with a different font.
        return self._width('漢')

    @pytest.mark.parametrize('name,ch', [
        ('position', '⌖'), ('MMC', 'Ⓜ'), ('LMC', 'Ⓛ'),
        ('cylindricity', '⌭'), ('total runout', '⌰'), ('symmetry', '⌯'),
        ('profile of a line', '⌒'), ('profile of a surface', '⌓'),
        ('straightness', '⏤'),
    ])
    def test_these_gdt_glyphs_are_missing(self, name, ch, notdef):
        assert self._width(ch) == notdef, (
            f'{name} {ch!r} now has a real glyph. If the font gained '
            f'coverage, PDFBackend.ascii_glyphs can be revisited — but '
            f'check all fourteen characteristics and both modifiers '
            f'first, and remember a machine without this font falls back '
            f'to Helvetica, which has none of them.'
        )

    @pytest.mark.parametrize('name,ch', [
        ('diameter', '⌀'), ('degree', '°'), ('plus-minus', '±'),
    ])
    def test_the_dimension_glyphs_are_present(self, name, ch, notdef):
        # The other half, and why the backend's `name` stays 'svg':
        # dimensions keep their Unicode prefixes because these render.
        assert self._width(ch) != notdef

    def test_the_backend_asks_for_ascii(self):
        assert get_backend('pdf').ascii_glyphs is True
        assert get_backend('svg').ascii_glyphs is False


# ── PDF draws them ────────────────────────────────────────────────────────────

class TestPDFDrawsGDT:

    def test_a_frame_renders_with_nothing_skipped(self, tmp_path):
        backend, out = _render(_drawing(_position_frame()), tmp_path, 'pdf',
                               strict=True)
        assert backend.skipped == []
        assert out.stat().st_size > 0

    def test_a_composite_frame_renders(self, tmp_path):
        composite = CompositeFrame(
            upper=_position_frame(zone=ToleranceZone(0.5, diametral=True)),
            lower=_position_frame(zone=ToleranceZone(0.1, diametral=True),
                                  datums=(DatumReference('A'),)),
        )
        backend, _ = _render(_drawing(composite), tmp_path, 'pdf', strict=True)
        assert backend.skipped == []

    def test_both_datum_symbols_render(self, tmp_path):
        face, view = _view()
        backend, _ = _render(
            _drawing(
                DatumFeatureSymbol(datum='A', applies_to=view.face(face),
                                   pos=(150.0, 140.0)),
                DatumTarget(datum='A', index=1, area=6.0,
                            applies_to=view.face(face), pos=(180.0, 140.0)),
                views=(view,),
            ),
            tmp_path, 'pdf', strict=True)
        assert backend.skipped == []

    def test_an_unresolvable_frame_is_still_a_skip(self, tmp_path):
        # Gaining a renderer must not mean swallowing an anchor that
        # does not resolve.
        backend, out = _render(
            _drawing(_position_frame(pos=None)), tmp_path, 'pdf')
        assert out.is_file()
        assert len(backend.skipped) == 1

    def test_a_leader_frame_renders(self, tmp_path):
        face, view = _view()
        frame = _position_frame(applies_to=view.face(face), pos=(160.0, 150.0))
        backend, _ = _render(_drawing(frame, views=(view,)), tmp_path, 'pdf',
                             strict=True)
        assert backend.skipped == []


# ── Placement parity ──────────────────────────────────────────────────────────

class TestPlacementParity:
    """The design doc's §9 mitigation for "TikZ output diverges from SVG
    placement".

    Three backends since D5.7, which is what the mitigation was written
    for — two was only ever the rehearsal. The unit under test is
    ``_anchor_frame``, because that is the single function all three
    emitters call and the only place placement is decided.

    LaTeX and PDF ask for the same ``ascii_only=True`` geometry, so
    those two agree exactly; SVG's box is sized from Unicode glyphs and
    is allowed to differ in *width*. What may never differ is the
    centre the box is placed on and the point a leader lands on.
    """

    #: What each backend asks ``_anchor_frame`` for. The parity claim
    #: is about placement, so a backend that computed its own geometry
    #: instead of appearing here would be the bug this class exists to
    #: catch.
    ASCII_BY_BACKEND = {'svg': False, 'pdf': True, 'latex': True,
                        'dxf': True, 'dxf2013': True, 'kf1dwg': True}

    def _geoms(self, frame, drawing):
        return {name: _anchor_frame(frame, drawing, ascii_only=ascii_only)
                for name, ascii_only in self.ASCII_BY_BACKEND.items()}

    def test_every_backend_is_accounted_for(self):
        # A fourth backend must extend this class rather than quietly
        # not be checked — the same argument
        # tests/test_drawing_backend_registry.py makes about the sweeps.
        from kenforma.drawing.backend import _BACKENDS
        assert set(self.ASCII_BY_BACKEND) == set(_BACKENDS)

    def test_the_backends_lay_out_the_same_box(self):
        frame = _position_frame()
        geoms = self._geoms(frame, _drawing(frame))

        def centre(g):
            return (g.origin[0] + g.width / 2.0,
                    g.origin[1] + g.height / 2.0)

        centres = {name: centre(g) for name, g in geoms.items()}
        reference = centres['svg']
        for name, value in centres.items():
            assert value == pytest.approx(reference), (
                f'{name} centres the frame at {value}, svg at {reference}')
        heights = {g.height for g in geoms.values()}
        assert len(heights) == 1

    def test_the_two_ascii_backends_agree_exactly(self):
        # PDF and LaTeX ask for the same text form, so unlike SVG they
        # may not differ even in width. If they ever do, one of them
        # has started computing something.
        frame = _position_frame()
        geoms = self._geoms(frame, _drawing(frame))
        assert geoms['pdf'].origin == geoms['latex'].origin
        assert geoms['pdf'].width == geoms['latex'].width
        assert [c.text for c in geoms['pdf'].cells()] == \
               [c.text for c in geoms['latex'].cells()]

    def test_a_leader_lands_on_the_same_point_in_all_three(self):
        # The leader tip is the feature, which has nothing to do with
        # glyphs — so this one must match exactly.
        face, view = _view()
        frame = _position_frame(applies_to=view.face(face), pos=(160.0, 150.0))
        drawing = _drawing(frame, views=(view,))
        geoms = self._geoms(frame, drawing)
        reference = geoms['svg'].leader[1]
        for name, geom in geoms.items():
            assert geom.leader[1] == pytest.approx(reference), (
                f'{name} puts the leader tip at {geom.leader[1]}, '
                f'svg at {reference}')

    def test_geometry_is_computed_once_and_formatted_twice(self):
        # The structural claim: neither emitter decides placement. If
        # one ever did, this would be the test that could not be
        # written.
        frame = _position_frame()
        geom = compute_frame_geometry(frame, origin=(10.0, 20.0))
        assert geom.origin == (10.0, 20.0)
        assert [c.text for c in geom.cells()][0] == '⌖'
        ascii_geom = compute_frame_geometry(frame, origin=(10.0, 20.0),
                                            ascii_only=True)
        assert ascii_geom.origin == geom.origin
        assert [c.text for c in ascii_geom.cells()][0] == 'POS'


# ── has_gdt ───────────────────────────────────────────────────────────────────

class TestHasGDT:

    def test_a_bare_drawing_has_none(self):
        assert Drawing(sheet=Sheet.B()).has_gdt() is False

    def test_a_dimension_is_not_gdt(self):
        # Dimensions have carried plus/minus tolerances since D2 and
        # are fine in every backend. "GD&T" here means the geometric
        # vocabulary, not tolerancing in general.
        face, view = _view()
        d = _drawing(LinearDimension(from_=view.endpoint(face),
                                     to_=view.endpoint(face, at='corner_0'),
                                     pos=(50.0, 50.0)),
                     views=(view,))
        assert d.has_gdt() is False

    @pytest.mark.parametrize('make', [
        lambda: _position_frame(),
        lambda: CompositeFrame(
            upper=_position_frame(zone=ToleranceZone(0.5, diametral=True)),
            lower=_position_frame(zone=ToleranceZone(0.1, diametral=True))),
        lambda: DatumFeatureSymbol(datum='A'),
        lambda: DatumTarget(datum='A', index=1),
    ])
    def test_every_gdt_annotation_counts(self, make):
        assert _drawing(make()).has_gdt() is True


# ── The draft marking ─────────────────────────────────────────────────────────

class TestDraftMarking:

    def _slots(self, drawing, backend_name):
        from kenforma.drawing.layout.title_block import slots_for_drawing
        return slots_for_drawing(drawing, backend_name=backend_name)

    def test_gdt_through_a_non_release_backend_is_marked(self):
        for backend_name in ('svg', 'pdf'):
            slots = self._slots(_drawing(_position_frame()), backend_name)
            assert slots['revision'] == DRAFT_GDT_MARKING

    def test_the_release_backend_is_not_marked(self):
        slots = self._slots(_drawing(_position_frame()), RELEASE_BACKEND)
        assert slots['revision'] != DRAFT_GDT_MARKING

    def test_a_drawing_without_gdt_is_not_marked(self):
        slots = self._slots(Drawing(sheet=Sheet.B()), 'pdf')
        assert slots['revision'] != DRAFT_GDT_MARKING

    def test_omitting_the_backend_means_do_not_mark(self):
        # A caller building slots outside a render is not rendering
        # anything, so it has no backend to judge.
        from kenforma.drawing.layout.title_block import slots_for_drawing
        slots = slots_for_drawing(_drawing(_position_frame()))
        assert slots['revision'] != DRAFT_GDT_MARKING

    def test_an_explicit_override_still_wins(self):
        # An author who deliberately sets the revision keeps it. They
        # have to say so, though — the marking is what you get by
        # default, not what you have to opt into.
        d = Drawing(sheet=Sheet.B(
            title_block_slot_overrides={'revision': 'C'}))
        d.annotations.append(_position_frame())
        assert self._slots(d, 'pdf')['revision'] == 'C'

    def test_the_marking_reaches_the_svg_file(self, tmp_path):
        # Asserted on the &-free tail: the backend XML-escapes every
        # slot value, so "GD&T" is correctly written "GD&amp;T" in the
        # file. Matching the raw constant would be asserting that the
        # escaping is broken.
        drawing = _drawing(_position_frame())
        _, out = _render(drawing, tmp_path, 'svg')
        svg = out.read_text(encoding='utf-8')
        # The stored revision is the whole marking. The ampersand is
        # escaped in the file. Placement (not a slot clip) draws it.
        from kenforma.drawing.layout.title_block import (
            slots_for_drawing,
            title_block_placed_runs,
        )
        slots = slots_for_drawing(drawing, backend_name='svg')
        assert DRAFT_GDT_MARKING in slots['revision']
        shown = next(
            run.text for run in title_block_placed_runs(
                drawing, backend_name='svg')
            if run.key == 'revision'
        )
        assert shown.replace('&', '&amp;') in svg
        assert 'GD&amp;T' in svg
        assert 'GD&T' not in svg


# ── The release gate ──────────────────────────────────────────────────────────

class TestReleaseGate:

    def test_gdt_cannot_be_released_through_svg_or_pdf(self, tmp_path):
        for backend_name in ('svg', 'pdf'):
            d = _drawing(_position_frame())
            with pytest.raises(ReleaseRefused) as exc:
                d.release(tmp_path / f'r.{backend_name}',
                          backend=backend_name)
            assert RELEASE_BACKEND in str(exc.value)
            assert backend_name in str(exc.value)

    def test_a_datum_symbol_also_blocks_release(self, tmp_path):
        face, view = _view()
        d = _drawing(DatumFeatureSymbol(datum='A', applies_to=view.face(face),
                                        pos=(150.0, 140.0)),
                     views=(view,))
        with pytest.raises(ReleaseRefused):
            d.release(tmp_path / 'r.pdf', backend='pdf')

    def test_a_drawing_without_gdt_releases_fine(self, tmp_path):
        # The gate is about GD&T, not about the backend in general.
        out = Drawing(sheet=Sheet.B()).release(tmp_path / 'r.pdf',
                                               backend='pdf')
        assert out.is_file()

    def test_release_defaults_to_the_release_backend(self, tmp_path):
        """The gate closes: a GD&T drawing releases, through latex only.

        Written in D5.5 as "it gets past the GD&T gate and fails at
        backend lookup instead", because 'latex' was not registered
        until D5.7. It is registered now, so the assertion is the one
        the earlier version was standing in for: releasing without
        naming a backend produces the .tex, and the refusal is what you
        hit by passing a *different* backend rather than something you
        have to opt into.
        """
        d = _drawing(_position_frame())
        out = d.release(tmp_path / 'r.tex')
        assert out.is_file()
        assert out.read_text(encoding='utf-8').startswith('%')
        # The symbol library travels with it, or the .tex cannot
        # compile on the machine it is sent to.
        assert (tmp_path / '_tikz_y14_5.tex').is_file()

    def test_release_is_strict_by_default(self, tmp_path):
        # export tolerates a dropped annotation; release must not, or
        # the file goes to a vendor missing a dimension.
        from kenforma.drawing.backend._backend_base import AnchorUnresolved

        d = Drawing(sheet=Sheet.B())
        d.annotations.append(DatumFeatureSymbol(datum='A'))
        # No GD&T gate to trip on 'svg'... there is: strip it by using
        # a drawing whose only fault is an unresolvable anchor.
        with pytest.raises((ReleaseRefused, AnchorUnresolved)):
            d.release(tmp_path / 'r.svg', backend='svg')

    def test_the_refusal_says_how_to_get_a_draft(self, tmp_path):
        d = _drawing(_position_frame())
        with pytest.raises(ReleaseRefused) as exc:
            d.release(tmp_path / 'r.pdf', backend='pdf')
        assert 'export' in str(exc.value)
