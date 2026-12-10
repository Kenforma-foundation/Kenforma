"""
tests/test_drawing_view_skips.py
=================================
A view that will not project costs the view, not the drawing.

``Backend.render`` has guarded ``render_annotation`` since Andrew's
export-skip decision: an anchor that will not resolve loses its
annotation, the sheet still renders, and the loss is recorded rather
than silent. ``render_view`` sat outside that guard, so one
unprojectable view killed the whole render in all four backends — the
same asymmetry between two failure paths that the decision removed for
annotations, one layer up. The drawings seat's handoff notes flagged it
every round from D4 and nobody owned it.

What the guard deliberately does **not** cover
----------------------------------------------
- **A missing pythonocc.** ``HLRUnavailableError`` is a fact about the
  machine, not about the drawing. Skipping it would turn "you have no
  OCC" into "here is a blank sheet", which is the silent loss this
  module keeps being written against.
- **``render_title_block``.** Nothing there fails for a reason that is a
  fact about the drawing rather than a defect, so a guard would only
  hide one.

And ``strict`` is what keeps the leniency honest: ``export`` defaults to
``strict=False`` and shows you what rendered, ``release`` defaults to
``strict=True``, so a sheet that lost a view can be looked at and cannot
be released.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.backend import get_backend
from kenforma.drawing.view._hidden_line import HLRError, HLRUnavailableError
from kenforma.drawing.view.orthographic import UnboundFaceError


class _RefusingView:
    """A view whose projection fails, with the failure of your choice.

    Hand-rolled rather than an ``OrthographicView`` subclass: the point
    is what ``Backend.render`` does when ``render_view`` raises, and a
    real view would need a part and an OCC stack to get there.
    """

    pos = (100.0, 100.0)
    scale = 1.0
    effective_scale = 1.0
    projection = 'front'

    def __init__(self, error):
        self._error = error
        self.was_asked = False

    def hidden_line_data(self):
        self.was_asked = True
        if self._error is not None:
            raise self._error
        from kenforma.drawing.view._hidden_line import HiddenLineData
        return HiddenLineData()          # projected nothing, and said so


def _drawing(*views) -> Drawing:
    d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
        title='Test Sheet', drawing_number='T-001'))
    d.views.extend(views)
    return d


BACKENDS = ['svg', 'pdf', 'latex', 'dxf', 'dxf2013', 'kf1dwg']


@pytest.mark.parametrize('backend_name', BACKENDS)
class TestAViewThatWillNotProject:
    """Every backend, because the whole complaint was that they differed."""

    def test_the_sheet_still_renders(self, backend_name, tmp_path):
        drawing = _drawing(_RefusingView(HLRError('bad shape')))
        out = tmp_path / f'sheet.{backend_name}'

        get_backend(backend_name).render(drawing, out)

        assert out.exists() and out.stat().st_size > 0

    def test_the_loss_is_recorded(self, backend_name, tmp_path):
        drawing = _drawing(_RefusingView(HLRError('bad shape')))
        backend = get_backend(backend_name)

        backend.render(drawing, tmp_path / f'sheet.{backend_name}')

        assert len(backend.skipped) == 1
        assert backend.skipped[0].annotation_type == '_RefusingView'
        assert 'bad shape' in backend.skipped[0].reason

    def test_strict_re_raises(self, backend_name, tmp_path):
        drawing = _drawing(_RefusingView(HLRError('bad shape')))

        with pytest.raises(HLRError):
            get_backend(backend_name).render(
                drawing, tmp_path / f'sheet.{backend_name}', strict=True)

    def test_strict_still_records_before_it_raises(self, backend_name,
                                                   tmp_path):
        """So a caller that catches the strict error can still say which
        view lost — the same promise the annotation guard makes."""
        drawing = _drawing(_RefusingView(HLRError('bad shape')))
        backend = get_backend(backend_name)

        with pytest.raises(HLRError):
            backend.render(drawing, tmp_path / f'sheet.{backend_name}',
                           strict=True)

        assert len(backend.skipped) == 1

    def test_a_view_that_projected_nothing_is_skipped_too(self, backend_name,
                                                          tmp_path):
        drawing = _drawing(_RefusingView(UnboundFaceError('no geometry')))
        backend = get_backend(backend_name)

        backend.render(drawing, tmp_path / f'sheet.{backend_name}')

        assert len(backend.skipped) == 1

    def test_a_missing_occ_is_not_a_skip(self, backend_name, tmp_path):
        """The one that must stay a hard error. A blank sheet is not the
        right answer to an uninstalled dependency."""
        drawing = _drawing(_RefusingView(HLRUnavailableError('no pythonocc')))

        with pytest.raises(HLRUnavailableError):
            get_backend(backend_name).render(
                drawing, tmp_path / f'sheet.{backend_name}')

    def test_one_bad_view_does_not_cost_a_good_one(self, backend_name,
                                                   tmp_path):
        """The point of the change. Before it, the first view's failure
        meant the second was never reached — which is what
        ``was_asked`` records, without depending on any backend's
        output syntax."""
        bad = _RefusingView(HLRError('bad shape'))
        good = _RefusingView(None)
        backend = get_backend(backend_name)

        backend.render(_drawing(bad, good),
                       tmp_path / f'sheet.{backend_name}')

        assert good.was_asked, 'the second view was never rendered'
        assert len(backend.skipped) == 1
        assert backend.skipped[0].annotation is bad


class TestTheGuardsDifferOnPurpose:
    """The view set is deliberately shorter than the annotation set."""

    def test_a_missing_occ_is_excluded(self):
        from kenforma.drawing.backend._backend_base import (
            _view_skippable_exceptions,
        )

        assert not issubclass(HLRUnavailableError,
                              _view_skippable_exceptions())

    def test_hlr_failure_is_included(self):
        from kenforma.drawing.backend._backend_base import (
            _view_skippable_exceptions,
        )

        assert issubclass(HLRError, _view_skippable_exceptions())

    def test_the_two_hlr_errors_are_siblings(self):
        """Which is why catching one cannot catch the other. If they ever
        become parent and child, the exclusion above stops working and
        this says so first."""
        assert not issubclass(HLRUnavailableError, HLRError)
        assert not issubclass(HLRError, HLRUnavailableError)

    def test_an_unimplemented_renderer_is_not_a_skip(self):
        """A backend with no render_view has a defect, not a drawing with
        a difficult view. NotImplementedError is in the *annotation* set
        for the opposite reason: an annotation type a backend cannot draw
        is a real, expected case."""
        from kenforma.drawing.backend._backend_base import (
            _skippable_exceptions, _view_skippable_exceptions,
        )

        assert issubclass(NotImplementedError, _skippable_exceptions())
        assert not issubclass(NotImplementedError,
                              _view_skippable_exceptions())


class TestTheResultSaysSo:
    """A skipped view must reach ``DrawResult.success`` the same way a
    skipped annotation does — otherwise the sweep would call a sheet
    that lost its geometry a success."""

    def test_export_records_the_skip_on_the_drawing(self, tmp_path):
        drawing = _drawing(_RefusingView(HLRError('bad shape')))

        drawing.export(tmp_path / 'sheet.svg')

        assert len(drawing.last_export_skips) == 1

    def test_release_refuses_a_sheet_that_lost_a_view(self, tmp_path):
        """``release`` is strict by default, so the leniency above can
        never reach a released drawing."""
        drawing = _drawing(_RefusingView(HLRError('bad shape')))
        drawing.revise('A', 'Initial release')

        with pytest.raises(HLRError):
            drawing.release(tmp_path / 'sheet.tex')
