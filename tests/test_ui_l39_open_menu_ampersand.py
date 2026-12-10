"""
tests/test_ui_l39_open_menu_ampersand.py
========================================
The Assembly tree's "Open <instance>" menu row shows an ``&`` in the
instance name as typed.

``assembly_actions.context_menu_entries`` builds the row as
``f'Open {label}'`` and ``AssemblyView`` passes it straight to
``QMenu.addAction``. QMenu reads a single ``&`` as a mnemonic marker,
so an instance named "R&D bracket" showed as "Open RD bracket" (D
underlined, Alt+D bound). ``menu_text`` doubles the ``&`` in the name
only; the wording and every other row are unchanged.

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
A1     Open row uses the bare name (main)              ``test_open_row_*``
A2     menu_text strips & instead of doubling it       ``test_menu_text_doubles_ampersands``
A3     whole label doubled, then doubled again          ``test_plain_name_is_unchanged`` / literal pins
A4     AssemblyView escapes the label a second time    ``test_assembly_menu_shows_the_name_and_opens``
A7     Open row disabled                               ``test_assembly_menu_shows_the_name_and_opens``
A5     only the first ``&`` doubled                     ``test_menu_text_doubles_ampersands``,
                                                       ``test_assembly_menu_shows_the_name_and_opens``
=====  ==============================================  ==============================================
"""

from __future__ import annotations

import pytest

from kenforma.assembly import PartInstance
from kenforma.ui.assembly_actions import (
    ACTION_OPEN, context_menu_entries, menu_text,
)


def _open_row(instance):
    return next(e for e in context_menu_entries(instance)
                if e.key == ACTION_OPEN)


@pytest.fixture
def source(tmp_path):
    p = tmp_path / 'bracket.kenforma'
    p.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    return p


def test_menu_text_doubles_ampersands():
    assert menu_text('R&D') == 'R&&D'
    assert menu_text('A&&B') == 'A&&&&B'
    assert menu_text('plain') == 'plain'


def test_open_row_keeps_an_ampersand_in_the_name(source):
    inst = PartInstance(name='R&D bracket', source_path=source,
                        part=None, units=None)
    assert _open_row(inst).label == 'Open R&&D bracket'


def test_open_row_keeps_an_ampersand_in_the_file_stem(tmp_path):
    p = tmp_path / 'R&D.kenforma'
    p.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    inst = PartInstance(name='', source_path=p, part=None, units=None)
    assert _open_row(inst).label == 'Open R&&D'


def test_plain_name_is_unchanged(source):
    inst = PartInstance(name='bracket_1', source_path=source,
                        part=None, units=None)
    assert _open_row(inst).label == 'Open bracket_1'


@pytest.fixture(scope='module')
def qapp():
    pytest.importorskip('PyQt6.QtWidgets')
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_open_row_has_no_mnemonic_in_a_menu(qapp, source):
    from PyQt6.QtGui import QKeySequence
    from PyQt6.QtWidgets import QMenu

    inst = PartInstance(name='R&D bracket', source_path=source,
                        part=None, units=None)
    menu = QMenu()
    try:
        action = menu.addAction(_open_row(inst).label)
        assert QKeySequence.mnemonic(action.text()).isEmpty()
    finally:
        menu.deleteLater()


@pytest.mark.parametrize('name,shown', [
    ('R&D bracket', 'Open R&D bracket'),
    ('A&&B', 'Open A&&B'),
    ('Pad<A>&B', 'Open Pad<A>&B'),
])
def test_assembly_menu_shows_the_name_and_opens(qapp, source, monkeypatch,
                                                 name, shown):
    """The real AssemblyView menu: literal &, no mnemonic, Open still runs."""
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QKeySequence
    from PyQt6.QtWidgets import QMenu
    from kenforma.ui.assembly_view import AssemblyView
    from kenforma.ui.menu_walk import menu_label

    view = AssemblyView()
    inst = PartInstance(name=name, source_path=source, part=None, units=None)
    monkeypatch.setattr(view, 'instance_at', lambda pos: inst)
    seen = {}

    def fake_exec(menu, *args, **kwargs):
        rows = [a for a in menu.actions() if not a.isSeparator()]
        row = next(a for a in rows if menu_label(a) == shown)
        seen['text'] = row.text()
        seen['mnemonic'] = QKeySequence.mnemonic(row.text()).isEmpty()
        seen['enabled'] = row.isEnabled()
        return row

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    opened = []
    view.open_instance_requested.connect(opened.append)
    try:
        view._on_context_menu(QPoint(1, 1))
        assert seen['text'] == 'Open ' + name.replace('&', '&&')
        assert seen['mnemonic'] is True
        assert seen['enabled'] is True
        assert [str(p) for p in opened] == [str(source)]
    finally:
        view.deleteLater()
