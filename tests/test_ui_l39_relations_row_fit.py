"""
tests/test_ui_l39_relations_row_fit.py
======================================
Relations dock rows fit the dock (UXC follow-ups on #4084).

Each Relations row is a caption (``Coincident: A1, L1``) and a Status
field (``Satisfied``). The row widget's size hint was its full caption
plus Status, and the caption could not shrink, so at the shipped 13 px
in the 260 px dock the third caption was clipped mid-name
(``Coincident: A1, L``), and at 14 pt / 26 px every row was wider than
the list: Status was cut to ``Sati`` behind a sideways scroll bar.
The caption now gives way to Status: it is cut on the right with "…",
the row's tooltip is then the full caption (plain text), and the rows
are only as wide as icon + Status need, so no scroll bar.

Offscreen. Focus rings on the dock's combos and buttons are held for
Andrew in #4014 (Lead 2 ruling on l39_101).

=====  ==============================================  =========================
id     mutant (sketch_relation_panel.py)               killed by
=====  ==============================================  =========================
F1     caption never elides (plain QLabel = tip)       ``test_rows_fit_*``
F2     caption keeps a Preferred width (full hint)      ``test_rows_fit_*``
F3     no tooltip while cut                            ``test_rows_fit_*``
F4     tooltip is the raw caption, not plain_tooltip   ``test_a_cut_caption_*``
F5     tooltip kept after the caption fits again       ``test_a_wide_dock_*``
F6     no re-elide on resize                           ``test_a_wide_dock_*``
F8     caption stays AutoText (``<b>`` paints bold)    ``test_a_tagged_caption_*``
=====  ==============================================  =========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtGui import QFont, QTextDocument               # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel           # noqa: E402

from kenforma.ui.drawing_context import plain_tooltip      # noqa: E402
from kenforma.ui.sketch_relation_panel import SketchRelationsPanel  # noqa: E402
from kenforma.ui.sketch_relations import RelationRow       # noqa: E402

ROWS = (
    RelationRow(relation_id=1, kind='parallel', title='Parallel',
                entity_names=('L1', 'L2'), lineno=3, warning=False, letter='∥'),
    RelationRow(relation_id=2, kind='horizontal', title='Horizontal',
                entity_names=('L3',), lineno=4, warning=False, letter='H'),
    RelationRow(relation_id=3, kind='coincident', title='Coincident',
                entity_names=('A1', 'L1'), lineno=5, warning=False, letter='C'),
)
#: UXC H-1: an entity whose name is HTML. AutoText would paint it bold
#: and elide against the raw tags.
TAGGED = '<b>A1&'
TAGGED_ROW = RelationRow(
    relation_id=4, kind='coincident', title='Coincident',
    entity_names=(TAGGED, 'L1'), lineno=6, warning=False, letter='C',
)
#: UXC's frames (r491) use the chrome's JetBrains Mono.
CHROME_FAMILY = 'JetBrains Mono'
#: chrome px, dock width (the shipped 260 px minimum; UXC's 14 pt frame).
SIZES = {'13px': (13, 260), '14pt': (19, 280), '26px': (26, 360)}


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def make(qapp):
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    made = []

    def build(px: int, width: int, rows=ROWS):
        f = QFont(CHROME_FAMILY)
        f.setPixelSize(px)
        qapp.setFont(f)
        panel = SketchRelationsPanel()
        panel.resize(width, 737)
        panel.set_rows(rows)
        panel.show()
        qapp.processEvents()
        made.append(panel)
        return panel

    yield build
    for panel in made:
        panel.close()
        panel.deleteLater()
    qapp.processEvents()
    qapp.setFont(before)
    qapp.setStyleSheet(before_sheet)


def _cells(panel):
    out = []
    for i in range(panel._list.count()):
        item = panel._list.item(i)
        widget = panel._list.itemWidget(item)
        caption, status = widget.findChildren(QLabel)
        out.append((item, caption, status))
    return out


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


def _check_fit(panel):
    view = panel._list.viewport()
    assert not panel._list.horizontalScrollBar().isVisible()
    cut = []
    for (item, caption, status), row in zip(_cells(panel), ROWS):
        assert status.text() == row.status
        assert status.width() >= status.fontMetrics().horizontalAdvance(status.text())
        right = status.mapTo(view, status.rect().topRight()).x()
        assert right < view.width(), (row.caption, right, view.width())
        shown = caption.text()
        assert caption.fontMetrics().horizontalAdvance(shown) <= caption.width(), shown
        tip = item.data(Qt.ItemDataRole.ToolTipRole)
        if shown == row.caption:
            assert not tip
        else:
            assert shown.endswith('…') and row.caption.startswith(shown[:-1])
            assert tip == plain_tooltip(row.caption)
            cut.append(row.caption)
        assert item.data(Qt.ItemDataRole.AccessibleTextRole) == row.caption
    return cut


@pytest.mark.parametrize('size', list(SIZES))
def test_rows_fit_the_dock_and_keep_status_whole(make, size):
    cut = _check_fit(make(*SIZES[size]))
    if size != '13px':
        # At 13 px the third caption is cut in JetBrains Mono but fits in
        # DejaVu Sans (the hardware runner's only family); the fit checks
        # above hold either way. 14 pt and 26 px cut it in every family.
        assert 'Coincident: A1, L1' in cut


def test_a_cut_caption_tooltip_is_plain_text(make):
    panel = make(*SIZES['14pt'])   # cut in DejaVu too (hardware fonts)
    item = _cells(panel)[2][0]
    tip = item.data(Qt.ItemDataRole.ToolTipRole)
    assert isinstance(tip, str), 'no tooltip on a cut caption'
    assert tip.startswith('<qt>') and 'Coincident: A1, L1' in tip


def test_a_wide_dock_shows_whole_captions_again(make, qapp):
    panel = make(19, 280)
    assert _check_fit(panel)
    panel.resize(900, 737)
    qapp.processEvents()
    assert _check_fit(panel) == []
    panel.resize(280, 737)
    qapp.processEvents()
    assert 'Coincident: A1, L1' in _check_fit(panel)


@pytest.mark.parametrize('size', list(SIZES))
def test_a_tagged_caption_shows_the_name_as_typed(make, size):
    """An entity named ``<b>A1&`` is painted as typed, not bold HTML.

    No grab: PlainText plus ``mightBeRichText`` is the same pin as the
    other l39 name-as-typed tests. Cut is required only at 14 pt / 26 px
    (DejaVu at 13 px can fit).
    """
    panel = make(*SIZES[size], rows=(TAGGED_ROW,))
    item, caption, _status = _cells(panel)[0]
    full = TAGGED_ROW.caption
    assert TAGGED in full
    assert Qt.mightBeRichText(full)
    assert _shown(full, Qt.TextFormat.AutoText) != full
    assert caption.textFormat() == Qt.TextFormat.PlainText
    shown = caption.text()
    assert _shown(shown, caption.textFormat()) == shown
    assert item.data(Qt.ItemDataRole.AccessibleTextRole) == full
    tip = item.data(Qt.ItemDataRole.ToolTipRole)
    if shown == full:
        assert not tip
    else:
        assert shown.endswith('…') and full.startswith(shown[:-1])
        assert tip == plain_tooltip(full)
        assert _shown(tip) == full
    if size != '13px':
        assert shown != full
        assert tip == plain_tooltip(full)
        assert _shown(tip) == full
