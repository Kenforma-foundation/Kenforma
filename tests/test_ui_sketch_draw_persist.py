"""
#2800 — committed sketch lines must appear on the overlay.

A viewport click finishes as ``sketchDrawn`` → ``_on_sketch_drawn``.
The file gets ``sk.line`` calls. On main those lines never show in
Sketch mode when the new ``@part.sketch`` is unused (no extrude /
revolve / cut calls it), because the overlay only paints sketches
that landed in ``part.features``. This file drives the same emit a
click uses and asserts the overlay (or the sitting model) has the
segments.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_constraint import OverlayLine        # noqa: E402

pytestmark = pytest.mark.display

BLANK = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='blank')
"""

CONSUMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

MUG = Path(__file__).resolve().parents[1] / 'examples' / 'coffee_mug.kenforma'


class RecordingOverlay:
    """The GL overlay the window talks to after a draw commit."""

    def __init__(self):
        self.frames = []
        self.committed = []
        self.selected = []

    def set_sketch_frame(self, frame, label='', feature=None):
        self.frames.append((frame, label))

    def clear_sketch_frame(self):
        self.frames.append(None)
        self.committed = []
        self.selected = []

    def set_selected_names(self, names):
        self.selected = list(names)

    def set_committed_entities(self, entities):
        self.committed = list(entities or ())

    def set_dynamic_mirror_axis(self, axis):
        return None

    def load_part(self, part):
        return None

    def update(self):
        return None


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = RecordingOverlay()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._viewport._gl_widget = StubGL()
    yield w
    closing(w, destroy=True)


def _overlay(window):
    return window._viewport._gl_widget._overlay


def _line_segments(window):
    """Segments the overlay was given to paint after a draw commit.

    ``viewport.overlay_entities`` already re-parses the file on main.
    The bug is that those entities never reach the overlay (and the
    live part never contains an unused ``@part.sketch``), so an L
    cannot be seen. Count the overlay's committed lines, then the
    sitting live sketch if the overlay was not told.
    """
    overlay = _overlay(window)
    committed = list(getattr(overlay, 'committed', ()) or ())
    lines = [item for item in committed if isinstance(item, OverlayLine)]
    if lines:
        return lines
    sketch = window._sitting_live_sketch()
    if sketch is None:
        return []
    return list((getattr(sketch, '_lines', {}) or {}).values())


def _draw_line(window, start, end):
    """The same commit a left-button release uses: session + ``sketchDrawn``."""
    session = window._viewport._draw_session
    assert session is not None
    session.press(start, (0.0, 0.0))
    session.move(end, (80.0, 60.0))
    stroke = session.release(end, (80.0, 60.0))
    assert stroke is not None and stroke.kind == 'line'
    window._viewport.sketchDrawn.emit(stroke)
    return stroke


class TestCommittedLinesReachTheOverlay:

    def test_two_line_draws_show_two_segments(self, window):
        window._editor.setText(BLANK)
        window._sketch_on_standard('xy')
        assert window._viewport.sketch_draw_mode is True
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        assert window._editor.text().count('sk.line(') == 2
        assert len(_line_segments(window)) == 2

    def test_an_unconsumed_sketch_still_shows_two_segments(self, window):
        """Coffee-mug XY: the new ``@part.sketch`` is never called."""
        window._editor.setText(MUG.read_text(encoding='utf-8'))
        window._run_now()
        window._sketch_on_standard('xy')
        assert window._viewport.sketch_draw_mode is True
        before = [
            feat.name for feat in getattr(window._last_part, 'features', ())
            if getattr(feat, 'kind', '') == 'sketch'
        ]
        _draw_line(window, (0.0, 0.0), (0.03, 0.0))
        _draw_line(window, (0.03, 0.0), (0.03, 0.02))
        text = window._editor.text()
        assert '@part.sketch(part.XY_plane)' in text
        assert text.count('sk.line(') == 2
        after = [
            feat.name for feat in getattr(window._last_part, 'features', ())
            if getattr(feat, 'kind', '') == 'sketch'
        ]
        assert after == before
        assert len(_line_segments(window)) == 2

    def test_a_consumed_sketch_also_shows_the_new_segments(self, window):
        window._editor.setText(CONSUMED)
        window._run_now()
        window._sketch_on_standard('xy')
        _draw_line(window, (0.01, 0.0), (0.03, 0.0))
        _draw_line(window, (0.03, 0.0), (0.03, 0.02))
        assert window._editor.text().count('sk.line(') == 2
        assert len(_line_segments(window)) == 2
