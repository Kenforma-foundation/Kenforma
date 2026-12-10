"""Painted first-ink pin for an elided status line (#4393 UI FU, l39_386).

#4393 pins ``text_draw_rect()`` and ``displayed_text()``, not where
``paintEvent`` actually draws. A paint that elides in
``contentsRect()`` (the r0 bug: QLabel's automatic indent skipped) left
those helpers intact and every pin green. This file renders the real
label on a live main window and compares the first painted column of
an elided ``✗`` line with a whole ``✗`` line: same glyph, so the same
first ink when both start at QLabel's indent.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QImage  # noqa: E402

from .test_ui_l39_statusbar_long_message_elides import (  # noqa: E402,F401
    VERY_LONG,
    _settle,
    _show,
    qapp,
    window,
)

#: Colour distance (sum of |dR|+|dG|+|dB|) that counts as ink.
INK_DELTA = 120


def _first_ink_x(label):
    """First painted column of the label, in logical pixels, or None.

    ``QWidget.render`` runs the label's own ``paintEvent`` (with its
    stylesheet background) into an image at the label's device pixel
    ratio, so the column is where the paint actually put ink.
    """
    ratio = label.devicePixelRatioF() or 1.0
    image = QImage(round(label.width() * ratio),
                   round(label.height() * ratio),
                   QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(ratio)
    image.fill(label.palette().window().color())
    label.render(image)
    background = image.pixelColor(image.width() - 1, 0)
    for x in range(image.width()):
        for y in range(image.height()):
            colour = image.pixelColor(x, y)
            delta = (abs(colour.red() - background.red())
                     + abs(colour.green() - background.green())
                     + abs(colour.blue() - background.blue()))
            if delta > INK_DELTA:
                return x / ratio
    return None


@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_elided_line_paints_where_a_whole_line_does(window, qapp, spec):
    bar, label = _show(window, qapp, spec, 900, VERY_LONG)
    assert label.is_elided(), spec
    elided = _first_ink_x(label)
    bar.show_message('Short', error=True)
    _settle(qapp)
    assert not label.is_elided(), spec
    whole = _first_ink_x(label)
    assert elided is not None and whole is not None, spec
    assert elided == whole, (spec, elided, whole)
    # The ink sits inside QLabel's indent, not at the contents edge.
    assert elided >= label.text_draw_rect().left(), (spec, elided)
