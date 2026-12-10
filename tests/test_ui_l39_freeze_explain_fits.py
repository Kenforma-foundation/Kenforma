"""
tests/test_ui_l39_freeze_explain_fits.py
========================================
L39 #45: Freeze Features keeps its whole explain paragraph at a large
font: the label is never shorter than its own height-for-width, and the
dialog grows (up to 768 px) instead of cutting the sentence. At the
default font the dialog still opens at 520 x 480. Offscreen; metric
pins against the label's own heightForWidth (no font name, no grab).
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.product_freeze import EXPLAIN_FREEZE        # noqa: E402
from kenforma.ui.product_freeze_dialog import (               # noqa: E402
    FreezeFeaturesDialog,
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def font_px(qapp):
    before = qapp.styleSheet()

    def _set(px: int) -> None:
        qapp.setStyleSheet('QWidget { font-size: %dpx; }' % px)

    yield _set
    qapp.setStyleSheet(before)
    QApplication.processEvents()


def _open():
    dlg = FreezeFeaturesDialog()
    dlg.show()
    QApplication.processEvents()
    return dlg


def _close(dlg) -> None:
    dlg.close()
    dlg.deleteLater()
    QApplication.processEvents()


def _explain_fits(dlg) -> tuple:
    label = dlg._explain
    assert label.text() == EXPLAIN_FREEZE
    return label.height(), label.heightForWidth(label.width())


@pytest.mark.parametrize('px', [26, 32])
def test_large_font_keeps_the_whole_explain_paragraph(font_px, px):
    font_px(px)
    dlg = _open()
    try:
        height, needed = _explain_fits(dlg)
        assert needed > 0
        assert height >= needed
        assert dlg.height() <= 768
        assert dlg.height() > 480
    finally:
        _close(dlg)


def test_wider_dialog_still_fits_the_paragraph(font_px):
    font_px(26)
    dlg = _open()
    try:
        dlg.resize(900, dlg.height())
        QApplication.processEvents()
        height, needed = _explain_fits(dlg)
        assert height >= needed
    finally:
        _close(dlg)


def test_default_font_still_opens_at_520_by_480(font_px):
    font_px(13)
    dlg = _open()
    try:
        assert (dlg.width(), dlg.height()) == (520, 480)
        height, needed = _explain_fits(dlg)
        assert height >= needed
    finally:
        _close(dlg)
