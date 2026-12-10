"""
tests/test_ui_l39_cosmetic_thread_note_plain.py
===============================================
L39 #42: Cosmetic Thread… shows a typed spec with ``<`` or ``&`` as typed
in its status note and the note's tooltip. Offscreen; literal pins only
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

from kenforma.ui.product_cosmetic_thread import (             # noqa: E402
    depth_too_long_message,
    unknown_spec_message,
)
from kenforma.ui.product_cosmetic_thread_dialog import (      # noqa: E402
    CosmeticThreadDialog,
)
from tests.test_ui_product_cosmetic_thread import (           # noqa: E402
    ThreadHost,
    _teardown,
)

TYPED = 'M6<b>x1&'
MARKUP_SPECS = ('M6<b>x1&', 'M6x1<A>&B', '<b>Bold</b>', 'x &amp; y')
LITERAL_WANTS = {
    'M6<b>x1&': 'Unknown thread spec M6<b>x1&. Try M6x1 or 1/4-20.',
    'M6x1<A>&B': 'Unknown thread spec M6x1<A>&B. Try M6x1 or 1/4-20.',
    '<b>Bold</b>': 'Unknown thread spec <b>Bold</b>. Try M6x1 or 1/4-20.',
    'x &amp; y': 'Unknown thread spec x &amp; y. Try M6x1 or 1/4-20.',
}


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def dialog(qapp):
    dlg = CosmeticThreadDialog(window=ThreadHost())
    dlg.show()
    QApplication.processEvents()
    yield dlg
    _teardown(dlg)


def _shown(text: str, fmt=Qt.TextFormat.AutoText) -> str:
    """Visible text of a QLabel (or a tooltip string) under ``fmt``."""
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


def _plain(tip: str) -> str:
    return _shown(tip, Qt.TextFormat.AutoText)


def _commit(dlg, spec):
    dlg._spec.setEditText(spec)
    QApplication.processEvents()
    assert dlg.commit() is False
    QApplication.processEvents()
    return dlg._note


@pytest.mark.parametrize('typed', MARKUP_SPECS)
def test_unknown_spec_note_is_plain_text(dialog, typed):
    note = _commit(dialog, typed)
    want = unknown_spec_message(typed)
    assert want == LITERAL_WANTS[typed]
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert note.text() == want == dialog._error
    assert _shown(note.text(), note.textFormat()) == want


@pytest.mark.parametrize('typed', MARKUP_SPECS)
def test_unknown_spec_tooltip_shows_the_typed_spec(dialog, typed):
    note = _commit(dialog, typed)
    want = unknown_spec_message(typed)
    assert _plain(note.toolTip()) == want


def test_note_without_markup_keeps_its_literal_tooltip(dialog):
    note = _commit(dialog, 'M6x9z')
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert note.text() == unknown_spec_message('M6x9z')
    assert note.toolTip() == note.text()


def test_depth_too_long_note_shows_the_face_name(dialog):
    want = depth_too_long_message(8, 'mm', 'Hole<A>&B')
    assert want == (
        'Depth must be at most 8 mm (the length of Hole<A>&B), '
        'or empty for Through.'
    )
    dialog.set_status(want)
    QApplication.processEvents()
    note = dialog._note
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert note.text() == want
    assert _shown(note.text(), note.textFormat()) == want
    assert _plain(note.toolTip()) == want
