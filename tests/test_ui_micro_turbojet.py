"""
tests/test_ui_micro_turbojet.py
===============================
The micro-turbojet opened through the path the UI uses.

``KenformaMainWindow._load_file`` reads the file and calls
``_run_now``, which is ``KenformaRunner().run(path)``. A direct
runner call is not this test.

Offscreen. No modal: the dialog trap is the same idea as
``tests/test_ui_mainwindow.py``. Unmarked so hardware quick's
pure-Python tier collects it (``QT_QPA_PLATFORM=offscreen``).
It does not construct ``KenformaGLViewport``, so it is not on
the xvfb list.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from ._ui_window import closing                               # noqa: E402

ASSEMBLY = (
    Path(__file__).parent.parent / 'examples' / 'micro_turbojet'
    / 'micro_turbojet.kenforma'
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))

    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    stored.setValue('projectsDir', str(projects))
    stored.sync()

    from PyQt6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox
    monkeypatch.setattr(
        QInputDialog, 'getText', staticmethod(lambda *a, **k: (None, False)))
    for name in ('warning', 'critical', 'information', 'about', 'question'):
        monkeypatch.setattr(
            QMessageBox, name, staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    monkeypatch.setattr(
        QFileDialog, 'getOpenFileName', staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(
        QFileDialog, 'getSaveFileName', staticmethod(lambda *a, **k: ('', '')))

    host = KenformaMainWindow()
    yield host
    closing(host)
    host.deleteLater()


def test_opening_the_assembly_rebuilds_with_no_errors_or_warnings(window):
    seen = []
    window.run_result_ready.connect(seen.append)
    window._load_file(ASSEMBLY)
    assert seen, 'File > Open did not run the file'
    result = seen[-1]
    assert result.errors == [], result.errors
    assert result.warnings == [], result.warnings
    assert result.assembly is not None
    assert result.assembly.n_instances == 30
    assert result.assembly.n_mates == 69
    solve = result.assembly_solve_result
    assert solve is not None and solve.converged
