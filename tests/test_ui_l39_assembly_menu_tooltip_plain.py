"""l39_87: Assembly tree context-menu tooltips show a typed name as typed.

UXC-4047 M1. The row tooltips quote the instance name (``Move {label} with
the triad``, ``Show {label} see-through…``) or its source path (the Open
row). The raw string went to ``QAction.setToolTip``, so a name like
``Part<b>1&`` lost its ``<b>`` and painted bold. AssemblyView now passes a
rich-looking tooltip through ``plain_tooltip``; plain sentences are left
alone. The Open row text keeps its literal ``&`` (#4054 ``menu_text``).

Pins drive the real ``AssemblyView._on_context_menu`` with ``QMenu.exec``
patched, and read the painted text through ``QTextDocument``.

=====  ==============================================  =========================
id     mutant                                          killed by
=====  ==============================================  =========================
U1     raw ``entry.tooltip`` (the tip)                 ``test_name_tooltips_*``
U3     every tooltip wrapped, plain ones too           ``test_plain_tooltip_*``
U4     view doubles ``&`` in the label again           ``test_open_row_*``
U5     Open tooltip left raw                           ``test_open_tooltip_*``
=====  ==============================================  =========================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt('PyQt6.QtWidgets')

from kenforma.assembly import PartInstance  # noqa: E402

NAME = 'Part<b>1&'


def _painted(tip):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QTextDocument
    doc = QTextDocument()
    if Qt.mightBeRichText(tip):
        doc.setHtml(tip)
    else:
        doc.setPlainText(tip)
    return doc.toPlainText()


def _menu_rows(monkeypatch, inst):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    from kenforma.ui.assembly_view import AssemblyView
    from kenforma.ui.menu_walk import menu_label

    view = AssemblyView()
    monkeypatch.setattr(view, 'instance_at', lambda pos: inst)
    rows = {}

    def fake_exec(menu, *args, **kwargs):
        for a in menu.actions():
            if not a.isSeparator():
                rows[menu_label(a)] = (a.text(), a.toolTip())
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    try:
        view._on_context_menu(QPoint(1, 1))
    finally:
        view.deleteLater()
    return rows


@pytest.fixture
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def source(tmp_path):
    p = tmp_path / 'bracket.kenforma'
    p.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    return p


@pytest.mark.parametrize('row,painted', [
    ('Move', f'Move {NAME} with the triad'),
    ('Transparent',
     f'Show {NAME} see-through so you can inspect what it encloses'),
])
def test_name_tooltips_paint_the_name_as_typed(qapp, monkeypatch, source,
                                               row, painted):
    inst = PartInstance(name=NAME, source_path=source, part=None, units=None)
    rows = _menu_rows(monkeypatch, inst)
    assert _painted(rows[row][1]) == painted


def test_open_tooltip_paints_a_missing_path_as_typed(qapp, monkeypatch,
                                                     tmp_path):
    missing = tmp_path / f'{NAME}.kenforma'
    inst = PartInstance(name='', source_path=missing, part=None, units=None)
    rows = _menu_rows(monkeypatch, inst)
    open_row = next(k for k in rows if k.startswith('Open '))
    assert _painted(rows[open_row][1]) == (
        f'{missing} is missing — it may have been moved or deleted.')


def test_open_row_text_keeps_a_literal_ampersand(qapp, monkeypatch, source):
    from PyQt6.QtGui import QKeySequence
    inst = PartInstance(name=NAME, source_path=source, part=None, units=None)
    rows = _menu_rows(monkeypatch, inst)
    text, _ = rows[f'Open {NAME}']
    assert text == 'Open Part<b>1&&'
    assert QKeySequence.mnemonic(text).isEmpty()


def test_plain_tooltip_sentence_is_left_alone(qapp, monkeypatch, source):
    inst = PartInstance(name='bracket_1', source_path=source,
                        part=None, units=None)
    rows = _menu_rows(monkeypatch, inst)
    assert rows['Move'][1] == 'Move bracket_1 with the triad'
    assert rows['Hide'][1] == rows['Hide'][1].strip()
    assert '<qt>' not in rows['Hide'][1]
