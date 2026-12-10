"""
tests/test_ui_l39_error_panel_title_plain.py
============================================
The error panel's one-line title shows a quoted name as typed.

The collapsed header (``ErrorPanel._title``) quotes the first warning,
or the last error line, and those quote typed sketch and feature names:
the runner writes ``Sketch 'S<b>1&amp;': Polyline 'o' starts and ends at
the same point …``. The title was a default AutoText ``QLabel``, so that
header painted "Sketch 'S1&'" with the rest in bold. The body (a plain
text edit) was already right. Offscreen; one case runs a real sketch.

=====  ===========================================  =========================
id     mutant                                       killed by
=====  ===========================================  =========================
T1     title left AutoText (= main)                 every ``*_as_typed`` test
T2     title RichText                               every ``*_as_typed`` test
=====  ===========================================  =========================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtGui import QTextDocument                      # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.error_panel import ErrorPanel             # noqa: E402

NAME = 'S<b>1&amp;'
WARN = f"Sketch '{NAME}': Polyline 'o' starts and ends at the same point."
ERR = f"Feature '{NAME}' has no profile."

SOURCE = f'''from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry
units = UnitSystem('mm', 'degree')
part = Part(name='p', units=units, material=Material.aluminum(),
            registry=ColorRegistry())
Z = 0.0 * mm
W = 10.0 * mm
@part.sketch(part.XY_plane, name={NAME!r})
def s(sk):
    sk.polyline([(Z, Z), (W, Z), (W, W), (Z, W), (Z, Z)], name='o')
    return sk
Boss = part.extrude(s, depth=W, name='Boss')
'''


def _painted(label) -> str:
    """What the label paints: AutoText is rich when
    ``Qt.mightBeRichText`` says so, RichText always, PlainText never."""
    text = label.text()
    fmt = label.textFormat()
    rich = fmt == Qt.TextFormat.RichText or (
        fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text))
    doc = QTextDocument()
    if rich:
        doc.setHtml(text)
    else:
        doc.setPlainText(text)
    return doc.toPlainText()


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ErrorPanel()
    p.show()
    qapp.processEvents()
    yield p
    p.close()
    p.deleteLater()
    qapp.processEvents()


def test_warning_title_reads_as_typed(panel):
    panel.show_warning([WARN, 'second'])
    title = panel._title
    assert title.text() == f'2 warnings  ·  {WARN}'
    assert _painted(title) == title.text()


def test_error_title_reads_as_typed(panel):
    panel.show_result(SimpleNamespace(
        success=False, warnings=[], exception='',
        errors=['Run stopped.', ERR]))
    title = panel._title
    assert title.text() == f'Error  ·  {ERR}'
    assert _painted(title) == title.text()


def test_a_real_sketch_warning_title_reads_as_typed(panel):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner(solve_sketches=False, verbose=False).run_source(
        SOURCE, 'l39_error_panel_title.kenforma')
    assert result.success, result.errors
    assert result.warnings[0].startswith(f"Sketch '{NAME}': ")
    panel.show_result(result)
    title = panel._title
    assert f"Sketch '{NAME}': " in title.text()
    assert _painted(title) == title.text()


def test_plain_titles_are_unchanged(panel):
    panel.show_warning(['Polyline o is open.'])
    assert panel._title.text() == '1 warning  ·  Polyline o is open.'
    panel.show_error('boom')
    assert panel._title.text() == 'Error'
    panel.clear()
    panel.mark_stale()
    assert panel._title.text() == 'stale'
