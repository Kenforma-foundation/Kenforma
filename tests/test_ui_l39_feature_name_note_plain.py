"""
tests/test_ui_l39_feature_name_note_plain.py
============================================
The Name row's inline note shows a quoted feature name as typed.

``FeatureNameField`` (Place hole / fillet / chamfer / draft / shell /
thicken / boundary / delete face) shows the duplicate-name sentence
"A feature named 'Pad<A>&B' already exists in this part." in a QLabel.
The label was in the default AutoText format, so Qt read ``<A>`` as a
tag and showed "A feature named 'Pad&B' ...". The note is now plain
text; the sentence and the OK-button rule are unchanged.

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
F1     note left AutoText (main)                       ``test_duplicate_note_shows_the_name``
F2     note set to RichText                            ``test_duplicate_note_shows_the_name``
F3     note set to MarkdownText                        ``test_note_is_plain_text``,
                                                       ``test_markup_names_show_as_typed``
F4     sentence html-escaped into the plain note       ``test_markup_names_show_as_typed``
F5     Revolve status note left AutoText (main)        ``test_revolve_status_note_shows_the_name``
F6     Revolve status tooltip not escaped (main)       ``test_revolve_status_note_shows_the_name``
=====  ==============================================  ==============================================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtGui import QTextDocument                         # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QFormLayout,
)

from kenforma.ui.feature_name_field import FeatureNameField   # noqa: E402

NAME = 'Pad<A>&B'
SENTENCE = "A feature named 'Pad<A>&B' already exists in this part."
MARKUP = ['<b>Bold</b>', 'x &amp; y', 'a < b', 'L1<br>L2',
          '<a href="x">lnk</a>']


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
def field(qapp):
    dlg = QDialog()
    form = QFormLayout(dlg)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel)
    f = FeatureNameField(dlg, form, buttons, [NAME, 'Fillet1'])
    yield f, buttons
    dlg.deleteLater()
    QApplication.processEvents()


def test_duplicate_note_shows_the_name(field):
    f, _ = field
    f.edit.setText(NAME)
    assert f.note.text() == SENTENCE
    assert _shown(f.note) == SENTENCE


@pytest.mark.parametrize('name', MARKUP)
def test_markup_names_show_as_typed(qapp, name):
    dlg = QDialog()
    form = QFormLayout(dlg)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
    f = FeatureNameField(dlg, form, buttons, [name])
    f.edit.setText(name)
    want = f"A feature named {name!r} already exists in this part."
    assert f.note.text() == want
    assert _shown(f.note) == want
    dlg.deleteLater()


def test_blank_note_sentence(field):
    f, _ = field
    f.edit.setText('   ')
    assert f.note.text() == 'A feature name cannot be empty.'
    assert _shown(f.note) == 'A feature name cannot be empty.'


def test_revolve_status_note_shows_the_name(qapp):
    # The Revolve dialog repeats the Name note's sentence in its own
    # status line and tooltip; both must show the name as typed.
    from kenforma.ui.product_revolve_dialog import RevolveCreateDialog

    dlg = RevolveCreateDialog(taken_names=[NAME])
    dlg._name.edit.setText(NAME)
    assert dlg._note.text() == SENTENCE
    assert _shown(dlg._note) == SENTENCE
    tip = QTextDocument()
    tip.setHtml(dlg._note.toolTip())
    assert tip.toPlainText() == SENTENCE
    dlg.deleteLater()


def test_note_is_plain_text(field):
    f, _ = field
    assert f.note.textFormat() == Qt.TextFormat.PlainText


def test_ok_rule_unchanged(field):
    f, buttons = field
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    f.edit.setText(NAME)
    assert not ok.isEnabled()
    f.edit.setText('Pad<A>&C')
    assert ok.isEnabled()
    assert f.note.text() == ''
