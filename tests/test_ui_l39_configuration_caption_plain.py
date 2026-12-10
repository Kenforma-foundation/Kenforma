"""
tests/test_ui_l39_configuration_caption_plain.py
================================================
L39 #39: the Configurations dock refusal caption shows a quoted
configuration name with ``<`` or ``&`` as typed, on the caption and on
its tooltip. Offscreen; literal pins only (no grab, no pixels).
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

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_EXISTS,
)
from kenforma.ui.configuration_panel import ConfigurationPanel  # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

TYPED = 'Thin<B>&C'
MARKUP_NAMES = ('Thin<B>&C', '<b>Bold</b>', 'x &amp; y')
DELETE_LABEL = 'Delete'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    p.resize(400, 360)
    yield p
    p.close()
    p.deleteLater()
    QApplication.processEvents()


def _part(*names):
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='caption_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    for name in names:
        part.add_configuration(name)
    return part


def _refuse_add(panel, typed):
    panel.show()
    QApplication.processEvents()
    panel.begin_add()
    panel._name_edit.setText(typed)
    assert panel.commit_add() is False
    QApplication.processEvents()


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


def _tooltip_plain(tip: str) -> str:
    return _shown(tip, Qt.TextFormat.AutoText)


@pytest.mark.parametrize('typed', MARKUP_NAMES)
def test_duplicate_caption_is_plain_text_with_the_typed_name(panel, typed):
    panel.load(_part(typed))
    _refuse_add(panel, typed)
    want = CONFIGURATION_EXISTS.format(name=typed)
    if typed == TYPED:
        assert want == "Configuration 'Thin<B>&C' already exists."
    elif typed == '<b>Bold</b>':
        assert want == "Configuration '<b>Bold</b>' already exists."
    elif typed == 'x &amp; y':
        assert want == "Configuration 'x &amp; y' already exists."
    assert panel._caption.textFormat() == Qt.TextFormat.PlainText
    assert panel._caption_full == want
    assert panel._caption.text() == want
    assert _shown(panel._caption.text(), panel._caption.textFormat()) == want


@pytest.mark.parametrize('typed', MARKUP_NAMES)
def test_duplicate_caption_tooltip_shows_the_typed_name(panel, typed):
    panel.load(_part(typed))
    _refuse_add(panel, typed)
    want = CONFIGURATION_EXISTS.format(name=typed)
    assert _tooltip_plain(panel._caption.toolTip()) == want


def test_caption_without_markup_keeps_its_literal_tooltip(panel):
    panel.load(_part())
    _refuse_add(panel, '   ')
    assert panel._caption.textFormat() == Qt.TextFormat.PlainText
    assert panel._caption.text() == CONFIGURATION_EMPTY_NAME
    assert panel._caption.toolTip() == CONFIGURATION_EMPTY_NAME


@pytest.mark.parametrize('typed', MARKUP_NAMES)
def test_rename_caption_shows_the_typed_name(panel, typed):
    panel.load(_part(typed, 'Other'))
    panel.show()
    QApplication.processEvents()
    panel.begin_rename('Other')
    panel._name_edit.setText(typed)
    assert panel.commit_rename() is False
    QApplication.processEvents()
    want = CONFIGURATION_EXISTS.format(name=typed)
    assert panel._caption.textFormat() == Qt.TextFormat.PlainText
    assert panel._caption.text() == want
    assert _shown(panel._caption.text(), panel._caption.textFormat()) == want
    assert _tooltip_plain(panel._caption.toolTip()) == want


@pytest.mark.parametrize('typed', MARKUP_NAMES)
def test_delete_disabled_tooltip_shows_the_typed_name(panel, typed):
    part = _part(typed)
    part.activate_configuration(typed)
    panel.load(part)
    panel.show()
    QApplication.processEvents()
    item = panel.row_item(typed)
    menu = panel.live_context_menu(item)
    by_text = {act.text(): act for act in menu.actions()}
    want = CONFIGURATION_ACTIVE_LOCKED.format(name=typed)
    if typed == TYPED:
        assert want == (
            "Cannot remove the active configuration 'Thin<B>&C'; "
            'activate another first.'
        )
    elif typed == '<b>Bold</b>':
        assert want == (
            "Cannot remove the active configuration '<b>Bold</b>'; "
            'activate another first.'
        )
    elif typed == 'x &amp; y':
        assert want == (
            "Cannot remove the active configuration 'x &amp; y'; "
            'activate another first.'
        )
    assert by_text[DELETE_LABEL].isEnabled() is False
    assert _tooltip_plain(by_text[DELETE_LABEL].toolTip()) == want
