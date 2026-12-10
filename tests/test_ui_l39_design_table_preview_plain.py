"""
tests/test_ui_l39_design_table_preview_plain.py
===============================================
The Design table dialog's preview shows typed variant names as typed.

The preview QLabel shows the diff ("Affected variants ...") or a
validation sentence such as "Validation: Configuration 'Pad<A>&B'
already exists." It was in the default AutoText format, so a one-line
sentence with ``<A>`` in a typed name was read as rich text and shown
as "... 'Pad&B' already exists." The preview is now plain text; the
sentences, the diff and the validation rule are unchanged.

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
P1     preview left AutoText (main)                    ``test_validation_sentence_shows_the_name``
P2     preview set to RichText                         both shown-text pins
P3     preview MarkdownText                            ``test_preview_is_plain_text``
P4     error label left AutoText (main)                ``test_error_line_shows_the_name[*]``
P5     error label RichText                            ``test_error_line_shows_the_name[*]``
=====  ==============================================  ==============================================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtGui import QTextDocument                         # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.design_table_dialog import DesignTableDialog  # noqa: E402

NAME = 'Pad<A>&B'


def _shown(label) -> str:
    """The text the label paints."""
    fmt = label.textFormat()
    text = label.text()
    if fmt == Qt.TextFormat.RichText or (
            fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text)):
        doc = QTextDocument()
        doc.setHtml(text)
        return doc.toPlainText()
    return text


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def dlg(qapp):
    d = DesignTableDialog(target=None)
    yield d
    d._ask_discard = lambda: True
    d.close()
    d.deleteLater()
    QApplication.processEvents()


def test_validation_sentence_shows_the_name(dlg):
    dlg._on_add_variant()
    for row in range(dlg._grid.rowCount()):
        dlg._grid.item(row, 0).setText(NAME)
    QApplication.processEvents()
    want = "Validation: Configuration 'Pad<A>&B' already exists."
    assert dlg.preview_text() == want
    assert _shown(dlg._preview) == want


def test_diff_shows_the_name(dlg):
    dlg._grid.item(0, 0).setText(NAME)
    QApplication.processEvents()
    want = 'Affected variants\n  Pad<A>&B (new)\nActive: None → Pad<A>&B'
    assert dlg.preview_text() == want
    assert _shown(dlg._preview) == want


def test_preview_is_plain_text(dlg):
    assert dlg._preview.textFormat() == Qt.TextFormat.PlainText


@pytest.mark.parametrize('name', [NAME, '<b>Bold</b>', 'x &amp; y'])
def test_error_line_shows_the_name(dlg, name):
    """The red error line under the preview quotes the same typed names."""
    dlg._grid.item(0, 0).setText(name)
    assert dlg.add_variant(name) is False
    want = f'Configuration {name!r} already exists.'
    assert dlg._error_label.text() == want
    assert _shown(dlg._error_label) == want


def test_duplicate_column_error_shows_the_header(dlg):
    header = '<b>Pad</b>.depth'
    assert dlg.add_column(header) is True
    assert dlg.add_column(header) is False
    want = "Design table has duplicate column '<b>Pad</b>.depth'."
    assert dlg._error_label.text() == want
    assert _shown(dlg._error_label) == want
