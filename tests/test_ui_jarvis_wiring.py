"""
tests/test_ui_jarvis_wiring.py
==============================
The JARVIS dock, its View-menu toggle, and the offline contract are
chrome, so assert the symbols exist and a real window grows the dock.

The 3D view is not part of either check. It is left out the same way
``tests/test_ui_shortcuts.py`` leaves it out: a ``QOpenGLWidget`` is
the one child whose lifetime is not Python's. See
``tests/_ui_window.without_gl``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.jarvis_model import OFFLINE_BANNER           # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def settings_file(tmp_path):
    return tmp_path / 'settings.ini'


@pytest.fixture
def projects(tmp_path):
    d = tmp_path / 'projects'
    d.mkdir()
    (d / '.git').mkdir()
    return d


@pytest.fixture
def window(qapp, tmp_path, settings_file, projects, monkeypatch):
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

    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


class TestMainWindowHooks:

    def test_mainwindow_declares_the_dock_hooks(self):
        require_editor_qt(allow_module_level=False)
        for name in ('_setup_jarvis_dock', '_remember_jarvis_visibility'):
            assert callable(getattr(KenformaMainWindow, name, None)), name


class TestTheJarvisDock:

    def test_it_builds_the_panel(self, window):
        assert window._jarvis_panel is not None
        assert window._jarvis_dock is not None
        assert window._jarvis_dock.objectName() == 'jarvisDock'
        assert window._jarvis_panel._banner.text() == OFFLINE_BANNER

    def test_it_is_visible_by_default(self, window):
        assert not window._jarvis_dock.isHidden()

    def test_the_view_action_carries_the_shortcut(self, window):
        assert window._jarvis_action.shortcut().toString() == 'Ctrl+Shift+J'
        assert 'JARVIS' in window._jarvis_action.text()

    def test_toggling_it_is_remembered(self, window):
        window._jarvis_action.setChecked(True)
        assert str(window._settings().value('jarvisPanelVisible')).lower() \
            in ('true', '1')
        window._jarvis_action.setChecked(False)
        assert str(window._settings().value('jarvisPanelVisible')).lower() \
            in ('false', '0')

    def test_the_stored_choice_is_honoured_at_startup(
            self, qapp, tmp_path, settings_file, projects, monkeypatch):
        s = QSettings(str(settings_file), QSettings.Format.IniFormat)
        s.setValue('projectsDir', str(projects))
        s.setValue('jarvisPanelVisible', False)
        s.sync()
        monkeypatch.setattr(
            KenformaMainWindow, '_settings',
            lambda self: QSettings(str(settings_file),
                                   QSettings.Format.IniFormat))
        home = tmp_path / 'home2'
        home.mkdir()
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
        with without_gl():
            w = KenformaMainWindow()
        try:
            assert w._jarvis_dock.isHidden()
        finally:
            closing(w, destroy=True)

    def test_run_fixture_from_the_window_panel(self, window):
        """The dock is the chrome entry: the same Run fixture the user hits."""
        panel = window._jarvis_panel
        panel.run_selected_fixture()
        assert panel.last_result() is not None
        assert panel.last_result().passed is True
        assert panel.last_result().fixture_id == 'block_then_hole_repair'
