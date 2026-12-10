"""Sketch Pattern OK in a bare ``from kenforma.units import meter`` file.

Before #4441 the sketch overlay had no SI coordinates for a bare
``import meter`` file, so Linear and Polar Sketch Pattern showed
"Select sketch entities first." with OK disabled. #4441 fixed the overlay
but nothing pinned the pattern dialogs end to end. This pins: the overlay
line has SI end points, OK is enabled for Linear and Polar, the click
writes ``0.2 * meter`` / ``360.0 * degree``, and the written file builds
copies 0.2 m apart. Captions and the seeded spacing are left to #4444.

Offscreen only; no display mark.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.product_sketch_pattern import CIRCULAR, LINEAR  # noqa: E402
from kenforma.ui.product_sketch_pattern_dialog import (  # noqa: E402
    open_sketch_pattern,
)

from ._ui_window import closing, without_gl  # noqa: E402

SOURCE = """\
from kenforma.units import meter
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * meter, 0.0 * meter, name='A')
    B = sk.point(0.01 * meter, 0.0 * meter, name='B')
    L1 = sk.line(A, B)
    return sk
"""

# --- end to end ------------------------------------------------------------

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-pattern-bare-meter.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    qapp.processEvents()


def _settle(qapp, n=6):
    for _ in range(n):
        qapp.processEvents()


def _call_line(text, func):
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip().startswith(func)]
    assert len(lines) == 1, lines
    return lines[0]


def _open(window, qapp, kind):
    window._editor.setText(SOURCE)
    window._sketch_on_standard('xy')
    _settle(qapp)
    by = {str(getattr(e, 'name', '') or ''): e
          for e in window._viewport._overlay_entities}
    window._viewport.set_selected_overlay_lines((by['L1'],))
    dialog = open_sketch_pattern(window, kind)
    assert dialog is not None
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    qapp.processEvents()


def test_bare_meter_overlay_line_is_si(window, qapp):
    window._editor.setText(SOURCE)
    window._sketch_on_standard('xy')
    _settle(qapp)
    by = {str(getattr(e, 'name', '') or ''): e
          for e in window._viewport._overlay_entities}
    assert by['L1'].start_uv == pytest.approx((0.0, 0.0))
    assert by['L1'].end_uv == pytest.approx((0.01, 0.0))


def test_linear_ok_is_enabled_and_writes_metres(window, qapp):
    dialog = _open(window, qapp, LINEAR)
    try:
        assert dialog._ok.isEnabled()
        dialog._spacing.setText('0.2')
        _settle(qapp, 4)
        assert dialog._ok.isEnabled()
        dialog._ok.click()
        _settle(qapp)
        text = window._editor.text()
        line = _call_line(text, 'linear_pattern_entities')
        assert line == ('linear_pattern_entities(sk, [L1], (1, 0), 3, '
                        '0.2 * meter)'), line
    finally:
        _close(dialog, qapp)
    built = _built_points(text)
    xs = sorted({round(p[0], 9) for p in built})
    assert xs == pytest.approx([0.0, 0.01, 0.2, 0.21, 0.4, 0.41]), xs


def test_polar_ok_is_enabled_and_writes_the_call(window, qapp):
    dialog = _open(window, qapp, CIRCULAR)
    try:
        assert dialog._ok.isEnabled()
        dialog._ok.click()
        _settle(qapp)
        line = _call_line(window._editor.text(), 'circular_pattern_entities')
        assert line == ('circular_pattern_entities(sk, [L1], sk.origin, 4, '
                        '360.0 * degree)'), line
    finally:
        _close(dialog, qapp)


def _built_points(text):
    from kenforma.units import execute_kenforma_source
    namespace = execute_kenforma_source(text)
    sk = namespace['sketch']()
    out = []
    for key in sk._points:
        point = sk._points[key]
        x = point.x
        out.append((float(x.to('meter').magnitude) if hasattr(x, 'to')
                    else float(x), 0.0))
    return out
