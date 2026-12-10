"""
tests/test_ui_l39_error_panel_header_oneline.py
===============================================
The error panel header title stays one line and keeps a trailing locator.

Two #4347 follow-ups:

* UI r800_ MEDIUM: since the 70 / 60 character pre-cuts went, a headline
  with a line break past character 60 / 70 reached the one-line title
  whole and painted two cramped lines. The title now joins the lines
  with one space; the expanded body keeps the original text.
* UXC r809_ MEDIUM (pre-existing since #4118): when a quoted Sketch /
  Feature name fits, the rest was elided on the right, so ``at line 42``
  vanished at a 400 px panel. The rest is now elided in its middle.

Offscreen; no display marker, no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
O0     main (no join, ElideRight after the name)   every pin below
O1     line breaks kept                            ``test_a_line_break_*``
O2     ElideRight after the name                   ``test_the_locator_*``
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

# UXC r809_'s 102-character warning: the name fits at 400 px, the tail
# locator ``line 42`` used to be cut on the right.
NAMED = ("Sketch 'HolePattern': the dimension on L2 is over-constrained, "
         "so the feature cannot update at line 42")
# A break past character 70 (warning) and 60 (error), as UI r800_ probed.
BROKEN = ('At 2:1 the front and top views run past the left border by 2.7 '
          'mm and the\nsection view is off the sheet. Move them, or use 1:1.')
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


def _joined(text: str) -> str:
    return ' '.join(text.replace('\n', ' ').split())


@pytest.mark.parametrize('show', ['warning', 'error'])
def test_a_line_break_in_the_headline_is_one_space(panel, qapp, show):
    assert BROKEN.index('\n') > 70
    if show == 'warning':
        panel.show_warning([BROKEN])
        full = f'1 warning  ·  {_joined(BROKEN)}'
    else:
        panel.show_error(BROKEN, TB)
        full = f'Error  ·  line 12  ·  {_joined(BROKEN)}'
    qapp.processEvents()
    title = panel._title
    assert title.full_text() == full
    assert '\n' not in title.full_text()
    assert title.toolTip() == plain_tooltip(full)
    assert title.elided_text() == full
    # One text line tall, like a title without a break.
    assert title.sizeHint().height() <= title.fontMetrics().height() + 2


def test_a_line_break_keeps_the_body_text(panel, qapp):
    panel.show_warning([BROKEN])
    qapp.processEvents()
    assert 'mm and the' in panel._body.toPlainText()
    assert 'section view is off the sheet' in panel._body.toPlainText()


def test_a_title_without_a_break_is_unchanged(panel, qapp):
    text = 'a  title   with runs  of spaces '
    panel._title.set_full_text(text)
    assert panel._title.full_text() == text


@pytest.mark.parametrize('show', ['warning', 'error'])
def test_the_locator_after_a_quoted_name_survives_at_400_px(
        panel, qapp, show):
    if show == 'warning':
        panel.show_warning([NAMED])
    else:
        panel.show_error(NAMED, TB)
    panel.resize(400, 300)
    qapp.processEvents()
    title = panel._title
    shown = title.elided_text()
    assert shown != title.full_text()
    assert shown.count('…') == 1
    # The error header spends more width on 'Error  ·  line 12  ·  ', so
    # the name gives way to the whole locator (#4352 UXC r821_).
    if show == 'warning':
        assert "Sketch 'HolePattern': " in shown
    assert shown.endswith(' line 42')
    assert (title.fontMetrics().horizontalAdvance(shown)
            <= title.contentsRect().width())


def test_the_locator_comes_back_when_the_panel_widens(panel, qapp):
    panel.show_warning([NAMED])
    panel.resize(400, 300)
    qapp.processEvents()
    panel.resize(1400, 300)
    qapp.processEvents()
    title = panel._title
    assert title.elided_text() == title.full_text()
    assert title.full_text() == f'1 warning  ·  {NAMED}'
