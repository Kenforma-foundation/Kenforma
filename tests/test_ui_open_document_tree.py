"""
tests/test_ui_open_document_tree.py
====================================
Opening a different file must not inherit the previous document's
feature-tree chrome.

``load_part`` writes ``_suppressed_names`` and the rollback bar back
by feature name so an F5 rerun of the *same* document keeps them.
File → New drops that scratchpad (``clear`` → ``reset_document_state``).
Every open of a *different* path has to do the same before ``_run_now``,
or a feature named ``X`` in the new file is hidden because the previous
file hid an ``X``.

Paths that reach ``_load_file`` (there is no drag-and-drop opener):

* File → Open — ``open_document``
* Open Recent — ``_open_recent`` (the menu action)
* command line / cold start — ``_open_startup_document`` →
  ``_open_hour_path_file``
* Ctrl+K / command palette — the Open row (dialog) and a harvested
  Open Recent row
* assembly Open — ``_open_instance``

A reload of the path already open keeps the scratchpad. There is no
revert command and no file-watch; ``_load_file`` of that same path is
the rerun F5 already does. Opening the file again *after another
document* restores only what the file itself executes (``part.suppress``),
not the scratchpad from the earlier visit.

Assembly selection is the same leak. ``_selected_mate_name`` and
``_selected_instance_name`` live on the window, and an assembly run
re-selects them by name. A different-path Open, File → New, and Close
clear both. A reload of the assembly already open keeps the pick.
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


def _source(name: str, *, suppress: bool) -> str:
    """One extrude named ``X``. ``suppress`` is what the file stores."""
    tail = "part.suppress(part.get_feature('X'))\n" if suppress else ''
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.part import Part, Material\n"
        "from kenforma.color import ColorRegistry\n"
        "\n"
        "part = Part(\n"
        f"    name={name!r},\n"
        "    units=UnitSystem('mm', 'degree'),\n"
        "    material=Material.default(),\n"
        "    registry=ColorRegistry(),\n"
        ")\n"
        "\n"
        "@part.sketch(part.XY_plane, name='profile')\n"
        "def profile(sk):\n"
        "    sk.polyline([\n"
        "        (0 * mm, 0 * mm), (10 * mm, 0 * mm),\n"
        "        (10 * mm, 10 * mm), (0 * mm, 10 * mm),\n"
        "    ])\n"
        "    return sk\n"
        "\n"
        "part.extrude(profile, depth=5 * mm, name='X')\n"
        f"{tail}"
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class _Dialogs:
    def __init__(self):
        self.shown = []
        self.answer = None

    def record(self, kind):
        def call(*args, **kwargs):
            title = args[1] if len(args) > 1 else ''
            text = args[2] if len(args) > 2 else ''
            self.shown.append((kind, str(title), str(text)))
            return self.answer
        return call


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

    trap = _Dialogs()
    for name in ('warning', 'critical', 'information', 'about'):
        monkeypatch.setattr(QMessageBox, name, staticmethod(trap.record(name)))
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(trap.record('question')))
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    monkeypatch.setattr(
        QFileDialog, 'getOpenFileName', staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(
        QFileDialog, 'getSaveFileName', staticmethod(lambda *a, **k: ('', '')))
    return trap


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
    s = QSettings(str(settings_file), QSettings.Format.IniFormat)
    s.setValue('projectsDir', str(projects))
    s.sync()
    w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


@pytest.fixture
def docs(tmp_path):
    """A stores a suppress of ``X``. B has an ``X`` and does not."""
    folder = tmp_path / 'docs'
    folder.mkdir()
    a = folder / 'a.kenforma'
    b = folder / 'b.kenforma'
    a.write_text(_source('doc-a', suppress=True), encoding='utf-8')
    b.write_text(_source('doc-b', suppress=False), encoding='utf-8')
    return a, b


def _errors(window) -> str:
    panel = window._error_panel
    title = getattr(getattr(panel, '_title', None), 'text', lambda: '')()
    body = getattr(getattr(panel, '_body', None), 'toPlainText', lambda: '')()
    return f'{title}\n{body}'


def _seed_previous_document(window, path_a: Path):
    """Open A, then hide ``X`` in the scratchpad the way the tree does."""
    window._load_file(path_a)
    part = window._last_part
    assert part is not None and part.name == 'doc-a', _errors(window)
    feature = part.get_feature('X')
    assert feature is not None and feature.suppressed is True
    tree = window._viewport._feature_tree_widget
    assert tree is not None
    tree._suppressed_names.add('X')
    tree._rollback_name = 'X'
    tree.select_feature('X')
    tree.set_edit_marks({'X': 'failed'})
    top = tree._tree.topLevelItem(0)
    assert top is not None
    top.setExpanded(True)
    window._viewport._focused_feature = 'X'
    assert window._selected_feature_name == 'X'
    return tree


def _assert_b_is_clean(window, path_b: Path):
    assert window._file_path.resolve() == path_b.resolve()
    part = window._last_part
    assert part is not None and part.name == 'doc-b', _errors(window)
    feature = part.get_feature('X')
    assert feature is not None
    assert feature.suppressed is False
    tree = window._viewport._feature_tree_widget
    assert 'X' not in tree._suppressed_names
    assert tree.rollback_feature_name is None
    assert part.rollback_index is None
    assert tree.selected_feature_name() is None
    assert window._selected_feature_name == ''
    assert not window._viewport._focused_feature
    assert tree.edit_mark('X') is None
    top = tree._tree.topLevelItem(0)
    assert top is not None and not top.isExpanded()


def _assert_a_is_only_what_the_file_stores(window, path_a: Path):
    assert window._file_path.resolve() == path_a.resolve()
    part = window._last_part
    assert part is not None and part.name == 'doc-a', _errors(window)
    feature = part.get_feature('X')
    assert feature is not None
    # The file calls part.suppress. The scratchpad from the earlier
    # visit must not be what brought the flag back.
    assert feature.suppressed is True
    tree = window._viewport._feature_tree_widget
    assert 'X' not in tree._suppressed_names
    assert tree.rollback_feature_name is None
    assert part.rollback_index is None


def _round_trip(window, path_a, path_b, open_b, open_a):
    _seed_previous_document(window, path_a)
    open_b()
    _assert_b_is_clean(window, path_b)
    open_a()
    _assert_a_is_only_what_the_file_stores(window, path_a)


class TestOpenPathsForgetThePreviousTree:

    def test_file_open(self, window, docs, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog

        path_a, path_b = docs
        chosen = {'path': path_b}

        def pick(*_a, **_k):
            return (str(chosen['path']), '')

        monkeypatch.setattr(QFileDialog, 'getOpenFileName', staticmethod(pick))

        def open_b():
            chosen['path'] = path_b
            window.open_document()

        def open_a():
            chosen['path'] = path_a
            window.open_document()

        _round_trip(window, path_a, path_b, open_b, open_a)

    def test_open_recent(self, window, docs):
        path_a, path_b = docs

        def trigger(path: Path):
            window._add_to_recent(path)
            target = str(path.resolve())
            for action in window._recent_menu.actions():
                if action.data() == target:
                    action.trigger()
                    return
            raise AssertionError(f'{path.name} is not on Open Recent')

        _round_trip(
            window, path_a, path_b,
            lambda: trigger(path_b), lambda: trigger(path_a),
        )

    def test_command_line_startup(self, window, docs, monkeypatch):
        import kenforma.ui.settings as settings_mod
        from kenforma.ui.app import KenformaApplication

        path_a, path_b = docs
        monkeypatch.setattr(
            settings_mod, 'app_settings', lambda *a, **k: window._settings())
        window._settings().setValue('hourPathFirstRun', False)
        app = KenformaApplication.__new__(KenformaApplication)
        app._window = window

        def launch(path: Path):
            app._open_startup_document(['kenforma', str(path)])

        _round_trip(
            window, path_a, path_b,
            lambda: launch(path_b), lambda: launch(path_a),
        )

    def test_command_palette_open(self, window, docs, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog

        path_a, path_b = docs
        chosen = {'path': path_b}

        def pick(*_a, **_k):
            return (str(chosen['path']), '')

        monkeypatch.setattr(QFileDialog, 'getOpenFileName', staticmethod(pick))

        def via_palette(path: Path):
            chosen['path'] = path
            window._open_command_palette()
            pal = window._command_palette
            pal._query.setText('Open')
            row = next(
                (i for i, item in enumerate(pal._visible) if item.spec.key == 'open'),
                None,
            )
            assert row is not None, [item.spec.key for item in pal._visible]
            pal._list.setCurrentRow(row)
            pal._activate_current()

        _round_trip(
            window, path_a, path_b,
            lambda: via_palette(path_b), lambda: via_palette(path_a),
        )

    def test_command_palette_recent_row(self, window, docs):
        path_a, path_b = docs

        def via_palette(path: Path):
            window._add_to_recent(path)
            window._open_command_palette()
            pal = window._command_palette
            pal._query.setText(path.name)
            row = next(
                (
                    i for i, item in enumerate(pal._visible)
                    if path.name in item.spec.title
                    and 'Recent' in (item.spec.group or '')
                ),
                None,
            )
            assert row is not None, [
                (item.spec.group, item.spec.title) for item in pal._visible
            ]
            pal._list.setCurrentRow(row)
            pal._activate_current()

        _round_trip(
            window, path_a, path_b,
            lambda: via_palette(path_b), lambda: via_palette(path_a),
        )

    def test_assembly_instance_open(self, window, docs):
        path_a, path_b = docs
        _round_trip(
            window, path_a, path_b,
            lambda: window._open_instance(path_b),
            lambda: window._open_instance(path_a),
        )

class TestSameFileReloadKeepsItsScratchpad:
    """No revert and no file-watch. Reloading the open path is an F5.

    Opening that file again after a different document does not bring
    the scratchpad back — only what the file executes.
    """

    def test_reloading_the_open_path_keeps_the_hide(self, window, tmp_path):
        path = tmp_path / 'same.kenforma'
        path.write_text(_source('doc-a', suppress=False), encoding='utf-8')
        window._load_file(path)
        part = window._last_part
        assert part is not None and part.get_feature('X').suppressed is False
        tree = window._viewport._feature_tree_widget
        tree._suppressed_names.add('X')
        tree._rollback_name = 'X'
        window._load_file(path)
        again = window._last_part
        assert again is not None
        assert again.get_feature('X').suppressed is True
        assert 'X' in tree._suppressed_names
        assert tree.rollback_feature_name == 'X'

    def test_opening_a_again_after_b_drops_a_hide_the_file_does_not_store(
            self, window, tmp_path, monkeypatch):
        from PyQt6.QtWidgets import QFileDialog

        folder = tmp_path / 'plain'
        folder.mkdir()
        path_a = folder / 'a.kenforma'
        path_b = folder / 'b.kenforma'
        path_a.write_text(_source('doc-a', suppress=False), encoding='utf-8')
        path_b.write_text(_source('doc-b', suppress=False), encoding='utf-8')
        window._load_file(path_a)
        tree = window._viewport._feature_tree_widget
        tree._suppressed_names.add('X')
        chosen = {'path': path_b}
        monkeypatch.setattr(
            QFileDialog, 'getOpenFileName',
            staticmethod(lambda *a, **k: (str(chosen['path']), '')),
        )
        window.open_document()
        assert window._last_part.name == 'doc-b'
        assert window._last_part.get_feature('X').suppressed is False
        chosen['path'] = path_a
        window.open_document()
        assert window._last_part.name == 'doc-a'
        assert window._last_part.get_feature('X').suppressed is False
        assert 'X' not in window._viewport._feature_tree_widget._suppressed_names


_BOLT = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='bolt-part',
    units=UnitSystem('mm', 'degree'),
    material=Material.default(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(profile, depth=5 * mm, name='body')
"""


def _assembly_source(name: str) -> str:
    """Two copies of the same part. Both files name an instance ``bolt``
    and a mate ``stack``. ``plate`` is inserted first, so a load's
    default row is not the name the user picked.
    """
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.assembly import Assembly\n"
        "\n"
        "assembly = Assembly(\n"
        f"    name={name!r},\n"
        "    units=UnitSystem('mm', 'degree'),\n"
        ")\n"
        "plate = assembly.insert('bolt.kenforma', name='plate')\n"
        "bolt = assembly.insert('bolt.kenforma', name='bolt')\n"
        "plate.fixed()\n"
        "bolt.translate(0 * mm, 0 * mm, 5 * mm)\n"
        "assembly.mate_coincident(\n"
        "    plate.face('+Z'),\n"
        "    bolt.face('-Z'),\n"
        "    name='stack',\n"
        ")\n"
    )


def _assembly_view(window):
    view = window._assembly_view()
    assert view is not None, _errors(window)
    return view


class TestAssemblySelectionDoesNotLeak:
    """A ``bolt`` picked in assembly A must not light up in assembly B."""

    @pytest.fixture
    def assemblies(self, tmp_path):
        folder = tmp_path / 'asms'
        folder.mkdir()
        (folder / 'bolt.kenforma').write_text(_BOLT, encoding='utf-8')
        a = folder / 'a.kenforma'
        b = folder / 'b.kenforma'
        a.write_text(_assembly_source('stack-a'), encoding='utf-8')
        b.write_text(_assembly_source('stack-b'), encoding='utf-8')
        return a, b

    def test_opening_b_does_not_rehighlight_the_shared_names(
            self, window, assemblies):
        path_a, path_b = assemblies
        window._load_file(path_a)
        view = _assembly_view(window)
        assembly = getattr(window._mate_result, 'assembly', None)
        assert assembly is not None, _errors(window)
        assert view.select_instance('bolt') is True
        view.select_mate('stack')
        window._selected_instance_name = 'bolt'
        window._selected_mate_name = 'stack'
        assert view.selected_instance_name() == 'bolt'
        assert view.selected_mate_name == 'stack'

        window._load_file(path_b)
        opened = _assembly_view(window)
        assembly = getattr(window._mate_result, 'assembly', None)
        assert assembly is not None and assembly.name == 'stack-b', _errors(window)
        assert window._selected_instance_name == ''
        assert window._selected_mate_name == ''
        # A load marks the first row (plate) and no mate. Restoring
        # the pick from A would mark bolt and stack instead.
        assert opened.selected_instance_name() == 'plate'
        assert opened.selected_mate_name == ''

    def test_reloading_the_open_assembly_keeps_the_pick(
            self, window, assemblies):
        path_a, _path_b = assemblies
        window._load_file(path_a)
        window._selected_instance_name = 'bolt'
        window._selected_mate_name = 'stack'
        window._load_file(path_a)
        view = _assembly_view(window)
        assert window._selected_instance_name == 'bolt'
        assert window._selected_mate_name == 'stack'
        assert view.selected_instance_name() == 'bolt'
        assert view.selected_mate_name == 'stack'

    def test_new_and_close_clear_the_names(self, window, assemblies):
        path_a, _path_b = assemblies
        window._load_file(path_a)
        assert getattr(window._mate_result, 'assembly', None) is not None, (
            _errors(window))
        window._selected_instance_name = 'bolt'
        window._selected_mate_name = 'stack'
        window.new_document()
        assert window._selected_instance_name == ''
        assert window._selected_mate_name == ''

        window._load_file(path_a)
        window._selected_instance_name = 'bolt'
        window._selected_mate_name = 'stack'
        window.close_document()
        assert window._selected_instance_name == ''
        assert window._selected_mate_name == ''


class TestTheResetCanSeeTheFeatureTree:

    def test_the_viewport_owns_a_feature_tree_widget(self, window):
        """``_reset_document_tree_state`` reaches the panel by this name.

        ``getattr(..., None)`` would quietly skip the reset if the
        attribute were renamed. The attribute has to exist.
        """
        assert hasattr(window._viewport, '_feature_tree_widget')
