"""
tests/test_ui_l39_suggest_dims_enter.py
=======================================
Enter on a Suggest dimensions row inserts that suggestion, exactly like
the existing double-click, and the key stops at the dock.

On main the list answers only ``itemDoubleClicked``: a row reached with
the arrow keys cannot be inserted, and the ignored Enter goes on to the
dock's parents (the main window). The panel now filters Return / Enter
on the list, calls the double-click slot for the current row (so a
note row still inserts nothing and says so) and accepts the key.
Offscreen, no grab, no main window (a plain host widget records any
key that escapes), no auto-dim pipeline run (results are synthesized
at the panel's ``_on_result`` boundary), settings isolated in tmp_path.

Behaviour mutant table:

=====  ============================================  ===============================================
id     mutant                                        pin
=====  ============================================  ===============================================
D1     list not watched by an event filter           ``test_enter_inserts_the_current_row``
D2     filter inserts row 0, not the current row     ``test_enter_inserts_the_current_row``
D3     filter lets Enter go on (returns False)       ``test_enter_does_not_reach_the_host``
D4     Enter bypasses the note refusal               ``test_enter_on_a_note_inserts_nothing``
D5     currentItemChanged inserts                    ``test_moving_the_row_inserts_nothing_then_enter_inserts_once``
D6     accept only when a row is current             ``test_enter_with_no_current_row_does_nothing_and_stops``
D7     auto-repeat Return inserts again              ``test_held_enter_inserts_once_and_does_not_type_in_the_editor``
D8     keyboard insert leaves focus on the editor    ``test_held_enter_keeps_focus_so_repeats_never_reach_the_editor``
=====  ============================================  ===============================================
"""

from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import QEvent, QSettings, Qt                # noqa: E402
from PyQt6.QtGui import QKeyEvent                             # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QPlainTextEdit, QVBoxLayout, QWidget,
)

from kenforma.drawing.autodim import format_autodim_output    # noqa: E402
from kenforma.drawing.autodim._rules import (                 # noqa: E402
    CatalogNote, DimensionIntent,
)
from kenforma.ui.autodim_controller import (                  # noqa: E402
    AutodimResult, blocks_from_run,
)
from kenforma.ui.suggest_dimensions_panel import (            # noqa: E402
    SuggestDimensionsPanel,
)

KEYS = [Qt.Key.Key_Return, Qt.Key.Key_Enter]
REPO_ROOT = Path(__file__).parent.parent


def _intent(kind, refs, code):
    return DimensionIntent(
        kind=kind, feature_refs=refs, view_name='top', priority=1,
        suggested_pos=(0.0, 0.0), rationale='r', suggested_code=code,
    )


DIAMETRAL = _intent('diametral', ('Cut1.wall',), textwrap.dedent("""\
    d.annotate(DiametralDimension(
        circle = top.circle(part.named_face('Cut1.wall')),
    ))"""))

LINEAR = _intent('linear', ('Boss1.side_0', 'Boss1.side_2'), textwrap.dedent("""\
    d.annotate(LinearDimension(
        a = top.edge(part.named_face('Boss1.side_0')),
        b = top.edge(part.named_face('Boss1.side_2')),
    ))"""))

NOTE = CatalogNote(severity='info', message='side faces are not named',
                   feature_kind='linear')


class _Run:
    def __init__(self):
        self.intents = (DIAMETRAL, LINEAR)
        self.notes = (NOTE,)
        self.classification = None
        self.errors = ()
        self.text = format_autodim_output(
            list(self.intents), list(self.notes),
            kendraw_path='bracket.kendraw')


def _result():
    run = _Run()
    return AutodimResult(ok=True, text=run.text.strip('\n'),
                         blocks=tuple(blocks_from_run(run)), warnings=())


class _Host(QWidget):
    """Stands in for the main window; records keys that reach it."""

    def __init__(self):
        super().__init__()
        self.keys = []
        self.panel = SuggestDimensionsPanel()
        QVBoxLayout(self).addWidget(self.panel)

    def keyPressEvent(self, event):
        self.keys.append(event.key())
        super().keyPressEvent(event)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def host(qapp, tmp_path, monkeypatch):
    import kenforma.ui.settings as settings_module

    store = QSettings(str(tmp_path / 'settings.ini'),
                      QSettings.Format.IniFormat)
    monkeypatch.setattr(settings_module, 'app_settings',
                        lambda *a, **k: store)
    h = _Host()
    h.panel._rerun_cb.setChecked(False)
    h.panel.set_kendraw_path(REPO_ROOT / 'drawings' / 'bracket.kendraw')
    h.panel._on_result(_result())
    h.inserted = []
    h.messages = []
    h.panel.insert_requested.connect(h.inserted.append)
    h.panel.status_message.connect(h.messages.append)
    yield h
    h.panel.cancel_rerun()
    h.close()
    h.deleteLater()
    QApplication.processEvents()


def _row(panel, fragment):
    lw = panel._list
    for i in range(lw.count()):
        if fragment in lw.item(i).text():
            return lw.item(i)
    raise AssertionError(f'no row matching {fragment!r}')


@pytest.mark.parametrize('key', KEYS)
def test_enter_inserts_the_current_row(host, key):
    item = _row(host.panel, 'linear')
    host.panel._list.setCurrentItem(item)
    QTest.keyClick(host.panel._list, key)
    block = item.data(Qt.ItemDataRole.UserRole)
    assert host.inserted == [block.text + '\n']
    assert host.messages[-1] == f'Inserted: {block.label}'


@pytest.mark.parametrize('key', KEYS)
def test_enter_does_not_reach_the_host(host, key):
    host.panel._list.setCurrentItem(_row(host.panel, 'diametral'))
    QTest.keyClick(host.panel._list, key)
    assert host.keys == []


def test_enter_on_a_note_inserts_nothing(host):
    host.panel._list.setCurrentItem(_row(host.panel, 'note [info]'))
    QTest.keyClick(host.panel._list, Qt.Key.Key_Return)
    assert host.inserted == []
    assert host.messages[-1] == (
        'That row is a note, not code — nothing to insert.')
    assert host.keys == []


@pytest.mark.parametrize('key', KEYS)
def test_moving_the_row_inserts_nothing_then_enter_inserts_once(host, key):
    """Only Enter inserts (not a current-row change), and only once."""
    item = _row(host.panel, 'linear')
    host.panel._list.setCurrentItem(item)
    assert host.inserted == []
    QTest.keyClick(host.panel._list, key)
    block = item.data(Qt.ItemDataRole.UserRole)
    assert host.inserted == [block.text + '\n']
    assert host.messages == [
        'Inserted: linear · Boss1.side_0 → Boss1.side_2']
    assert host.keys == []


def test_enter_with_no_current_row_does_nothing_and_stops(host):
    host.panel._list.setCurrentItem(None)
    QTest.keyClick(host.panel._list, Qt.Key.Key_Return)
    assert host.inserted == []
    assert host.messages == []
    assert host.keys == []


def test_held_enter_inserts_once_and_does_not_type_in_the_editor(host):
    """A held Enter is one insert; auto-repeats must not insert again."""
    editor = QPlainTextEdit()
    host.layout().addWidget(editor)
    host.panel.insert_requested.connect(editor.insertPlainText)
    item = _row(host.panel, 'linear')
    host.panel._list.setCurrentItem(item)
    QTest.keyClick(host.panel._list, Qt.Key.Key_Return)
    block = item.data(Qt.ItemDataRole.UserRole)
    snippet = block.text + '\n'
    assert host.inserted == [snippet]
    assert editor.toPlainText() == snippet
    QApplication.sendEvent(
        host.panel._list,
        QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return,
            Qt.KeyboardModifier.NoModifier, '', True, 1))
    assert host.inserted == [snippet]
    assert editor.toPlainText() == snippet
    assert host.keys == []


def test_held_enter_keeps_focus_so_repeats_never_reach_the_editor(host):
    """Real routing: the window focuses its editor on insert (as
    ``KenformaMainWindow._insert_suggestion`` does); auto-repeats go to
    whatever has focus. One held Enter must leave exactly one snippet and
    no stray newlines in the editor."""
    editor = QPlainTextEdit()
    host.layout().addWidget(editor)

    def _insert(text):
        editor.insertPlainText(text)
        editor.setFocus()

    host.panel.insert_requested.connect(_insert)
    host.show()
    host.activateWindow()
    QTest.qWaitForWindowActive(host)
    lw = host.panel._list
    item = _row(host.panel, 'linear')
    lw.setCurrentItem(item)
    lw.setFocus()
    QApplication.processEvents()
    assert QApplication.focusWidget() is lw
    QTest.keyClick(lw, Qt.Key.Key_Return)
    snippet = item.data(Qt.ItemDataRole.UserRole).text + '\n'
    assert editor.toPlainText() == snippet
    for _ in range(3):
        QApplication.sendEvent(
            QApplication.focusWidget(),
            QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Return,
                Qt.KeyboardModifier.NoModifier, '\r', True, 1))
    QApplication.processEvents()
    assert host.inserted == [snippet]
    assert editor.toPlainText() == snippet
    assert QApplication.focusWidget() is lw
    assert host.keys == []
