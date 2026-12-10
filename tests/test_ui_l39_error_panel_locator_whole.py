"""
tests/test_ui_l39_error_panel_locator_whole.py
==============================================
The error panel title keeps a trailing ``line N`` whole, and a lone line
break no longer grows the title.

Two #4352 UXC r821_ follow-ups:

* MEDIUM: ElideMiddle could cut inside the locator, so at 14pt / 400 px
  the title read ``Feature 'Pad': t…2``. The locator is now reserved:
  name (if it fits beside it), mid-elided middle, then `` line 42``.
* LOW: a lone trailing ``\\n`` was not joined and grew sizeHint to 31 /
  45 / 61 px; a leading ``\\n`` collapsed the ``  ·  `` chrome. The
  warning message and the error headline are now stripped at compose.

Offscreen; no display marker, no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
E0     main                                        every pin below
E1     locator not reserved (main elide)           ``test_the_locator_*``
E2     no re-measure after the join                ``test_never_wider_*``
E3     warning message not stripped at compose     ``test_a_lone_*``
E4     error headline not stripped at compose      ``test_a_leading_*``
E5     name always dropped                         ``test_the_name_stays_*``
=====  ==========================================  ==========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                    # noqa: E402
from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui.error_panel import ErrorPanel                 # noqa: E402

PAD = ("Feature 'Pad': the dimension on L2 is over-constrained, so the "
       "feature cannot update at line 42")
NAMED = ("Sketch 'HolePattern': the dimension on L2 is over-constrained, "
         "so the feature cannot update at line 42")
PLAIN = ("The dimension on L2 is over-constrained, so the feature cannot "
         "update at line 42")
TB = ('Traceback (most recent call last):\n'
      '  File "part.py", line 12, in <module>\n')
PX = (13, 19, 23, 26)
WIDTHS = range(250, 1400, 23)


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


def _show(panel, qapp, show, msg, px):
    if show == 'warning':
        panel.show_warning([msg])
    else:
        panel.show_error(msg, TB)
    title = panel._title
    title.setStyleSheet(title.styleSheet() + f' font-size: {px}px;')
    qapp.processEvents()
    return title


def _sweep(panel, qapp, title):
    for w in WIDTHS:
        panel.resize(w, 300)
        qapp.processEvents()
        avail = title.contentsRect().width()
        yield w, avail, title.elided_text(), title.fontMetrics()


@pytest.mark.parametrize('px', PX)
@pytest.mark.parametrize('show', ['warning', 'error'])
@pytest.mark.parametrize('msg', [PAD, NAMED, PLAIN],
                         ids=['pad', 'named', 'plain'])
def test_the_locator_is_never_cut(panel, qapp, show, msg, px):
    title = _show(panel, qapp, show, msg, px)
    for w, avail, shown, fm in _sweep(panel, qapp, title):
        if shown == title.full_text():
            continue
        if fm.horizontalAdvance('… line 42') <= avail:
            assert shown.endswith(' line 42'), (px, w, shown)


@pytest.mark.parametrize('px', PX)
@pytest.mark.parametrize('show', ['warning', 'error'])
def test_never_wider_than_the_title(panel, qapp, show, px):
    title = _show(panel, qapp, show, PAD, px)
    for w, avail, shown, fm in _sweep(panel, qapp, title):
        assert fm.horizontalAdvance(shown) <= avail, (px, w, shown)


def test_the_uxc_case_reads_line_42(panel, qapp):
    # UXC r821_: 14pt (~19 px) at a 400 px panel showed 'Feature 'Pad': t…2'.
    title = _show(panel, qapp, 'warning', PAD, 19)
    panel.resize(400, 300)
    qapp.processEvents()
    shown = title.elided_text()
    assert shown.endswith(' line 42'), shown
    assert '…' in shown


def test_the_name_stays_when_it_fits_beside_the_locator(panel, qapp):
    title = _show(panel, qapp, 'warning', NAMED, 13)
    panel.resize(560, 300)
    qapp.processEvents()
    shown = title.elided_text()
    assert "Sketch 'HolePattern': " in shown, shown
    assert shown.endswith(' line 42'), shown


def test_a_title_without_a_locator_is_unchanged(panel, qapp):
    msg = "Feature 'Pad': the dimension on L2 is over-constrained " * 2
    title = _show(panel, qapp, 'warning', msg.strip(), 13)
    panel.resize(400, 300)
    qapp.processEvents()
    fm = title.fontMetrics()
    full = title.full_text()
    keep_end = full.index("'Pad': ") + len("'Pad': ")
    keep = full[:keep_end]
    expect = keep + fm.elidedText(
        full[keep_end:], Qt.TextElideMode.ElideMiddle,
        max(0, title.contentsRect().width() - fm.horizontalAdvance(keep)))
    assert title.elided_text() == expect


@pytest.mark.parametrize('px', PX)
def test_a_lone_trailing_newline_is_one_line(panel, qapp, px):
    title = _show(panel, qapp, 'warning', 'Looks good.\n', px)
    assert title.full_text() == '1 warning  ·  Looks good.'
    assert title.sizeHint().height() < 2 * title.fontMetrics().height()


@pytest.mark.parametrize('show', ['warning', 'error'])
def test_a_leading_newline_keeps_the_dot_spacing(panel, qapp, show):
    title = _show(panel, qapp, show, '\nLooks good.', 13)
    assert title.full_text().endswith('  ·  Looks good.'), title.full_text()
    assert '\n' not in title.full_text()
