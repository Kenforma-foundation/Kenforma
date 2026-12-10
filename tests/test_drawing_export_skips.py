"""
tests/test_drawing_export_skips.py
==================================
What happens to an annotation the backend cannot draw.

The rule, and the reason it is worth a test file of its own: one
unresolvable anchor costs that annotation and nothing else — the sheet
still renders — but it is never silent. The skip is logged, recorded on
the backend, carried into ``Drawing.last_export_skips``, surfaced as an
export warning, and it makes the run unsuccessful, because a drawing
missing a dimension is not a finished drawing.

Before this, the per-annotation catch lived in ``SVGBackend`` alone. The
same bad anchor produced a silent skip in SVG and a dead render in PDF —
QA's drawings sweep found exactly that on coffee_mug.kendraw. The catch
now lives in ``Backend.render``, so the parity tests below are the ones
that would catch a regression back to per-backend behaviour.

Pure Python: the stub annotations raise the anchor errors directly, so
none of this needs OCC or a real part.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from kenforma.drawing.backend import get_backend
from kenforma.drawing.backend._backend_base import (
    AnnotationUnsupported,
    SkippedAnnotation,
    SKIP_LOG_PREFIX,
)
from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.orthographic import (
    UnboundFaceError,
    UnknownEndpointError,
)


BACKENDS = ['svg', 'pdf', 'latex', 'dxf', 'dxf2013', 'kf1dwg']


# ── Stub annotations ──────────────────────────────────────────────────────────

class _StubAnnotation:
    """Enough of the Annotation surface for Drawing.export.

    ``export`` runs a default-tolerance audit over every annotation
    before dispatching to the backend, so a stub needs this even when
    the test only cares about rendering.
    """

    def uses_default_tolerance(self) -> bool:
        return False


class _UnanchorableDimension(_StubAnnotation):
    """An annotation whose anchor doesn't resolve, in either backend.

    Stands in for the real case: a LinearDimension on a face that is
    edge-on in its view, so the view has no projected polylines to
    anchor to.
    """

    REASON = "No projected polylines for face 'Handle.bottom' in this view"

    def render(self, backend, drawing):
        raise UnboundFaceError(self.REASON)

    def render_pdf(self, backend, drawing):
        raise UnboundFaceError(self.REASON)

    def render_latex(self, backend, drawing):
        raise UnboundFaceError(self.REASON)

    def render_dxf(self, backend, drawing):
        raise UnboundFaceError(self.REASON)


class _BadEndpointDimension(_StubAnnotation):
    def render(self, backend, drawing):
        raise UnknownEndpointError("'at' value 'corner_9' not recognized")

    def render_pdf(self, backend, drawing):
        raise UnknownEndpointError("'at' value 'corner_9' not recognized")

    def render_latex(self, backend, drawing):
        raise UnknownEndpointError("'at' value 'corner_9' not recognized")

    def render_dxf(self, backend, drawing):
        raise UnknownEndpointError("'at' value 'corner_9' not recognized")


class _NotYetImplemented(_StubAnnotation):
    def render(self, backend, drawing):
        raise NotImplementedError

    def render_pdf(self, backend, drawing):
        raise NotImplementedError

    def render_latex(self, backend, drawing):
        raise NotImplementedError

    def render_dxf(self, backend, drawing):
        raise NotImplementedError


class _NoRendererAtAll(_StubAnnotation):
    """No renderer of any kind — no backend can draw it."""


class _GoodAnnotation(_StubAnnotation):
    """Draws without complaint, so it must survive a neighbour's skip."""

    def __init__(self):
        self.rendered = 0

    def render(self, backend, drawing):
        self.rendered += 1

    def render_pdf(self, backend, drawing):
        self.rendered += 1

    def render_latex(self, backend, drawing):
        self.rendered += 1

    def render_dxf(self, backend, drawing):
        self.rendered += 1


def _drawing(*annotations) -> Drawing:
    d = Drawing(sheet=Sheet.B())
    d.annotations.extend(annotations)
    return d


# ── Both backends behave the same ─────────────────────────────────────────────

@pytest.mark.parametrize('backend_name', BACKENDS)
class TestSkipParity:
    """The point of moving the catch into Backend.render."""

    def test_render_still_writes_the_sheet(self, backend_name, tmp_path):
        d = _drawing(_UnanchorableDimension())
        out = tmp_path / f'x.{backend_name}'
        get_backend(backend_name).render(d, out)
        assert out.is_file() and out.stat().st_size > 0

    def test_skip_is_recorded_on_the_backend(self, backend_name, tmp_path):
        d = _drawing(_UnanchorableDimension())
        backend = get_backend(backend_name)
        backend.render(d, tmp_path / f'x.{backend_name}')
        assert len(backend.skipped) == 1
        skip = backend.skipped[0]
        assert isinstance(skip, SkippedAnnotation)
        assert skip.annotation_type == '_UnanchorableDimension'
        assert _UnanchorableDimension.REASON in skip.reason

    def test_skip_is_logged(self, backend_name, tmp_path, caplog):
        d = _drawing(_UnanchorableDimension())
        with caplog.at_level(logging.WARNING, logger='kenforma'):
            get_backend(backend_name).render(d, tmp_path / f'x.{backend_name}')
        assert [r for r in caplog.records if SKIP_LOG_PREFIX in r.getMessage()]

    def test_a_good_annotation_still_draws(self, backend_name, tmp_path):
        good = _GoodAnnotation()
        d = _drawing(_UnanchorableDimension(), good, _BadEndpointDimension())
        backend = get_backend(backend_name)
        backend.render(d, tmp_path / f'x.{backend_name}')
        assert good.rendered == 1
        assert len(backend.skipped) == 2

    @pytest.mark.parametrize('annotation_cls', [
        _UnanchorableDimension, _BadEndpointDimension,
        _NotYetImplemented, _NoRendererAtAll,
    ])
    def test_every_undrawable_kind_is_recorded(self, backend_name,
                                               annotation_cls, tmp_path):
        # Including _NoRendererAtAll, which both backends used to drop
        # in silence — PDF by returning early, SVG by the same.
        d = _drawing(annotation_cls())
        backend = get_backend(backend_name)
        backend.render(d, tmp_path / f'x.{backend_name}')
        assert len(backend.skipped) == 1
        assert backend.skipped[0].annotation_type == annotation_cls.__name__

    def test_strict_raises_instead(self, backend_name, tmp_path):
        d = _drawing(_UnanchorableDimension())
        with pytest.raises(UnboundFaceError):
            get_backend(backend_name).render(
                d, tmp_path / f'x.{backend_name}', strict=True)

    def test_strict_raises_for_an_unsupported_type(self, backend_name,
                                                   tmp_path):
        d = _drawing(_NoRendererAtAll())
        with pytest.raises(AnnotationUnsupported):
            get_backend(backend_name).render(
                d, tmp_path / f'x.{backend_name}', strict=True)

    def test_clean_drawing_records_nothing(self, backend_name, tmp_path):
        d = _drawing(_GoodAnnotation())
        backend = get_backend(backend_name)
        backend.render(d, tmp_path / f'x.{backend_name}')
        assert backend.skipped == []


def test_both_backends_skip_the_same_annotation(tmp_path):
    """The regression this file exists for.

    coffee_mug.kendraw rendered "successfully" with a dimension missing
    under SVG and failed outright under PDF, from one bad anchor.
    """
    reasons = {}
    for name in BACKENDS:
        d = _drawing(_UnanchorableDimension())
        backend = get_backend(name)
        backend.render(d, tmp_path / f'x.{name}')      # neither raises
        reasons[name] = [(s.annotation_type, s.reason) for s in backend.skipped]
    assert reasons['svg'] == reasons['pdf']
    assert len(reasons['svg']) == 1


# ── SVG leaves a marker in the file ───────────────────────────────────────────

class TestSVGPlaceholder:

    def test_placeholder_comment_is_emitted(self, tmp_path):
        d = _drawing(_UnanchorableDimension())
        out = tmp_path / 'x.svg'
        get_backend('svg').render(d, out)
        svg = out.read_text(encoding='utf-8')
        assert '<!-- skipped _UnanchorableDimension:' in svg

    def test_placeholder_is_xml_safe(self, tmp_path):
        # The reason text reaches the file, so it has to be escaped or
        # a stray < in an error message breaks the document.
        from xml.etree import ElementTree as ET

        class _AngryDimension:
            def render(self, backend, drawing):
                raise UnboundFaceError('bad <face> & "quotes" > here')

        d = _drawing(_AngryDimension())
        out = tmp_path / 'x.svg'
        get_backend('svg').render(d, out)
        ET.parse(out)      # raises on malformed XML

    def test_no_placeholder_when_nothing_is_skipped(self, tmp_path):
        d = _drawing(_GoodAnnotation())
        out = tmp_path / 'x.svg'
        get_backend('svg').render(d, out)
        assert '<!-- skipped ' not in out.read_text(encoding='utf-8')


# ── Drawing.export ────────────────────────────────────────────────────────────

class TestDrawingExport:

    def test_records_skips_on_the_drawing(self, tmp_path):
        d = _drawing(_UnanchorableDimension())
        d.export(tmp_path / 'x.svg')
        assert len(d.last_export_skips) == 1
        assert d.last_export_skips[0].annotation_type == '_UnanchorableDimension'

    def test_skips_are_empty_before_any_export(self):
        assert Drawing(sheet=Sheet.B()).last_export_skips == ()

    def test_skips_are_replaced_not_accumulated(self, tmp_path):
        d = _drawing(_UnanchorableDimension())
        d.export(tmp_path / 'a.svg')
        d.export(tmp_path / 'b.svg')
        assert len(d.last_export_skips) == 1

    def test_clean_export_clears_previous_skips(self, tmp_path):
        d = _drawing(_UnanchorableDimension())
        d.export(tmp_path / 'a.svg')
        assert d.last_export_skips
        d.annotations.clear()
        d.export(tmp_path / 'b.svg')
        assert d.last_export_skips == ()

    def test_strict_propagates_and_still_records(self, tmp_path):
        # A caller that catches the strict error can still ask which
        # annotation lost.
        d = _drawing(_UnanchorableDimension())
        with pytest.raises(UnboundFaceError):
            d.export(tmp_path / 'x.svg', strict=True)
        assert len(d.last_export_skips) == 1

    def test_export_still_returns_the_path(self, tmp_path):
        d = _drawing(_GoodAnnotation())
        out = tmp_path / 'x.svg'
        assert d.export(out) == out.resolve()


# ── draw_kendraw_file result semantics ────────────────────────────────────────

class TestDrawResultSemantics:
    """The three-line contract: a skip is a warning, a warning means
    not-success, and the file is still written."""

    def _kendraw(self, tmp_path, body: str):
        path = tmp_path / 'stub.kendraw'
        path.write_text(body, encoding='utf-8')
        return path

    def _drawing_source(self, annotation_expr: str) -> str:
        return (
            'from kenforma.drawing.document import Drawing\n'
            'from kenforma.drawing.sheet import Sheet\n'
            'import tests.test_drawing_export_skips as m\n'
            'd = Drawing(sheet=Sheet.B())\n'
            f'd.annotations.append(m.{annotation_expr})\n'
        )

    def test_skip_makes_the_run_unsuccessful(self, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file
        path = self._kendraw(
            tmp_path, self._drawing_source('_UnanchorableDimension()'))
        result = draw_kendraw_file(path, out=tmp_path / 'x.svg')
        assert result.success is False

    def test_skip_appears_in_warnings_not_errors(self, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file
        path = self._kendraw(
            tmp_path, self._drawing_source('_UnanchorableDimension()'))
        result = draw_kendraw_file(path, out=tmp_path / 'x.svg')
        assert result.errors == []
        assert len(result.warnings) == 1
        assert SKIP_LOG_PREFIX in result.warnings[0]
        assert '_UnanchorableDimension' in result.warnings[0]

    def test_output_is_still_written_on_a_skip(self, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file
        out = tmp_path / 'x.svg'
        path = self._kendraw(
            tmp_path, self._drawing_source('_UnanchorableDimension()'))
        result = draw_kendraw_file(path, out=out)
        assert result.output_path == out.resolve()
        assert out.is_file()

    def test_clean_drawing_is_successful_with_no_warnings(self, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file
        path = self._kendraw(
            tmp_path, self._drawing_source('_GoodAnnotation()'))
        result = draw_kendraw_file(path, out=tmp_path / 'x.svg')
        assert result.success is True
        assert result.warnings == []

    def test_strict_turns_the_skip_into_an_error(self, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file
        path = self._kendraw(
            tmp_path, self._drawing_source('_UnanchorableDimension()'))
        result = draw_kendraw_file(path, out=tmp_path / 'x.svg', strict=True)
        assert result.success is False
        assert result.errors and 'UnboundFaceError' in result.errors[0]


# ── The PDF file shows the loss: STATUS.md §4 item 5, closed ─────────────────
#
# The first half of that item — "drops any annotation with no render_pdf and
# logs nothing at all" — was closed first. `PDFBackend.render_annotation`
# raises `AnnotationUnsupported`, `Backend.render` records and logs it, and
# every test in `TestSkipParity` above passes for both backends.
#
# The half left after that was the one the parity tests cannot reach, because
# they all assert against the backend object rather than against the file.
# `SVGBackend` overrode `note_skipped_annotation` and wrote a comment;
# `PDFBackend` did not override it at all, so the base-class no-op ran and the
# PDF was written exactly as if nothing had been skipped. The person holding
# the sheet could not tell that a dimension was missing — which is the whole
# argument the SVG placeholder was added for: logging can be reconfigured out
# from under a caller, the file on disk cannot.
#
# QA raised it here as an xfail(strict=True) with the fix assigned to the
# drawings seat (seat 3), asserting only the consequence — a PDF that lost an
# annotation must not be byte-identical to one that lost nothing — and leaving
# the choice of marker to that seat.
#
# It landed in `kenforma/drawing/backend/pdf.py`: `note_skipped_annotation`
# collects the skips, `finalize` stamps a boxed "INCOMPLETE — N ANNOTATIONS NOT
# DRAWN" notice on the sheet and writes the full skip strings into the PDF's
# `/Keywords`. Two channels, as in SVG, plus a visible one because a PDF is the
# artefact that gets printed. The xfail and the characterisation test that
# pinned the old behaviour are gone with it; what the notice *contains* is
# tested in `tests/test_drawing_backend_pdf.py::TestTheSkipNotice`, and the
# consequence stays asserted below, next to its SVG twin.


def _normalised_pdf(path) -> bytes:
    """PDF bytes with the two fields that change on every write removed.

    `/ID` is a per-write random pair and the creation date is a
    timestamp; everything else reportlab emits is deterministic for a
    deterministic drawing. Without this the comparison below would be
    true for the wrong reason.
    """
    import re as _re
    raw = Path(path).read_bytes()
    raw = _re.sub(rb'/ID\s*\[.*?\]', b'/ID[]', raw, flags=_re.DOTALL)
    raw = _re.sub(rb'\(D:\d+[^)]*\)', b'(D:0)', raw)
    return raw


class TestTheOutputFileShowsTheLoss:
    """Not "was the skip recorded" — "can the reader of the file tell"."""

    def _render(self, backend_name, tmp_path, tag, *annotations):
        d = _drawing(*annotations)
        out = tmp_path / f'{tag}.{backend_name}'
        get_backend(backend_name).render(d, out)
        return out

    def test_svg_that_lost_an_annotation_differs_from_a_clean_one(
            self, tmp_path):
        """The control. This is what the PDF backend should also do."""
        lost = self._render('svg', tmp_path, 'lost', _UnanchorableDimension())
        kept = self._render('svg', tmp_path, 'kept', _GoodAnnotation())
        assert lost.read_bytes() != kept.read_bytes()

    def test_pdf_that_lost_an_annotation_differs_from_a_clean_one(
            self, tmp_path):
        lost = self._render('pdf', tmp_path, 'lost', _UnanchorableDimension())
        kept = self._render('pdf', tmp_path, 'kept', _GoodAnnotation())
        assert _normalised_pdf(lost) != _normalised_pdf(kept)

    def test_the_skip_really_did_happen_in_that_pdf(self, tmp_path):
        """Guards the test above from passing for a trivial reason.

        If the annotation stopped being skipped, the comparison above
        would still hold — two different annotations produce two
        different PDFs — and would read as "the marker works" when
        nothing had been marked. This pins the premise: the skip is on
        the backend, in the log and in the result, and the file now
        says so too.
        """
        d = _drawing(_UnanchorableDimension())
        backend = get_backend('pdf')
        backend.render(d, tmp_path / 'x.pdf')
        assert [s.annotation_type for s in backend.skipped] == \
               ['_UnanchorableDimension']

    def test_a_clean_pdf_carries_no_notice(self, tmp_path):
        """The other half of the marker's contract.

        A marker that appears on every render is not a marker. This is
        also what lets every golden-file test over a complete drawing
        stand unchanged: with nothing skipped, the bytes are what they
        were before the notice existed.
        """
        one = self._render('pdf', tmp_path, 'one', _GoodAnnotation())
        two = self._render('pdf', tmp_path, 'two', _GoodAnnotation())
        assert _normalised_pdf(one) == _normalised_pdf(two)
        assert b'INCOMPLETE' not in Path(one).read_bytes()
