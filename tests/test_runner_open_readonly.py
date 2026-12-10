"""File → Open must not rewrite the file it opened.

``_load_file`` reads the source into the editor and runs that buffer.
A clean open is not a save. The bytes and the mtime stay what they
were, for the same shapes the runner test covers, including a copy of
the shipped examples outside ``/tmp/`` so the old hue write-back would
have accepted the path.

Offscreen Qt. The 3D view is left out: this is about the file, not
the picture.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QDialog, QFileDialog, QMessageBox,
)

from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402
from .test_runner_source_readonly import (                    # noqa: E402
    ASSEMBLY,
    COMMENTED,
    EXAMPLES,
    LUG,
    MULTILINE,
    SINGLE,
    _assert_unchanged,
    _stamp,
    _write,
    user_design_dir,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    """An untrapped modal blocks on the offscreen platform."""
    def record(*args, **kwargs):
        return None

    for name in ('warning', 'critical', 'information', 'about', 'question'):
        monkeypatch.setattr(QMessageBox, name, staticmethod(record))
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    monkeypatch.setattr(QFileDialog, 'getOpenFileName',
                        staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(QFileDialog, 'getSaveFileName',
                        staticmethod(lambda *a, **k: ('', '')))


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
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)

    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    stored.setValue('projectsDir', str(projects))
    stored.sync()

    with without_gl():
        opened = KenformaMainWindow()
        yield opened
        closing(opened, destroy=True)


def _open_all(window, files: list[Path]) -> None:
    """Open each file. Snapshot every file first.

    Opening an assembly runs the parts it inserts. The snapshot is
    from before any open, so a rewrite of a sibling is still a failure.
    """
    before = {path: _stamp(path) for path in files}
    for path in files:
        window._load_file(path)
        assert window._file_path == path
        assert window._dirty is False
    for path, stamp in before.items():
        _assert_unchanged(path, stamp)


def test_open_does_not_rewrite_the_four_shapes(window):
    with user_design_dir() as designs:
        files = [
            _write(designs, 'lug.kenforma', LUG),
            _write(designs, 'single.kenforma', SINGLE),
            _write(designs, 'commented.kenforma', COMMENTED),
            _write(designs, 'multi.kenforma', MULTILINE),
            _write(designs, 'widget.kenforma', SINGLE),
            _write(designs, 'stack.kenforma', ASSEMBLY),
        ]
        _open_all(window, files)


def test_open_does_not_rewrite_example_files(window):
    with user_design_dir() as designs:
        dest = designs / 'shipped'
        shutil.copytree(EXAMPLES, dest)
        files = sorted(dest.glob('*.kenforma'))
        assert files
        _open_all(window, files)
