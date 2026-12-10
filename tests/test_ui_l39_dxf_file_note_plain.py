"""
tests/test_ui_l39_dxf_file_note_plain.py
========================================
L39 #44: Import DXF… names a typed file with ``<`` or ``&`` as typed in
its file note ("DXF file <v2>&.dxf could not be found."). Offscreen;
literal pins only (no grab, no pixels).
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

from kenforma.ui.dxf_import_dialog import DxfImportDialog    # noqa: E402
from kenforma.ui.dxf_import_source import (                  # noqa: E402
    malformed_file_sentence,
    missing_file_sentence,
    used_by_feature_sentence,
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def dialog(qapp):
    dlg = DxfImportDialog(sketches=('profile',))
    dlg.show()
    QApplication.processEvents()
    yield dlg
    dlg.close()
    dlg.deleteLater()
    QApplication.processEvents()




def _painted(label):
    text, fmt = label.text(), label.textFormat()
    if fmt == Qt.TextFormat.RichText or (
            fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text)):
        doc = QTextDocument()
        doc.setHtml(text)
        return doc.toPlainText()
    return text


def test_missing_file_note_is_plain_text_with_the_typed_name(dialog, tmp_path):
    path = str(tmp_path / '<v2>&.dxf')
    dialog._path.setText(path)
    QApplication.processEvents()
    want = missing_file_sentence(path)
    assert want == 'DXF file <v2>&.dxf could not be found.'
    assert dialog._file_unit.textFormat() == Qt.TextFormat.PlainText
    assert dialog._file_unit.text() == want
    assert _painted(dialog._file_unit) == want


def test_malformed_file_note_is_plain_text_with_the_typed_name(dialog, tmp_path):
    bad = tmp_path / 'R&D <b>.dxf'
    bad.write_text('not a dxf\n', encoding='utf-8')
    dialog._path.setText(str(bad))
    QApplication.processEvents()
    want = malformed_file_sentence(str(bad))
    assert want == 'DXF file R&D <b>.dxf is malformed.'
    assert dialog._file_unit.textFormat() == Qt.TextFormat.PlainText
    assert dialog._file_unit.text() == want
    assert _painted(dialog._file_unit) == want


def test_empty_path_clears_the_note(dialog):
    dialog._path.setText('')
    QApplication.processEvents()
    assert dialog._file_unit.text() == ''


@pytest.mark.parametrize('name', ['Pad<A>&B', '<b>Bold</b>', 'x &amp; y'])
def test_used_warning_shows_the_typed_sketch_name(dialog, name):
    want = used_by_feature_sentence(name)
    dialog.set_used_warning(want)
    QApplication.processEvents()
    assert want == f"Sketch '{name}' is used by a feature. Importing adds geometry to that profile."
    assert dialog._used.textFormat() == Qt.TextFormat.PlainText
    assert dialog._used.text() == want
    assert _painted(dialog._used) == want
