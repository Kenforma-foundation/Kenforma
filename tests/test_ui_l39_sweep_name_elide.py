"""
tests/test_ui_l39_sweep_name_elide.py
=====================================
A long start, end or spine name no longer widens Edit sweep.

The three name rows were word-wrapped QLabels, but a typed name with no
spaces cannot wrap: its size hint set the form width, so an 80-character
start name opened Edit sweep 482 px wider at 13 px (718 px at 14 pt) and
a 120-character one at 1521 px at 14 pt, past a 1280 px screen. A typed
name now goes through ``kenforma.ui.elided_name.fit_name_label`` (#4085):
one line, cut in the middle, the full name in a plain-text tooltip. The
"(… stays put)" notes and short names are unchanged. Offscreen.

=====  ==============================================  ==========================
id     mutant                                          killed by
=====  ==============================================  ==========================
E1     no fit on any row (= #4100 tip)                 ``test_long_*_narrow``
E2     start row not fitted                            ``test_long_*_narrow[start]``
E3     end row not fitted                              ``test_long_*_narrow[end]``
E4     spine row not fitted                            ``test_long_*_narrow[spine]``
E5     stay-put notes fitted too (cut when narrow)     ``test_stay_put_*_narrow*``
=====  ==============================================  ==========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont, QTextDocument               # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.sweep_dialog import SweepDialog            # noqa: E402

LONG = 'Section<b>&_' + 'N' * 120 + '_tail'
SCREEN = 1280
ROWS = ('start', 'end', 'spine')


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=['13px', '14pt'])
def font(request, qapp):
    before = QFont(qapp.font())
    f = QFont(before)
    if request.param == '14pt':
        f.setPointSize(14)
    else:
        f.setPixelSize(13)
    qapp.setFont(f)
    yield request.param
    qapp.setFont(before)


@pytest.fixture
def opened(qapp):
    made = []

    def _open(**names):
        dlg = SweepDialog(unit='mm', length=5.0, **names)
        made.append(dlg)
        dlg.show()
        qapp.processEvents()
        return dlg

    yield _open
    for dlg in made:
        dlg.close()
        dlg.deleteLater()
    qapp.processEvents()


def _plain(html_or_text: str) -> str:
    doc = QTextDocument()
    doc.setHtml(html_or_text)
    return doc.toPlainText()


def _kw(row, name):
    key = {'start': 'sketch_start', 'end': 'sketch_end', 'spine': 'spine'}[row]
    return {key: name}


@pytest.mark.parametrize('row', ROWS)
def test_long_name_keeps_the_dialog_narrow(opened, font, row):
    short = opened(**_kw(row, 'Sk1'))
    wide = opened(**_kw(row, LONG))
    label = getattr(wide, '_' + row)
    assert wide.width() == short.width()
    assert wide.height() == short.height()
    assert wide.width() < SCREEN
    assert '\u2026' in label.text()
    assert label.text().startswith('Section')
    assert label.text().endswith('_tail')
    assert label.fontMetrics().horizontalAdvance(label.text()) <= (
        label.contentsRect().width())
    assert _plain(label.toolTip()) == LONG


def test_short_names_are_shown_whole(opened, font):
    dlg = opened(sketch_start='Part<b>1&', sketch_end='End2',
                 spine='<u>elbow</u>')
    assert [dlg._start.text(), dlg._end.text(), dlg._spine.text()] == [
        'Part<b>1&', 'End2', '<u>elbow</u>']
    assert [dlg._start.toolTip(), dlg._end.toolTip(),
            dlg._spine.toolTip()] == ['', '', '']


def test_stay_put_notes_still_wrap(opened, font):
    dlg = opened()
    for row in ROWS:
        label = getattr(dlg, '_' + row)
        assert label.text() == f'({row} stays put)'
        assert label.wordWrap()
        assert label.toolTip() == ''


def test_stay_put_notes_wrap_whole_in_a_narrow_dialog(opened, font, qapp):
    dlg = opened()
    dlg.resize(60, dlg.height())
    qapp.processEvents()
    for row in ROWS:
        label = getattr(dlg, '_' + row)
        assert label.text() == f'({row} stays put)'
        assert '\u2026' not in label.text()
        words = max(label.fontMetrics().horizontalAdvance(w)
                    for w in label.text().split())
        assert label.width() >= words
