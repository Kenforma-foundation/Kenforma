"""
tests/test_drawing_preview.py
=============================
Widget-tier tests for the drawing preview panel.

Qt6 required, so the file carries the ``display`` marker and the
``require_qt()`` guard. No test renders a real drawing: results are
built by hand with genuine SVG markup, so the panel's own behaviour is
what is under test rather than the drawing pipeline's. The controller
is covered without Qt in ``tests/test_drawing_preview_controller.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt, require_qt

# Guards the submodules, not just the PyQt6 package. See tests/_qt.py.
require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.drawing_preview import DrawingPreviewPanel  # noqa: E402
from kenforma.ui.drawing_preview_controller import (         # noqa: E402
    SKIP_PREFIX, DrawingRenderResult, split_warnings,
)

pytestmark = pytest.mark.display

SVG_BODY = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" '
    'viewBox="0 0 400 200">'
    '<rect x="10" y="10" width="380" height="180" fill="none" stroke="black"/>'
    '</svg>'
)

SKIP_ONE = f'{SKIP_PREFIX} — LinearDimension: face Boss1.side_0 is unbound'
SKIP_TWO = f'{SKIP_PREFIX} — DiametralDimension: circle has no radius'


def make_result(*, ok=True, skips=(), error='', svg=SVG_BODY, path=None):
    parsed, _ = split_warnings(skips)
    if not ok:
        return DrawingRenderResult(ok=False, error=error or 'it did not render',
                                   skips=parsed)
    return DrawingRenderResult(ok=True, svg_text=svg, skips=parsed, path=path)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = DrawingPreviewPanel()
    p.resize(600, 400)
    yield p
    p.deleteLater()


DRAWING = Path('drawings/bracket.kendraw')


def _showing_canvas(panel) -> bool:
    """Which of the two pages the panel chose.

    ``isVisible()`` is False for every child of a window that was never
    shown, so it cannot answer this in a headless test; ``isHidden()``
    reads the explicit flag the panel itself set.
    """
    return not panel._view.isHidden() and panel._message.isHidden()


def _showing_message(panel) -> bool:
    return not panel._message.isHidden() and panel._view.isHidden()


# ── Empty state ───────────────────────────────────────────────────────────────

class TestEmptyState:

    def test_a_fresh_panel_invites_a_run(self, panel):
        assert 'F5' in panel._message.text()
        assert panel.result is None

    def test_the_controls_are_disabled(self, panel):
        assert not panel._fit_btn.isEnabled()
        assert not panel._one_to_one_btn.isEnabled()

    def test_the_canvas_is_hidden(self, panel):
        assert _showing_message(panel)

    def test_qt_svg_is_available_in_the_standard_wheel(self, panel):
        """PyQt6.QtSvgWidgets ships with PyQt6; no extra dependency was
        added. If this ever fails on a runner, the panel degrades to a
        message rather than breaking the app."""
        assert panel.svg_available


# ── Showing a sheet ───────────────────────────────────────────────────────────

class TestShowingASheet:

    def test_a_clean_render_shows_the_canvas(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert _showing_canvas(panel)

    def test_the_sheet_lands_in_the_scene(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert len(panel._scene.items()) == 1
        assert panel._scene.sceneRect().width() > 0

    def test_the_header_names_the_drawing_and_says_complete(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert 'bracket.kendraw' in panel._header.text()
        assert 'complete' in panel._header.text()

    def test_the_controls_enable(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert panel._fit_btn.isEnabled()
        assert panel._one_to_one_btn.isEnabled()

    def test_it_announces_itself_on_the_status_channel(self, panel):
        messages = []
        panel.status_message.connect(messages.append)
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert messages and 'bracket.kendraw' in messages[0]

    def test_a_second_render_replaces_the_first(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert len(panel._scene.items()) == 1

    def test_it_reads_from_disk_when_no_markup_was_carried(self, panel, tmp_path):
        """export/preview may hand back a path without the text."""
        f = tmp_path / 'sheet.svg'
        f.write_text(SVG_BODY, encoding='utf-8')
        panel.show_result(DrawingRenderResult(ok=True, path=f),
                          kendraw_path=DRAWING)
        assert _showing_canvas(panel)


# ── Skips are never silent ────────────────────────────────────────────────────

class TestSkipsAreVisible:

    def test_the_header_states_the_count(self, panel):
        panel.show_result(make_result(skips=[SKIP_ONE, SKIP_TWO]),
                          kendraw_path=DRAWING)
        assert '2 annotations skipped' in panel._header.text()

    def test_one_skip_is_singular(self, panel):
        panel.show_result(make_result(skips=[SKIP_ONE]), kendraw_path=DRAWING)
        assert '1 annotation skipped' in panel._header.text()

    def test_an_incomplete_sheet_is_still_shown(self, panel):
        """The drawing rendered; a dimension is missing from it. Hiding
        the sheet would help nobody."""
        panel.show_result(make_result(skips=[SKIP_ONE]), kendraw_path=DRAWING)
        assert _showing_canvas(panel)
        assert len(panel._scene.items()) == 1

    def test_the_header_changes_colour_when_incomplete(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        clean = panel._header.styleSheet()
        panel.show_result(make_result(skips=[SKIP_ONE]), kendraw_path=DRAWING)
        assert panel._header.styleSheet() != clean

    def test_a_complete_sheet_does_not_claim_skips(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        assert 'skipped' not in panel._header.text()


# ── Failures ──────────────────────────────────────────────────────────────────

class TestFailure:

    def test_a_failed_render_shows_its_message(self, panel):
        panel.show_result(make_result(ok=False, error='needs OCC'),
                          kendraw_path=DRAWING)
        assert _showing_message(panel)
        assert 'needs OCC' in panel._message.text()

    def test_a_failed_render_says_so_in_the_header(self, panel):
        panel.show_result(make_result(ok=False), kendraw_path=DRAWING)
        assert 'did not render' in panel._header.text()

    def test_a_failed_render_disables_the_controls(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.show_result(make_result(ok=False), kendraw_path=DRAWING)
        assert not panel._fit_btn.isEnabled()

    def test_invalid_svg_is_reported_rather_than_crashing(self, panel):
        panel.show_result(make_result(svg='this is not svg at all'),
                          kendraw_path=DRAWING)
        assert _showing_message(panel)
        assert 'not valid SVG' in panel._message.text()

    def test_a_none_result_is_handled(self, panel):
        panel.show_result(None, kendraw_path=DRAWING)
        assert _showing_message(panel)

    def test_clear_returns_to_the_empty_state(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.clear()
        assert panel.result is None
        assert _showing_message(panel)
        assert not panel._fit_btn.isEnabled()


# ── Zoom and pan ──────────────────────────────────────────────────────────────

class TestZoom:

    def test_fit_scales_the_sheet_into_the_view(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.fit_to_window()
        assert panel._view.transform().m11() > 0

    def test_one_to_one_resets_the_transform(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.fit_to_window()
        panel.reset_zoom()
        assert panel._view.transform().m11() == pytest.approx(1.0)
        assert panel._view.zoom_percent == 100

    def test_the_zoom_label_tracks_the_scale(self, panel):
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.reset_zoom()
        assert panel._zoom_label.text() == '100%'

    def test_zooming_is_a_no_op_with_nothing_loaded(self, panel):
        panel.fit_to_window()
        panel.reset_zoom()          # must not raise
        assert panel._zoom_label.text() == ''

    def test_the_view_pans_by_dragging(self, panel):
        from PyQt6.QtWidgets import QGraphicsView
        assert panel._view.dragMode() == \
            QGraphicsView.DragMode.ScrollHandDrag

    def test_the_wheel_zooms_about_the_cursor(self, panel):
        from PyQt6.QtWidgets import QGraphicsView
        assert panel._view.transformationAnchor() == \
            QGraphicsView.ViewportAnchor.AnchorUnderMouse

    def test_the_wheel_scales_the_view(self, panel):
        from PyQt6.QtCore import QPoint, QPointF, Qt
        from PyQt6.QtGui import QWheelEvent
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.reset_zoom()
        before = panel._view.transform().m11()
        event = QWheelEvent(
            QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        panel._view.wheelEvent(event)
        assert panel._view.transform().m11() > before

    def test_zoom_is_clamped(self, panel):
        """Far enough out and the sheet would be unfindable."""
        from PyQt6.QtCore import QPoint, QPointF, Qt
        from PyQt6.QtGui import QWheelEvent
        panel.show_result(make_result(), kendraw_path=DRAWING)
        panel.reset_zoom()
        for _ in range(80):
            panel._view.wheelEvent(QWheelEvent(
                QPointF(10, 10), QPointF(10, 10), QPoint(0, 0),
                QPoint(0, -120), Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                False))
        assert panel._view.transform().m11() >= 0.05


# ── Wiring above the panel ────────────────────────────────────────────────────

class TestWiring:

    def test_the_worker_exists_and_emits_a_result(self):
        from kenforma.ui.drawing_preview import _DrawingRenderWorker
        assert hasattr(_DrawingRenderWorker, 'result_ready')

    def test_the_worker_reuses_an_unchanged_drawing(self, tmp_path, qapp):
        """Round nine: the preview no longer re-executes a drawing that
        has not changed. Driven through the worker rather than the
        controller, because the worker calls render_drawing with
        defaults -- which is what picks up the shared cache -- and a
        test of the controller alone would not notice that changing.

        ``run()`` is called directly rather than started: the point is
        what it renders, not that it threads.
        """
        from kenforma.ui.drawing_preview import _DrawingRenderWorker
        from kenforma.ui.drawing_preview_controller import _CACHE

        log = tmp_path / 'executions.log'
        kendraw = tmp_path / 'sheet.kendraw'
        kendraw.write_text(
            'from pathlib import Path\n'
            'from kenforma.drawing import Drawing, Sheet\n'
            f'with Path({str(log)!r}).open("a", encoding="utf-8") as _log:\n'
            '    _log.write("ran\\n")\n'
            'd = Drawing(sheet=Sheet(297.0, 210.0))\n',
            encoding='utf-8')

        _CACHE.clear()
        try:
            seen = []
            for _ in range(2):
                worker = _DrawingRenderWorker(str(kendraw))
                worker.result_ready.connect(seen.append)
                worker.run()
            assert all(result.ok for result in seen), seen[0].error
            runs = len([line for line in
                        log.read_text(encoding='utf-8').splitlines() if line])
            assert runs == 1, f'the drawing was executed {runs} times'
        finally:
            # Shared process-wide state: leave it as it was found.
            _CACHE.clear()

    def test_the_viewport_can_host_the_preview(self, qapp):
        from kenforma.ui.viewport import KenformaViewport
        vp = KenformaViewport()
        try:
            assert vp.drawing_preview is None
            vp.show_drawing_preview(make_result(), kendraw_path=DRAWING)
            assert vp.drawing_preview is not None
            assert 'complete' in vp.drawing_preview._header.text()
        finally:
            vp.deleteLater()

    def test_the_preview_panel_survives_a_part_load(self, qapp):
        """Rebuilding it on every run would throw away the author's zoom
        and pan; the GL widget is spared the same way."""
        from kenforma.ui.viewport import KenformaViewport
        from kenforma.units import UnitSystem, inch, degree
        from kenforma.part import Part, Material
        vp = KenformaViewport()
        try:
            vp.show_drawing_preview(make_result(), kendraw_path=DRAWING)
            panel = vp.drawing_preview
            part = Part(units=UnitSystem(length=inch, angle=degree),
                        name='p', material=Material.aluminum())
            vp.load_part(part)
            assert vp.drawing_preview is panel
        finally:
            vp.deleteLater()

    def test_mainwindow_declares_the_drawing_hooks(self):
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        for name in ('_render_drawing_preview', '_on_drawing_rendered',
                     '_export_drawing'):
            assert callable(getattr(KenformaMainWindow, name, None)), name

    def test_the_export_uses_the_remembered_export_directory(self):
        import inspect
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        source = inspect.getsource(KenformaMainWindow._export_drawing)
        assert '_export_dir()' in source
        assert '_remember_export_dir' in source

    def test_the_export_reports_an_incomplete_sheet(self):
        """A file the user is about to send someone must not silently
        omit three dimensions."""
        import inspect
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        source = inspect.getsource(KenformaMainWindow._export_drawing)
        assert 'result.skips' in source
