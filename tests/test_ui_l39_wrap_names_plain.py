"""
tests/test_ui_l39_wrap_names_plain.py
=====================================
L39 #48: Wrap shows a typed sketch or face name with ``<`` or ``&`` as typed
(Sk<b>&1), instead of reading <b> as a tag. Offscreen; literal pins only
(no grab, no pixels).
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QTextDocument                        # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.wrap_dialog import WrapDialog                    # noqa: E402

SKETCH = 'Sk<b>&1'
FACE = 'Pad<A>&B.top'
MARKUP_NAMES = ('Sk<b>&1', '<b>Bold</b>', 'x &amp; y', 'a < b', 'Pad<A>&B.top')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def opened(qapp):
    made = []

    def _open(**kwargs):
        dlg = WrapDialog(**kwargs)
        dlg.show()
        QApplication.processEvents()
        made.append(dlg)
        return dlg

    yield _open
    for dlg in made:
        dlg.close()
        dlg.deleteLater()
    QApplication.processEvents()


def _shown(text: str, fmt=Qt.TextFormat.AutoText) -> str:
    if not text:
        return text
    if fmt == Qt.TextFormat.PlainText:
        return text
    if fmt == Qt.TextFormat.RichText or (
            fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text)):
        doc = QTextDocument()
        doc.setHtml(text)
        return doc.toPlainText()
    return text


@pytest.mark.parametrize('typed', MARKUP_NAMES)
def test_sketch_name_label_is_plain_text(opened, typed):
    dlg = opened(sketch_name=typed)
    if typed == SKETCH:
        assert Qt.mightBeRichText(typed)
    assert dlg._sketch.textFormat() == Qt.TextFormat.PlainText
    assert dlg._sketch.text() == typed
    assert _shown(dlg._sketch.text(), dlg._sketch.textFormat()) == typed


def test_plain_sketch_name_reads_the_same(opened):
    dlg = opened(sketch_name='profile')
    assert dlg._sketch.textFormat() == Qt.TextFormat.PlainText
    assert dlg._sketch.text() == 'profile'
    assert _shown(dlg._sketch.text(), dlg._sketch.textFormat()) == 'profile'


@pytest.mark.parametrize('typed', MARKUP_NAMES)
def test_face_name_label_is_plain_text(opened, typed):
    dlg = opened(sketch_name=SKETCH, face=typed)
    if typed == FACE:
        assert Qt.mightBeRichText(typed)
    assert dlg._face.textFormat() == Qt.TextFormat.PlainText
    assert dlg._face.text() == typed
    assert _shown(dlg._face.text(), dlg._face.textFormat()) == typed
