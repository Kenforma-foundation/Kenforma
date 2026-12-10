"""
tests/test_ui_l39_sweep_names_plain.py
======================================
Edit sweep shows the start, end and spine names as typed.

The Edit sweep form (``SweepDialog``) shows the stored start / end
section and spine names in three labels built by ``format_sweep_*``.
Those names come from the call's params, so a sketch named
``Part<b>1&`` reached a default AutoText ``QLabel`` and painted as
"Part1&" in bold. The length note (``Sweep needs a length in mm.``) is
format-built too and is set the same way. Offscreen, no OpenCASCADE.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
S1     no PlainText on any label (= main)          every test
S2     start left AutoText                          ``test_start_*``
S3     end left AutoText                            ``test_end_*``
S4     spine left AutoText                          ``test_spine_*``
S5     length note left AutoText                   ``test_length_note_*``
=====  ==========================================  ==========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtGui import QTextDocument                      # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.sweep_dialog import SweepDialog            # noqa: E402

START = 'Part<b>1&'
END = 'R&amp;D<i>end'
SPINE = '<u>elbow</u>'


def _painted(label) -> str:
    """What the label paints: Qt reads AutoText as rich when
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
def dialog(qapp):
    dlg = SweepDialog(unit='mm', length=None, sketch_start=START,
                      sketch_end=END, spine=SPINE)
    dlg.show()
    qapp.processEvents()
    yield dlg
    dlg.close()
    dlg.deleteLater()
    qapp.processEvents()


def test_start_name_reads_as_typed(dialog):
    assert dialog._start.text() == START
    assert _painted(dialog._start) == START


def test_end_name_reads_as_typed(dialog):
    assert dialog._end.text() == END
    assert _painted(dialog._end) == END


def test_spine_name_reads_as_typed(dialog):
    assert dialog._spine.text() == SPINE
    assert _painted(dialog._spine) == SPINE


def test_length_note_is_plain_text(dialog, qapp):
    dialog.accept()
    qapp.processEvents()
    note = dialog._note
    assert note.text() == 'Sweep needs a length in mm.'
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert _painted(note) == 'Sweep needs a length in mm.'


def test_empty_names_keep_the_stay_put_notes(qapp):
    dlg = SweepDialog(unit='mm', length=5.0)
    try:
        assert [_painted(lbl) for lbl in (dlg._start, dlg._end, dlg._spine)] == [
            '(start stays put)', '(end stays put)', '(spine stays put)']
    finally:
        dlg.deleteLater()
