"""
tests/test_ui_l39_properties_error_plain.py
===========================================
L39 #41: Part Properties… shows a typed property name with ``<`` or ``&``
as typed in its red error line.
Offscreen; literal pins only (no grab, no pixels).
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

from kenforma.runner import KenformaRunner                   # noqa: E402
from kenforma.ui.product_properties import RENAME_REFUSED    # noqa: E402
from kenforma.ui.product_properties_dialog import (           # noqa: E402
    ProductPropertiesDialog,
)

TYPED = 'Wid<b>th&x'

_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
part.set_prop('Tilt', 45.0 * degree)
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def dialog(qapp):
    result = KenformaRunner().run_source(_SOURCE)
    assert result.success and result.part is not None
    dlg = ProductPropertiesDialog(target=result.part, source=_SOURCE)
    dlg.show()
    QApplication.processEvents()
    yield dlg
    dlg._ask_discard = lambda: True
    dlg.close()
    dlg.deleteLater()
    QApplication.processEvents()



FIX = 'Edit Value, Type, or Units on the existing row.'


def _full(old: str, new: str) -> str:
    return f'{RENAME_REFUSED.format(old=old, new=new)} {FIX}'


def _painted(label):
    text, fmt = label.text(), label.textFormat()
    if fmt == Qt.TextFormat.RichText or (
            fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text)):
        doc = QTextDocument()
        doc.setHtml(text)
        return doc.toPlainText()
    return text


def _plain_tip(tip: str) -> str:
    if not Qt.mightBeRichText(tip):
        return tip
    doc = QTextDocument()
    doc.setHtml(tip)
    return doc.toPlainText()


def _rename_first_row(dlg, name):
    dlg.set_cell(0, 0, name)
    QApplication.processEvents()
    assert dlg.cell_text(0, 0) == name
    return dlg._error_label


def test_error_line_is_plain_text_with_the_typed_name(dialog):
    label = _rename_first_row(dialog, TYPED)
    want = _full('Width', TYPED)
    assert want == (
        "Renaming 'Width' to 'Wid<b>th&x' is out of scope. "
        "Change the value, not the name. " + FIX)
    assert label.textFormat() == Qt.TextFormat.PlainText
    assert label.text() == want == dialog._error
    assert _painted(label) == want


def test_error_line_clears_when_the_name_is_restored(dialog):
    label = _rename_first_row(dialog, TYPED)
    assert label.isVisible()
    _rename_first_row(dialog, 'Width')
    assert label.isHidden()


def test_refusal_without_markup_reads_the_same(dialog):
    label = _rename_first_row(dialog, 'Length')
    want = _full('Width', 'Length')
    assert label.textFormat() == Qt.TextFormat.PlainText
    assert label.text() == want == dialog._error
    assert _painted(label) == want


@pytest.mark.parametrize('name', ['Wid<b>th&x', '<b>Bold</b>', 'x &amp; y'])
def test_error_cell_tooltip_shows_the_typed_name(dialog, name):
    _rename_first_row(dialog, name)
    want = _full('Width', name)
    widget = dialog._grid.cellWidget(*dialog._cell_error)
    item = dialog._grid.item(*dialog._cell_error)
    tip = widget.toolTip() if widget is not None else item.toolTip()
    assert _plain_tip(tip) == want
