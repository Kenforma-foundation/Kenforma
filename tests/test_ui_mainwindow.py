"""
tests/test_ui_mainwindow.py
===========================
Behavioural tests for the main window.

QA's round-seven re-baseline calls this the largest reachable gap in
the repo: 761 statements at 42.6%, 437 of them uncovered and every one
reachable offscreen. Nothing had ever driven the window itself -- the
editor, viewport, error panel and status bar all have their own tests,
but the thing that wires them together did not.

How this is tested
------------------
A real ``KenformaMainWindow``, constructed offscreen, driven through
the methods the menus and toolbar call. Two things have to be isolated
first, and the ``window`` fixture does both:

- **QSettings** is redirected to an ini file under ``tmp_path``. The
  window reads and writes real user settings otherwise -- recent files,
  remembered directories, the projects directory.
- **The projects directory** is pointed at ``tmp_path`` too. Startup,
  File → New, Open, and Close must not write there; if a regression
  does, the file lands under ``tmp_path`` rather than in the home
  directory of whoever runs the suite.

**No test may open a dialog.** ``QMessageBox`` and ``QFileDialog`` block
on the offscreen platform exactly as they do on a real display, so a
test that reaches one hangs the suite rather than failing it. Every
flow that ends in a dialog is either driven with the dialog patched, or
driven along the branch that returns before reaching it -- and the
tests say which.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from ._qt import require_editor_qt

# The main window builds the editor, so QScintilla is needed too and
# ships in its own distribution. See tests/_qt.py.
require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.mainwindow import (                          # noqa: E402
    ERROR_PANEL_SYNC_MS,
    KenformaMainWindow,
)
from ._ui_window import closing                               # noqa: E402

pytestmark = pytest.mark.display

REPO_ROOT = Path(__file__).parent.parent
BRACKET = REPO_ROOT / 'examples' / 'bracket.kenforma'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class Dialogs:
    """Every modal the window can raise, recorded instead of shown.

    A modal blocks on the offscreen platform exactly as it does on a
    real display, so an untrapped one hangs the suite instead of
    failing a test -- which is what happened the first time this file
    reached ``_open_recent`` with a missing file. The trap is autouse
    so no test can hang; ``answer`` sets what a question returns.
    """

    def __init__(self):
        self.shown = []
        self.answer = None
        # What the user types into a QInputDialog. None means they
        # cancelled, which is what an untouched trap should look like.
        self.typed = None

    def record(self, kind):
        def call(*args, **kwargs):
            # Static QMessageBox helpers are (parent, title, text, ...).
            title = args[1] if len(args) > 1 else ''
            text = args[2] if len(args) > 2 else ''
            self.shown.append((kind, str(title), str(text)))
            return self.answer
        return call

    def titles(self):
        return [title for _, title, _ in self.shown]

    def texts(self):
        return [text for _, _, text in self.shown]


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    from PyQt6.QtWidgets import (
        QDialog, QFileDialog, QInputDialog, QMessageBox,
    )

    trap = Dialogs()
    monkeypatch.setattr(
        QInputDialog, 'getText',
        staticmethod(lambda *a, **k: (trap.typed, trap.typed is not None)))
    for name in ('warning', 'critical', 'information', 'about'):
        monkeypatch.setattr(QMessageBox, name,
                            staticmethod(trap.record(name)))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(trap.record('question')))
    # The shortcuts sheet is a plain modal QDialog; exec would block too.
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    # No test should reach a file dialog without saying so. Reaching one
    # unpatched returns "cancelled", which every caller handles.
    monkeypatch.setattr(QFileDialog, 'getOpenFileName',
                        staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(QFileDialog, 'getSaveFileName',
                        staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(QFileDialog, 'getExistingDirectory',
                        staticmethod(lambda *a, **k: ''))
    return trap


@pytest.fixture
def settings_file(tmp_path):
    return tmp_path / 'settings.ini'


@pytest.fixture
def projects(tmp_path):
    """A projects directory that already looks git-initialised.

    ``_ensure_projects_dir`` shells out to git three times when it finds
    no ``.git``; the marker skips that, which keeps the fixture fast.
    The git path itself is covered by its own tests below.
    """
    d = tmp_path / 'projects'
    d.mkdir()
    (d / '.git').mkdir()
    return d


@pytest.fixture
def window(qapp, tmp_path, settings_file, projects, monkeypatch):
    """A real main window with its settings and files under tmp_path."""
    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    # Recovery follows XDG_CACHE_HOME / LOCALAPPDATA when set. Pin both
    # off so a developer machine does not receive test files in its
    # real cache, and so the path is home/.cache under tmp_path.
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)

    s = QSettings(str(settings_file), QSettings.Format.IniFormat)
    s.setValue('projectsDir', str(projects))
    s.sync()

    w = KenformaMainWindow()
    yield w
    # tests/_ui_window.closing() — the debounce timer stopped so a
    # timeout cannot fire into a window that is going away, the dirty
    # flag cleared so the modal save prompt does not block a platform
    # with nobody to answer it, then close().
    #
    # This fixture wrote those three steps out itself, under a comment
    # saying closing() was deliberately avoided because closing a window
    # here aborted the interpreter. That was true while closeEvent
    # shelled out to git; #274 took the commit out, the close came back
    # on 2026-09-08, and the "deliberately not" note outlived its
    # reason. 206 windows a run go through this line.
    closing(w)
    # deleteLater() stays and still does not destroy anything — see that
    # module's docstring. The accumulation is real, measured, and not
    # what this fixture is for.
    w.deleteLater()


# ── It constructs ─────────────────────────────────────────────────────────────

class TestConstruction:
    """Nothing had ever built this window in-process."""

    def test_it_builds_its_parts(self, window):
        for attr in ('_editor', '_viewport', '_error_panel', '_statusbar',
                     '_jarvis_panel'):
            assert getattr(window, attr, None) is not None, attr

    def test_it_starts_on_a_recovery_path_outside_the_designs_folder(
            self, window, projects):
        assert window._file_path is None
        assert window._temp_path is not None
        assert window._temp_path.name.startswith('unsaved_')
        assert window._temp_path.is_file()
        assert window._recovery_file == window._temp_path
        assert projects not in window._temp_path.parents
        assert 'kenforma-designs' not in window._temp_path.parts

    def test_startup_writes_the_blank_part_into_the_cache(self, window,
                                                          projects):
        """Startup is File → New. The blank Part has source, so recovery
        writes that source. The file is the cache, not the designs
        folder. An empty editor still writes nothing."""
        from kenforma.ui.new_document import BLANK_PART_SOURCE
        path = window._recovery_file
        assert path is not None and path.is_file()
        assert path == window._temp_path
        assert path.read_text(encoding='utf-8') == BLANK_PART_SOURCE
        assert path.stat().st_size > 0
        assert projects not in path.parents
        assert list(projects.glob('unsaved_*.kenforma')) == []
        # setText armed the recovery timer. Startup already wrote the
        # blank Part, so the timer must be stopped or it writes again.
        assert not window._recovery_timer.isActive()

    def test_it_starts_clean(self, window):
        assert window._dirty is False

    def test_the_title_names_the_autosave_file(self, window):
        assert window._temp_path.name in window.windowTitle()
        assert 'Kenforma' in window.windowTitle()


# ── The title bar ─────────────────────────────────────────────────────────────

class TestTheTitle:
    """The title is the only place the window says what you are editing
    and whether it is saved."""

    def test_a_saved_file_shows_its_name(self, window, tmp_path):
        window._file_path = tmp_path / 'bracket.kenforma'
        window._update_title()
        assert window.windowTitle().startswith('bracket.kenforma')

    def test_an_unsaved_document_says_so(self, window):
        assert window.windowTitle().startswith('unsaved (')

    def test_dirty_is_marked_with_a_star(self, window, tmp_path):
        window._file_path = tmp_path / 'bracket.kenforma'
        window._dirty = True
        window._update_title()
        assert ' *' in window.windowTitle()

    def test_clean_has_no_star(self, window, tmp_path):
        window._file_path = tmp_path / 'bracket.kenforma'
        window._dirty = False
        window._update_title()
        assert ' *' not in window.windowTitle()

    def test_no_file_at_all_is_untitled(self, window):
        window._file_path = None
        window._temp_path = None
        window._update_title()
        assert window.windowTitle().startswith('Untitled')

    def test_typing_marks_the_document_dirty(self, window):
        assert not window._dirty
        window._editor.setText('part = Part()')
        assert window._dirty
        assert ' *' in window.windowTitle()


# ── Recent files ──────────────────────────────────────────────────────────────

class TestRecentFiles:
    """File → Open Recent. The list lives in QSettings, so every one of
    these would have written into the real user's settings before the
    fixture isolated them."""

    def _make(self, tmp_path, name):
        p = tmp_path / name
        p.write_text('# part\n', encoding='utf-8')
        return p

    def test_a_new_file_goes_to_the_front(self, window, tmp_path):
        first = self._make(tmp_path, 'a.kenforma')
        second = self._make(tmp_path, 'b.kenforma')
        window._add_to_recent(first)
        window._add_to_recent(second)
        assert window._recent_files()[0] == str(second.resolve())

    def test_re_opening_a_file_moves_it_up_without_duplicating(
            self, window, tmp_path):
        first = self._make(tmp_path, 'a.kenforma')
        second = self._make(tmp_path, 'b.kenforma')
        window._add_to_recent(first)
        window._add_to_recent(second)
        window._add_to_recent(first)
        files = window._recent_files()
        assert files[0] == str(first.resolve())
        assert files.count(str(first.resolve())) == 1

    def test_the_list_is_capped(self, window, tmp_path):
        made = [self._make(tmp_path, f'f{i}.kenforma')
                for i in range(window._MAX_RECENT + 3)]
        for p in made:
            window._add_to_recent(p)
        assert len(window._recent_files()) == window._MAX_RECENT

    def test_a_deleted_file_drops_out_of_the_list(self, window, tmp_path):
        gone = self._make(tmp_path, 'gone.kenforma')
        window._add_to_recent(gone)
        gone.unlink()
        assert window._recent_files() == []

    def test_clearing_empties_the_list(self, window, tmp_path):
        window._add_to_recent(self._make(tmp_path, 'a.kenforma'))
        window._clear_recent()
        assert window._recent_files() == []

    def test_the_menu_lists_the_files(self, window, tmp_path):
        window._add_to_recent(self._make(tmp_path, 'a.kenforma'))
        window._add_to_recent(self._make(tmp_path, 'b.kenforma'))
        labels = [a.text() for a in window._recent_menu.actions()]
        assert any('b.kenforma' in text for text in labels)
        assert any('a.kenforma' in text for text in labels)

    def test_an_empty_menu_says_so_and_is_not_clickable(self, window):
        window._clear_recent()
        actions = window._recent_menu.actions()
        assert len(actions) == 1
        assert 'no recent' in actions[0].text().lower()
        assert not actions[0].isEnabled()

    def test_opening_a_recent_file_that_vanished_warns(
            self, window, tmp_path, dialogs):
        """The file can be deleted between listing and clicking."""
        gone = tmp_path / 'vanished.kenforma'
        window._open_recent(str(gone))
        assert dialogs.titles() == ['File Not Found']
        assert 'vanished.kenforma' in dialogs.texts()[0]

    def test_opening_a_recent_file_that_vanished_loads_nothing(
            self, window, tmp_path):
        gone = tmp_path / 'vanished.kenforma'
        window._open_recent(str(gone))
        assert window._file_path is None

    def test_opening_a_recent_file_loads_it(self, window, tmp_path):
        target = self._make(tmp_path, 'wanted.kenforma')
        window._open_recent(str(target))
        assert window._file_path == target
        assert window._editor.text() == '# part\n'


# ── Documents ─────────────────────────────────────────────────────────────────

class TestNewDocument:

    def test_it_writes_the_blank_part_not_an_empty_buffer(self, window, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        from kenforma.ui.new_document import (
            BLANK_PART_SOURCE, is_blank_part_source,
        )
        dialogs.answer = QMessageBox.StandardButton.Discard
        window._editor.setText('part = Part()')
        window.new_document()
        assert window._editor.text() == BLANK_PART_SOURCE
        assert is_blank_part_source(window._editor.text())

    def test_it_starts_a_fresh_recovery_file_outside_the_designs_folder(
            self, window, projects):
        """File → New used to drop a real ``unsaved_*.kenforma`` in the
        projects directory. The blank Part is non-empty, so recovery
        keeps it, in the cache, and deletes the previous file even
        though New clears ``_temp_path`` first."""
        from kenforma.ui.new_document import BLANK_PART_SOURCE
        first = window._recovery_file
        assert first is not None and first.is_file()
        window.new_document()
        assert window._file_path is None
        current = window._recovery_file
        assert current is not None and current.is_file()
        assert current == window._temp_path
        assert current.read_text(encoding='utf-8') == BLANK_PART_SOURCE
        assert projects not in current.parents
        assert window._active_path() == window._temp_path
        assert not first.exists()
        assert list(projects.glob('unsaved_*.kenforma')) == []
        assert not window._recovery_timer.isActive()

    def test_it_comes_back_clean(self, window, dialogs):
        """Regression: _dirty was cleared before the editor was, and
        clearing the editor emits textChanged, which sets it again. A
        brand-new document came up with a star in the title and
        would prompt "Save changes?" on the next close."""
        from PyQt6.QtWidgets import QMessageBox
        dialogs.answer = QMessageBox.StandardButton.Discard
        window._editor.setText('x = 1')
        assert window._dirty
        window.new_document()
        assert not window._dirty

    def test_it_comes_back_without_a_star(self, window, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        dialogs.answer = QMessageBox.StandardButton.Discard
        window._editor.setText('x = 1')
        window.new_document()
        assert ' *' not in window.windowTitle()

    def test_a_dirty_new_asks_first(self, window, dialogs):
        """File → New on a dirty buffer is not a silent wipe."""
        from PyQt6.QtWidgets import QMessageBox
        dialogs.answer = QMessageBox.StandardButton.Cancel
        window._editor.setText('x = 1')
        window.new_document()
        assert dialogs.titles() == ['Unsaved Changes']
        assert window._editor.text() == 'x = 1'

    def test_a_new_document_closes_without_asking(self, window, dialogs):
        """The consequence of the regression above, from the user's
        side: New then Close used to raise an unsaved-changes prompt on
        a document with nothing in it."""
        from PyQt6.QtWidgets import QMessageBox
        dialogs.answer = QMessageBox.StandardButton.Discard
        window._editor.setText('x = 1')
        window.new_document()
        dialogs.shown.clear()
        window.close_document()
        assert dialogs.shown == []

    def test_it_replaces_the_last_part_with_a_blank_one(self, window):
        from kenforma.ui.new_document import NEW_PART_NAME
        previous = object()
        window._last_part = previous
        window.new_document()
        assert window._last_part is not previous
        assert window._last_part.name == NEW_PART_NAME
        assert window._last_part.n_features == 0

    def test_it_stops_a_pending_auto_run(self, window):
        window._run_timer.start(50_000)
        window.new_document()
        assert not window._run_timer.isActive()

    def test_it_announces_the_change(self, window):
        seen = []
        window.document_changed.connect(seen.append)
        window.new_document()
        assert seen == [None]


class TestCloseDocument:

    def test_a_clean_document_closes_without_asking(self, window, dialogs):
        window.close_document()
        assert dialogs.shown == []
        assert window._editor.text() == ''

    def test_it_deletes_the_autosave_file(self, window, tmp_path):
        """The replacement autosave file is named for the current
        second, so closing twice inside one second reuses the name.
        Point the window at a distinctly named one to see the delete."""
        temp = tmp_path / 'projects' / 'unsaved_old.kenforma'
        temp.write_text('', encoding='utf-8')
        window._temp_path = temp
        window.close_document()
        assert not temp.exists()

    def test_it_opens_a_fresh_recovery_path_without_a_file(self, window,
                                                           tmp_path):
        """Close deletes the recovery file and does not replace it
        with an empty one while the editor is blank."""
        window._temp_path = tmp_path / 'projects' / 'unsaved_old.kenforma'
        window._temp_path.write_text('part = 1\n', encoding='utf-8')
        window.close_document()
        assert not (tmp_path / 'projects' / 'unsaved_old.kenforma').exists()
        assert window._temp_path is not None
        assert window._temp_path.name != 'unsaved_old.kenforma'
        assert not window._temp_path.exists()

    def test_a_dirty_document_asks_first(self, window, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        window._editor.setText('x = 1')
        dialogs.answer = QMessageBox.StandardButton.Cancel
        window.close_document()
        assert dialogs.titles() == ['Unsaved Changes']
        assert window._editor.text() == 'x = 1', 'cancel must keep the text'

    def test_discarding_a_dirty_document_closes_it(self, window, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        window._editor.setText('x = 1')
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.close_document()
        assert window._editor.text() == ''


class TestNoEmptyUnsavedFiles:
    """The designs folder is not a scratch directory.

    Andrew, 2026-09-25: ``~/kenforma-designs`` held 13,524 zero-byte
    ``unsaved_YYYYMMDD_HHMMSS.kenforma`` files. ``_new_temp_file`` is
    the only writer. On main it writes the projects directory, from
    startup, File → New, and File → Close (Ctrl+W). File → New also
    clears ``_temp_path`` first, so the previous file is orphaned.
    A blank Part that already has source is the same writer with
    non-empty text: that must not land in the designs folder either.
    These tests point the projects directory at ``tmp_path`` and
    require the listing to stay put.
    """

    def _names(self, projects):
        return sorted(p.name for p in projects.iterdir())

    def test_startup_new_open_and_close_leave_the_designs_folder_alone(
            self, qapp, tmp_path, settings_file, projects, monkeypatch,
            dialogs):
        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QMessageBox

        from ._ui_window import closing

        def _settings(self):
            return QSettings(str(settings_file), QSettings.Format.IniFormat)

        monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
        home = tmp_path / 'home'
        home.mkdir()
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(projects))
        s.sync()

        before = self._names(projects)
        window = KenformaMainWindow()
        try:
            # Startup.
            assert self._names(projects) == before
            assert list(projects.glob('unsaved_*.kenforma')) == []

            # File → New.
            window.new_document()
            assert self._names(projects) == before

            # Open a file.
            source = tmp_path / 'opened.kenforma'
            source.write_text('part = 1\n', encoding='utf-8')
            window._load_file(source)
            assert self._names(projects) == before
            assert window._file_path == source

            # Close an untitled document, discarding edits. The edits
            # are real, so recovery has something to write — and that
            # write must not be the designs folder.
            window.new_document()
            window._editor.setText('part = 2\n')
            window._autosave()
            recovery = window._temp_path
            assert recovery is not None and recovery.is_file()
            assert recovery.stat().st_size > 0
            assert projects not in recovery.parents
            assert recovery.read_text(encoding='utf-8') == 'part = 2\n'
            dialogs.answer = QMessageBox.StandardButton.Discard
            window.close_document()
            assert not recovery.exists()
            assert self._names(projects) == before
        finally:
            closing(window)
            window.deleteLater()

    def test_autosave_of_an_empty_editor_writes_no_file(self, window, projects):
        """Startup's blank Part is not an empty editor. Clearing the
        text is, and that must not leave a zero-byte file."""
        before = self._names(projects)
        window._editor.setText('')
        window._autosave()
        assert self._names(projects) == before
        assert window._recovery_file is None
        assert window._temp_path is None or not window._temp_path.exists()

    def test_recovery_is_a_loadable_kenforma_outside_the_designs_folder(
            self, window, projects):
        text = 'part = Part()\n'
        window._editor.setText(text)
        window._autosave()
        path = window._temp_path
        assert path is not None and path.is_file()
        assert path.suffix == '.kenforma'
        assert path.stat().st_size > 0
        assert projects not in path.parents
        assert path.read_text(encoding='utf-8') == text
        # The same read File → Open uses. Loading the recovery file
        # must not delete it: it is now the open document.
        window._load_file(path)
        assert window._editor.text() == text
        assert window._file_path == path
        assert path.is_file()

    def test_closing_the_window_removes_the_recovery_file(self, window,
                                                          dialogs):
        from PyQt6.QtGui import QCloseEvent
        from PyQt6.QtWidgets import QMessageBox

        window._editor.setText('part = 1\n')
        window._autosave()
        path = window._temp_path
        assert path.is_file() and path.stat().st_size > 0
        dialogs.answer = QMessageBox.StandardButton.Discard
        event = QCloseEvent()
        window.closeEvent(event)
        assert event.isAccepted()
        assert not path.exists()

    def test_cancelling_close_keeps_the_recovery_file(self, window, dialogs):
        from PyQt6.QtGui import QCloseEvent
        from PyQt6.QtWidgets import QMessageBox

        window._editor.setText('part = 1\n')
        window._autosave()
        path = window._temp_path
        dialogs.answer = QMessageBox.StandardButton.Cancel
        event = QCloseEvent()
        window.closeEvent(event)
        assert not event.isAccepted()
        assert path.is_file()
        assert path.read_text(encoding='utf-8') == 'part = 1\n'

    def test_save_suggests_a_name_in_the_designs_folder_without_creating_it(
            self, window, projects, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog

        seen = {}

        def grab(*args, **kwargs):
            seen['start'] = args[2]
            return ('', '')

        monkeypatch.setattr(QFileDialog, 'getSaveFileName', staticmethod(grab))
        before = self._names(projects)
        window.save_document_as()
        start = Path(seen['start'])
        assert start.parent == projects
        assert start.name.startswith('unsaved_')
        assert start.suffix == '.kenforma'
        assert not start.exists()
        assert self._names(projects) == before

    def test_existing_empty_unsaved_files_are_left_alone(self, window,
                                                         projects, dialogs):
        """No sweep of the designs folder. The 13,524 files already on
        disk are the user's, and this change does not delete them."""
        from PyQt6.QtWidgets import QMessageBox

        stale = projects / 'unsaved_20260501_120000.kenforma'
        stale.write_text('', encoding='utf-8')
        window.new_document()
        window._editor.setText('part = 3\n')
        window._autosave()
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.close_document()
        window._autosave()
        assert stale.is_file()
        assert stale.stat().st_size == 0

    def test_file_new_deletes_recovery_and_writes_nothing_in_designs(
            self, window, projects, dialogs):
        """File → New clears ``_temp_path`` before ``_new_temp_file``.

        The previous recovery file still has to go. The blank Part
        source is non-empty, so the replacement is a cache file, and
        the designs folder stays as it was. A dirty buffer asks first;
        Discard is what continues into the blank Part.
        """
        from PyQt6.QtWidgets import QMessageBox

        from kenforma.ui.new_document import BLANK_PART_SOURCE
        before = self._names(projects)
        window._editor.setText('part = 8\n')
        window._autosave()
        recovery = window._recovery_file
        assert recovery is not None and recovery.is_file()
        assert projects not in recovery.parents
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.new_document()
        assert not recovery.exists()
        fresh = window._recovery_file
        assert fresh is not None and fresh.is_file()
        assert fresh == window._temp_path
        assert fresh.read_text(encoding='utf-8') == BLANK_PART_SOURCE
        assert projects not in fresh.parents
        assert self._names(projects) == before

    def test_ctrl_w_discards_untitled_work_without_a_designs_file(
            self, window, projects, dialogs):
        from PyQt6.QtWidgets import QMessageBox

        from kenforma.ui.primary_chrome import CHORD_CLOSE

        assert window._close_action.shortcut().toString() == CHORD_CLOSE
        before = self._names(projects)
        window._editor.setText('part = 4\n')
        window._autosave()
        recovery = window._recovery_file
        assert recovery is not None and recovery.is_file()
        assert recovery.stat().st_size > 0
        assert projects not in recovery.parents
        dialogs.answer = QMessageBox.StandardButton.Discard
        window._close_action.trigger()
        assert window._editor.text() == ''
        assert not recovery.exists()
        assert window._recovery_file is None
        assert window._temp_path is None or not window._temp_path.exists()
        assert self._names(projects) == before
        assert list(projects.glob('unsaved_*.kenforma')) == []

    def test_new_after_close_leaves_the_designs_folder_alone(
            self, window, projects, dialogs):
        from PyQt6.QtWidgets import QMessageBox

        from kenforma.ui.new_document import BLANK_PART_SOURCE

        before = self._names(projects)
        window._editor.setText('part = 5\n')
        window._autosave()
        first = window._recovery_file
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.close_document()
        assert not first.exists()
        assert self._names(projects) == before
        assert list(projects.glob('unsaved_*.kenforma')) == []

        window._editor.setText('part = 6\n')
        window._autosave()
        second = window._recovery_file
        assert second is not None and second.is_file()
        # Close deleted the first file, so this second may reuse its
        # name. What matters is the new text, and that New removes it.
        assert projects not in second.parents
        assert second.read_text(encoding='utf-8') == 'part = 6\n'
        window.new_document()
        assert not second.exists()
        fresh = window._recovery_file
        assert fresh is not None and fresh.is_file()
        assert fresh.read_text(encoding='utf-8') == BLANK_PART_SOURCE
        assert projects not in fresh.parents
        assert self._names(projects) == before

    def test_source_passed_to_new_temp_file_stays_out_of_the_designs_folder(
            self, window, projects, monkeypatch):
        """The blank-Part New passes source into ``_new_temp_file``.

        That text is not empty, and the call still happens after
        ``_temp_path`` is cleared. Both calls share one frozen second,
        so dropping the ``_2`` suffix would reuse the first name.
        """
        class _Frozen:
            @staticmethod
            def now():
                class _Stamp:
                    def strftime(self, _fmt):
                        return '20260925_121500'
                return _Stamp()

        before = self._names(projects)
        window._editor.setText('part = 7\n')
        window._autosave()
        first = window._recovery_file
        assert first is not None and first.is_file()

        monkeypatch.setattr('kenforma.ui.mainwindow.datetime', _Frozen)
        window._file_path = None
        window._temp_path = None
        window._new_temp_file('blank = 1\n')
        assert not first.exists()
        current = window._recovery_file
        assert current is not None and current.is_file()
        assert current.name == 'unsaved_20260925_121500.kenforma'
        assert current.read_text(encoding='utf-8') == 'blank = 1\n'
        assert current.stat().st_size > 0
        assert projects not in current.parents
        assert 'kenforma-designs' not in current.parts

        window._temp_path = None
        window._new_temp_file('blank = 2\n')
        assert not current.exists()
        nxt = window._recovery_file
        assert nxt is not None and nxt.is_file()
        assert nxt.name == 'unsaved_20260925_121500_2.kenforma'
        assert nxt.name != current.name
        assert nxt.read_text(encoding='utf-8') == 'blank = 2\n'
        assert projects not in nxt.parents
        assert self._names(projects) == before
        assert list(projects.glob('unsaved_*.kenforma')) == []

    def test_write_recovery_of_empty_text_writes_nothing(
            self, window, projects, tmp_path):
        """``_write_recovery`` itself refuses a zero-byte file."""
        target = tmp_path / 'missing-cache' / 'unsaved_empty.kenforma'
        before = self._names(projects)
        returned = window._write_recovery(target, '')
        assert returned == target
        assert not target.exists()
        assert not target.parent.exists()
        assert self._names(projects) == before

    def test_typing_with_auto_off_writes_recovery_outside_the_designs_folder(
            self, window, projects):
        """Auto reruns the model. It is not what writes recovery.

        With Auto off, pausing after a keystroke still has to put a
        real file in the cache and nothing in the designs folder.
        """
        from kenforma.ui.new_document import BLANK_PART_SOURCE
        window._auto_run_cb.setChecked(False)
        before = self._names(projects)
        startup = window._recovery_file
        assert startup is not None and startup.is_file()
        assert startup.read_text(encoding='utf-8') == BLANK_PART_SOURCE
        window._editor.setText('part = 9\n')
        assert window._recovery_timer.isActive()
        assert not window._run_timer.isActive()
        # The keystroke has not been written yet. The cache still
        # holds the blank Part from startup.
        assert startup.read_text(encoding='utf-8') == BLANK_PART_SOURCE
        window._recovery_timer.timeout.emit()
        window._recovery_timer.stop()
        recovery = window._recovery_file
        assert recovery is not None and recovery.is_file()
        assert recovery.stat().st_size > 0
        assert recovery.read_text(encoding='utf-8') == 'part = 9\n'
        assert projects not in recovery.parents
        assert self._names(projects) == before
        assert list(projects.glob('unsaved_*.kenforma')) == []

    def test_commit_and_commit_and_push_refuse_an_untitled_document(
            self, window, projects, dialogs, monkeypatch):
        """The recovery file is not in the designs repository.

        Ctrl+Shift+G and Commit & Push used to no-op, or say the cache
        was not a git repo. Both refuse before any git command.
        """
        import kenforma.ui.mainwindow as mainwindow

        ran = []
        monkeypatch.setattr(mainwindow.subprocess, 'run',
                            lambda *a, **k: ran.append(list(a)))
        before = self._names(projects)
        window._editor.setText('part = 1\n')
        window._autosave()
        assert window._file_path is None
        assert window._recovery_file is not None
        assert window._recovery_file.is_file()
        assert projects not in window._recovery_file.parents
        dialogs.typed = 'should not commit'

        window._named_commit()
        window._commit_and_push()

        assert dialogs.texts() == [
            'Save the document before committing.',
            'Save the document before committing.',
        ]
        assert 'Not inside a git repository.' not in dialogs.texts()
        assert ran == []
        assert self._names(projects) == before


class TestLoadingAFile:

    @pytest.fixture
    def source(self, tmp_path):
        p = tmp_path / 'loaded.kenforma'
        p.write_text('# hello\n', encoding='utf-8')
        return p

    def test_it_puts_the_text_in_the_editor(self, window, source):
        window._load_file(source)
        assert window._editor.text() == '# hello\n'

    def test_it_becomes_the_active_path(self, window, source):
        window._load_file(source)
        assert window._file_path == source
        assert window._temp_path is None
        assert window._active_path() == source

    def test_it_is_clean_after_loading(self, window, source):
        window._load_file(source)
        assert not window._dirty

    def test_it_lands_in_the_recent_list(self, window, source):
        window._load_file(source)
        assert str(source.resolve()) in window._recent_files()

    def test_it_remembers_the_directory(self, window, source):
        window._load_file(source)
        stored = window._settings().value('lastOpenDir', '', type=str)
        assert stored == str(source.parent.resolve())

    def test_an_unreadable_file_reports_and_changes_nothing(
            self, window, tmp_path, dialogs):
        """A file listed a moment ago can be gone by the time it is
        read. That is a dialog, and the document must not change."""
        before = window._active_path()
        window._load_file(tmp_path / 'not-there.kenforma')
        assert dialogs.titles() == ['Open Error']
        assert window._active_path() == before

    def test_it_announces_the_change(self, window, source):
        seen = []
        window.document_changed.connect(seen.append)
        window._load_file(source)
        assert seen == [source]


class TestSaving:

    def test_saving_an_unsaved_document_asks_where(self, window, monkeypatch):
        """File → Save on a never-saved document is Save As."""
        called = []
        monkeypatch.setattr(window, 'save_document_as',
                            lambda: called.append(True))
        window.save_document()
        assert called == [True]

    def test_saving_a_named_document_writes_it(self, window, tmp_path):
        target = tmp_path / 'saved.kenforma'
        window._file_path = target
        window._editor.setText('part = 1')
        window.save_document()
        assert target.read_text(encoding='utf-8') == 'part = 1'

    def test_save_as_writes_promotes_and_cleans_up(
            self, window, tmp_path, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog
        target = tmp_path / 'promoted.kenforma'
        window._editor.setText('part = 2')
        window._autosave()
        temp = window._temp_path
        assert temp.is_file() and temp.stat().st_size > 0
        monkeypatch.setattr(QFileDialog, 'getSaveFileName',
                            staticmethod(lambda *a, **k: (str(target), '')))
        window.save_document_as()
        assert target.read_text(encoding='utf-8') == 'part = 2'
        assert window._file_path == target
        assert window._temp_path is None
        assert not temp.exists(), 'the recovery file should be cleaned up'
        assert not window._dirty

    def test_save_as_adds_the_extension(self, window, tmp_path, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: (str(tmp_path / 'noext'), '')))
        window.save_document_as()
        assert window._file_path == tmp_path / 'noext.kenforma'

    def test_cancelling_save_as_changes_nothing(self, window):
        before = window._active_path()
        window.save_document_as()      # the trap returns '' -- cancelled
        assert window._active_path() == before
        assert window._file_path is None

    def test_a_write_failure_is_reported(self, window, tmp_path, dialogs):
        window._file_path = tmp_path / 'no-such-dir' / 'x.kenforma'
        window.save_document()
        assert dialogs.titles() == ['Save Error']


# ── Running ───────────────────────────────────────────────────────────────────

class TestRunning:
    """F5. The window's busiest method: it runs the source, updates the
    status bar, the error panel, the viewport, the named-face inspector
    and the drawing preview, and emits a result."""

    # The repo's own example rather than a hand-rolled snippet: it is
    # the shape a user actually types, and it cannot drift away from
    # the kernel API without the example tests noticing first.
    GOOD = BRACKET.read_text(encoding='utf-8')
    BAD = 'this is not python(\n'

    def test_a_good_run_emits_a_result(self, window):
        seen = []
        window.run_result_ready.connect(seen.append)
        window._editor.setText(self.GOOD)
        window._run_now()
        assert len(seen) == 1
        assert seen[0].success, seen[0].errors

    def test_a_good_run_remembers_the_part(self, window):
        window._editor.setText(self.GOOD)
        window._run_now()
        assert window._last_part is not None
        assert window._last_part.name == 'bracket'

    def test_a_failing_run_reports_and_keeps_going(self, window):
        seen = []
        window.run_result_ready.connect(seen.append)
        window._editor.setText(self.BAD)
        window._run_now()
        assert len(seen) == 1
        assert not seen[0].success
        assert seen[0].errors

    def test_an_empty_editor_does_not_run(self, window):
        seen = []
        window.run_result_ready.connect(seen.append)
        window._editor.setText('   \n\n')
        window._run_now()
        assert seen == []

    def test_a_run_cannot_re_enter_itself(self, window):
        """The cancel callback pumps the event loop, so a second F5 can
        land mid-run. The guard makes the second one a no-op."""
        window._editor.setText(self.GOOD)
        window._run_in_progress = True
        seen = []
        window.run_result_ready.connect(seen.append)
        window._run_now()
        assert seen == []

    def test_the_guard_is_released_afterwards(self, window):
        window._editor.setText(self.GOOD)
        window._run_now()
        assert not window._run_in_progress

    def test_the_guard_is_released_after_a_failure(self, window):
        window._editor.setText(self.BAD)
        window._run_now()
        assert not window._run_in_progress

    def test_running_stops_a_pending_auto_run(self, window):
        window._editor.setText(self.GOOD)
        window._run_timer.start(50_000)
        window._run_now()
        assert not window._run_timer.isActive()

    def test_a_debounced_run_of_an_untitled_document_does_not_write(
            self, window, projects):
        """Auto-run builds. It does not Save-As, and it does not write
        the designs folder. Recovery is the recovery timer, not a
        second write from the run."""
        before = window._temp_path.read_bytes()
        names = sorted(p.name for p in projects.iterdir())
        window._editor.setText(self.GOOD)
        window._run_debounced()
        assert window._file_path is None
        assert window._temp_path.read_bytes() == before
        assert sorted(p.name for p in projects.iterdir()) == names

    def test_a_crash_inside_the_run_handler_is_shown_not_raised(
            self, window, monkeypatch):
        """Deliberately broad except in _run: anything escaping is a
        kenforma bug, and the window must survive it."""
        def boom(*args, **kwargs):
            raise RuntimeError('viewport exploded')

        monkeypatch.setattr(window._viewport, 'load_part', boom)
        window._editor.setText(self.GOOD)
        window._run_now()          # must not raise
        assert not window._run_in_progress

    def test_a_crash_inside_the_run_handler_drops_the_drawing_check_basis(
            self, window, monkeypatch):
        """A crashed run leaves nothing fresh to certify: the Check
        Drawing dock goes unavailable, not 'No drawing problems found'."""
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.ui.drawing_check_panel import (
            UNAVAILABLE_STATE,
            CheckBasis,
            drawing_from_window,
        )

        def boom(*args, **kwargs):
            raise RuntimeError('viewport exploded')

        drawing = Drawing(sheet=Sheet.B())
        window._drawing_check_basis = CheckBasis(
            drawing, window._active_path())
        assert drawing_from_window(window) is drawing
        monkeypatch.setattr(window._viewport, 'load_part', boom)
        window._editor.setText(self.GOOD)
        window._run_now()          # must not raise
        assert window._drawing_check_basis is None
        assert drawing_from_window(window) is None
        window._drawing_check_panel.recheck()
        assert window._drawing_check_panel._empty.text() == UNAVAILABLE_STATE

    def _seed_good_check(self, window):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.ui.drawing_check_panel import (
            EMPTY_STATE,
            CheckBasis,
            drawing_from_window,
        )

        drawing = Drawing(sheet=Sheet.B())
        window._drawing_check_basis = CheckBasis(
            drawing, window._active_path())
        assert drawing_from_window(window) is drawing
        window._drawing_check_panel.recheck()
        assert window._drawing_check_panel._empty.text() == EMPTY_STATE
        return drawing

    def test_an_empty_buffer_run_after_a_good_build_is_unavailable(
            self, window):
        """Run on an empty buffer builds nothing: no clean check."""
        from kenforma.ui.drawing_check_panel import (
            UNAVAILABLE_STATE,
            drawing_from_window,
        )

        self._seed_good_check(window)
        window._editor.setText('')
        window._run_now()
        assert window._drawing_check_basis is None
        assert drawing_from_window(window) is None
        window._drawing_check_panel.recheck()
        assert window._drawing_check_panel._empty.text() == UNAVAILABLE_STATE

    def test_the_model_phase_of_a_run_does_not_check_the_last_build(
            self, window, monkeypatch):
        """The runner pumps events; a Re-check then must not certify
        the drawing from before this Run."""
        import kenforma.ui.runner as runner
        from kenforma.ui.drawing_check_panel import (
            UNAVAILABLE_STATE,
            drawing_from_window,
        )

        self._seed_good_check(window)
        real = runner.run_editor_buffer
        seen = []

        def during(*args, **kwargs):
            window._drawing_check_panel.recheck()
            seen.append((
                window._drawing_check_basis,
                drawing_from_window(window),
                window._drawing_check_panel._empty.text(),
            ))
            return real(*args, **kwargs)

        monkeypatch.setattr(runner, 'run_editor_buffer', during)
        window._editor.setText(self.GOOD)
        window._run_now()
        assert seen == [(None, None, UNAVAILABLE_STATE)]

    def test_the_selector_refuses_a_basis_while_a_run_is_in_progress(
            self, window):
        from kenforma.ui.drawing_check_panel import drawing_from_window

        self._seed_good_check(window)
        window._run_in_progress = True
        try:
            assert drawing_from_window(window) is None
        finally:
            window._run_in_progress = False

    def test_an_old_preview_worker_after_an_empty_run_cannot_certify(
            self, window, monkeypatch):
        """Gated worker: a preview started before an empty-buffer Run
        finishes after it. Its result is a stale check generation and
        must set neither the CheckBasis nor the clean label."""
        import threading
        from types import SimpleNamespace

        import kenforma.ui.drawing_preview_controller as controller
        import kenforma.ui.drawing_rebuild_panel as rebuild
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.ui.drawing_check_panel import (
            EMPTY_STATE,
            UNAVAILABLE_STATE,
        )

        drawing = Drawing(sheet=Sheet.B())
        gate = threading.Event()
        gate.set()

        def render(path, drawing=None, **kwargs):
            assert gate.wait(5)
            return SimpleNamespace(ok=True, drawing=drawing_built,
                                   skips=[], warnings=[])

        drawing_built = drawing
        monkeypatch.setattr(controller, 'render_drawing', render)
        monkeypatch.setattr(window, '_on_drawing_rendered',
                            lambda result: None)
        delivered = []
        real_deliver = rebuild.deliver_rebuild_result

        def deliver(host, payload):
            real_deliver(host, payload)
            delivered.append(payload)

        monkeypatch.setattr(rebuild, 'deliver_rebuild_result', deliver)
        panel = window._drawing_check_panel
        path = window._active_path()

        # A good build first: the positive path still certifies.
        rebuild.schedule_preview_rebuild(window, path, None)
        assert _wait_until(lambda: len(delivered) == 1, timeout_ms=5000)
        assert window._drawing_check_basis is not None
        panel.recheck()
        assert panel._empty.text() == EMPTY_STATE

        # Gate the next worker, then Run an empty buffer, then release.
        gate.clear()
        rebuild.schedule_preview_rebuild(window, path, None)
        window._editor.setText('')
        window._run_now()
        gate.set()
        assert _wait_until(lambda: len(delivered) == 2, timeout_ms=5000)
        assert window._drawing_check_basis is None
        assert panel._empty.text() == UNAVAILABLE_STATE
        panel.recheck()
        assert panel._empty.text() == UNAVAILABLE_STATE


class TestEscCancelsASolve:

    def _press_escape(self, window):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QKeyEvent
        event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape,
                          Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(event)
        return event

    def test_escape_during_a_run_requests_cancellation(self, window):
        window._run_in_progress = True
        event = self._press_escape(window)
        assert window._run_cancel_requested
        assert event.isAccepted()

    def test_escape_outside_a_run_does_nothing(self, window):
        window._run_in_progress = False
        self._press_escape(window)
        assert not window._run_cancel_requested

    def test_a_run_clears_a_stale_cancel_request(self, window):
        window._run_cancel_requested = True
        window._editor.setText(TestRunning.GOOD)
        window._run_now()
        assert not window._run_cancel_requested


# ── Autosave and git ──────────────────────────────────────────────────────────

class TestAutosave:

    def test_it_writes_the_editor_text_to_the_active_path(self, window):
        window._editor.setText('part = 1')
        window._autosave()
        assert window._temp_path.read_text(encoding='utf-8') == 'part = 1'

    def test_it_writes_to_the_saved_file_once_there_is_one(
            self, window, tmp_path):
        target = tmp_path / 'saved.kenforma'
        target.write_text('', encoding='utf-8')
        window._file_path = target
        window._editor.setText('part = 2')
        window._autosave()
        assert target.read_text(encoding='utf-8') == 'part = 2'

    def test_no_active_path_is_a_no_op(self, window):
        window._file_path = None
        window._temp_path = None
        window._autosave()          # must not raise

    def test_an_unwritable_path_is_swallowed(self, window, tmp_path):
        """Autosave is silent by design: it fires every 500ms and must
        never interrupt typing with a dialog."""
        window._file_path = tmp_path / 'no-such-dir' / 'x.kenforma'
        window._temp_path = None
        window._autosave()          # must not raise


class TestGitIntegration:

    def test_it_finds_the_repo_a_file_sits_in(self, window, tmp_path):
        repo = tmp_path / 'repo'
        (repo / '.git').mkdir(parents=True)
        deep = repo / 'a' / 'b'
        deep.mkdir(parents=True)
        assert window._git_repo(deep / 'part.kenforma') == repo

    def test_a_file_outside_any_repo_has_none(self, window, tmp_path):
        loose = tmp_path / 'loose'
        loose.mkdir()
        assert window._git_repo(loose / 'part.kenforma') is None

    def test_no_path_has_no_repo(self, window):
        assert window._git_repo(None) is None

    def test_autosaving_outside_a_repo_is_a_no_op(self, window, tmp_path):
        loose = tmp_path / 'loose'
        loose.mkdir()
        window._file_path = loose / 'part.kenforma'
        window._editor.setText('x = 1')
        window._autosave()              # must not raise
        assert window._file_path.read_text(encoding='utf-8') == 'x = 1'

    def test_autosave_writes_the_file_and_commits_nothing(self, window,
                                                          tmp_path):
        """Andrew's decision of 2026-09-09: no automatic git commits
        anywhere. This used to end with ``_git_commit('autosave')``, so
        every debounced run added a commit the author did not ask for,
        in whatever repository the open file happened to be in.

        The save is the point and stays: work is not lost because it is
        on disk, not because it is in a commit nobody wanted."""
        import subprocess
        repo = tmp_path / 'realrepo'
        repo.mkdir()
        for args in (['init'], ['config', 'user.email', 'test@example.com'],
                     ['config', 'user.name', 'Test']):
            subprocess.run(['git', *args], cwd=repo, capture_output=True)
        target = repo / 'part.kenforma'
        target.write_text('part = 1', encoding='utf-8')
        window._file_path = target
        window._editor.setText('part = 2')

        window._autosave()

        assert target.read_text(encoding='utf-8') == 'part = 2'
        log = subprocess.run(['git', 'log', '--oneline'], cwd=repo,
                             capture_output=True, text=True)
        assert log.stdout.strip() == '', (
            f'autosave committed: {log.stdout!r}')

    def test_a_run_commits_nothing_either(self, window, tmp_path,
                                          monkeypatch):
        """The debounced run is where the autosave commit came from, so
        the whole path is asserted rather than just the method."""
        import kenforma.ui.mainwindow as mainwindow

        ran = []
        monkeypatch.setattr(mainwindow.subprocess, 'run',
                            lambda *a, **k: ran.append(a))
        window._file_path = tmp_path / 'part.kenforma'
        window._editor.setText('x = 1')
        window._run_debounced()
        assert ran == []


class TestTheProjectsDirectory:

    def test_the_setting_wins_when_it_exists(self, window, projects):
        assert window._projects_dir() == projects

    def test_a_stale_setting_falls_back_to_the_default(
            self, window, tmp_path, settings_file):
        from PyQt6.QtCore import QSettings
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(tmp_path / 'deleted'))
        s.sync()
        assert window._projects_dir() == Path.home() / 'kenforma-designs'

    def test_it_is_created_on_demand(self, window, tmp_path, settings_file):
        from PyQt6.QtCore import QSettings
        fresh = tmp_path / 'fresh-projects'
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(fresh))
        s.sync()
        # Not in the settings' eyes until it exists, so the default is
        # what _ensure_projects_dir creates; either way it must exist.
        made = window._ensure_projects_dir()
        assert made.is_dir()

    def test_a_new_projects_dir_gets_a_gitignore(self, window, tmp_path,
                                                 settings_file, monkeypatch):
        home = tmp_path / 'newhome'
        home.mkdir()
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        from PyQt6.QtCore import QSettings
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.remove('projectsDir')
        s.sync()
        made = window._ensure_projects_dir()
        assert (made / '.gitignore').is_file()
        assert 'ITAR' in (made / '.gitignore').read_text(encoding='utf-8')

    def test_an_unwritable_recovery_dir_falls_back_to_a_temp_file(
            self, window, monkeypatch):
        """A read-only cache must not drop the only copy of the work,
        and it must not invent a zero-byte file when there is none."""
        real_mkdir = Path.mkdir
        target = window._recovery_dir()

        def boom(self, *args, **kwargs):
            if self == target:
                raise OSError('read-only filesystem')
            return real_mkdir(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'mkdir', boom)
        window._new_temp_file()
        assert window._temp_path is not None
        assert not window._temp_path.exists()

        window._editor.setText('part = 1\n')
        window._autosave()
        assert window._temp_path.is_file()
        assert window._temp_path.stat().st_size > 0
        assert window._temp_path.suffix == '.kenforma'
        assert window._temp_path.parent != target
        assert window._temp_path.read_text(encoding='utf-8') == 'part = 1\n'


# ── The named-face inspector ──────────────────────────────────────────────────

class TestTheNamedFaceDock:

    class Result:
        def __init__(self, part=None, assembly=None, success=True):
            self.part = part
            self.assembly = assembly
            self.success = success

    @pytest.fixture
    def part(self):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(BRACKET))
        assert result.success, result.errors
        return result.part

    def test_it_is_visible_by_default(self, window):
        assert not window._named_face_dock.isHidden()

    def test_a_successful_part_run_fills_it(self, window, part):
        window._update_named_faces(self.Result(part=part))
        assert window._named_face_panel._tree.topLevelItemCount() > 0

    def test_a_failed_run_empties_it(self, window, part):
        window._update_named_faces(self.Result(part=part))
        window._update_named_faces(self.Result(part=part, success=False))
        assert window._named_face_panel._tree.topLevelItemCount() == 0

    def test_an_assembly_run_empties_it(self, window, part):
        """An assembly has no single face registry to describe."""
        window._update_named_faces(self.Result(part=part))
        window._update_named_faces(
            self.Result(part=part, assembly=object()))
        assert window._named_face_panel._tree.topLevelItemCount() == 0

    def test_a_result_with_no_part_empties_it(self, window, part):
        window._update_named_faces(self.Result(part=part))
        window._update_named_faces(self.Result(part=None))
        assert window._named_face_panel._tree.topLevelItemCount() == 0

    def test_undo_re_lists_it(self, window, part):
        window._reload_named_faces(part)
        assert window._named_face_panel._tree.topLevelItemCount() > 0
        window._reload_named_faces(None)
        assert window._named_face_panel._tree.topLevelItemCount() == 0

    def test_toggling_it_is_remembered(self, window):
        """Driven through the dock's own toggle action, which is what
        both the View menu and the dock's close button use.

        The action starts unchecked here: its checked state mirrors
        ``isVisible()``, and nothing is visible in a window that was
        never shown. So this drives it on, then off, which exercises
        both directions of the connection.
        """
        window._named_faces_action.setChecked(True)
        assert str(window._settings().value('namedFacesVisible')).lower() \
            in ('true', '1')
        window._named_faces_action.setChecked(False)
        assert str(window._settings().value('namedFacesVisible')).lower() \
            in ('false', '0')

    def test_the_stored_choice_is_honoured_at_startup(
            self, qapp, tmp_path, settings_file, projects, monkeypatch):
        from PyQt6.QtCore import QSettings
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(projects))
        s.setValue('namedFacesVisible', False)
        s.sync()
        monkeypatch.setattr(
            KenformaMainWindow, '_settings',
            lambda self: QSettings(str(settings_file),
                                   QSettings.Format.IniFormat))
        home = tmp_path / 'home2'
        home.mkdir()
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        # Recovery follows XDG_CACHE_HOME / LOCALAPPDATA when set. Pin
        # both off so this window does not write the real cache, and
        # close through closing() so the blank-Part file is dropped.
        monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
        w = KenformaMainWindow()
        try:
            assert w._named_face_dock.isHidden()
        finally:
            closing(w)
            w.deleteLater()


# ── The feature DAG ───────────────────────────────────────────────────────────

class TestTheFeatureDagDock:

    class Result:
        def __init__(self, part=None, assembly=None, success=True):
            self.part = part
            self.assembly = assembly
            self.success = success

    @pytest.fixture
    def part(self):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(BRACKET))
        assert result.success, result.errors
        return result.part

    def test_it_is_visible_by_default(self, window):
        assert not window._feature_dag_dock.isHidden()

    def test_a_successful_part_run_fills_it(self, window, part):
        window._update_feature_dag(self.Result(part=part))
        assert window._feature_dag_panel._tree.topLevelItemCount() > 0
        assert window._feature_dag_panel.dag.edges

    def test_a_failed_run_empties_it(self, window, part):
        window._update_feature_dag(self.Result(part=part))
        window._update_feature_dag(self.Result(part=part, success=False))
        assert window._feature_dag_panel._tree.topLevelItemCount() == 0

    def test_an_assembly_run_empties_it(self, window, part):
        window._update_feature_dag(self.Result(part=part))
        window._update_feature_dag(
            self.Result(part=part, assembly=object()))
        assert window._feature_dag_panel._tree.topLevelItemCount() == 0

    def test_undo_re_lists_it(self, window, part):
        window._reload_feature_dag(part)
        assert window._feature_dag_panel._tree.topLevelItemCount() > 0
        window._reload_feature_dag(None)
        assert window._feature_dag_panel._tree.topLevelItemCount() == 0

    def test_toggling_it_is_remembered(self, window):
        window._feature_dag_action.setChecked(True)
        assert str(window._settings().value('featureDagVisible')).lower() \
            in ('true', '1')
        window._feature_dag_action.setChecked(False)
        assert str(window._settings().value('featureDagVisible')).lower() \
            in ('false', '0')

    def test_the_dag_survives_a_window_without_the_panel(self, window):
        panel = window._feature_dag_panel
        try:
            del window._feature_dag_panel
            window._reload_feature_dag(None)
            window._update_feature_dag(object())
            window._sync_feature_dag_selection('Boss1')
        finally:
            window._feature_dag_panel = panel


# ── The drawing dock ──────────────────────────────────────────────────────────

KENDRAW = REPO_ROOT / 'drawings' / 'bracket.kendraw'


def _panel_text(panel) -> str:
    """Everything the error panel is showing: its headline and body."""
    return f'{panel._title.text()}\n{panel._body.toPlainText()}'


class TestTheDrawingDock:
    """Suggest dimensions and the SVG/PDF exports only apply to
    ``.kendraw`` files, and the actions say so when they are off."""

    def test_it_starts_hidden(self, window):
        assert window._suggest_dock.isHidden()

    def test_suggest_is_off_for_a_part(self, window, tmp_path):
        window._update_drawing_target(tmp_path / 'part.kenforma')
        assert not window._suggest_action.isEnabled()

    def test_suggest_is_on_for_a_drawing(self, window):
        window._update_drawing_target(KENDRAW)
        assert window._suggest_action.isEnabled()

    def test_the_exports_follow_the_same_rule(self, window, tmp_path):
        window._update_drawing_target(KENDRAW)
        assert window._export_svg_action.isEnabled()
        assert window._export_pdf_action.isEnabled()
        assert window._export_dxf2013_action.isEnabled()
        assert window._export_dwg_converter_action.isEnabled()
        window._update_drawing_target(tmp_path / 'part.kenforma')
        assert not window._export_svg_action.isEnabled()
        assert not window._export_pdf_action.isEnabled()
        assert not window._export_dxf2013_action.isEnabled()
        assert not window._export_dwg_converter_action.isEnabled()

    def test_a_disabled_action_says_why(self, window, tmp_path):
        window._update_drawing_target(tmp_path / 'part.kenforma')
        assert '.kendraw' in window._suggest_action.toolTip()
        assert '.kendraw' in window._export_svg_action.toolTip()

    def test_opening_a_drawing_enables_it(self, window, tmp_path):
        """The wiring, not just the method: document_changed drives it."""
        target = tmp_path / 'copy.kendraw'
        target.write_text(KENDRAW.read_text(encoding='utf-8'),
                          encoding='utf-8')
        window.document_changed.emit(target)
        assert window._suggest_action.isEnabled()

    def test_suggesting_without_a_drawing_refuses(self, window, tmp_path):
        window._update_drawing_target(tmp_path / 'part.kenforma')
        window._suggest_dimensions()
        assert window._suggest_dock.isHidden(), 'nothing to suggest for'

    def test_a_suggest_error_reaches_both_places(self, window):
        window._on_suggest_error('the pipeline refused')
        assert 'the pipeline refused' in _panel_text(window._error_panel)


# ── Drawing preview ───────────────────────────────────────────────────────────

class TestTheDrawingPreview:

    class Rendered:
        def __init__(self, ok=True, error='', detail='', skips=(),
                     warnings=()):
            self.ok = ok
            self.error = error
            self.detail = detail
            self.skips = list(skips)
            self.warnings = list(warnings)

    def test_a_part_file_clears_the_preview(self, window, tmp_path):
        """No .kendraw open means no sheet to show."""
        window._file_path = tmp_path / 'part.kenforma'
        window._render_drawing_preview()
        assert getattr(window, '_draw_worker', None) is None

    def test_a_failed_render_is_reported(self, window):
        window._on_drawing_rendered(
            self.Rendered(ok=False, error='pythonocc-core is not installed',
                          detail='pip install ...'))
        assert 'pythonocc-core' in _panel_text(window._error_panel)

    def test_skipped_annotations_are_listed(self, window):
        window._on_drawing_rendered(
            self.Rendered(skips=['Annotation skipped: no such face']))
        assert 'no such face' in _panel_text(window._error_panel)

    def test_a_clean_render_says_nothing(self, window):
        window._error_panel.clear()
        window._on_drawing_rendered(self.Rendered())
        assert _panel_text(window._error_panel).strip() == ''

    def test_a_part_file_does_not_start_a_rebuild(self, window, tmp_path):
        """The window used to clear ``_draw_worker`` from a finished slot.

        That slot is gone. The preview no longer starts
        ``_DrawingRenderWorker`` from the window. A part file starts
        neither that attribute nor a rebuild scheduler.
        """
        window._file_path = tmp_path / 'part.kenforma'
        window._render_drawing_preview()
        assert getattr(window, '_draw_worker', None) is None
        assert getattr(window, '_rebuild_scheduler', None) is None


# ── What the error panel puts in its headline ─────────────────────────────────

class TestTheErrorHeadline:
    """Regression, found by the drawing-preview tests above.

    ``show_error(message, detail)`` builds the headline from the
    detail's last line, falling back to the message. The fallback never
    fired, because the parser returned everything up to the first colon
    of *any* last line -- so a detail that is not a traceback ("pip
    install pythonocc-core") became the headline and the real message
    was shown nowhere. The parser now recognises only an identifier
    followed by a colon, which is what an exception line looks like.
    """

    def test_a_real_exception_type_still_wins(self, window):
        window._error_panel.show_error(
            'run failed',
            'Traceback (most recent call last):\n'
            '  File "x.py", line 2\n'
            'ValueError: bad units\n')
        assert 'ValueError' in window._error_panel._title.text()

    def test_a_dotted_custom_exception_still_wins(self, window):
        window._error_panel.show_error(
            'run failed',
            'kenforma.units.DimensionMismatch: inch vs degree\n')
        assert 'DimensionMismatch' in window._error_panel._title.text()

    def test_prose_detail_leaves_the_message_as_the_headline(self, window):
        window._error_panel.show_error(
            'Drawing preview: pythonocc-core is not installed',
            'pip install pythonocc-core to render drawings')
        assert 'pythonocc-core is not installed' in \
            window._error_panel._title.text()

    def test_the_detail_is_still_in_the_body(self, window):
        window._error_panel.show_error(
            'Drawing preview: pythonocc-core is not installed',
            'pip install pythonocc-core to render drawings')
        assert 'pip install' in window._error_panel._body.toPlainText()

    def test_a_message_with_no_detail_is_unchanged(self, window):
        window._error_panel.show_error('the pipeline refused')
        assert 'the pipeline refused' in _panel_text(window._error_panel)


# ── Where the dialogs open ────────────────────────────────────────────────────

class TestDialogDirectories:
    """The rules live in kenforma.ui._dialog_dirs and are tested there
    without Qt; these pin that the window supplies the right values."""

    def test_the_open_dialog_starts_beside_the_open_file(
            self, window, tmp_path):
        here = tmp_path / 'work'
        here.mkdir()
        window._file_path = here / 'part.kenforma'
        assert window._start_dir() == str(here)

    def test_without_a_file_it_uses_the_remembered_directory(
            self, window, tmp_path):
        remembered = tmp_path / 'elsewhere'
        remembered.mkdir()
        window._file_path = None
        window._remember_open_dir(remembered / 'x.kenforma')
        assert window._start_dir() == str(remembered)

    def test_with_nothing_remembered_it_uses_the_projects_dir(
            self, window, projects):
        window._file_path = None
        assert window._start_dir() == str(projects)

    def test_export_remembers_its_own_directory(self, window, tmp_path):
        exports = tmp_path / 'step-out'
        exports.mkdir()
        window._remember_export_dir(exports / 'part.step')
        assert window._export_dir() == str(exports)

    def test_an_export_does_not_move_the_document_directory(
            self, window, tmp_path):
        docs = tmp_path / 'docs'
        docs.mkdir()
        exports = tmp_path / 'step-out'
        exports.mkdir()
        window._file_path = None
        window._remember_open_dir(docs / 'part.kenforma')
        window._remember_export_dir(exports / 'part.step')
        assert window._start_dir() == str(docs)

    def test_the_first_export_starts_where_the_documents_are(
            self, window, projects):
        window._file_path = None
        assert window._export_dir() == str(projects)

    def test_no_path_leaves_the_stored_value_alone(self, window, tmp_path):
        """``dir_to_remember`` returns None when there is nothing to
        resolve, and the window must then leave the stored directory
        as it was rather than overwriting it with an empty string.

        Two shapes that look unresolvable are deliberately not used
        here, because neither is: a NUL byte and ``Path('')`` both
        resolve to the working directory, so a test built on either
        would pass while proving nothing."""
        kept = tmp_path / 'kept'
        kept.mkdir()
        window._remember_open_dir(kept / 'part.kenforma')
        window._remember_open_dir(None)
        assert window._settings().value('lastOpenDir', '', type=str) == \
            str(kept)


# ── STEP export ───────────────────────────────────────────────────────────────

class TestStepExport:
    """Export → STEP. Round four found this dead since the root commit
    because of an import; these drive the branches around it."""

    def test_it_refuses_without_a_part(self, window, dialogs):
        window._last_part = None
        window._export_step()
        assert dialogs.titles() == ['Export']
        assert 'Run first' in dialogs.texts()[0]

    def test_cancelling_the_dialog_does_nothing(self, window, dialogs):
        window._last_part = object()
        window._export_step()          # the trap returns '' -- cancelled
        assert dialogs.shown == []

    def test_an_export_control_refusal_is_explained(
            self, window, monkeypatch, dialogs, tmp_path):
        from PyQt6.QtWidgets import QFileDialog
        from kenforma.export.step import ITARViolationError

        def refuse(*args, **kwargs):
            raise ITARViolationError('bracket is ITAR CONTROLLED')

        monkeypatch.setattr('kenforma.export.export_step', refuse)
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: (str(tmp_path / 'o.step'), '')))
        window._last_part = object()
        window._export_step()
        assert dialogs.titles() == ['Export Refused — Export Controlled']
        assert 'ITAR' in dialogs.texts()[0]

    def test_a_missing_backend_is_explained(
            self, window, monkeypatch, dialogs, tmp_path):
        from PyQt6.QtWidgets import QFileDialog
        from kenforma.export.step import ExportUnavailableError

        def unavailable(*args, **kwargs):
            raise ExportUnavailableError('pythonocc-core is not installed')

        monkeypatch.setattr('kenforma.export.export_step', unavailable)
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: (str(tmp_path / 'o.step'), '')))
        window._last_part = object()
        window._export_step()
        assert dialogs.titles() == ['Export Unavailable']

    def test_a_successful_export_remembers_the_directory(
            self, window, monkeypatch, tmp_path):
        from PyQt6.QtWidgets import QFileDialog

        class Result:
            success = True
            path = 'out.step'
            file_size_bytes = 1234

        out = tmp_path / 'step-out'
        out.mkdir()
        monkeypatch.setattr('kenforma.export.export_step',
                            lambda *a, **k: Result())
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: (str(out / 'o.step'), '')))
        window._last_part = object()
        window._export_step()
        assert window._export_dir() == str(out)

    def test_a_failed_export_does_not_move_the_directory(
            self, window, monkeypatch, tmp_path, dialogs):
        from PyQt6.QtWidgets import QFileDialog

        class Result:
            success = False
            errors = ['the solid could not be rebuilt']

        out = tmp_path / 'step-out'
        out.mkdir()
        before = window._export_dir()
        monkeypatch.setattr('kenforma.export.export_step',
                            lambda *a, **k: Result())
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: (str(out / 'o.step'), '')))
        window._last_part = object()
        window._export_step()
        assert dialogs.titles() == ['Export Failed']
        assert window._export_dir() == before

    def test_an_assembly_in_the_viewport_is_what_is_exported(
            self, window, monkeypatch, tmp_path):
        from PyQt6.QtWidgets import QFileDialog

        seen = {}

        class Result:
            success = True
            path = 'out.step'
            file_size_bytes = 1

        def capture(target, path):
            seen['target'] = target
            seen['path'] = path
            return Result()

        out = tmp_path / 'asm-out'
        out.mkdir()
        monkeypatch.setattr('kenforma.export.export_step', capture)
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: (str(out / 'o.step'), '')))
        window._last_part = object()
        assembly = object()
        window._viewport._assembly = assembly
        window._export_step()
        assert seen['target'] is assembly


# ── Undo and redo ─────────────────────────────────────────────────────────────

def _edit_menu(window):
    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None:
            continue
        if action.text().replace('&', '') == 'Edit':
            return menu
    raise AssertionError('Edit menu not found')


def _editor_owns_focus(editor) -> bool:
    focused = QApplication.focusWidget()
    return focused is editor or (
        focused is not None and editor.isAncestorOf(focused))


def _activate_and_focus_editor(window, editor) -> None:
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    editor.setFocus(Qt.FocusReason.OtherFocusReason)
    assert _wait_until(lambda: _editor_owns_focus(editor))
    assert window._editor_is_focused()


def _send_editor_history_key(editor, *, redo: bool = False,
                             auto_repeat: bool = False,
                             ctrl_y: bool = False) -> None:
    """Real Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y: ShortcutOverride, then KeyPress.

    Does not call ``_undo_from_keyboard``. QScintilla accepts the
    override for Undo; the editor's ``event()`` must take it.
    Ctrl+Y is redo (E04). ``ctrl_y`` wins over ``redo``.
    """
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    if ctrl_y:
        key = Qt.Key.Key_Y
        mods = Qt.KeyboardModifier.ControlModifier
    else:
        key = Qt.Key.Key_Z
        mods = Qt.KeyboardModifier.ControlModifier
        if redo:
            mods |= Qt.KeyboardModifier.ShiftModifier
    for kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
        QApplication.sendEvent(
            editor,
            QKeyEvent(kind, key, mods, '', auto_repeat, 1),
        )


def _wait_error_panel_sync(predicate) -> None:
    """Wait until the 150 ms panel-sync Run has finished.

    A fixed ``qWait(ERROR_PANEL_SYNC_MS + 50)`` loses under ``-n 4``:
    the timer fires, but ``_run_now`` of the restored box is still
    going when the extra 50 ms ends. This file's ``_wait_until`` is
    the qWaitUntil / qtbot.waitUntil stand-in (timeout 2000 ms).
    """
    assert _wait_until(predicate, timeout_ms=2000)


class _SourceUndoStack:
    """Duck-typed stand-in. ``SourceUndoStack`` is not on this base."""

    class Command:
        def __init__(self, label, before, after):
            self.label = label
            self.before = before
            self.after = after

    def __init__(self):
        self.undo_items = []
        self.redo_items = []

    def push(self, label, before, after):
        self.undo_items.append(self.Command(label, before, after))
        self.redo_items.clear()

    def peek_undo(self):
        return self.undo_items[-1] if self.undo_items else None

    def peek_redo(self):
        return self.redo_items[-1] if self.redo_items else None

    def undo(self):
        if not self.undo_items:
            return None
        command = self.undo_items.pop()
        self.redo_items.append(command)
        return command

    def redo(self):
        if not self.redo_items:
            return None
        command = self.redo_items.pop()
        self.undo_items.append(command)
        return command


class TestUndoRedo:
    """Edit ▸ Undo works on the Part. Ctrl+Z follows focus."""

    class Part:
        def __init__(self, can_undo=False, can_redo=False):
            self.can_undo = can_undo
            self.can_redo = can_redo
            self.calls = []

        def undo(self):
            self.calls.append('undo')

        def redo(self):
            self.calls.append('redo')

    class Buffer:
        def __init__(self, can_undo=True, can_redo=True):
            self.can_undo = can_undo
            self.can_redo = can_redo
            self.calls = []

        def isUndoAvailable(self):
            return self.can_undo

        def isRedoAvailable(self):
            return self.can_redo

        def undo(self):
            self.calls.append('undo')

        def redo(self):
            self.calls.append('redo')

    def test_undo_is_off_without_a_part(self, window):
        window._last_part = None
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

    def test_the_keyboard_stays_on_when_the_menu_is_off(self, window):
        """An empty Part stack must not swallow Ctrl+Z in the editor."""
        window._last_part = None
        window._refresh_undo_redo_actions()
        assert window._undo_key_action.isEnabled()
        assert not window._redo_key_action.isEnabled()

    def test_undo_is_on_when_the_part_has_history(self, window):
        window._last_part = self.Part(can_undo=True)
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

    def test_redo_is_on_after_an_undo(self, window):
        window._last_part = self.Part(can_redo=True)
        window._refresh_undo_redo_actions()
        assert window._redo_action.isEnabled()

    def test_undo_calls_the_part(self, window, monkeypatch):
        part = self.Part(can_undo=True)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        window._undo()
        assert part.calls == ['undo']

    def test_redo_calls_the_part(self, window, monkeypatch):
        part = self.Part(can_redo=True)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        window._redo()
        assert part.calls == ['redo']

    def test_the_menu_undoes_the_part_even_when_the_editor_has_focus(
            self, window, monkeypatch):
        """Edit ▸ Undo is program regardless of focus."""
        part = self.Part(can_undo=True)
        buffer = self.Buffer()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
        window._last_part = part
        window._editor = buffer
        window._undo()
        assert part.calls == ['undo']
        assert buffer.calls == []

    @pytest.mark.xdist_group('real_display_focus')
    def test_edit_menu_undo_with_editor_focus_does_not_undo_the_part(
            self, window, qapp, monkeypatch):
        """Lead B7b — Edit ▸ Undo undoes the newest typed step, not the Part."""
        from PyQt6.QtTest import QTest

        edit_menu = _edit_menu(window)
        assert window._undo_action in edit_menu.actions()
        assert window._redo_action in edit_menu.actions()

        part = self.Part(can_undo=True, can_redo=True)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        editor = window._editor
        before = 'part = Part(name="t")\n'
        editor.setText(before)
        _activate_and_focus_editor(window, editor)
        QTest.keyClicks(editor, 'x')
        qapp.processEvents()
        typed = editor.text()
        assert typed != before
        edit_menu.aboutToShow.emit()
        assert window._undo_action.isEnabled()
        window._undo_action.trigger()
        qapp.processEvents()
        # B7b: typed edit is the newest shared step; menu Undo
        # undoes it. The Part stack is older.
        assert part.calls == []
        assert editor.text() == before

        edit_menu.aboutToShow.emit()
        assert window._redo_action.isEnabled()
        window._redo_action.trigger()
        qapp.processEvents()
        assert part.calls == []
        assert editor.text() == typed

    def test_keyboard_undo_in_the_editor_is_the_buffer(
            self, window, monkeypatch):
        part = self.Part(can_undo=True)
        buffer = self.Buffer()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
        window._last_part = part
        window._editor = buffer
        window._undo_from_keyboard()
        assert buffer.calls == ['undo']
        assert part.calls == []

    def test_editor_delivered_ctrl_z_undoes_the_buffer_when_viewport_has_focus(
            self, window, monkeypatch):
        """#3088: a key that arrived on the editor is a buffer step.

        #3020 routes ``KenformaEditor.event`` through
        ``_history_from_editor_key`` → ``_undo_from_keyboard``. After
        #3043 / #3059 the viewport often owns launch focus, so
        ``_editor_is_focused()`` is false. The key still arrived on
        the editor; one undo must be the buffer, not the Part.
        """
        part = self.Part(can_undo=True)
        buffer = self.Buffer()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._last_part = part
        window._editor = buffer
        window._history_from_editor_key(redo=False)
        assert buffer.calls == ['undo']
        assert part.calls == []
        # B1: the try/finally flag must be off after return, so a
        # later window-action Ctrl+Z is the Part again. Deleting the
        # finally reset leaves the flag set and this stays on the
        # buffer.
        window._undo_from_keyboard()
        assert window._history_key_arrived_on_editor() is False
        assert part.calls == ['undo']
        assert buffer.calls == ['undo']

    def test_editor_delivered_ctrl_shift_z_redoes_the_buffer_when_viewport_has_focus(
            self, window, monkeypatch):
        """#3088: the matching redo chord stays a buffer step."""
        part = self.Part(can_redo=True)
        buffer = self.Buffer()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._last_part = part
        window._editor = buffer
        window._history_from_editor_key(redo=True)
        assert buffer.calls == ['redo']
        assert part.calls == []
        window._redo_from_keyboard()
        assert window._history_key_arrived_on_editor() is False
        assert part.calls == ['redo']
        assert buffer.calls == ['redo']

    def test_keyboard_undo_in_the_viewport_is_the_part(
            self, window, monkeypatch):
        part = self.Part(can_undo=True)
        buffer = self.Buffer()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._last_part = part
        window._editor = buffer
        window._undo_from_keyboard()
        assert part.calls == ['undo']
        assert buffer.calls == []

    def test_keyboard_undo_in_chrome_is_the_chrome_stack(
            self, window, monkeypatch):
        part = self.Part(can_undo=True)
        buffer = self.Buffer()

        class Chrome:
            def __init__(self):
                self.can_undo = True
                self.calls = []

            def undo(self):
                self.calls.append('undo')

        chrome = Chrome()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: True)
        monkeypatch.setattr(window, '_chrome_undo_stack', lambda: chrome)
        window._last_part = part
        window._editor = buffer
        window._undo_from_keyboard()
        assert chrome.calls == ['undo']
        assert part.calls == []
        assert buffer.calls == []

    def test_keyboard_redo_follows_the_same_split(self, window, monkeypatch):
        part = self.Part(can_redo=True)
        buffer = self.Buffer()
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
        window._last_part = part
        window._editor = buffer
        window._redo_from_keyboard()
        assert buffer.calls == ['redo']
        assert part.calls == []
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._redo_from_keyboard()
        assert part.calls == ['redo']

    def test_undo_with_nothing_to_undo_is_a_no_op(self, window):
        part = self.Part(can_undo=False)
        window._last_part = part
        window._undo()
        assert part.calls == []

    def test_undo_without_a_part_is_a_no_op(self, window):
        window._last_part = None
        window._undo()          # must not raise
        window._redo()

    @pytest.mark.xdist_group('real_display_focus')
    def test_window_undo_redo_uses_source_undo_and_keeps_a_stale_command(
            self, window, qapp, monkeypatch, qtbot):
        """Ctrl+Z / Ctrl+Shift+Z go through the keyboard actions.

        Edit ▸ Undo stays on the Part. The keyboard actions are the
        window path that calls ``source_undo_step``. A matching buffer
        round-trips through those actions. After the editor's own
        undo, the command no longer matches, so the next window Undo
        leaves it on the stack and does not ``setText``.
        """
        pytest.importorskip('PyQt6')
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication

        class Command:
            def __init__(self, label, before, after):
                self.label = label
                self.before = before
                self.after = after

        class Stack:
            def __init__(self):
                self.undo_items = []
                self.redo_items = []

            def push(self, label, before, after):
                self.undo_items.append(Command(label, before, after))
                self.redo_items.clear()

            def peek_undo(self):
                return self.undo_items[-1] if self.undo_items else None

            def peek_redo(self):
                return self.redo_items[-1] if self.redo_items else None

            def undo(self):
                if not self.undo_items:
                    return None
                command = self.undo_items.pop()
                self.redo_items.append(command)
                return command

            def redo(self):
                if not self.redo_items:
                    return None
                command = self.redo_items.pop()
                self.undo_items.append(command)
                return command

        editor = window._editor
        original = 'alpha beta'
        editor.setText(original)
        editor.setModified(False)
        stack = Stack()
        window._source_undo = stack
        assert editor.replace_span(
            0, 5, 'alpha', 'ALPHA', label='move', source_undo=stack,
        ) is None
        after = editor.text()
        assert after == 'ALPHA beta'
        command = stack.peek_undo()
        assert command.before == original
        assert command.after == after

        part = self.Part(can_undo=True, can_redo=True)
        monkeypatch.setattr(window._viewport, 'load_part', lambda p: None)
        window._last_part = part
        # Product focus is not wrong: _editor_is_focused reports the
        # real focus widget. On xcb the window is not active after
        # show() + setFocus + processEvents, so this test used to
        # fail at that assert. Activate, raise, then wait.
        window.show()
        window.activateWindow()
        window.raise_()
        editor.setFocus(Qt.FocusReason.OtherFocusReason)
        qtbot.waitUntil(lambda: window._editor_is_focused(), timeout=2000)
        focused = QApplication.focusWidget()
        assert window._editor_is_focused()
        assert focused is editor or (
            focused is not None and editor.isAncestorOf(focused))

        written = []
        real_set_text = editor.setText

        def trap(text):
            written.append(text)
            return real_set_text(text)

        editor.setText = trap
        window._undo_key_action.trigger()
        qapp.processEvents()
        assert editor.text() == original
        assert written == []
        assert stack.peek_undo() is None
        assert stack.peek_redo() is command
        assert part.calls == []

        window._redo_key_action.trigger()
        qapp.processEvents()
        assert editor.text() == after
        assert written == []
        assert stack.peek_undo() is command
        assert part.calls == []

        # The editor's own undo, not the window action. Ctrl+Z is the
        # window shortcut, so this is the QScintilla call that shortcut
        # would have made on a bare editor. The command stays.
        editor.undo()
        qapp.processEvents()
        assert editor.text() == original
        assert stack.peek_undo() is command
        assert written == []

        undo_calls = []
        real_undo = editor.undo

        def counting_undo():
            undo_calls.append('undo')
            return real_undo()

        editor.undo = counting_undo
        window._undo_key_action.trigger()
        qapp.processEvents()
        assert written == []
        assert undo_calls == []
        assert editor.text() == original
        assert stack.peek_undo() is command
        assert command.before == original
        assert command.after == after
        assert part.calls == []


class TestToolbarUndoRedoBesideRun:
    """#2916 — Undo / Redo sit next to Run on their own toolbar actions."""

    class Part:
        def __init__(self, can_undo=False, can_redo=False):
            self.can_undo = can_undo
            self.can_redo = can_redo
            self.calls = []

        def undo(self):
            self.calls.append('undo')

        def redo(self):
            self.calls.append('redo')

    def _stems(self, window):
        return [
            action.iconText()
            for action in window._toolbar.actions()
            if not action.isSeparator()
        ]

    def test_buttons_sit_immediately_after_run(self, window):
        from kenforma.ui.primary_chrome import STEM_REDO, STEM_RUN, STEM_UNDO

        stems = self._stems(window)
        assert stems[stems.index(STEM_RUN) + 1] == STEM_UNDO
        assert stems[stems.index(STEM_RUN) + 2] == STEM_REDO

    def test_toolbar_is_run_separator_undo_redo_separator_sketch(self, window):
        """#2918 UX 1 — Run | Undo Redo | Sketch."""
        from kenforma.ui.primary_chrome import STEM_SKETCH

        actions = window._toolbar.actions()
        run = next(i for i, a in enumerate(actions) if a is window._run_action)
        assert actions[run].isSeparator() is False
        assert actions[run + 1].isSeparator()
        assert actions[run + 2] is window._undo_toolbar_action
        assert actions[run + 3] is window._redo_toolbar_action
        assert window._undo_toolbar_action is not window._undo_action
        assert window._redo_toolbar_action is not window._redo_action
        assert actions[run + 4].isSeparator()
        assert actions[run + 5].iconText() == STEM_SKETCH

    def test_tooltips_use_native_shortcut_text(self, window):
        """#2918 UX 2 — exact 'Undo (<keys>)' from the live shortcut."""
        from PyQt6.QtGui import QKeySequence

        undo_keys = window._native_shortcut_text(window._undo_key_action)
        redo_keys = window._native_shortcut_text(window._redo_key_action)
        assert undo_keys
        assert redo_keys
        assert window._undo_action.toolTip() == f'Undo ({undo_keys})'
        assert window._redo_action.toolTip() == f'Redo ({redo_keys})'
        native = QKeySequence.SequenceFormat.NativeText
        assert undo_keys == window._undo_key_action.shortcuts()[0].toString(native)
        assert redo_keys == window._redo_key_action.shortcuts()[0].toString(native)

    def test_tooltip_uses_history_step_name_when_present(self, window):
        """#2918 UX 3 — source-undo and part labels become Undo <step>."""
        class Command:
            def __init__(self, label):
                self.label = label

        class Stack:
            def peek_undo(self):
                return Command('Move')

            def peek_redo(self):
                return Command('Move')

        window._source_undo = Stack()
        window._refresh_undo_redo_actions()
        assert window._undo_action.toolTip() == 'Undo Move'
        assert window._redo_action.toolTip() == 'Redo Move'

        class HistPart(self.Part):
            undo_history = ('Boss',)
            redo_history = ('Boss',)

        window._source_undo = None
        window._last_part = HistPart(can_undo=True, can_redo=True)
        window._refresh_undo_redo_actions()
        assert window._undo_action.toolTip() == 'Undo Boss'
        assert window._redo_action.toolTip() == 'Redo Boss'

    def test_enabled_state_follows_the_stacks(self, window):
        window._last_part = self.Part()
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()
        undo_btn = window._toolbar.widgetForAction(
            window._undo_toolbar_action)
        redo_btn = window._toolbar.widgetForAction(
            window._redo_toolbar_action)
        if undo_btn is not None:
            assert not undo_btn.isEnabled()
        if redo_btn is not None:
            assert not redo_btn.isEnabled()

        window._last_part = self.Part(can_undo=True)
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()
        if undo_btn is not None:
            assert undo_btn.isEnabled()
        if redo_btn is not None:
            assert not redo_btn.isEnabled()

        window._last_part = self.Part(can_redo=True)
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()
        assert window._redo_action.isEnabled()
        if undo_btn is not None:
            assert not undo_btn.isEnabled()
        if redo_btn is not None:
            assert redo_btn.isEnabled()

    def test_clicking_calls_the_existing_actions(self, window, monkeypatch):
        part = self.Part(can_undo=True, can_redo=True)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._last_part = part
        window._refresh_undo_redo_actions()
        window._undo_toolbar_action.trigger()
        window._redo_toolbar_action.trigger()
        assert part.calls == ['undo', 'redo']

    def test_enabled_state_refreshes_on_every_stack_change(
            self, window, monkeypatch, tmp_path):
        """#2918 B1 — four exits, no manual refresh in this test."""

        class StackPart(self.Part):
            def undo(self):
                super().undo()
                self.can_undo = False
                self.can_redo = True

            def redo(self):
                super().redo()
                self.can_undo = True
                self.can_redo = False

        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(
            window._viewport, 'load_assembly',
            lambda *args, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        monkeypatch.setattr(window, '_sketch_source_undo_active', lambda: False)

        part = StackPart(can_undo=True)
        window._last_part = part
        window._undo()
        assert part.calls == ['undo']
        assert not window._undo_action.isEnabled()
        assert window._redo_action.isEnabled()
        window._redo()
        assert part.calls == ['undo', 'redo']
        assert window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

        window.new_document()
        assert not window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

        part = StackPart(can_undo=True)
        window._last_part = part
        window._undo()
        assert window._redo_action.isEnabled()
        opened = tmp_path / 'opened.kenforma'
        opened.write_text(
            "from kenforma.part import Part\npart = Part(name='opened')\n",
            encoding='utf-8',
        )
        from PyQt6.QtWidgets import QFileDialog
        monkeypatch.setattr(
            QFileDialog, 'getOpenFileName',
            staticmethod(lambda *a, **k: (str(opened), '')))
        window.open_document()
        assert not window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

        part = StackPart(can_undo=True)
        window._last_part = part
        window._undo()
        assert window._redo_action.isEnabled()
        part.can_undo = False
        part.can_redo = False
        window._editor.setText('this is not python(\n')
        window._run_now()
        assert not window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

    @pytest.mark.xdist_group('real_display_focus')
    def test_editor_focused_edit_enables_toolbar_undo(self, window, qapp):
        """#2918 B2 — focused editor typing enables toolbar Undo."""
        from PyQt6.QtTest import QTest

        window._last_part = self.Part()
        editor = window._editor
        editor.setText('part = Part(name="t")\n')
        _activate_and_focus_editor(window, editor)
        assert not editor.isUndoAvailable()
        assert not window._undo_action.isEnabled()
        assert not window._undo_toolbar_action.isEnabled()

        QTest.keyClicks(editor, 'x')
        qapp.processEvents()
        assert editor.isUndoAvailable()
        assert window._undo_action.isEnabled()
        assert window._undo_toolbar_action.isEnabled()

    @pytest.mark.xdist_group('real_display_focus')
    def test_editor_focus_toolbar_follows_editor_not_part(self, window, qapp):
        """#2918 UX — focused editor: toolbar is editor, menu is Part."""
        class HistPart(self.Part):
            undo_history = ('Boss',)

        window._last_part = HistPart(can_undo=True)
        editor = window._editor
        editor.setText('part = Part(name="t")\n')
        _activate_and_focus_editor(window, editor)
        assert not editor.isUndoAvailable()
        _edit_menu(window).aboutToShow.emit()
        undo_keys = window._native_shortcut_text(window._undo_key_action)
        assert window._undo_toolbar_action.toolTip() == f'Undo ({undo_keys})'
        assert window._undo_toolbar_action.toolTip() != 'Undo Boss'
        assert not window._undo_toolbar_action.isEnabled()
        assert window._undo_action.isEnabled()
        assert window._undo_action.toolTip() == 'Undo Boss'

    @pytest.mark.xdist_group('real_display_focus')
    def test_edit_enables_undo_without_explicit_refresh(self, window, qapp):
        """#2918 UX 5 / B2 — history-change signals enable toolbar Undo.

        This test does not call ``_refresh_undo_redo_actions``.
        """
        window._last_part = self.Part()
        editor = window._editor
        editor.setText('part = Part(name="t")\n')
        _activate_and_focus_editor(window, editor)
        assert not window._undo_action.isEnabled()
        assert not window._undo_toolbar_action.isEnabled()
        editor.insert('x')
        qapp.processEvents()
        assert editor.isUndoAvailable()
        assert window._undo_action.isEnabled()
        assert window._undo_toolbar_action.isEnabled()

    def test_part_history_signal_enables_undo(self, window):
        """#2918 UX 5 — Part stack notify enables Undo, no refresh call."""
        part = self.Part()
        part._history_changed_hooks = []
        window._last_part = part
        window._bind_part_history(part)
        assert not window._undo_action.isEnabled()
        part.can_undo = True
        part._notify_history_changed = None
        for hook in list(part._history_changed_hooks):
            hook()
        assert window._undo_action.isEnabled()
        assert window._undo_toolbar_action.isEnabled()

    def test_history_tool_buttons_do_not_take_focus(self, window):
        """#2918 UX 4 — a click must not steal the undo target."""
        from PyQt6.QtCore import Qt

        undo_btn = window._toolbar.widgetForAction(
            window._undo_toolbar_action)
        redo_btn = window._toolbar.widgetForAction(
            window._redo_toolbar_action)
        assert undo_btn is not None
        assert redo_btn is not None
        assert undo_btn.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert redo_btn.focusPolicy() == Qt.FocusPolicy.NoFocus

    @pytest.mark.xdist_group('real_display_focus')
    def test_toolbar_undo_click_with_editor_focus_undoes_the_editor(
            self, window, qapp):
        """#2918 F1 / UX 4 — toolbar click uses the same handler as Ctrl+Z."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        part = self.Part()
        window._last_part = part
        editor = window._editor
        editor.setText('part = Part(name="t")\n')
        before = editor.text()
        _activate_and_focus_editor(window, editor)

        QTest.keyClicks(editor, 'x')
        qapp.processEvents()
        assert 'x' in editor.text()
        assert editor.text() != before

        undo_btn = window._toolbar.widgetForAction(
            window._undo_toolbar_action)
        redo_btn = window._toolbar.widgetForAction(
            window._redo_toolbar_action)
        assert undo_btn is not None and redo_btn is not None
        QTest.mouseClick(undo_btn, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert editor.text() == before
        assert part.calls == []

        QTest.mouseClick(redo_btn, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert 'x' in editor.text()
        assert part.calls == []


# ── The rest of the window ────────────────────────────────────────────────────

class TestTheViewportToggle:
    """``_toggle_viewport`` reads ``isVisible()``, which is False for
    every child of a window that was never shown -- so these show the
    window first. Without that, both calls are no-ops and the tests
    would pass while proving nothing."""

    @pytest.fixture
    def shown(self, window):
        window.show()
        yield window
        window.hide()

    def test_it_hides_a_visible_viewport(self, shown):
        assert shown._viewport.isVisible()
        shown._toggle_viewport()
        assert not shown._viewport.isVisible()

    def test_it_brings_it_back(self, shown):
        shown._toggle_viewport()
        shown._toggle_viewport()
        assert shown._viewport.isVisible()


_BOX_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='p',
    )
    return sk

part.extrude(outline, depth=side, name='Box')
"""

_ZERO_RADIUS_SOURCE = (
    _BOX_SOURCE
    + "\npart.fillet('Box.top.edge_0', radius=(0 * mm, 3 * mm), name='Var')\n"
)


class TestStaleBuildErrorPanel:
    """A FeatureBuildError shown on undo / reload must not stay after
    the solid loads again. Edit Feature of a two-radius fillet that
    then undoes is the user-visible case."""

    def test_a_successful_reload_clears_a_build_error(self, window):
        from kenforma.export.step import FeatureBuildError

        calls = {'n': 0}

        def load_part(part, **kwargs):
            calls['n'] += 1
            if calls['n'] == 1:
                raise FeatureBuildError('must be positive, got 0 mm')

        window._viewport.load_part = load_part
        window._load_part_reporting_build_errors(object())
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'
        assert window._build_error_active
        window._load_part_reporting_build_errors(object())
        assert 'must be positive' not in _panel_text(window._error_panel)
        assert window._error_panel._state == 'ok'
        assert not window._build_error_active

    def test_a_shader_error_survives_a_successful_reload(self, window):
        window._on_shader_compile_failed('0:12(4): error: syntax error')
        window._viewport.load_part = lambda part, **kwargs: None
        window._load_part_reporting_build_errors(object())
        assert 'syntax error' in _panel_text(window._error_panel)

    def test_a_runtime_error_survives_a_successful_reload(self, window):
        window._error_panel.show_error('ValueError: bad units')
        window._shader_error_active = False
        window._build_error_active = False
        window._viewport.load_part = lambda part, **kwargs: None
        window._load_part_reporting_build_errors(object())
        assert 'bad units' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'

    def test_a_failed_run_then_a_good_run_clears_the_panel(self, window):
        window._editor.setText(_ZERO_RADIUS_SOURCE)
        window._run_now()
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        assert 'must be positive' not in _panel_text(window._error_panel)
        assert window._error_panel._state == 'ok'

    def test_a_failed_run_then_ctrl_z_clears_the_panel(self, window):
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
        )
        window._run_now()
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._apply_source_undo()
        assert window._editor.text() == before
        assert 'must be positive' not in _panel_text(window._error_panel)
        assert window._error_panel._state == 'ok'

    @pytest.mark.xdist_group('real_display_focus')
    def test_a_failed_run_then_editor_ctrl_z_clears_the_panel(
            self, window, qapp, monkeypatch):
        """QA #3001 N1: Ctrl+Z in the editor, not Edit ▸ Undo.

        The keyboard path undoes the buffer and used to leave the
        failed-Run sentence up. The panel must match the restored
        source.
        """
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
        )
        window._run_now()
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'
        _activate_and_focus_editor(window, window._editor)
        window._undo_from_keyboard()
        _wait_error_panel_sync(lambda: window._error_panel._state == 'ok')
        assert window._editor.text() == before
        assert 'must be positive' not in _panel_text(window._error_panel)
        assert window._error_panel._state == 'ok'

    @pytest.mark.xdist_group('real_display_focus')
    def test_a_real_ctrl_z_key_clears_the_panel_after_source_undo(
            self, window, qapp, monkeypatch):
        """QA1 A1 / N06: a real Ctrl+Z, not ``_undo_from_keyboard()``.

        ShortcutOverride then KeyPress on the focused editor. The
        edit is on ``source_undo`` so the window path is
        ``source_undo_step``, not only ``apply_editor_undo``.
        """
        from PyQt6.QtCore import QEvent, Qt
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtWidgets import QApplication

        editor = window._editor
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        stack = _SourceUndoStack()
        window._source_undo = stack
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
            source_undo=stack,
        )
        window._run_now()
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'
        assert stack.peek_undo() is not None
        _activate_and_focus_editor(window, editor)

        handler_calls = []
        real_handler = window._undo_from_keyboard

        def counted():
            handler_calls.append('window')
            return real_handler()

        monkeypatch.setattr(window, '_undo_from_keyboard', counted)
        override = QKeyEvent(
            QEvent.Type.ShortcutOverride, Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier, '', False, 1)
        press = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier, '', False, 1)
        QApplication.sendEvent(editor, override)
        assert override.isAccepted()
        QApplication.sendEvent(editor, press)
        assert handler_calls == ['window']
        assert window._editor.text() == before
        assert 'must be positive' in _panel_text(window._error_panel)
        _wait_error_panel_sync(
            lambda: 'must be positive' not in _panel_text(window._error_panel))
        assert window._error_panel._state == 'ok'
        assert stack.peek_undo() is None

    @pytest.mark.xdist_group('real_display_focus')
    def test_a_feature_build_error_then_editor_ctrl_z_clears_the_panel(
            self, window, qapp, monkeypatch):
        """#3001 N6: FeatureBuildError, not the script-error path."""
        from kenforma.export.step import FeatureBuildError

        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(1.0 * mm, 3.0 * mm), name='Var')\n"
        )
        stack = _SourceUndoStack()
        window._source_undo = stack
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
            source_undo=stack,
        )

        def load_part(part, **kwargs):
            raise FeatureBuildError('must be positive, got 0 mm')

        window._viewport.load_part = load_part
        window._load_part_reporting_build_errors(object())
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._build_error_active
        window._viewport.load_part = lambda part, **kwargs: None
        _activate_and_focus_editor(window, window._editor)
        window._undo_from_keyboard()
        _wait_error_panel_sync(
            lambda: 'must be positive' not in _panel_text(window._error_panel))
        assert window._editor.text() == before
        assert window._error_panel._state == 'ok'
        assert not window._build_error_active

    def test_a_runtime_run_clears_the_stale_build_error_flag(self, window):
        """#3001 N7: a later Run owns the panel; the flag must drop."""
        from kenforma.export.step import FeatureBuildError

        def load_part(part, **kwargs):
            raise FeatureBuildError('must be positive, got 0 mm')

        window._viewport.load_part = load_part
        window._load_part_reporting_build_errors(object())
        assert window._build_error_active
        window._editor.setText('this is not a kenforma file ((((')
        window._run_now()
        assert not window._build_error_active
        assert window._error_panel._state == 'error'
        window._viewport.load_part = lambda part, **kwargs: None
        window._load_part_reporting_build_errors(object())
        assert window._error_panel._state == 'error'

    @pytest.mark.xdist_group('real_display_focus')
    def test_rapid_editor_undos_re_run_once(self, window, qapp, monkeypatch):
        """Holding Ctrl+Z after an error starts one Run, not one per key."""
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        for label, extra in (
                ('Edit A', "\n# a\n"),
                ('Edit B', "\n# b\n"),
                ('Edit C', "\n# c\n"),
        ):
            text = window._editor.text()
            window._editor.replace_spans(
                [(len(text), len(text), '', extra)], label=label)
        window._editor.replace_spans(
            [(len(window._editor.text()), len(window._editor.text()),
              '', "\npart.fillet('Box.top.edge_0', "
                  "radius=(0 * mm, 3 * mm), name='Var')\n")],
            label='Edit Var',
        )
        window._run_now()
        assert window._error_panel._state == 'error'
        _activate_and_focus_editor(window, window._editor)
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        for _ in range(4):
            window._undo_from_keyboard()
        assert calls['n'] == 0
        qapp.processEvents()
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert window._editor.text() == before
        assert window._error_panel._state == 'ok'

    @pytest.mark.xdist_group('real_display_focus')
    def test_held_ctrl_z_auto_repeat_re_runs_once(
            self, window, qapp, monkeypatch):
        """QA1 A2: auto-repeat KeyPress events start one Run, not one each."""
        assert 100 <= ERROR_PANEL_SYNC_MS <= 150
        editor = window._editor
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        for label, extra in (
                ('Edit A', "\n# a\n"),
                ('Edit B', "\n# b\n"),
                ('Edit C', "\n# c\n"),
        ):
            text = window._editor.text()
            window._editor.replace_spans(
                [(len(text), len(text), '', extra)], label=label)
        window._editor.replace_spans(
            [(len(window._editor.text()), len(window._editor.text()),
              '', "\npart.fillet('Box.top.edge_0', "
                  "radius=(0 * mm, 3 * mm), name='Var')\n")],
            label='Edit Var',
        )
        window._run_now()
        assert window._error_panel._state == 'error'
        _activate_and_focus_editor(window, editor)
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        from PyQt6.QtTest import QTest
        _send_editor_history_key(editor, auto_repeat=False)
        for _ in range(3):
            QTest.qWait(30)
            _send_editor_history_key(editor, auto_repeat=True)
        assert calls['n'] == 0
        qapp.processEvents()
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert window._editor.text() == before
        assert window._error_panel._state == 'ok'

    @pytest.mark.xdist_group('real_display_focus')
    def test_a_real_ctrl_shift_z_key_re_runs_after_redo(
            self, window, qapp, monkeypatch):
        """QA1 N08: keyboard redo syncs the panel, same as undo."""
        from kenforma.ui.editor import source_undo_step

        editor = window._editor
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        stack = _SourceUndoStack()
        window._source_undo = stack
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
            source_undo=stack,
        )
        after = window._editor.text()
        window._run_now()
        assert window._error_panel._state == 'error'
        # Undo the buffer only. A completed undo+Run would clear
        # ``in_error`` and the redo sync would have nothing to do.
        assert source_undo_step(editor, stack)
        assert window._editor.text() == before
        assert window._error_panel._state == 'error'
        _activate_and_focus_editor(window, editor)
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        redo_calls = []
        real_redo = window._redo_from_keyboard

        def counted_redo():
            redo_calls.append('window')
            return real_redo()

        monkeypatch.setattr(window, '_redo_from_keyboard', counted_redo)
        _send_editor_history_key(editor, redo=True)
        assert redo_calls == ['window']
        assert window._editor.text() == after
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'

    def test_an_ok_panel_goes_stale_on_source_undo_or_redo(self, window):
        """#3061 A2: undo/redo must not leave the panel saying ok."""
        assert window._error_panel._state == 'ok'
        window._sync_error_panel_after_source_edit()
        assert window._error_panel._state == 'stale'
        assert window._error_panel._title.text() == 'stale'
        timer = window._error_panel_sync_timer
        assert timer is not None and timer.isActive()
        window._stop_error_panel_sync_timer()
        assert not timer.isActive()

    def test_an_error_panel_keeps_its_sentence_when_marked_stale(
            self, window):
        window._error_panel.show_error('must be positive')
        window._error_panel.mark_stale()
        assert window._error_panel._state == 'error'
        assert 'must be positive' in _panel_text(window._error_panel)

    def test_undoing_a_move_marks_an_ok_panel_stale(
            self, window, monkeypatch):
        """#3061 B1: ``_source_undo_move`` undo starts the panel sync."""
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        assert window._error_panel._state == 'ok'
        before = window._editor.text()
        stack = _SourceUndoStack()
        window._source_undo = stack
        extra = '\n# moved\n'
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Move',
            source_undo=stack,
        )
        window._run_now()
        assert window._error_panel._state == 'ok'
        assert stack.peek_undo() is not None
        assert stack.peek_undo().label == 'Move'
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        window._undo_from_keyboard()
        assert window._editor.text() == before
        assert window._error_panel._state == 'stale'
        assert window._error_panel._title.text() == 'stale'
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert window._error_panel._state == 'ok'

    def test_redoing_a_move_marks_an_ok_panel_stale(
            self, window, monkeypatch):
        """#3061 B1: ``_source_undo_move`` redo starts the panel sync."""
        from kenforma.ui.editor import source_undo_step

        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        assert window._error_panel._state == 'ok'
        before = window._editor.text()
        stack = _SourceUndoStack()
        window._source_undo = stack
        extra = '\n# moved\n'
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Move',
            source_undo=stack,
        )
        after = window._editor.text()
        window._run_now()
        assert window._error_panel._state == 'ok'
        assert source_undo_step(window._editor, stack)
        assert window._editor.text() == before
        assert window._error_panel._state == 'ok'
        assert stack.peek_redo() is not None
        assert stack.peek_redo().label == 'Move'
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        window._redo_from_keyboard()
        assert window._editor.text() == after
        assert window._error_panel._state == 'stale'
        assert window._error_panel._title.text() == 'stale'
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert window._error_panel._state == 'ok'

    @pytest.mark.xdist_group('real_display_focus')
    def test_redo_after_a_clean_undo_does_not_leave_the_panel_ok(
            self, window, qapp, monkeypatch):
        """#3061 A2: redo of a failed edit must not stay ``ok``."""
        editor = window._editor
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
        )
        after = window._editor.text()
        window._run_now()
        assert window._error_panel._state == 'error'
        _activate_and_focus_editor(window, editor)
        _send_editor_history_key(editor)
        _wait_error_panel_sync(lambda: window._error_panel._state == 'ok')
        assert window._editor.text() == before
        _send_editor_history_key(editor, redo=True)
        assert window._editor.text() == after
        assert window._error_panel._state != 'ok'
        assert window._error_panel._state == 'stale'
        _wait_error_panel_sync(lambda: window._error_panel._state == 'error')
        assert 'must be positive' in _panel_text(window._error_panel)

    @pytest.mark.xdist_group('real_display_focus')
    def test_editor_redo_without_source_undo_syncs_the_panel(
            self, window, qapp, monkeypatch):
        """#3061 N08: ``apply_editor_redo`` must start the panel sync.

        The #3020 pin used ``source_undo_step``. Dropping the sync
        after the editor's own redo survived that. This path has no
        ``SourceUndoStack`` command.
        """
        from kenforma.ui.undo_scope import apply_editor_undo

        editor = window._editor
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
        )
        after = window._editor.text()
        window._run_now()
        assert window._error_panel._state == 'error'
        assert apply_editor_undo(editor)
        assert window._editor.text() == before
        assert window._error_panel._state == 'error'
        _activate_and_focus_editor(window, editor)
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        _send_editor_history_key(editor, redo=True)
        assert window._editor.text() == after
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'

    @pytest.mark.xdist_group('real_display_focus')
    def test_a_real_ctrl_y_key_re_runs_after_redo(
            self, window, qapp, monkeypatch):
        """#3061 E04: Ctrl+Y is redo and must start the panel sync."""
        from kenforma.ui.undo_scope import apply_editor_undo

        editor = window._editor
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        window._editor.replace_spans(
            [(len(before), len(before), '', extra)],
            label='Edit Var',
        )
        after = window._editor.text()
        window._run_now()
        assert window._error_panel._state == 'error'
        assert apply_editor_undo(editor)
        assert window._editor.text() == before
        _activate_and_focus_editor(window, editor)
        calls = {'n': 0}
        real = window._run_now

        def counted():
            calls['n'] += 1
            real()

        monkeypatch.setattr(window, '_run_now', counted)
        redo_calls = []
        real_redo = window._redo_from_keyboard

        def counted_redo():
            redo_calls.append('window')
            return real_redo()

        monkeypatch.setattr(window, '_redo_from_keyboard', counted_redo)
        _send_editor_history_key(editor, ctrl_y=True)
        assert redo_calls == ['window']
        assert window._editor.text() == after
        assert calls['n'] == 0
        _wait_error_panel_sync(lambda: calls['n'] == 1)
        assert 'must be positive' in _panel_text(window._error_panel)
        assert window._error_panel._state == 'error'

    def test_f5_cancels_a_pending_sync_run(self, window, monkeypatch):
        """#3061 E12: F5 owns the panel; the 150 ms timer must not fire."""
        from PyQt6.QtTest import QTest

        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        window._sync_error_panel_after_source_edit()
        timer = window._error_panel_sync_timer
        assert timer is not None and timer.isActive()
        calls = {'n': 0}
        real = window._run

        def counted(solve=False):
            calls['n'] += 1
            return real(solve)

        monkeypatch.setattr(window, '_run', counted)
        window._run_action.trigger()
        assert calls['n'] == 1
        assert not timer.isActive()
        QTest.qWait(ERROR_PANEL_SYNC_MS + 80)
        assert calls['n'] == 1

    def test_a_new_document_cancels_a_pending_sync_run(
            self, window, monkeypatch, dialogs):
        """#3061 E12: File → New stops the pending Ctrl+Z re-run."""
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QMessageBox

        window._editor.setText(_BOX_SOURCE)
        window._sync_error_panel_after_source_edit()
        timer = window._error_panel_sync_timer
        assert timer is not None and timer.isActive()
        calls = {'n': 0}
        real = window._run

        def counted(solve=False):
            calls['n'] += 1
            return real(solve)

        monkeypatch.setattr(window, '_run', counted)
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.new_document()
        assert not timer.isActive()
        QTest.qWait(ERROR_PANEL_SYNC_MS + 80)
        assert calls['n'] == 0

    def test_undo_during_a_run_does_not_paint_ok_over_the_new_source(
            self, window, monkeypatch):
        """#3061 UXC H1: a mid-Run undo must not leave the panel ok."""
        import kenforma.ui.runner as runner

        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        assert window._error_panel._state == 'ok'
        before = window._editor.text()
        extra = (
            "\npart.fillet('Box.top.edge_0', "
            "radius=(0 * mm, 3 * mm), name='Var')\n"
        )
        after = before + extra
        real = runner.run_editor_buffer

        def mid_run(source, **kwargs):
            monkeypatch.setattr(runner, 'run_editor_buffer', real)
            window._editor.setText(after)
            window._sync_error_panel_after_source_edit()
            return real(source, **kwargs)

        monkeypatch.setattr(runner, 'run_editor_buffer', mid_run)
        window._run_now()
        assert window._editor.text() == after
        assert window._error_panel._state != 'ok'
        assert window._error_panel._state == 'stale'
        _wait_error_panel_sync(
            lambda: window._error_panel._state == 'error')
        assert 'must be positive' in _panel_text(window._error_panel)

    def test_undo_sync_run_does_not_save_a_named_file(
            self, window, tmp_path):
        """#3061 UXC H2: Auto off — undo/redo must not write the file."""
        path = tmp_path / 'block.kenforma'
        path.write_text(_BOX_SOURCE, encoding='utf-8')
        window._file_path = path
        window._editor.setText(_BOX_SOURCE)
        window._dirty = False
        window._run_now()
        assert path.read_text(encoding='utf-8') == _BOX_SOURCE
        window._editor.setText(_BOX_SOURCE + '\n# edited\n')
        assert window._dirty
        on_disk = path.read_text(encoding='utf-8')
        window._sync_error_panel_after_source_edit()
        _wait_error_panel_sync(
            lambda: window._error_panel._state == 'ok')
        assert path.read_text(encoding='utf-8') == on_disk == _BOX_SOURCE
        assert window._dirty

    def test_undo_sync_run_saves_a_named_file_with_auto_on(
            self, window, tmp_path):
        """#3061 P1: Auto on — undo/redo must write, as main does."""
        path = tmp_path / 'block.kenforma'
        path.write_text(_BOX_SOURCE, encoding='utf-8')
        window._file_path = path
        window._editor.setText(_BOX_SOURCE)
        window._dirty = False
        window._run_now()
        edited = _BOX_SOURCE + '\n# edited\n'
        window._editor.setText(edited)
        assert window._dirty
        window._auto_run_cb.setChecked(True)
        window._sync_error_panel_after_source_edit()
        _wait_error_panel_sync(
            lambda: (
                path.read_text(encoding='utf-8') == edited
                and not window._dirty
            ))
        assert path.read_text(encoding='utf-8') == edited
        assert path.read_text(encoding='utf-8') == window._editor.text()
        assert not window._dirty

    def test_an_empty_buffer_sync_does_not_skip_the_next_save(
            self, window, tmp_path):
        """#3061 P2: empty-buffer sync must consume the no-save flag."""
        path = tmp_path / 'block.kenforma'
        path.write_text(_BOX_SOURCE, encoding='utf-8')
        window._file_path = path
        window._editor.setText(_BOX_SOURCE)
        window._dirty = False
        window._run_now()
        window._editor.setText('')
        window._sync_error_panel_after_source_edit()
        _wait_error_panel_sync(
            lambda: window._error_panel._state == 'ok')
        edited = _BOX_SOURCE + '\n# next\n'
        window._editor.setText(edited)
        assert window._dirty
        window._run_now()
        assert path.read_text(encoding='utf-8') == edited

    def test_undo_to_an_empty_buffer_clears_a_stale_panel(self, window):
        """#3061 M6: empty buffer must not leave the panel stuck stale."""
        window._editor.setText(_BOX_SOURCE)
        window._run_now()
        assert window._error_panel._state == 'ok'
        window._editor.setText('')
        window._sync_error_panel_after_source_edit()
        assert window._error_panel._state == 'stale'
        _wait_error_panel_sync(
            lambda: window._error_panel._state == 'ok')
        assert window._error_panel.maximumHeight() == 0

    @pytest.mark.xdist_group('real_display_focus')
    def test_ctrl_z_restores_tangent_chain_after_adding_an_end(
            self, window, qapp, monkeypatch):
        """Kernel N2: one Ctrl+Z restores tangent_chain=True and the radius."""
        from kenforma.ui.feature_edit import FilletEdit, apply_edit
        from kenforma.ui.rounding_emit import replacement_span

        source = (
            _BOX_SOURCE
            + "\npart.fillet('Box.top.edge_0', radius=2.0 * mm, "
            "tangent_chain=True, name='Rim')\n"
        )
        window._editor.setText(source)
        window._run_now()
        got = apply_edit(source, FilletEdit(
            name='Rim', radius=1.0, radius_end=3.0,
            radius_changed=True, radius_end_changed=True,
            tangent_chain=True, chain_changed=False))
        span = replacement_span(source, got.text)
        assert span is not None
        window._editor.replace_spans([span], label=got.summary)
        assert 'radius=(1.0 * mm, 3.0 * mm)' in window._editor.text()
        assert 'tangent_chain' not in window._editor.text().split(
            'part.fillet(')[1]
        _activate_and_focus_editor(window, window._editor)
        window._undo_from_keyboard()
        qapp.processEvents()
        assert window._editor.text() == source
        assert "tangent_chain=True, name='Rim')" in window._editor.text()


class TestShaderErrors:
    """A GLSL compile failure belongs in the error panel, not only in
    the terminal -- and a later success must not wipe a runtime error
    the user is still reading."""

    def test_a_compile_failure_is_shown(self, window):
        window._on_shader_compile_failed('0:12(4): error: syntax error')
        assert 'syntax error' in _panel_text(window._error_panel)
        assert window._shader_error_active

    def test_a_later_success_clears_it(self, window):
        window._on_shader_compile_failed('0:12(4): error: syntax error')
        window._on_shader_compile_succeeded()
        assert not window._shader_error_active

    def test_a_success_does_not_wipe_a_runtime_error(self, window):
        window._error_panel.show_error('ValueError: bad units')
        window._shader_error_active = False
        window._on_shader_compile_succeeded()
        assert 'bad units' in _panel_text(window._error_panel)

    def test_a_run_takes_the_panel_back(self, window):
        """After a run writes to the panel, a shader success must not
        clear what the run put there."""
        window._on_shader_compile_failed('error: syntax error')
        window._editor.setText(TestRunning.GOOD)
        window._run_now()
        assert not window._shader_error_active


class TestOpeningAnAssemblyInstance:

    def test_it_loads_the_instance_source(self, window, tmp_path):
        target = tmp_path / 'casing.kenforma'
        target.write_text('# casing\n', encoding='utf-8')
        window._open_instance(target)
        assert window._file_path == target

    def test_a_missing_source_is_a_status_message(self, window, tmp_path,
                                                  dialogs):
        """Right-clicking an instance whose file was moved must not
        raise a dialog -- the assembly still renders."""
        window._open_instance(tmp_path / 'gone.kenforma')
        assert dialogs.shown == []
        assert window._file_path is None

    def test_it_asks_before_discarding(self, window, tmp_path, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        target = tmp_path / 'casing.kenforma'
        target.write_text('# casing\n', encoding='utf-8')
        window._editor.setText('mine = 1')
        dialogs.answer = QMessageBox.StandardButton.Cancel
        window._open_instance(target)
        assert window._file_path is None


class TestPartSelection:

    def test_a_selection_names_the_part(self, window):
        window._on_part_selected('casing')
        assert 'casing' in window._statusbar._msg_label.text()

    def test_no_selection_says_so(self, window):
        window._on_part_selected('')
        assert 'No selection' in window._statusbar._msg_label.text()

    def test_a_named_pick_jumps_the_assembly_tree(self, window):
        """3D pick → select_instance. The tree is chrome; the window
        owns the name. A FakeView stands in so this does not need a
        real assembly run."""
        seen = []

        class FakeView:
            def select_instance(self, name, *, announce=False):
                seen.append((name, announce))
                return True

        window._viewport._previews['__assembly__'] = FakeView()
        window._on_part_selected('casing')
        assert seen == [('casing', False)]
        assert window._selected_instance_name == 'casing'

    def test_an_empty_pick_clears_the_assembly_tree(self, window):
        cleared = []

        class FakeView:
            def clear_instance_selection(self):
                cleared.append(True)

        window._viewport._previews['__assembly__'] = FakeView()
        window._on_part_selected('')
        assert cleared == [True]
        assert window._selected_instance_name == ''

    def test_a_part_run_pick_selects_the_solid_row(self, window):
        """UXC A: a part run has no assembly view. The 3D pick
        must land on the feature-tree body row."""
        seen = []

        class FakeTree:
            def select_solid(self, name):
                seen.append(name)
                return True

        window._viewport._previews.pop('__assembly__', None)
        window._viewport._feature_tree_widget = FakeTree()
        window._on_part_selected('casing')
        assert seen == ['casing']
        assert window._selected_instance_name == 'casing'

    def test_an_empty_part_run_pick_clears_the_feature_tree(self, window):
        cleared = []

        class FakeTree:
            def clear_feature_selection(self):
                cleared.append(True)

        window._viewport._previews.pop('__assembly__', None)
        window._viewport._feature_tree_widget = FakeTree()
        window._on_part_selected('')
        assert cleared == [True]
        assert window._selected_instance_name == ''

    def test_a_tree_click_names_the_instance_without_reselecting(self, window):
        """instance_selected is a user click; the row is already current."""
        called = []

        class FakeView:
            def select_instance(self, name, *, announce=False):
                called.append(name)
                return True

        window._viewport._previews['__assembly__'] = FakeView()
        window._on_assembly_instance_selected(type('I', (), {'name': 'plate_1'})())
        assert called == []
        assert window._selected_instance_name == 'plate_1'
        assert 'plate_1' in window._statusbar._msg_label.text()

    def test_restore_after_rerun_is_quiet(self, window):
        seen = []

        class FakeView:
            def select_instance(self, name, *, announce=False):
                seen.append((name, announce))
                return True

        window._selected_instance_name = 'bolt_1'
        window._viewport._previews['__assembly__'] = FakeView()
        window._restore_instance_selection()
        assert seen == [('bolt_1', False)]

    def test_restore_without_a_name_leaves_the_tree(self, window):
        seen = []

        class FakeView:
            def select_instance(self, name, *, announce=False):
                seen.append(name)
                return True

        window._viewport._previews['__assembly__'] = FakeView()
        window._restore_instance_selection()
        assert seen == []

    def test_a_run_restores_the_instance_after_the_mate(self, window):
        """load_assembly builds a new tree; the name lives on the window."""
        import inspect
        source = inspect.getsource(type(window)._run)
        mate = source.index('_restore_mate_selection')
        inst = source.index('_restore_instance_selection')
        assert mate < inst


class TestHelpDialogs:
    """Both are modal; the trap makes them safe to call. What matters
    is that they build without raising."""

    def test_the_shortcut_sheet_opens(self, window):
        window._show_shortcuts()

    def test_the_first_hour_sheet_opens(self, window):
        window._show_first_hour()

    def test_the_gl_diagnostics_report_opens(self, window, dialogs):
        window._show_gl_diagnostics()
        assert dialogs.titles() == ['OpenGL Diagnostics']

    def test_the_sheet_the_dialog_shows_is_the_constant(self, window):
        """The dialog is modal, so the sheet is read from the helper.

        This is the one line joining the two: if ``_show_shortcuts``
        ever inlines its HTML again, the class below would go on
        passing while testing a string nobody displays. Outside a
        drawing the helper paints ``SHORTCUT_SHEET_HTML``. A drawing
        omits chords that do not apply.
        """
        from kenforma.ui.mainwindow import SHORTCUT_SHEET_HTML
        import inspect
        source = inspect.getsource(type(window)._show_shortcuts)
        assert 'setHtml(shortcut_sheet_html(self))' in source
        assert 'shortcut_sheet_html' in source
        assert SHORTCUT_SHEET_HTML.strip()

    def test_the_first_hour_dialog_shows_the_module_constant(self, window):
        """Writeup lives in the dock Read more, not a second modal."""
        from kenforma.ui.first_hour import FIRST_HOUR_HTML
        import inspect
        source = inspect.getsource(type(window)._show_first_hour)
        assert 'show_read_more' in source
        assert 'QDialog' not in source
        window._show_first_hour()
        assert not window._hour_path_panel._read_more.isHidden()
        html = window._hour_path_panel._read_more.toHtml()
        assert 'Hour path' in html
        assert FIRST_HOUR_HTML.strip()


class TestTheHourPathTour:
    """Help → Hour path is the guided 0.1-gate walk."""

    def test_the_dock_is_wired(self, window):
        assert window._hour_path_panel is not None
        assert window._hour_path_dock.objectName() == 'hourPathDock'

    def test_open_sample_loads_the_teaching_part(self, window):
        from kenforma.ui.hour_path import HOUR_PATH_SAMPLE, SKETCH_FACE
        window.open_hour_path_sample()
        assert window._file_path is not None
        assert window._file_path.name == Path(HOUR_PATH_SAMPLE).name
        assert SKETCH_FACE in window._editor.text()
        assert "plane_from_face" in window._editor.text()

    def test_start_tour_raises_the_dock(self, window):
        window.show()
        window._hour_path_dock.setVisible(False)
        window.start_hour_path_tour()
        assert window._hour_path_dock.isVisible()
        # Opening the sample verifies beat 1 and auto-advances.
        assert window._hour_path_panel.tour.step.key == 'sketch'
        assert window._hour_path_panel.tour.is_completed(0)

    def test_sketch_button_sits_on_the_named_face(self, window):
        from kenforma.ui.hour_path import SKETCH_FACE
        window.open_hour_path_sample()
        window._hour_path_sketch_named_face(SKETCH_FACE)
        current = window._sketch_on_plane.current
        assert current is not None
        assert current.identifier == SKETCH_FACE

    def test_help_menu_uses_hour_path_only(self, window):
        from kenforma.ui.hour_path import HOUR_PATH_MENU
        help_menu = None
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is not None and menu.title() == '&Help':
                help_menu = menu
                break
        assert help_menu is not None
        titles = [a.text() for a in help_menu.actions() if a.text()]
        assert HOUR_PATH_MENU in titles
        assert '&Hour path tour' not in titles
        assert '&First hour' not in titles

    def test_finish_hides_the_dock_and_persists(self, window):
        from kenforma.ui.hour_path import (
            DONE_KEY, HOUR_PATH_FINISHED, VISIBLE_KEY,
        )
        window.show()
        window._hour_path_dock.setVisible(True)
        window._finish_hour_path()
        assert not window._hour_path_dock.isVisible()
        settings = window._settings()
        assert str(settings.value(VISIBLE_KEY)).lower() in ('false', '0')
        assert str(settings.value(DONE_KEY)).lower() in ('true', '1')
        assert HOUR_PATH_FINISHED in window._statusbar._msg_label.text()

    def test_extrude_edit_run_auto_advances(self, window):
        from kenforma.ui.feature_edit import ExtrudeEdit
        from kenforma.ui.hour_path import EXTRUDE_FEATURE, TEACHING_DEPTH
        window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
            name=EXTRUDE_FEATURE, depth=20.0)
        window.start_hour_path_tour()
        tour = window._hour_path_panel.tour
        while tour.step.key != 'extrude' and not tour.at_end:
            tour.mark_complete(tour.step.key)
        window._hour_path_panel._refresh()
        window._hour_path_extrude()
        text = window._editor.text()
        assert EXTRUDE_FEATURE in text
        assert f'depth={TEACHING_DEPTH}' not in text
        assert 'part.union(' not in text and 'part.difference(' not in text
        assert window._hour_path_panel.tour.is_completed(
            [s.key for s in window._hour_path_panel.tour.steps].index(
                'extrude'))

    def test_extrude_cancel_does_not_complete(self, window):
        window.start_hour_path_tour()
        tour = window._hour_path_panel.tour
        while tour.step.key != 'extrude' and not tour.at_end:
            tour.mark_complete(tour.step.key)
        window._hour_path_panel._refresh()
        window._hour_path_extrude()
        assert not tour.is_completed(
            [s.key for s in tour.steps].index('extrude'))

    def test_boolean_edit_run_auto_advances(self, window):
        from kenforma.ui.feature_edit import ExtrudeEdit
        from kenforma.ui.hour_path import EXTRUDE_FEATURE
        window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
            name=EXTRUDE_FEATURE, depth=20.0)
        window._ask_boolean_edit = lambda current='union': 'union'
        window.start_hour_path_tour()
        tour = window._hour_path_panel.tour
        while tour.step.key != 'extrude' and not tour.at_end:
            tour.mark_complete(tour.step.key)
        window._hour_path_panel._refresh()
        window._hour_path_extrude()
        window._hour_path_boolean()
        assert 'part.union(' in window._editor.text()
        assert window._hour_path_panel.tour.is_completed(
            [s.key for s in window._hour_path_panel.tour.steps].index(
                'boolean'))

    def test_boolean_uses_the_three_verb_picker(self, window):
        import inspect
        source = inspect.getsource(type(window)._hour_path_boolean)
        assert '_ask_boolean_edit' in source
        ask = inspect.getsource(type(window)._ask_boolean_edit)
        assert 'ask_boolean_edit' in ask
        assert 'BooleanDialog' in ask or 'boolean_dialog' in ask

    def test_none_run_is_not_success(self, window):
        window._mate_result = None
        assert window._hour_path_run_ok() is False

    def test_help_resume_does_not_wipe_progress(self, window):
        window.start_hour_path_tour()
        tour = window._hour_path_panel.tour
        tour.mark_complete('sketch')
        window._hour_path_panel._refresh()
        window.start_hour_path_tour()
        assert window._hour_path_panel.tour.is_completed(0)
        assert window._hour_path_panel.tour.step.key != 'sample'

    def test_document_swap_parks_the_tour(self, window, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        from kenforma.ui.hour_path import HOUR_PATH_PARKED
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.start_hour_path_tour()
        window.open_sample_bracket()
        assert window._hour_path_panel.tour.parked
        assert window._hour_path_panel._status.text() == HOUR_PATH_PARKED

    def test_boolean_cancel_does_not_complete(self, window):
        from kenforma.ui.feature_edit import ExtrudeEdit
        from kenforma.ui.hour_path import EXTRUDE_FEATURE
        window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
            name=EXTRUDE_FEATURE, depth=20.0)
        window._ask_boolean_edit = lambda current='union': None
        window.start_hour_path_tour()
        tour = window._hour_path_panel.tour
        while tour.step.key != 'extrude' and not tour.at_end:
            tour.mark_complete(tour.step.key)
        window._hour_path_panel._refresh()
        window._hour_path_extrude()
        window._hour_path_boolean()
        assert not tour.is_completed(
            [s.key for s in tour.steps].index('boolean'))

    def test_cold_start_sketch_buffer_has_no_teaching_tail(self, window):
        from kenforma.ui.hour_path import (
            has_boss_extrude, has_joined_boolean, hour_path_paths,
        )
        assert window._open_hour_path_file(hour_path_paths()['sample'])
        window._complete_hour_path_beat('sample')
        text = window._editor.text()
        assert not has_boss_extrude(text)
        assert not has_joined_boolean(text)
        assert window._hour_path_panel.tour.step.key == 'sketch'

    def test_cold_start_routes_through_prepare(self):
        import inspect
        from kenforma.ui.app import KenformaApplication
        source = inspect.getsource(KenformaApplication._open_startup_document)
        assert '_complete_hour_path_beat' in source
        assert "complete_current('sample')" not in source

    def test_drawing_without_prebound_dim_does_not_complete(
            self, window, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        from kenforma.ui.hour_path import drawing_binds_face
        dialogs.answer = QMessageBox.StandardButton.Discard
        window.start_hour_path_tour()
        tour = window._hour_path_panel.tour
        while tour.step.key != 'drawing' and not tour.at_end:
            tour.mark_complete(tour.step.key)
        window._hour_path_panel._refresh()
        window.open_hour_path_drawing()
        assert not drawing_binds_face(window._editor.text())
        assert not tour.is_completed(
            [s.key for s in tour.steps].index('drawing'))

    def test_hour_path_window_title_count_is_one(self, window):
        from PyQt6.QtWidgets import QWidget
        window._show_first_hour()
        titles = [
            w.windowTitle()
            for w in window.findChildren(QWidget)
            if w.windowTitle() == 'Hour path'
        ]
        assert titles == ['Hour path']

    def test_hour_path_stays_on_the_help_menu(self, window):
        """Hour path is a Help menu item. It has no keyboard chord, so
        the Ctrl+? sheet does not invent one."""
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        help_menu = None
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is not None and menu.title().replace('&', '') == 'Help':
                help_menu = menu
                break
        assert help_menu is not None
        labels = [a.text().replace('&', '') for a in help_menu.actions()]
        assert 'Hour path' in labels
        chords = [chord for chord, _action in shortcut_sheet_rows()]
        assert 'Hour path' not in chords


class TestTheShortcutSheet:
    """Ctrl+? is the only description of the app the user reads inside
    the app — and it is the last place a removed behaviour gets removed
    from.

    It went four merges stale before anyone looked: it still promised
    an autosave commit and a "session end" commit on quit after #326
    and #274 took both out, while the module docstring, ``_autosave``
    and ``closeEvent`` had all been updated. Nothing caught it because
    the only test on the dialog checked that it *built*.

    So these assert the sheet's claims, not its markup. No window is
    built: the sheet is a module constant, which is what makes that
    possible.
    """

    #: Phrases that would mean the app commits on its own. The decision
    #: (Andrew, #326) is that it never does; the sheet may not say it
    #: does. Matched case-insensitively against the sheet's text.
    PROMISES_AN_AUTOMATIC_COMMIT = (
        'auto-commit',
        'autocommit',
        'auto-commits',
        'silent git commit',
        'session end',
        'amends last autosave',
    )

    @staticmethod
    def _sheet() -> str:
        from kenforma.ui.mainwindow import SHORTCUT_SHEET_HTML
        return SHORTCUT_SHEET_HTML.lower()

    @pytest.mark.parametrize('phrase', PROMISES_AN_AUTOMATIC_COMMIT)
    def test_it_never_promises_an_automatic_commit(self, phrase):
        assert phrase not in self._sheet(), (
            f'The shortcut sheet says {phrase!r}. Nothing in this window '
            f'commits by itself (Andrew, #326; #274 for the close), so '
            f'the sheet may not tell the user it does.'
        )

    def test_commit_is_ctrl_shift_g_and_push_has_no_chord(self):
        """The sheet names the commit chord. Commit & Push is not a
        row: Ctrl+Shift+P is not in HELP_CHORDS."""
        from kenforma.ui.primary_chrome import HELP_CHORDS, command_by_key
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        rows = dict(shortcut_sheet_rows())
        assert rows['Ctrl+Shift+G'] == 'Commit with a message you type'
        assert 'Ctrl+Shift+P' not in rows
        assert all(row.chord != 'Ctrl+Shift+P' for row in HELP_CHORDS)
        assert all('push' not in row.action.lower() for row in HELP_CHORDS)
        assert command_by_key('commit_push').shortcut == ''
        assert 'ctrl+shift+p' not in self._sheet()

    def test_ctrl_z_undoes_the_focused_pane(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        rows = dict(shortcut_sheet_rows())
        assert 'undo' in rows['Ctrl+Z'].lower()
        assert 'focused' in rows['Ctrl+Z'].lower()

    def test_mate_and_mate_distances_are_real_chords(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        rows = dict(shortcut_sheet_rows())
        assert 'mate' in rows['Ctrl+M'].lower()
        assert 'mate' in rows['Ctrl+Shift+4'].lower()

    def test_home_fit_and_insert_are_real_chords(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        rows = dict(shortcut_sheet_rows())
        assert 'camera' in rows['Home'].lower()
        assert 'fit' in rows['F'].lower()
        assert 'face' in rows['I'].lower()

    def test_mouse_gestures_are_not_listed_as_chords(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        chords = [chord.lower() for chord, _action in shortcut_sheet_rows()]
        assert 'middle drag' not in chords
        assert 'left drag' not in chords
        assert 'alt+left drag' not in chords


class TestClosingTheWindow:

    def test_a_clean_window_closes(self, window):
        from PyQt6.QtGui import QCloseEvent
        event = QCloseEvent()
        window.closeEvent(event)
        assert event.isAccepted()

    def test_a_dirty_window_can_refuse(self, window, dialogs):
        from PyQt6.QtGui import QCloseEvent
        from PyQt6.QtWidgets import QMessageBox
        window._editor.setText('x = 1')
        dialogs.answer = QMessageBox.StandardButton.Cancel
        event = QCloseEvent()
        window.closeEvent(event)
        assert not event.isAccepted()

    def test_closing_runs_no_git(self, window, monkeypatch):
        """Andrew's decision of 2026-09-08. Closing used to shell out to
        ``git add`` and ``git commit`` in whatever repository the file
        sat in, silently and with no way to say no.

        Asserted against ``subprocess.run`` rather than against
        ``_git_commit``, because a stub of that method is exactly the
        workaround this replaces: what must be true is that closing
        starts no process, however it would have got there."""
        import kenforma.ui.mainwindow as mainwindow
        from PyQt6.QtGui import QCloseEvent

        ran = []
        monkeypatch.setattr(mainwindow.subprocess, 'run',
                            lambda *a, **k: ran.append(a))
        window.closeEvent(QCloseEvent())
        assert ran == []

    def test_closing_a_document_runs_no_git_either(self, window,
                                                   monkeypatch):
        """The sibling call, and the odder of the two: it committed the
        autosave file on the line before deleting it, so what it left in
        the author's history was a file that no longer exists."""
        import kenforma.ui.mainwindow as mainwindow

        ran = []
        monkeypatch.setattr(mainwindow.subprocess, 'run',
                            lambda *a, **k: ran.append(a))
        window.close_document()
        assert ran == []

    def test_an_explicit_commit_still_runs_git(self, window, monkeypatch,
                                               dialogs, projects):
        """The other half of the decision: commits stay on the Git menu.
        A change that quietened the close by quietening ``_git_commit``
        would pass every assertion above and break the feature."""
        import subprocess

        import kenforma.ui.mainwindow as mainwindow

        ran = []

        def record(cmd, *a, **k):
            ran.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

        monkeypatch.setattr(mainwindow.subprocess, 'run', record)
        # The recovery file is not in a repository. An explicit commit
        # follows the open document, which is what this test is about.
        window._file_path = projects / 'part.kenforma'
        window._temp_path = None
        window._editor.setText('part = 1\n')
        dialogs.typed = 'a real commit'
        window._named_commit()
        assert any('commit' in cmd for cmd in ran)

    def test_an_untitled_document_refuses_before_commit(
            self, window, dialogs, monkeypatch):
        """Untitled twin of the saved-file commit above.

        Ctrl+Shift+G and Commit & Push both refuse. The recovery file
        is not a document to commit.
        """
        from kenforma.ui.primary_chrome import CHORD_COMMIT

        import kenforma.ui.mainwindow as mainwindow

        ran = []
        monkeypatch.setattr(mainwindow.subprocess, 'run',
                            lambda *a, **k: ran.append(list(a)))
        window._file_path = None
        window._editor.setText('part = 1\n')
        window._autosave()
        assert window._recovery_file is not None
        assert window._recovery_file.is_file()
        dialogs.typed = 'should not commit'
        assert window._commit_action.shortcut().toString() == CHORD_COMMIT
        window._commit_action.trigger()
        window._commit_and_push()
        assert dialogs.texts() == [
            'Save the document before committing.',
            'Save the document before committing.',
        ]
        assert ran == []


# ── Drawing export ────────────────────────────────────────────────────────────

class TestExportingADrawing:

    class Result:
        def __init__(self, ok=True, path='sheet.svg', error='', skips=()):
            self.ok = ok
            self.path = path
            self.error = error
            self.skips = list(skips)

        def summary(self):
            return f'{len(self.skips)} annotations skipped'

    @pytest.fixture
    def drawing(self, window, tmp_path):
        target = tmp_path / 'sheet.kendraw'
        target.write_text(KENDRAW.read_text(encoding='utf-8'),
                          encoding='utf-8')
        window._file_path = target
        return target

    def _choose(self, monkeypatch, path):
        from PyQt6.QtWidgets import QFileDialog
        monkeypatch.setattr(QFileDialog, 'getSaveFileName',
                            staticmethod(lambda *a, **k: (str(path), '')))

    def _exports(self, monkeypatch, result):
        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.export_drawing',
            lambda *a, **k: result)

    def test_it_refuses_for_a_part_file(self, window, tmp_path, dialogs):
        window._file_path = tmp_path / 'part.kenforma'
        window._export_drawing('svg')
        assert dialogs.shown == [], 'a status message, not a dialog'

    def test_cancelling_writes_nothing(self, window, drawing, dialogs):
        window._export_drawing('svg')      # trap returns '' -- cancelled
        assert dialogs.shown == []

    def test_a_successful_export_says_where_it_went(
            self, window, drawing, tmp_path, monkeypatch, dialogs):
        out = tmp_path / 'out' / 'sheet.svg'
        out.parent.mkdir()
        self._choose(monkeypatch, out)
        self._exports(monkeypatch, self.Result(path=str(out)))
        window._export_drawing('svg')
        assert dialogs.titles() == ['Export Complete']
        assert str(out) in dialogs.texts()[0]

    def test_a_successful_export_remembers_the_directory(
            self, window, drawing, tmp_path, monkeypatch):
        out = tmp_path / 'out' / 'sheet.svg'
        out.parent.mkdir()
        self._choose(monkeypatch, out)
        self._exports(monkeypatch, self.Result(path=str(out)))
        window._export_drawing('svg')
        assert window._export_dir() == str(out.parent)

    def test_the_extension_is_added(self, window, drawing, tmp_path,
                                    monkeypatch):
        seen = {}
        self._choose(monkeypatch, tmp_path / 'noext')

        def record(path, out, backend='svg'):
            seen['out'] = out
            return self.Result(path=str(out))

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.export_drawing', record)
        window._export_drawing('pdf')
        assert seen['out'].suffix == '.pdf'

    def test_a_failed_export_is_a_dialog(self, window, drawing, tmp_path,
                                         monkeypatch, dialogs):
        self._choose(monkeypatch, tmp_path / 'sheet.svg')
        self._exports(monkeypatch,
                      self.Result(ok=False, error='no OCC backend'))
        window._export_drawing('svg')
        assert dialogs.titles() == ['Export Failed']
        assert 'no OCC backend' in _panel_text(window._error_panel)

    def test_skipped_annotations_are_called_out(
            self, window, drawing, tmp_path, monkeypatch, dialogs):
        """A sheet that renders with three dimensions missing looks
        finished, and the user is about to send it to somebody."""
        out = tmp_path / 'sheet.svg'
        self._choose(monkeypatch, out)
        self._exports(monkeypatch, self.Result(
            path=str(out), skips=['Annotation skipped: no such face']))
        window._export_drawing('svg')
        assert 'missing those annotations' in dialogs.texts()[0]
        assert 'no such face' in _panel_text(window._error_panel)

    def test_a_raising_exporter_is_reported_not_propagated(
            self, window, drawing, tmp_path, monkeypatch):
        self._choose(monkeypatch, tmp_path / 'sheet.svg')

        def boom(*args, **kwargs):
            raise RuntimeError('backend exploded')

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.export_drawing', boom)
        window._export_drawing('svg')      # must not raise
        assert 'backend exploded' in _panel_text(window._error_panel)


# ── Git from the menus ────────────────────────────────────────────────────────

class TestCommittingFromTheMenu:

    @pytest.fixture
    def repo(self, window, tmp_path):
        import subprocess
        repo = tmp_path / 'repo'
        repo.mkdir()
        for args in (['init'], ['config', 'user.email', 'a@b.c'],
                     ['config', 'user.name', 'Test']):
            subprocess.run(['git', *args], cwd=repo, capture_output=True)
        target = repo / 'part.kenforma'
        target.write_text('part = 1', encoding='utf-8')
        # The editor holds the same text as the file, so an autosave in
        # the middle of one of these flows writes no change and makes no
        # extra commit -- which is what makes the amend below legible.
        window._editor.setText('part = 1')
        window._file_path = target
        window._temp_path = None
        return repo

    def _log(self, repo):
        import subprocess
        return subprocess.run(['git', 'log', '--pretty=%s'], cwd=repo,
                              capture_output=True, text=True).stdout

    def test_a_named_commit_uses_the_message(self, window, repo, dialogs):
        dialogs.typed = 'flange thickness to 6mm'
        window._named_commit()
        assert 'flange thickness to 6mm' in self._log(repo)

    def test_cancelling_commits_nothing(self, window, repo, dialogs):
        dialogs.typed = None
        window._named_commit()
        assert self._log(repo).strip() == ''

    def test_an_empty_message_commits_nothing(self, window, repo, dialogs):
        dialogs.typed = '   '
        window._named_commit()
        assert self._log(repo).strip() == ''

    def test_two_named_commits_stack(self, window, repo, dialogs):
        """This used to amend: a named commit absorbed the ``autosave``
        commit it landed on, because autosave made one on every run.
        Autosave does not commit any more (Andrew, 2026-09-09), so there
        is nothing to absorb — and amending would now rewrite whatever
        the author committed last."""
        dialogs.typed = 'first'
        window._named_commit()
        window._editor.setText('part = 2')
        dialogs.typed = 'second'
        window._named_commit()

        log = [line for line in self._log(repo).split('\n') if line]
        assert log == ['second', 'first'], (
            'a named commit rewrote the one before it')

    def test_it_says_so_on_the_status_bar(self, window, repo, dialogs):
        dialogs.typed = 'flange'
        window._named_commit()
        assert 'flange' in window._statusbar._msg_label.text()

    def test_a_push_with_no_remote_is_reported(self, window, repo, dialogs):
        """A branch with no upstream is refused before any push. The
        status line is git's own reason, via ``_git_refusal``."""
        import subprocess
        from kenforma.ui.mainwindow import _git_refusal

        subprocess.run(['git', 'add', '.'], cwd=repo, capture_output=True)
        subprocess.run(['git', 'commit', '-m', 'first'], cwd=repo,
                       capture_output=True)
        window._editor.setText('part = 2')
        dialogs.typed = 'ship it'
        window._commit_and_push()
        parsed = subprocess.run(
            ['git', 'rev-parse', '--abbrev-ref', '@{u}'],
            cwd=repo, capture_output=True, text=True)
        assert window._statusbar._msg_label.text() == (
            f'✗ No upstream: {_git_refusal(parsed)}')
        assert _git_refusal(parsed) == (
            "fatal: no upstream configured for branch 'master'")
        assert dialogs.shown == []
        assert [line for line in self._log(repo).split('\n') if line] == [
            'first']

    def test_a_push_to_a_real_remote_reports_success(
            self, window, repo, tmp_path, dialogs):
        import subprocess
        remote = tmp_path / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)],
                       capture_output=True)
        subprocess.run(['git', 'remote', 'add', 'origin', str(remote)],
                       cwd=repo, capture_output=True)
        subprocess.run(['git', 'add', '.'], cwd=repo, capture_output=True)
        subprocess.run(['git', 'commit', '-m', 'first'], cwd=repo,
                       capture_output=True)
        subprocess.run(['git', 'push', '-u', 'origin', 'HEAD'], cwd=repo,
                       capture_output=True)
        # The tree is clean after that first push. Committing it again
        # fails, and a later push of the same commits must not toast
        # "Pushed" for a message that never landed. Change the buffer.
        window._editor.setText('part = 2')
        dialogs.typed = 'ship it'
        from PyQt6.QtWidgets import QMessageBox
        dialogs.answer = QMessageBox.StandardButton.Yes
        window._commit_and_push()
        upstream = subprocess.run(
            ['git', 'rev-parse', '--abbrev-ref', '@{u}'],
            cwd=repo, capture_output=True, text=True).stdout.strip()
        assert dialogs.titles() == ['Commit & Push']
        assert dialogs.texts() == [f'Commit and push to {upstream}?']
        assert window._statusbar._msg_label.text() == f'Pushed to {upstream}'
        assert upstream == 'origin/master'
        assert 'ship it' in self._log(repo)

    def test_pushing_outside_a_repo_says_so(self, window, tmp_path, dialogs):
        loose = tmp_path / 'loose'
        loose.mkdir()
        window._file_path = loose / 'part.kenforma'
        window._temp_path = None
        dialogs.typed = 'ship it'
        window._commit_and_push()
        assert dialogs.titles() == ['Git']
        assert dialogs.texts() == ['Not inside a git repository.']

    def test_the_log_lists_commits(self, window, repo, dialogs):
        dialogs.typed = 'flange'
        window._named_commit()
        window._show_git_log()
        assert 'flange' in dialogs.texts()[-1]

    def test_the_log_outside_a_repo_says_so(self, window, tmp_path, dialogs):
        loose = tmp_path / 'loose'
        loose.mkdir()
        window._file_path = loose / 'part.kenforma'
        window._temp_path = None
        window._show_git_log()
        assert 'Not inside a git repository.' in dialogs.texts()[-1]


# ── Opening and the projects directory, through their dialogs ─────────────────

class TestOpenAndProjectsDialogs:

    def test_open_loads_the_chosen_file(self, window, tmp_path, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog
        target = tmp_path / 'chosen.kenforma'
        target.write_text('# chosen\n', encoding='utf-8')
        monkeypatch.setattr(QFileDialog, 'getOpenFileName',
                            staticmethod(lambda *a, **k: (str(target), '')))
        window.open_document()
        assert window._file_path == target

    def test_cancelling_open_changes_nothing(self, window):
        before = window._active_path()
        window.open_document()
        assert window._active_path() == before

    def test_open_asks_before_discarding(self, window, tmp_path,
                                         monkeypatch, dialogs):
        from PyQt6.QtWidgets import QFileDialog, QMessageBox
        target = tmp_path / 'chosen.kenforma'
        target.write_text('# chosen\n', encoding='utf-8')
        monkeypatch.setattr(QFileDialog, 'getOpenFileName',
                            staticmethod(lambda *a, **k: (str(target), '')))
        window._editor.setText('mine = 1')
        dialogs.answer = QMessageBox.StandardButton.Cancel
        window.open_document()
        assert window._file_path is None

    def test_setting_the_projects_directory_stores_it(
            self, window, tmp_path, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog
        chosen = tmp_path / 'my-designs'
        chosen.mkdir()
        monkeypatch.setattr(QFileDialog, 'getExistingDirectory',
                            staticmethod(lambda *a, **k: str(chosen)))
        window.set_projects_dir()
        assert window._projects_dir() == chosen

    def test_cancelling_leaves_it_alone(self, window, projects):
        window.set_projects_dir()          # the trap returns '' -- cancelled
        assert window._projects_dir() == projects


# ── The last few paths ────────────────────────────────────────────────────────

class TestRunWithSolve:
    """F6. Same run, with the assembly mate solver switched on."""

    def test_it_runs_and_emits(self, window):
        seen = []
        window.run_result_ready.connect(seen.append)
        window._editor.setText(TestRunning.GOOD)
        window._run_solve()
        assert len(seen) == 1

    def test_it_stops_a_pending_auto_run(self, window):
        window._editor.setText(TestRunning.GOOD)
        window._run_timer.start(50_000)
        window._run_solve()
        assert not window._run_timer.isActive()


class TestTheCancelCallback:
    """The solver polls this every iteration; Esc flips the flag."""

    def test_it_is_false_while_nothing_is_cancelled(self, window):
        assert window._make_cancel_callback()() is False

    def test_it_reports_a_requested_cancellation(self, window):
        window._run_cancel_requested = True
        assert window._make_cancel_callback()() is True

    def test_it_reads_the_flag_each_time_it_is_called(self, window):
        should_cancel = window._make_cancel_callback()
        assert should_cancel() is False
        window._run_cancel_requested = True
        assert should_cancel() is True


class TestSuggestDimensions:

    def test_it_raises_the_dock_for_a_drawing(self, window, monkeypatch,
                                              tmp_path):
        """The pipeline itself is the suggest panel's business; what the
        window owns is raising the dock and starting the run."""
        started = []
        window._update_drawing_target(KENDRAW)
        monkeypatch.setattr(window._suggest_panel, 'run',
                            lambda: started.append(True))
        window._suggest_dimensions()
        assert started == [True]
        assert not window._suggest_dock.isHidden()

    def test_it_does_not_start_a_run_without_a_drawing(
            self, window, monkeypatch, tmp_path):
        started = []
        window._update_drawing_target(tmp_path / 'part.kenforma')
        monkeypatch.setattr(window._suggest_panel, 'run',
                            lambda: started.append(True))
        window._suggest_dimensions()
        assert started == []


def _wait_until(predicate, timeout_ms=2000) -> bool:
    """PyQt 6.11 does not wrap ``QTest.qWaitUntil``. Same wait."""
    from PyQt6.QtCore import QElapsedTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    timer = QElapsedTimer()
    timer.start()
    app = QApplication.instance()
    while timer.elapsed() < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(10)
    if app is not None:
        app.processEvents()
    return bool(predicate())


class TestThePreviewWorker:
    """The render runs off the GUI thread, so the window only schedules it.

    A second Run while the first is still projecting does not start a
    second worker. It replaces the single pending generation.
    """

    @pytest.fixture
    def drawing(self, window, tmp_path):
        target = tmp_path / 'sheet.kendraw'
        target.write_text(KENDRAW.read_text(encoding='utf-8'),
                          encoding='utf-8')
        window._file_path = target
        return target

    def _hold_render(self, monkeypatch, hold):
        def fake_render(path, drawing=None):
            hold.wait(2)
            return TestTheDrawingPreview.Rendered()

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.render_drawing',
            fake_render)

    def test_a_drawing_starts_a_render(self, window, drawing, monkeypatch):
        hold = threading.Event()
        started = threading.Event()

        def fake_render(path, drawing=None):
            started.set()
            hold.wait(2)
            return TestTheDrawingPreview.Rendered()

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.render_drawing',
            fake_render)
        try:
            window._render_drawing_preview()
            assert started.wait(1)
            assert window._rebuild_scheduler.running_count == 1
        finally:
            hold.set()
            window._rebuild_scheduler.close()

    def test_it_says_what_it_is_rendering(self, window, drawing, monkeypatch):
        hold = threading.Event()
        self._hold_render(monkeypatch, hold)
        try:
            window._render_drawing_preview()
            assert 'sheet.kendraw' in window._statusbar._msg_label.text()
        finally:
            hold.set()
            if getattr(window, '_rebuild_scheduler', None) is not None:
                window._rebuild_scheduler.close()

    def test_a_second_render_does_not_start_another_worker(
            self, window, drawing, monkeypatch):
        hold = threading.Event()
        started = threading.Event()

        def fake_render(path, drawing=None):
            started.set()
            hold.wait(2)
            return TestTheDrawingPreview.Rendered()

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.render_drawing',
            fake_render)
        try:
            window._render_drawing_preview()
            assert started.wait(1)
            window._render_drawing_preview()
            assert window._rebuild_scheduler.running_count == 1
        finally:
            hold.set()
            window._rebuild_scheduler.close()

    def test_the_result_reaches_the_window(self, window, drawing, monkeypatch):
        def fake_render(path, drawing=None):
            return TestTheDrawingPreview.Rendered(
                ok=False, error='no backend')

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.render_drawing',
            fake_render)
        window._error_panel.clear()
        window._render_drawing_preview()
        assert _wait_until(
            lambda: 'no backend' in _panel_text(window._error_panel))
        assert 'no backend' in _panel_text(window._error_panel)

    def test_a_raised_render_clears_the_updating_header(
            self, window, drawing, monkeypatch):
        from kenforma.drawing.rebuild_report import UPDATING_HEADER

        window._viewport.show_drawing_preview(
            TestTheDrawingPreview.Rendered(ok=False, error='kept'),
            kendraw_path=drawing)
        preview = window._viewport.drawing_preview

        def fake_render(path, drawing=None):
            raise RuntimeError('backend exploded')

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.render_drawing',
            fake_render)
        window._render_drawing_preview()
        assert preview._header.text() == UPDATING_HEADER
        assert _wait_until(
            lambda: window._statusbar._msg_label.text()
            == '✗ Drawing preview: backend exploded')
        assert preview._header.text() != UPDATING_HEADER
        assert preview._result.error == 'kept'
        window._rebuild_scheduler.close()

    def test_a_late_first_generation_is_not_shown(
            self, window, drawing, monkeypatch):
        window._viewport.show_drawing_preview(
            TestTheDrawingPreview.Rendered(ok=False, error='kept'),
            kendraw_path=drawing)
        preview = window._viewport.drawing_preview
        hold = threading.Event()
        started = threading.Event()

        def fake_render(path, drawing=None):
            if not started.is_set():
                started.set()
                hold.wait(2)
                return TestTheDrawingPreview.Rendered(ok=False, error='first')
            return TestTheDrawingPreview.Rendered(ok=False, error='second')

        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.render_drawing',
            fake_render)
        try:
            window._render_drawing_preview()
            assert started.wait(1)
            window._render_drawing_preview()
            hold.set()
            assert _wait_until(
                lambda: getattr(preview._result, 'error', '') == 'second',
                3000)
            assert _wait_until(
                lambda: not window._rebuild_scheduler.is_busy, 3000)
            assert preview._result.error == 'second'
        finally:
            hold.set()
            window._rebuild_scheduler.close()


# ── The last of the reachable branches ────────────────────────────────────────

ASSEMBLY = REPO_ROOT / 'examples' / 'bolt_stack.kenforma'


class TestBranchesTheFirstPassMissed:
    """Round nine: the 34 statements #63 left uncovered.

    What is left after these is listed in that PR's body with a reason
    each; the rest is here.
    """

    def test_running_an_assembly_loads_the_assembly_view(self, window):
        """The other half of the run: `_run` takes a different branch
        for a result carrying an assembly rather than a part."""
        window._editor.setText(ASSEMBLY.read_text(encoding='utf-8'))
        seen = []
        window.run_result_ready.connect(seen.append)
        window._run_now()
        assert seen and seen[0].assembly is not None, seen[0].errors
        assert window._viewport._previews.get('__assembly__') is not None

    def test_an_assembly_run_leaves_the_face_list_empty(self, window):
        window._editor.setText(ASSEMBLY.read_text(encoding='utf-8'))
        window._run_now()
        assert window._named_face_panel._tree.topLevelItemCount() == 0

    def test_auto_run_schedules_a_run_when_the_box_is_checked(self, window):
        """Auto-run is off by default; with it on, typing arms the
        debounce timer rather than running immediately."""
        window._auto_run_cb.setChecked(True)
        try:
            assert not window._run_timer.isActive()
            window._editor.setText('part = 1')
            assert window._run_timer.isActive()
        finally:
            window._run_timer.stop()
            window._auto_run_cb.setChecked(False)

    def test_typing_with_auto_run_off_schedules_nothing(self, window):
        window._editor.setText('part = 1')
        assert not window._run_timer.isActive()

    def test_the_real_settings_name_the_application(self, window,
                                                    monkeypatch):
        """Every other test here redirects _settings at an ini file, so
        the real one -- the two names the app's QSettings is keyed on --
        was never executed. Constructing it reads nothing and writes
        nothing."""
        monkeypatch.undo()      # drop the fixture's _settings override
        settings = KenformaMainWindow._settings(window)
        assert settings.organizationName() == 'Kenforma'
        assert settings.applicationName() == 'Kenforma'

    def test_a_single_recent_file_stored_as_a_string_still_reads(
            self, window, tmp_path):
        """QSettings hands back a bare string rather than a one-item
        list when only one value was ever stored, which the ini backend
        does routinely."""
        only = tmp_path / 'only.kenforma'
        only.write_text('# one\n', encoding='utf-8')
        window._settings().setValue('recentFiles', str(only.resolve()))
        assert window._recent_files() == [str(only.resolve())]

    def test_rebuilding_the_recent_menu_before_it_exists_is_a_no_op(
            self, window):
        """_add_to_recent rebuilds the menu, and the menu is built after
        the first files can be added."""
        window._recent_menu = None
        window._rebuild_recent_menu()      # must not raise

    def test_opening_a_recent_file_asks_before_discarding(
            self, window, tmp_path, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        target = tmp_path / 'recent.kenforma'
        target.write_text('# recent\n', encoding='utf-8')
        window._editor.setText('mine = 1')
        dialogs.answer = QMessageBox.StandardButton.Cancel
        window._open_recent(str(target))
        assert window._file_path is None

    def test_answering_save_writes_and_continues(self, window, tmp_path,
                                                 dialogs):
        """The Save arm of the unsaved-changes prompt: it saves, and the
        close continues only because the save cleared the dirty flag."""
        from PyQt6.QtWidgets import QMessageBox
        target = tmp_path / 'answered.kenforma'
        window._file_path = target
        window._editor.setText('part = 1')
        dialogs.answer = QMessageBox.StandardButton.Save
        assert window._confirm_discard() is True
        assert target.read_text(encoding='utf-8') == 'part = 1'

    def test_answering_save_stops_the_close_if_the_save_failed(
            self, window, tmp_path, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        window._file_path = tmp_path / 'no-such-dir' / 'x.kenforma'
        window._editor.setText('part = 1')
        dialogs.answer = QMessageBox.StandardButton.Save
        assert window._confirm_discard() is False

    def test_a_named_commit_outside_a_repo_does_nothing(
            self, window, tmp_path, dialogs):
        loose = tmp_path / 'loose'
        loose.mkdir()
        window._file_path = loose / 'part.kenforma'
        window._temp_path = None
        dialogs.typed = 'a message'
        window._named_commit()          # must not raise
        assert not (loose / '.git').exists()

    def test_a_named_commit_never_rewrites_the_one_before_it(
            self, window, tmp_path, dialogs):
        """The commit before this one is somebody's real work whatever
        it is called, so the new one goes on top of it. With the amend
        gone there is no arm of this that could do otherwise, which is
        the point of asserting it."""
        import subprocess
        repo = tmp_path / 'repo'
        repo.mkdir()
        for args in (['init'], ['config', 'user.email', 'a@b.c'],
                     ['config', 'user.name', 'Test']):
            subprocess.run(['git', *args], cwd=repo, capture_output=True)
        target = repo / 'part.kenforma'
        target.write_text('part = 1', encoding='utf-8')
        window._editor.setText('part = 1')
        window._file_path = target
        window._temp_path = None
        subprocess.run(['git', 'add', '.'], cwd=repo, capture_output=True)
        subprocess.run(['git', 'commit', '-m', 'autosave'],
                       cwd=repo, capture_output=True)
        target.write_text('part = 2', encoding='utf-8')
        window._editor.setText('part = 2')
        dialogs.typed = 'later work'
        window._named_commit()
        log = subprocess.run(['git', 'log', '--pretty=%s'], cwd=repo,
                             capture_output=True, text=True).stdout
        assert 'later work' in log
        assert 'autosave' in log, (
            'a commit literally named "autosave" — an old one from before '
            'this changed, or the author\'s own — was amended away')

    def test_cancelling_commit_and_push_does_nothing(self, window, tmp_path,
                                                     dialogs):
        loose = tmp_path / 'loose'
        loose.mkdir()
        window._file_path = loose / 'part.kenforma'
        window._temp_path = None
        dialogs.typed = None            # cancelled
        window._commit_and_push()
        assert dialogs.shown == [], 'nothing should have been reported'

    def test_an_empty_push_message_does_nothing(self, window, tmp_path,
                                                dialogs):
        loose = tmp_path / 'loose'
        loose.mkdir()
        window._file_path = loose / 'part.kenforma'
        window._temp_path = None
        dialogs.typed = '   '
        window._commit_and_push()
        assert dialogs.shown == []

    def test_a_projects_dir_that_cannot_be_git_inited_still_works(
            self, window, tmp_path, settings_file, monkeypatch):
        """No git binary on the machine: autosave still works, there is
        just no version history."""
        import subprocess
        from PyQt6.QtCore import QSettings

        fresh = tmp_path / 'no-git-here'
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(fresh))
        s.sync()
        fresh.mkdir()

        def no_git(*args, **kwargs):
            raise FileNotFoundError('git: command not found')

        monkeypatch.setattr(subprocess, 'run', no_git)
        made = window._ensure_projects_dir()
        assert made.is_dir()
        assert not (made / '.git').exists()

    def test_a_temp_file_that_will_not_delete_does_not_block_the_close(
            self, window, tmp_path, monkeypatch):
        """Cleanup is best-effort: a locked or read-only autosave file
        leaves itself behind rather than stopping File → Close."""
        temp = tmp_path / 'projects' / 'unsaved_stuck.kenforma'
        temp.write_text('', encoding='utf-8')
        window._temp_path = temp

        real_unlink = Path.unlink

        def refuse(self, *args, **kwargs):
            if self == temp:
                raise OSError('permission denied')
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'unlink', refuse)
        window.close_document()
        assert window._editor.text() == ''
        assert temp.exists(), 'the fixture proved nothing if it was deleted'

    def test_a_temp_file_that_will_not_delete_does_not_block_save_as(
            self, window, tmp_path, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog

        window._editor.setText('part = 2')
        window._autosave()
        temp = window._temp_path
        assert temp.is_file()
        target = tmp_path / 'promoted.kenforma'
        real_unlink = Path.unlink

        def refuse(self, *args, **kwargs):
            if self == temp:
                raise OSError('permission denied')
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'unlink', refuse)
        monkeypatch.setattr(QFileDialog, 'getSaveFileName',
                            staticmethod(lambda *a, **k: (str(target), '')))
        window.save_document_as()
        assert window._file_path == target
        assert window._temp_path is None

    def test_the_drawing_target_survives_a_window_without_the_panel(
            self, window):
        """Both drawing entry points check for the panel before using
        it, because _setup_drawing_dock can be skipped."""
        panel = window._suggest_panel
        try:
            del window._suggest_panel
            window._update_drawing_target(KENDRAW)   # must not raise
            window._suggest_dimensions()             # must not raise
        finally:
            window._suggest_panel = panel


class TestACommitThatDoesNotHappen:
    """Found while covering the amend branch: committing an unchanged
    file exits non-zero with "nothing to commit" on stdout, and the
    status bar said "Committed: <message>" regardless -- so the one
    case where the user most needs to know their message went nowhere
    looked exactly like success.
    """

    @pytest.fixture
    def repo(self, window, tmp_path):
        import subprocess
        repo = tmp_path / 'repo'
        repo.mkdir()
        for args in (['init'], ['config', 'user.email', 'a@b.c'],
                     ['config', 'user.name', 'Test']):
            subprocess.run(['git', *args], cwd=repo, capture_output=True)
        target = repo / 'part.kenforma'
        target.write_text('part = 1', encoding='utf-8')
        window._editor.setText('part = 1')
        window._file_path = target
        window._temp_path = None
        subprocess.run(['git', 'add', '.'], cwd=repo, capture_output=True)
        subprocess.run(['git', 'commit', '-m', 'earlier work'], cwd=repo,
                       capture_output=True)
        return repo

    def test_an_unchanged_file_says_nothing_was_committed(self, window,
                                                          repo, dialogs):
        dialogs.typed = 'a message that goes nowhere'
        window._named_commit()
        assert 'Nothing committed' in window._statusbar._msg_label.text()

    def test_it_says_why(self, window, repo, dialogs):
        dialogs.typed = 'a message that goes nowhere'
        window._named_commit()
        assert 'nothing to commit' in \
            window._statusbar._msg_label.text().lower()

    def test_a_real_commit_still_reports_success(self, window, repo,
                                                 dialogs, tmp_path):
        (repo / 'part.kenforma').write_text('part = 2', encoding='utf-8')
        window._editor.setText('part = 2')
        dialogs.typed = 'real change'
        window._named_commit()
        assert 'Committed: real change' in window._statusbar._msg_label.text()

    def test_the_refusal_reader_skips_git_s_boilerplate(self):
        """The reason is the *last* stdout line, not the first: git
        leads with "On branch master", which explains nothing. My first
        version took the first line and this test is why it did not
        ship that way."""
        from kenforma.ui.mainwindow import _git_refusal

        class Completed:
            stdout = 'On branch master\nnothing to commit, working tree clean\n'
            stderr = ''

        assert _git_refusal(Completed()) == \
            'nothing to commit, working tree clean'

    def test_a_real_error_on_stderr_wins(self):
        """An actual failure -- no git identity, a hook refusing --
        writes one line to stderr, and that is the whole answer."""
        from kenforma.ui.mainwindow import _git_refusal

        class Completed:
            stdout = 'On branch master\n'
            stderr = 'Author identity unknown\n'

        assert _git_refusal(Completed()) == 'Author identity unknown'

    def test_a_silent_refusal_still_says_something(self):
        from kenforma.ui.mainwindow import _git_refusal

        class Completed:
            stdout = ''
            stderr = ''

        assert _git_refusal(Completed())


class _GitResult:
    def __init__(self, returncode=0, stdout='', stderr=''):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class TestCommitAndPushGatesOnTheCommit:
    """Commit & Push used to run a bare ``git push`` even when the
    commit did not land, and then toast "Pushed". The push now waits
    on the commit's return code and names the upstream.
    """

    @pytest.fixture(autouse=True)
    def _document_in_a_repo(self, window, projects):
        """The gates follow the open file. Recovery is outside the
        designs repo, so these tests open a saved document in one."""
        target = projects / 'part.kenforma'
        target.write_text('part = 1\n', encoding='utf-8')
        window._file_path = target
        window._temp_path = None
        window._editor.setText('part = 1\n')

    UPSTREAM = 'origin/main'
    NO_UPSTREAM = "fatal: no upstream configured for branch 'main'"
    NOTHING = 'nothing to commit, working tree clean'
    REJECTED = 'rejected'

    def _git(self, monkeypatch, outcomes):
        calls = []

        def run(args, **kwargs):
            calls.append(list(args))
            sub = args[1] if len(args) > 1 else ''
            return outcomes.get(sub, _GitResult())

        monkeypatch.setattr('kenforma.ui.mainwindow.subprocess.run', run)
        return calls

    def _yes(self, dialogs):
        from PyQt6.QtWidgets import QMessageBox
        dialogs.answer = QMessageBox.StandardButton.Yes

    def _record_prompt(self, monkeypatch, dialogs):
        from PyQt6.QtWidgets import QInputDialog
        prompts = []

        def get_text(*args, **kwargs):
            prompts.append((args[1], args[2]))
            typed = dialogs.typed
            return (typed, typed is not None)

        monkeypatch.setattr(QInputDialog, 'getText', staticmethod(get_text))
        return prompts

    @staticmethod
    def _pushed(calls):
        return [call for call in calls if len(call) > 1 and call[1] == 'push']

    def test_a_failed_commit_does_not_push_or_say_pushed(
            self, window, dialogs, monkeypatch):
        dialogs.typed = 'will not land'
        self._yes(dialogs)
        prompts = self._record_prompt(monkeypatch, dialogs)
        window._statusbar.show_message('idle')
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(
                returncode=1,
                stdout='On branch master\n' + self.NOTHING + '\n',
            ),
            'push': _GitResult(returncode=0),
        })
        window._commit_and_push()
        assert self._pushed(calls) == []
        assert any(call[1] == 'commit' for call in calls)
        assert prompts == [('Commit & Push', 'Commit message:')]
        assert dialogs.titles() == ['Commit & Push']
        assert dialogs.texts() == [f'Commit and push to {self.UPSTREAM}?']
        assert window._statusbar._msg_label.text() == (
            f'✗ Nothing committed: {self.NOTHING}')

    def test_no_upstream_does_not_commit_or_push(
            self, window, dialogs, monkeypatch):
        dialogs.typed = 'will not land'
        self._yes(dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=128, stderr=self.NO_UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=0),
        })
        window._commit_and_push()
        assert not any(call[1] == 'commit' for call in calls)
        assert self._pushed(calls) == []
        assert dialogs.shown == []
        assert window._statusbar._msg_label.text() == (
            f'✗ No upstream: {self.NO_UPSTREAM}')

    def test_declining_the_confirmation_does_not_commit_or_push(
            self, window, dialogs, monkeypatch):
        dialogs.typed = 'will not land'
        dialogs.answer = None
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=0),
        })
        window._statusbar.show_message('idle')
        window._commit_and_push()
        assert not any(call[1] == 'commit' for call in calls)
        assert self._pushed(calls) == []
        assert dialogs.titles() == ['Commit & Push']
        assert dialogs.texts() == [f'Commit and push to {self.UPSTREAM}?']
        assert window._statusbar._msg_label.text() == 'idle'

    def test_a_failed_push_does_not_say_pushed(
            self, window, dialogs, monkeypatch):
        dialogs.typed = 'landed locally'
        self._yes(dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=1, stderr=self.REJECTED + '\n'),
        })
        window._commit_and_push()
        assert self._pushed(calls) == [
            ['git', 'push', 'origin', 'HEAD:main']]
        assert ['git', 'push'] not in calls
        assert dialogs.texts() == [f'Commit and push to {self.UPSTREAM}?']
        assert window._statusbar._msg_label.text() == (
            f'✗ Push failed: {self.REJECTED}')

    def test_success_says_pushed_to_the_upstream(
            self, window, dialogs, monkeypatch):
        dialogs.typed = 'ship it'
        self._yes(dialogs)
        prompts = self._record_prompt(monkeypatch, dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=0),
        })
        window._commit_and_push()
        assert self._pushed(calls) == [
            ['git', 'push', 'origin', 'HEAD:main']]
        assert prompts == [('Commit & Push', 'Commit message:')]
        assert dialogs.titles() == ['Commit & Push']
        assert dialogs.texts() == [f'Commit and push to {self.UPSTREAM}?']
        assert window._statusbar._msg_label.text() == (
            f'Pushed to {self.UPSTREAM}')

    def _as_untitled(self, window):
        """Drop the saved file the autouse fixture opened.

        The recovery file is real and outside the designs repo. Commit
        must still refuse it.
        """
        window._file_path = None
        window._editor.setText('part = 1\n')
        window._autosave()
        assert window._recovery_file is not None
        assert window._recovery_file.is_file()

    def _both_commands_refuse(self, window, dialogs, calls):
        dialogs.typed = 'should not commit'
        window._named_commit()
        window._commit_and_push()
        assert calls == []
        assert dialogs.texts() == [
            'Save the document before committing.',
            'Save the document before committing.',
        ]
        assert 'Not inside a git repository.' not in dialogs.texts()

    def test_an_untitled_failed_commit_refuses_before_either_command(
            self, window, dialogs, monkeypatch):
        """Untitled twin of the failed-commit gate."""
        self._as_untitled(window)
        self._yes(dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(
                returncode=1,
                stdout='On branch master\n' + self.NOTHING + '\n',
            ),
            'push': _GitResult(returncode=0),
        })
        self._both_commands_refuse(window, dialogs, calls)

    def test_an_untitled_missing_upstream_refuses_before_either_command(
            self, window, dialogs, monkeypatch):
        """Untitled twin of the missing-upstream gate."""
        self._as_untitled(window)
        self._yes(dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(
                returncode=128, stderr=self.NO_UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=0),
        })
        self._both_commands_refuse(window, dialogs, calls)

    def test_an_untitled_declined_push_refuses_before_either_command(
            self, window, dialogs, monkeypatch):
        """Untitled twin of the declined-confirmation gate."""
        self._as_untitled(window)
        dialogs.answer = None
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=0),
        })
        self._both_commands_refuse(window, dialogs, calls)

    def test_an_untitled_failed_push_refuses_before_either_command(
            self, window, dialogs, monkeypatch):
        """Untitled twin of the failed-push gate."""
        self._as_untitled(window)
        self._yes(dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=1, stderr=self.REJECTED + '\n'),
        })
        self._both_commands_refuse(window, dialogs, calls)

    def test_an_untitled_successful_push_refuses_before_either_command(
            self, window, dialogs, monkeypatch):
        """Untitled twin of the successful-push gate."""
        self._as_untitled(window)
        self._yes(dialogs)
        calls = self._git(monkeypatch, {
            'rev-parse': _GitResult(returncode=0, stdout=self.UPSTREAM + '\n'),
            'commit': _GitResult(returncode=0),
            'push': _GitResult(returncode=0),
        })
        self._both_commands_refuse(window, dialogs, calls)


class TestCtrlBackslashSheetMatchesTheBinding:
    """Ctrl+\\ is one backslash and the HELP_CHORDS viewport row.

    The sheet used to drop the backslash. INSTALL used to write two.
    The registry action is what both the sheet and INSTALL say.
    """

    def test_the_sheet_and_install_match_the_binding(self, window):
        import inspect

        from kenforma.ui.primary_chrome import (
            CHORD_TOGGLE_VIEWPORT, HELP_CHORDS,
        )
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        found = []

        def walk(actions):
            for item in actions:
                if item.isSeparator():
                    continue
                found.append(item)
                menu = item.menu()
                if menu is not None:
                    walk(menu.actions())

        walk(window.menuBar().actions())
        action = next(
            a for a in found
            if a.text().replace('&', '') == 'Toggle Viewport')
        chord = action.shortcut().toString()
        assert chord == 'Ctrl+\\'
        assert chord == CHORD_TOGGLE_VIEWPORT
        registry = next(
            row for row in HELP_CHORDS if row.chord == CHORD_TOGGLE_VIEWPORT)
        assert registry.action == 'Show or hide the 3D view'
        assert dict(shortcut_sheet_rows())[chord] == registry.action

        install = (REPO_ROOT / 'INSTALL.md').read_text(encoding='utf-8')
        assert f'| `{chord}` | {registry.action} |' in install
        menu_row = (
            'Git → Commit and Push | Commit with a message, then push '
            'to the upstream branch. No keyboard shortcut. '
            'Not on the Ctrl+? sheet. |'
        )
        assert menu_row in install
        assert 'Ctrl+Shift+P' not in install
        assert 'Ctrl+Shift+U' not in install
        source = inspect.getsource(type(window)._toggle_viewport)
        assert 'setVisible' in source
        assert 'isVisible' in source


class TestTheLastReachableBranches:
    """Three more the first pass missed. What remains after these is
    listed in the PR body with a reason each."""

    def test_a_stored_visibility_string_is_read_as_a_boolean(
            self, qapp, tmp_path, settings_file, projects, monkeypatch):
        """QSettings' ini backend hands booleans back as the strings
        'true' and 'false'. Read naively, 'false' is truthy and the
        dock the user closed comes back on the next launch."""
        from PyQt6.QtCore import QSettings
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(projects))
        s.setValue('namedFacesVisible', 'false')      # the string, as ini
        s.sync()
        monkeypatch.setattr(
            KenformaMainWindow, '_settings',
            lambda self: QSettings(str(settings_file),
                                   QSettings.Format.IniFormat))
        home = tmp_path / 'home3'
        home.mkdir()
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
        w = KenformaMainWindow()
        try:
            assert w._named_face_dock.isHidden()
        finally:
            closing(w)
            w.deleteLater()

    def test_the_face_list_survives_a_window_without_the_panel(self, window):
        """Both entry points check for the panel first, because
        _setup_named_face_dock can be skipped."""
        panel = window._named_face_panel
        try:
            del window._named_face_panel
            window._reload_named_faces(None)          # must not raise
            window._update_named_faces(object())      # must not raise
        finally:
            window._named_face_panel = panel


class TestPartPickingIsWired:
    """The GL widget emits ``partSelected`` when the user clicks a part
    in the assembly viewport, and the window shows the name.

    I first listed this as not offscreen-reachable, on the grounds that
    it needs a real GL context. That was wrong: the window imports
    ``KenformaViewport`` inside ``_setup_central_widget``, so a subclass
    that carries a GL widget is enough, and the connection then runs
    exactly as it does on a machine with PyOpenGL. Nothing had covered
    the part-picking wiring at all.
    """

    @pytest.fixture
    def picking_window(self, qapp, tmp_path, settings_file, projects,
                       monkeypatch):
        from PyQt6.QtCore import QSettings, pyqtSignal
        from PyQt6.QtWidgets import QWidget
        import kenforma.ui.viewport as viewport_module

        class FakeGL(QWidget):
            """Only the signal the window looks for."""
            partSelected = pyqtSignal(str)

        class ViewportWithGl(viewport_module.KenformaViewport):
            def __init__(self, parent=None):
                super().__init__(parent)
                self._gl_widget = FakeGL()

        monkeypatch.setattr(viewport_module, 'KenformaViewport',
                            ViewportWithGl)
        monkeypatch.setattr(
            KenformaMainWindow, '_settings',
            lambda self: QSettings(str(settings_file),
                                   QSettings.Format.IniFormat))
        home = tmp_path / 'home4'
        home.mkdir()
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(projects))
        s.sync()

        w = KenformaMainWindow()
        yield w
        closing(w)
        w.deleteLater()

    @pytest.fixture
    def window_over(self, qapp, tmp_path, settings_file, projects,
                    monkeypatch):
        """Build a window over a viewport whose ``_gl_widget`` is what
        the test says it is, whatever this machine has installed.

        The subclass sets the attribute *after* ``super().__init__``, so
        a real GL widget built by a machine with PyOpenGL is replaced
        rather than raced with.
        """
        import contextlib

        from PyQt6.QtCore import QSettings
        import kenforma.ui.viewport as viewport_module

        real_viewport = viewport_module.KenformaViewport

        @contextlib.contextmanager
        def build(*, gl_widget):
            class ViewportWithGivenGl(real_viewport):
                def __init__(self, parent=None):
                    super().__init__(parent)
                    self._gl_widget = gl_widget

                def _get_or_create_gl(self):
                    # Startup File → New calls load_part, which would
                    # otherwise build a real widget when this is None.
                    # The test's widget — including None — is the one.
                    return self._gl_widget

            monkeypatch.setattr(viewport_module, 'KenformaViewport',
                                ViewportWithGivenGl)
            monkeypatch.setattr(
                KenformaMainWindow, '_settings',
                lambda self: QSettings(str(settings_file),
                                       QSettings.Format.IniFormat))
            home = tmp_path / 'home5'
            home.mkdir(exist_ok=True)
            monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
            monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
            monkeypatch.delenv('LOCALAPPDATA', raising=False)
            s = QSettings(str(settings_file), QSettings.Format.IniFormat)
            s.setValue('projectsDir', str(projects))
            s.sync()

            w = KenformaMainWindow()
            try:
                yield w
            finally:
                closing(w)
                w.deleteLater()

        return build

    def test_the_signal_is_connected(self, picking_window):
        assert picking_window._viewport._gl_widget is not None

    def test_clicking_a_part_names_it_on_the_status_bar(self,
                                                        picking_window):
        picking_window._viewport._gl_widget.partSelected.emit('casing')
        assert 'casing' in picking_window._statusbar._msg_label.text()

    def test_clicking_empty_space_says_no_selection(self, picking_window):
        picking_window._viewport._gl_widget.partSelected.emit('')
        assert 'No selection' in picking_window._statusbar._msg_label.text()

    def test_the_connection_is_made_exactly_once(self, picking_window):
        """A second connect would show the name twice."""
        gl = picking_window._viewport._gl_widget
        assert gl.receivers(gl.partSelected) == 1

    def test_a_viewport_with_no_gl_widget_builds_a_working_window(
            self, window_over):
        """Every machine reaches this: no PyOpenGL at all.

        The first version of this test asserted the *ambient*
        ``_gl_widget is None``, which is a statement about the machine
        rather than about the code -- true in the cloud sandbox, false
        on the laptop, where PyOpenGL is installed and Qt builds a
        QOpenGLWidget under the offscreen platform while complaining
        about it. It broke main. The condition is constructed here, so
        it holds wherever this runs.
        """
        with window_over(gl_widget=None) as w:
            assert w._viewport._gl_widget is None
            assert w._statusbar is not None
            # The slot is still there and still works; it is simply not
            # connected to anything.
            w._on_part_selected('casing')
            assert 'casing' in w._statusbar._msg_label.text()

    def test_a_gl_widget_with_no_picking_signal_builds_a_working_window(
            self, window_over):
        """The other half of the guard. An older GL widget, or a build
        with picking compiled out, has no ``partSelected`` -- and the
        window must come up rather than raising AttributeError out of
        its constructor."""
        from PyQt6.QtWidgets import QWidget

        class GlWithoutPicking(QWidget):
            pass

        with window_over(gl_widget=GlWithoutPicking()) as w:
            assert not hasattr(w._viewport._gl_widget, 'partSelected')
            assert w._statusbar is not None
            w._on_part_selected('casing')
            assert 'casing' in w._statusbar._msg_label.text()
