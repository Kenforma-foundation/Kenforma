"""
tests/test_ui_l39_error_panel_header_whole.py
=============================================
The error panel header title carries the whole first warning or error
headline; the title elides it to the width it really has (#4118).

Before, the warning was cut at 70 characters and the error headline at
60 whatever the panel width, so at 1400 px the fit warning's remedy was
cut inside "Move" although the line needs 679 of 1114 px (UXC LOW on
#4338 and #4342 r779_, flagged twice). Offscreen; no display marker, no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
W0     main (70 / 60 character cuts)               every whole-text pin
W1     70-character warning cut back               ``test_a_long_warning_*``
W2     60-character error cut back                 ``test_a_long_error_*``
=====  ==========================================  ==========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui.error_panel import ErrorPanel                 # noqa: E402
from kenforma.ui.tooltip_text import plain_tooltip             # noqa: E402

# The #4342 fit warning UXC r779_ measured: 89 characters.
FIT = ('At 2:1 the front and top views run past the left border by 2.7 mm. '
       'Move them, or use 1:1.')
ERR = ('the sketch profile is open at two points, so the extrude has no '
       'face to sweep along')
TB = ('Traceback (most recent call last):\n'
      '  File "part.py", line 12, in <module>\n')


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ErrorPanel()
    p.resize(1400, 300)
    p.show()
    qapp.processEvents()
    yield p
    p.close()
    p.deleteLater()
    qapp.processEvents()


def _fits(title, text) -> bool:
    return (title.fontMetrics().horizontalAdvance(text)
            <= title.contentsRect().width())


def test_a_long_warning_keeps_every_word_in_the_title(panel, qapp):
    assert len(FIT) == 89
    panel.show_warning([FIT])
    qapp.processEvents()
    title = panel._title
    full = f'1 warning  ·  {FIT}'
    assert title.full_text() == full
    assert title.toolTip() == plain_tooltip(full)
    assert _fits(title, full)
    assert title.elided_text() == full


def test_the_count_and_the_first_warning_are_whole(panel, qapp):
    panel.show_warning([FIT, 'the parts list has no rows'])
    qapp.processEvents()
    assert panel._title.full_text() == f'2 warnings  ·  {FIT}'


def test_a_long_error_headline_keeps_every_word(panel, qapp):
    assert len(ERR) > 60
    panel.show_error(ERR, TB)
    qapp.processEvents()
    title = panel._title
    full = f'Error  ·  line 12  ·  {ERR}'
    assert title.full_text() == full
    assert title.toolTip() == plain_tooltip(full)
    assert _fits(title, full)
    assert title.elided_text() == full


@pytest.mark.parametrize('show', ['warning', 'error'])
def test_a_narrow_panel_still_elides_to_its_width(panel, qapp, show):
    if show == 'warning':
        panel.show_warning([FIT])
    else:
        panel.show_error(ERR, TB)
    panel.resize(400, 300)
    qapp.processEvents()
    title = panel._title
    shown = title.elided_text()
    assert shown != title.full_text()
    assert '…' in shown
    assert (title.fontMetrics().horizontalAdvance(shown)
            <= title.contentsRect().width())
