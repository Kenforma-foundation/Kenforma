"""
tests/test_ui_l39_statusbar_plain_text.py
=========================================
L39 #60: the status-bar message shows a typed name with < or & as
typed. ``KenformaStatusBar._msg_label`` was a default AutoText QLabel,
so Qt.mightBeRichText() read "Added configuration Pad<A>&B." as rich
text and drew "Added configuration Pad&B." (UXC frame
r452_tip_statusbar_PadltAgtampB.png). The label is now PlainText.

Metric pins, no grab: the label's sizeHint width equals a PlainText
QLabel's with the same text, style and font; a rich-text render (tags
dropped) is narrower.
Offscreen, no main window, no OCC.

Mutant table:

=====  =====================================  ==================================
id     mutant                                 pin
=====  =====================================  ==================================
P1     no setTextFormat (main)                every test
P2     RichText instead of PlainText          every test
P3     PlainText on the DOF label only        every test
=====  =====================================  ==================================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel              # noqa: E402

from kenforma.ui.statusbar import KenformaStatusBar           # noqa: E402

TYPED = ['Added configuration Pad<A>&B.', 'Renamed <b>Sk1</b> to Sk2.']


@pytest.fixture
def bar():
    _app = QApplication.instance() or QApplication([])
    widget = KenformaStatusBar()
    yield widget
    widget.deleteLater()


def _shows_literally(label, text):
    assert label.text() == text
    assert label.textFormat() == Qt.TextFormat.PlainText
    # Same text, style and font on a PlainText QLabel: rich text drops
    # <A> / <b>, so its size hint is narrower than the literal one.
    ref = QLabel(text)
    ref.setTextFormat(Qt.TextFormat.PlainText)
    ref.setStyleSheet(label.styleSheet())
    ref.setFont(label.font())
    assert label.sizeHint().width() == ref.sizeHint().width(), (
        label.sizeHint(), ref.sizeHint())


@pytest.mark.parametrize('text', TYPED)
def test_show_message_draws_the_typed_name(bar, text):
    bar.show_message(text)
    _shows_literally(bar._msg_label, text)


@pytest.mark.parametrize('text', TYPED)
def test_show_message_error_draws_the_typed_name(bar, text):
    bar.show_message(text, error=True)
    _shows_literally(bar._msg_label, f'✗ {text}')


@pytest.mark.parametrize('text', TYPED)
def test_run_warning_draws_the_typed_name(bar, text):
    result = SimpleNamespace(errors=[], warnings=[text], run_time=0,
                             sketch_results=[], classification=None)
    bar.update_from_result(result)
    _shows_literally(bar._msg_label, f'⚠ {text}')


def test_plain_message_is_unchanged(bar):
    bar.show_message('OK')
    _shows_literally(bar._msg_label, 'OK')
