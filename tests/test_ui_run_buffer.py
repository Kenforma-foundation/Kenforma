"""
Run saves a named file the way Ctrl+S does, then builds the editor.

``MainWindow._run`` used to execute the file on disk whenever the
document had been saved, so an unsaved edit was ignored. A named
document is now written first (``save_document``, the Ctrl+S path)
and the build always executes the buffer. A failed save is a status
bar line, not a dialog, and the build still runs. An untitled
document is not saved and is not asked to Save As.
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

pytestmark = pytest.mark.display


def block_source(dia: int) -> str:
    """A square pad whose side is ``DIA`` millimetres."""
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.units import UnitSystem, mm\n"
        "from kenforma.part import Part, Material\n"
        "units = UnitSystem('mm', 'degree')\n"
        f"DIA = {dia} * mm\n"
        "part = Part(\n"
        "    name='block',\n"
        "    units=units,\n"
        "    material=Material.aluminum(),\n"
        "    color_hue=40.0,\n"
        ")\n"
        "\n"
        "@part.sketch(part.XY_plane, name='outline')\n"
        "def outline(sk):\n"
        "    sk.polyline([\n"
        "        (0 * mm, 0 * mm),\n"
        "        (DIA, 0 * mm),\n"
        "        (DIA, DIA),\n"
        "        (0 * mm, DIA),\n"
        "    ], name='rim')\n"
        "    return sk\n"
        "\n"
        "part.extrude(outline, depth=1 * mm, name='Box')\n"
    )


PLATE = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
units = UnitSystem('mm', 'degree')
part = Part(
    name='sibling_plate',
    units=units,
    material=Material.aluminum(),
    color_hue=40.0,
)

@part.sketch(part.XY_plane, name='sk')
def sk(s):
    s.polyline([
        (0 * mm, 0 * mm),
        (5 * mm, 0 * mm),
        (5 * mm, 5 * mm),
        (0 * mm, 5 * mm),
    ], name='o')
    return s

part.extrude(sk, depth=1 * mm, name='Body')
"""


def stack_source(gap: int) -> str:
    """An assembly that inserts a sibling and shifts it by ``GAP``."""
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "units = UnitSystem('mm', 'degree')\n"
        f"GAP = {gap} * mm\n"
        "assembly = Assembly(name='stack', units=units)\n"
        "plate = assembly.insert('plate.kenforma', name='plate')\n"
        "plate.translate(GAP, 0 * mm, 0 * mm)\n"
    )


def x_span_mm(part) -> float:
    lo, hi = part.bbox_si()
    return (hi[0] - lo[0]) * 1000.0


class Dialogs:
    """Record modals instead of showing them.

    An untrapped ``QMessageBox`` blocks on the offscreen platform.
    """

    def __init__(self):
        self.shown = []

    def record(self, kind):
        def call(*args, **kwargs):
            title = args[1] if len(args) > 1 else ''
            text = args[2] if len(args) > 2 else ''
            self.shown.append((kind, str(title), str(text)))
            return None
        return call


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

    trap = Dialogs()
    for name in ('warning', 'critical', 'information', 'about'):
        monkeypatch.setattr(QMessageBox, name, staticmethod(trap.record(name)))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(trap.record('question')))
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    monkeypatch.setattr(QFileDialog, 'getOpenFileName',
                        staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(QFileDialog, 'getSaveFileName',
                        staticmethod(lambda *a, **k: ('', '')))
    return trap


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
    """The same isolated main window ``tests/test_ui_mainwindow.py`` builds."""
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

    w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


def _open_saved(window, path: Path, text: str) -> bytes:
    path.write_text(text, encoding='utf-8')
    original = path.read_bytes()
    window._load_file(path)
    assert window._file_path == path
    assert not window._dirty
    assert window._mate_result.success, window._mate_result.errors
    return original


#: Status bar text when Run could not write the open file. ``show_error``
#: supplies the leading ``✗``.
SAVE_FAILED = (
    "✗ Couldn't save {name}: {reason}. Built from the editor."
)


def _saved_clean(window, path: Path, text: str) -> None:
    assert window._mate_result.success, window._mate_result.errors
    assert x_span_mm(window._last_part) == pytest.approx(20.0)
    assert path.read_text(encoding='utf-8') == text
    assert path.read_text(encoding='utf-8') == window._editor.text()
    assert window._dirty is False
    assert ' *' not in window.windowTitle()
    assert window.windowTitle() == f'{path.name} — Kenforma'


class TestRunSavesThenBuilds:
    """A named document: Ctrl+S, then the buffer."""

    def test_run_now_saves_the_edit_and_builds_it(self, window, tmp_path):
        path = tmp_path / 'block.kenforma'
        _open_saved(window, path, block_source(10))
        assert x_span_mm(window._last_part) == pytest.approx(10.0)

        edited = block_source(20)
        window._editor.setText(edited)
        assert window._dirty
        assert ' *' in window.windowTitle()

        window._run_now()
        _saved_clean(window, path, edited)

    def test_run_solve_saves_the_edit_and_builds_it(self, window, tmp_path):
        path = tmp_path / 'block.kenforma'
        _open_saved(window, path, block_source(10))
        edited = block_source(20)
        window._editor.setText(edited)
        assert window._dirty

        window._run_solve()
        _saved_clean(window, path, edited)

    def test_auto_run_saves_and_builds_on_the_first_fire(
            self, window, tmp_path, monkeypatch):
        """One write. The old debounce ran, then autosaved, so a run
        that read the file was one edit behind — and a save inside the
        run plus that autosave would write the file twice."""
        path = tmp_path / 'block.kenforma'
        _open_saved(window, path, block_source(10))
        writes = []
        real = Path.write_text

        def counting(self, *args, **kwargs):
            if Path(self) == path:
                writes.append(args[0] if args else kwargs.get('data'))
            return real(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'write_text', counting)
        seen = []
        window.run_result_ready.connect(seen.append)

        edited = block_source(20)
        window._auto_run_cb.setChecked(True)
        window._editor.setText(edited)
        assert window._run_timer.isActive()
        # One fire. Leaving the timer armed would run again at 500 ms.
        window._run_timer.stop()
        window._run_timer.timeout.emit()

        assert writes == [edited]
        assert len(seen) == 1
        assert seen[0].success, seen[0].errors
        assert x_span_mm(seen[0].part) == pytest.approx(20.0)
        _saved_clean(window, path, edited)

    def test_a_failed_save_still_builds_and_says_so(
            self, window, tmp_path, monkeypatch, dialogs):
        path = tmp_path / 'block.kenforma'
        _open_saved(window, path, block_source(10))
        on_disk = path.read_bytes()
        assert b'DIA = 10 * mm' in on_disk
        window._editor.setText(block_source(20))
        real = Path.write_text

        def refuse(self, *args, **kwargs):
            if Path(self) == path:
                raise PermissionError('read-only')
            return real(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'write_text', refuse)
        window._run_now()

        assert window._mate_result.success, window._mate_result.errors
        assert x_span_mm(window._last_part) == pytest.approx(20.0)
        assert path.read_bytes() == on_disk
        assert window._dirty is True
        assert window.windowTitle() == 'block.kenforma * — Kenforma'
        assert window._statusbar._msg_label.text() == SAVE_FAILED.format(
            name='block.kenforma', reason='read-only')
        assert dialogs.shown == []

    def test_an_unsaved_edit_still_resolves_a_relative_insert(
            self, window, tmp_path):
        plate = tmp_path / 'plate.kenforma'
        plate.write_text(PLATE, encoding='utf-8')
        plate_bytes = plate.read_bytes()
        path = tmp_path / 'stack.kenforma'
        _open_saved(window, path, stack_source(10))
        loaded = window._mate_result
        assert loaded.success, loaded.errors
        assert loaded.assembly.instances[0].source_path.resolve() == plate.resolve()
        assert loaded.assembly.instances[0].transform[0, 3] == pytest.approx(0.010)

        edited = stack_source(20)
        window._editor.setText(edited)
        assert window._dirty
        window._run_now()

        result = window._mate_result
        assert result.success, result.errors
        inst = result.assembly.instances[0]
        assert inst.part.name == 'sibling_plate'
        assert inst.source_path.resolve() == plate.resolve()
        assert inst.transform[0, 3] == pytest.approx(0.020)
        assert path.read_text(encoding='utf-8') == edited
        assert window._dirty is False
        assert plate.read_bytes() == plate_bytes

    def test_opening_a_read_only_file_does_not_save(self, window, tmp_path):
        """File → Open runs the model. A clean open must not write,
        or a read-only file reports ``Couldn't save`` before any edit."""
        path = tmp_path / 'block.kenforma'
        path.write_bytes(block_source(10).encode('utf-8'))
        path.chmod(0o444)
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns

        window._load_file(path)

        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert "Couldn't save" not in window._statusbar._msg_label.text()
        assert window._mate_result.success, window._mate_result.errors
        assert x_span_mm(window._last_part) == pytest.approx(10.0)
        assert window._dirty is False

    def test_opening_a_crlf_file_does_not_rewrite_it(self, window, tmp_path):
        """read_text folds CRLF to LF. Writing that back on open would
        change the file, and git, with no edit."""
        path = tmp_path / 'block.kenforma'
        crlf = block_source(10).replace('\n', '\r\n').encode('utf-8')
        assert b'\r\n' in crlf
        path.write_bytes(crlf)
        before = path.read_bytes()

        window._load_file(path)
        assert not window._dirty
        window._run_now()

        assert path.read_bytes() == before
        assert window._mate_result.success, window._mate_result.errors

    def test_a_clean_run_does_not_write(self, window, tmp_path, monkeypatch):
        path = tmp_path / 'block.kenforma'
        _open_saved(window, path, block_source(10))
        assert window._dirty is False
        writes = []
        real = Path.write_text

        def counting(self, *args, **kwargs):
            writes.append(Path(self))
            return real(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'write_text', counting)
        window._run_now()

        assert writes == []
        assert window._mate_result.success, window._mate_result.errors
        assert x_span_mm(window._last_part) == pytest.approx(10.0)


class TestUntitledRunSource:
    """No saved path. No Save As, nothing in the designs folder, and
    ``run_source`` keeps ``'<unsaved>'`` so a file that exists only
    beside the recovery cache is not the one a relative lookup finds."""

    def test_an_untitled_document_runs_the_buffer_without_saving(
            self, window, projects, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog

        assert window._file_path is None
        save_as = []
        monkeypatch.setattr(
            QFileDialog, 'getSaveFileName',
            staticmethod(lambda *a, **k: save_as.append(a) or ('', '')))
        designs = sorted(p.name for p in projects.iterdir())
        recovery = window._temp_path.read_bytes()
        cache = window._temp_path.parent
        marker = cache / 'only_in_cache.txt'
        marker.write_text('from-cache\n', encoding='utf-8')
        source = (
            "from pathlib import Path\n"
            "_marker = Path(__file__).resolve().parent / 'only_in_cache.txt'\n"
            "if _marker.is_file():\n"
            "    raise RuntimeError(\n"
            "        'untitled run resolved from the recovery cache: '\n"
            "        + str(_marker))\n"
            + block_source(20)
        )
        window._editor.setText(source)
        # Typing arms recovery. Stop it so this asserts what Run writes,
        # not the timer that is still the recovery path.
        assert window._recovery_timer.isActive()
        window._recovery_timer.stop()
        window._run_now()

        assert save_as == []
        assert sorted(p.name for p in projects.iterdir()) == designs
        assert window._temp_path.read_bytes() == recovery
        assert window._file_path is None
        assert window._mate_result.success, window._mate_result.errors
        assert window._mate_result.file_path == '<unsaved>'
        assert x_span_mm(window._last_part) == pytest.approx(20.0)
