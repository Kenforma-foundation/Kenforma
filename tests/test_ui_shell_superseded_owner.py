"""Reentrant Shell Place/Edit wrappers must not show a superseded form.

``pick_session.start`` returns None and keeps a nested newer owner when
the previous close starts another session. ``open_shell_place`` and
``open_shell_edit`` used to ``show()`` anyway. These tests drive the
real wrappers and the real ``start``, not a mock.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.fillet_dialog import FilletDialog, open_fillet_place  # noqa: E402
from kenforma.ui.pick_session import start  # noqa: E402
from kenforma.ui.qt_alive import qt_alive  # noqa: E402
from kenforma.ui.shell_dialog import (  # noqa: E402
    ShellDialog, open_shell_edit, open_shell_place,
)
from kenforma.ui.theme import current_theme  # noqa: E402

import kenforma.ui.pick_session as pick_session  # noqa: E402

import pytest  # noqa: E402


HOST_SOURCE = (
    "from kenforma.part import Part\n"
    "from kenforma.units import mm\n"
    "part = Part(name='box')\n"
)


class _NestedOwner:
    """Previous pick owner whose cancel opens a real Place form."""

    def __init__(self, opener, selector, *, on_commit=None, unit='mm',
                 parent=None):
        self._opener = opener
        self._selector = selector
        self._on_commit = on_commit
        self._unit = unit
        self._parent = parent
        self.nested = None
        self.closed = 0

    def cancel(self):
        self.closed += 1
        if self.nested is not None:
            return
        self.nested = self._opener(
            self._parent, self._selector, unit=self._unit,
            on_commit=self._on_commit)

    def close(self):
        self.cancel()


class _NestedEditOwner:
    """Previous pick owner whose cancel opens a real Edit-shell form."""

    def __init__(self, edit, *, on_commit=None, unit='mm', parent=None):
        self._edit = edit
        self._on_commit = on_commit
        self._unit = unit
        self._parent = parent
        self.nested = None
        self.closed = 0

    def cancel(self):
        self.closed += 1
        if self.nested is not None:
            return
        self.nested = open_shell_edit(
            self._parent, self._edit, unit=self._unit,
            on_commit=self._on_commit)

    def close(self):
        self.cancel()


def _shell_edit():
    return SimpleNamespace(
        name='Skin',
        thickness=2.0,
        openings=('Box.top',),
        openings_writable=True,
        face_thickness=(),
        face_thickness_writable=True,
        source_unit='mm',
        source_magnitude=2.0,
    )


def _settle():
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _visible_dialogs(*types):
    app = QApplication.instance()
    found = []
    for widget in app.topLevelWidgets():
        if isinstance(widget, types) is False:
            continue
        if qt_alive(widget) is False:
            continue
        if widget.isVisible() is True:
            found.append(widget)
    return found


def _assert_real_start():
    assert start.__module__ == 'kenforma.ui.pick_session'
    assert open_shell_place.__module__ == 'kenforma.ui.shell_dialog'
    assert open_shell_edit.__module__ == 'kenforma.ui.shell_dialog'
    assert open_fillet_place.__module__ == 'kenforma.ui.fillet_dialog'


def _seed_place(opener, selector, *, on_commit=None, parent=None):
    previous = _NestedOwner(
        opener, selector, on_commit=on_commit, parent=parent)
    start(
        previous,
        pick_filter=lambda _h: None,
        on_preview=lambda _h: None,
        on_commit=lambda: None,
    )
    return previous


def _seed_edit(edit, *, on_commit=None, parent=None):
    previous = _NestedEditOwner(edit, on_commit=on_commit, parent=parent)
    start(
        previous,
        pick_filter=lambda _h: None,
        on_preview=lambda _h: None,
        on_commit=lambda: None,
    )
    return previous


def _close_owner_dialog(dialog):
    if qt_alive(dialog) is True:
        dialog.close()
        dialog.deleteLater()


@pytest.fixture
def harness(qapp):
    assert pick_session._current is None
    sheet = qapp.styleSheet()
    palette = QPalette(qapp.palette())
    theme = current_theme()
    live = []
    try:
        yield live
        assert pick_session._current is None
        assert qapp.styleSheet() == sheet
        assert qapp.palette() == palette
        assert current_theme() is theme
    finally:
        pick_session._current = None
        extra = []
        for widget in qapp.topLevelWidgets():
            if isinstance(widget, (ShellDialog, FilletDialog)) is True:
                extra.append(widget)
        seen = []
        for widget in list(live) + extra:
            if widget in seen:
                continue
            seen.append(widget)
            _close_owner_dialog(widget)
        live.clear()
        QApplication.sendPostedEvents(
            None, QEvent.Type.DeferredDelete.value)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)


def test_place_supersede_shows_only_nested_owner(harness):
    _assert_real_start()
    host = SimpleNamespace(source=HOST_SOURCE)
    snapshot = host.source
    nested_commits = []
    outer_commits = []
    previous = _seed_place(
        open_shell_place, 'Box.top', on_commit=nested_commits.append)
    loser = open_shell_place(
        None, 'Box.side_0', on_commit=outer_commits.append)
    harness.append(loser)
    winner = previous.nested
    harness.append(winner)
    _settle()

    visible = _visible_dialogs(ShellDialog)
    assert previous.closed == 1
    assert len(visible) == 1
    assert visible[0] is winner
    assert winner is not loser
    assert winner.isVisible() is True
    assert loser.isVisible() is False
    assert pick_session.active() is not None
    assert pick_session.active().owner is winner
    assert loser.result() == QDialog.DialogCode.Rejected
    assert len(outer_commits) == 0
    assert len(nested_commits) == 0
    assert host.source == snapshot

    winner.reject()
    _settle()
    assert pick_session._current is None
    assert len(outer_commits) == 0
    assert host.source == snapshot


def test_edit_supersede_shows_only_nested_owner(harness):
    _assert_real_start()
    host = SimpleNamespace(source=HOST_SOURCE)
    snapshot = host.source
    nested_commits = []
    outer_commits = []
    edit = _shell_edit()
    previous = _seed_edit(edit, on_commit=nested_commits.append)
    loser = open_shell_edit(None, edit, on_commit=outer_commits.append)
    harness.append(loser)
    winner = previous.nested
    harness.append(winner)
    _settle()

    visible = _visible_dialogs(ShellDialog)
    assert previous.closed == 1
    assert len(visible) == 1
    assert visible[0] is winner
    assert winner is not loser
    assert winner.isVisible() is True
    assert loser.isVisible() is False
    assert pick_session.active() is not None
    assert pick_session.active().owner is winner
    assert loser.result() == QDialog.DialogCode.Rejected
    assert len(outer_commits) == 0
    assert len(nested_commits) == 0
    assert host.source == snapshot

    winner.reject()
    _settle()
    assert pick_session._current is None
    assert len(outer_commits) == 0
    assert host.source == snapshot


def test_uncontended_place_is_visible_owner(harness):
    _assert_real_start()
    commits = []
    dialog = open_shell_place(
        None, 'Box.top', on_commit=commits.append)
    harness.append(dialog)
    _settle()

    visible = _visible_dialogs(ShellDialog)
    assert len(visible) == 1
    assert visible[0] is dialog
    assert dialog.isVisible() is True
    assert pick_session.active() is not None
    assert pick_session.active().owner is dialog
    assert len(commits) == 0

    dialog.reject()
    _settle()
    assert pick_session._current is None
    assert len(commits) == 0


def test_uncontended_edit_is_visible_owner(harness):
    _assert_real_start()
    commits = []
    dialog = open_shell_edit(
        None, _shell_edit(), on_commit=commits.append)
    harness.append(dialog)
    _settle()

    visible = _visible_dialogs(ShellDialog)
    assert len(visible) == 1
    assert visible[0] is dialog
    assert dialog.isVisible() is True
    assert pick_session.active() is not None
    assert pick_session.active().owner is dialog
    assert len(commits) == 0

    dialog.reject()
    _settle()
    assert pick_session._current is None
    assert len(commits) == 0


def test_fillet_nested_inside_shell_outer_one_visible_form(harness):
    _assert_real_start()
    nested_commits = []
    outer_commits = []
    previous = _seed_place(
        open_fillet_place, 'Box.side_0', on_commit=nested_commits.append)
    loser = open_shell_place(
        None, 'Box.top', on_commit=outer_commits.append)
    harness.append(loser)
    winner = previous.nested
    harness.append(winner)
    _settle()

    visible = _visible_dialogs(ShellDialog, FilletDialog)
    assert previous.closed == 1
    assert len(visible) == 1
    assert visible[0] is winner
    assert isinstance(winner, FilletDialog) is True
    assert isinstance(loser, ShellDialog) is True
    assert winner.isVisible() is True
    assert loser.isVisible() is False
    assert pick_session.active() is not None
    assert pick_session.active().owner is winner
    assert loser.result() == QDialog.DialogCode.Rejected
    assert len(outer_commits) == 0
    assert len(nested_commits) == 0

    winner.reject()
    _settle()
    assert pick_session._current is None
    assert len(outer_commits) == 0


def test_shell_nested_inside_fillet_outer_one_visible_form(harness):
    _assert_real_start()
    nested_commits = []
    outer_commits = []
    previous = _seed_place(
        open_shell_place, 'Box.top', on_commit=nested_commits.append)
    loser = open_fillet_place(
        None, 'Box.side_0', on_commit=outer_commits.append)
    harness.append(loser)
    winner = previous.nested
    harness.append(winner)
    _settle()

    visible = _visible_dialogs(ShellDialog, FilletDialog)
    assert previous.closed == 1
    assert len(visible) == 1
    assert visible[0] is winner
    assert isinstance(winner, ShellDialog) is True
    assert isinstance(loser, FilletDialog) is True
    assert winner.isVisible() is True
    assert loser.isVisible() is False
    assert pick_session.active() is not None
    assert pick_session.active().owner is winner
    assert loser.result() == QDialog.DialogCode.Rejected
    assert len(outer_commits) == 0
    assert len(nested_commits) == 0

    winner.reject()
    _settle()
    assert pick_session._current is None
    assert len(outer_commits) == 0
