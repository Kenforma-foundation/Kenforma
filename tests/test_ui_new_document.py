"""
tests/test_ui_new_document.py
=============================
File → New offscreen.

A populated tree, then New: no leftover rows, no suppression, no
rollback bar, no badges, no selection. The blank document is origin
plus the three datum planes and the default template. GL is the
repo's sketch-only fallback, with a stand-in widget where the
uploaded field has to be read.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings, Qt                       # noqa: E402
from PyQt6.QtWidgets import QApplication, QTreeWidgetItem, QWidget  # noqa: E402

from kenforma.color import ColorRegistry                   # noqa: E402
from kenforma.part import Material, Part                   # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.new_document import (                       # noqa: E402
    BLANK_PART_SOURCE,
    DATUM_PLANE_LABELS,
    EMPTY_FIELD_DISTANCE,
    NEW_PART_NAME,
    NEW_PART_STATUS,
    PLACEHOLDER_SOLID,
    blank_part,
    scene_distance_at,
    scene_is_empty_field,
    template_units_match,
    tree_is_datums_only,
)
from kenforma.units import UnitSystem, degree, mm          # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _open_window(qapp, tmp_path, monkeypatch, *, stub_run):
    """A real main window, settings and autosave under tmp_path.

    OpenGL is left out at construction. A test that must read the
    uploaded field installs :class:`FakeGL` itself.

    ``stub_run`` keeps a tree rebuild from F5-ing the blank editor.
    The N2 test leaves it off so ``window._run_now()`` is the real F5.
    """
    del qapp
    settings_file = tmp_path / 'settings.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    if stub_run:
        # Connected in __init__ as the bound method. Patching the
        # instance afterwards does not retarget that signal.
        monkeypatch.setattr(KenformaMainWindow, '_run_now', lambda self: None)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    # Recovery follows XDG_CACHE_HOME / LOCALAPPDATA when set. Pin both
    # off so the blank Part lands under this home, and closing() drops it.
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)

    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    store.setValue('projectsDir', str(projects))
    store.sync()

    with without_gl():
        return KenformaMainWindow()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    w = _open_window(qapp, tmp_path, monkeypatch, stub_run=True)
    yield w
    closing(w, destroy=True)


class FakeGL(QWidget):
    """Stand-in that compiles with the real compiler.

    ``cleared`` is not the pin. The pin is ``_sdf_glsl``.
    """

    def __init__(self):
        super().__init__()
        self.cleared = 0
        self.loaded = []
        self._sdf_glsl = ''
        self._overlay = SimpleNamespace(
            load_part=lambda part: None, update=lambda: None)

    def clear(self):
        self.cleared += 1
        self.loaded.clear()
        self._sdf_glsl = '\nfloat sdf_scene(vec3 p) { return 1.0; }\n'

    def load_part(self, part, *, keep_camera: bool = False):
        del keep_camera
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        self.loaded.append(part)
        self._sdf_glsl = GlslSdfCompiler().compile(part)


def _populated():
    """A small part with a named solid. Not an ITAR example."""
    part = Part(
        name='bracket',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (0.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Boss1')
    return part


def _labels(window):
    tree = window._viewport._feature_tree_widget
    widget = tree._tree
    rows = []
    for i in range(widget.topLevelItemCount()):
        text = widget.topLevelItem(i).text(1)
        if text:
            rows.append(text)
        data = widget.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature':
            rows.append(data[1].name)
    return tuple(rows)


def _load(window):
    part = _populated()
    window._viewport.load_part(part)
    window._last_part = part
    return part


class TestStartupIsABlankPart:

    def test_the_new_window_has_origin_planes_and_the_template(self, window):
        from kenforma.ui.sketch_overlay import plane_is_visible

        part = window._last_part
        assert part is not None
        assert part.name == NEW_PART_NAME
        assert part.origin == (0.0, 0.0, 0.0)
        assert part.n_features == 0
        assert template_units_match(part)
        assert part.material.name == Material.default().name
        assert window._editor.text() == BLANK_PART_SOURCE
        assert _labels(window) == DATUM_PLANE_LABELS
        assert plane_is_visible(part.XY_plane)
        assert plane_is_visible(part.XZ_plane)
        assert plane_is_visible(part.YZ_plane)
        assert NEW_PART_STATUS in window._statusbar._msg_label.text()
        assert window._viewport._feature_tree_widget._suppressed_names == set()


class TestNewDropsThePreviousTree:

    def test_rows_selection_rollback_and_badges_are_gone(self, window):
        _load(window)
        tree = window._viewport._feature_tree_widget
        assert 'Boss1' in _labels(window)
        tree._suppressed_names.add('Boss1')
        boss = next(f for f in tree._part.features if f.name == 'Boss1')
        boss.suppressed = True
        tree.set_edit_marks({'Boss1': 'failed'})
        tree.select_feature('Boss1')
        tree.rollback_to_feature('Boss1')
        row = tree._tree.topLevelItem(0)
        child = QTreeWidgetItem(row)
        child.setText(1, 'leftover-child')
        row.setExpanded(True)
        assert tree.selected_feature_name() == 'Boss1'
        assert tree.rollback_feature_name == 'Boss1'
        assert 'Boss1' in tree._rollback_label.text()

        window.new_document()

        labels = _labels(window)
        assert labels == DATUM_PLANE_LABELS
        assert 'Boss1' not in labels
        assert 'profile' not in labels
        assert 'leftover-child' not in labels
        assert 'bracket' not in tree._header.text()
        assert tree._suppressed_names == set()
        assert tree._edit_marks == {}
        assert tree.edit_mark('Boss1') is None
        assert tree.selected_feature_name() is None
        assert tree.rollback_feature_name is None
        assert 'Boss1' not in tree._rollback_label.text()
        assert window._selected_feature_name == ''
        fresh = tree._tree.topLevelItem(0)
        assert fresh.childCount() == 0
        assert not fresh.isExpanded()

    def test_suppression_does_not_leak_onto_the_next_part(self, window):
        _load(window)
        tree = window._viewport._feature_tree_widget
        tree._suppressed_names.add('Boss1')
        window.new_document()
        assert tree._suppressed_names == set()
        again = _populated()
        tree.load_part(again)
        boss = next(f for f in again.features if f.name == 'Boss1')
        assert boss.suppressed is False
        assert 'Boss1' not in tree._suppressed_names

    def test_the_uploaded_field_is_not_the_placeholder_cube(self, window):
        gl = FakeGL()
        window._viewport._gl_widget = gl
        window._viewport._get_or_create_gl = lambda: gl
        _load(window)
        assert any(getattr(p, 'name', None) == 'bracket' for p in gl.loaded)
        window.new_document()
        assert gl.cleared >= 1
        assert gl.loaded[-1].n_features == 0
        assert PLACEHOLDER_SOLID not in gl._sdf_glsl
        assert 'sdf_box' not in gl._sdf_glsl
        assert '1e9' in gl._sdf_glsl


def _impeller_like():
    """A cheap part that carries the leftover names Andrew named."""
    part = Part(
        name='turbopump_impeller',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ], name='hub_outline')
        return sk

    part.extrude(hub, depth=10 * mm, name='ImpellerBody')

    @part.sketch(part.XY_plane, name='vane')
    def vane(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (5 * mm, 0 * mm),
            (5 * mm, 5 * mm), (0 * mm, 5 * mm),
        ], name='vane_outline')
        return sk

    part.extrude(vane, depth=10 * mm, name='Vane1')
    return part


def _run(part):
    return SimpleNamespace(part=part, assembly=None, drawing=None,
                           success=True)


def _tree_labels(window):
    """Plane captions plus feature names. Feature rows paint via a
    QLabel, so ``item.text(1)`` is empty for them — read UserRole."""
    tree = getattr(window._viewport, '_feature_tree_widget', None)
    if tree is None:
        return ()
    rows = []
    widget = tree._tree
    for i in range(widget.topLevelItemCount()):
        item = widget.topLevelItem(i)
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature':
            rows.append(data[1].name)
            continue
        text = item.text(1)
        if text:
            rows.append(text)
    return tuple(rows)


def _load_impeller(window, gl=None):
    part = _impeller_like()
    if gl is not None:
        window._viewport._get_or_create_gl = lambda: gl
        window._viewport._gl_widget = gl
    window._viewport.load_part(part)
    window._last_part = part
    window._mate_result = _run(part)
    window._update_named_faces(_run(part))
    window._update_feature_dag(_run(part))
    window._update_pmi(_run(part))
    window._update_interference(None, has_assembly=False)
    return part


class TestN1N3FromTheFileNewCritique:
    """N1–N3 from PR #1656, the pins that still apply on this main."""

    @pytest.fixture
    def window(self, qapp, tmp_path, monkeypatch):
        w = _open_window(qapp, tmp_path, monkeypatch, stub_run=False)
        yield w
        closing(w, destroy=True)

    def test_the_uploaded_sdf_is_an_empty_field(self, window):
        """N1 — read the field. FakeGL.cleared is not enough."""
        gl = FakeGL()
        _load_impeller(window, gl)
        window.new_document()
        glsl = window._viewport.scene_glsl()
        assert PLACEHOLDER_SOLID not in glsl
        assert PLACEHOLDER_SOLID not in (gl._sdf_glsl or '')
        assert scene_is_empty_field(glsl)
        d = scene_distance_at(glsl, (0.0, 0.0, 0.0))
        assert d > 0.0
        assert d >= EMPTY_FIELD_DISTANCE * 0.5
        assert all(getattr(p, 'n_features', 1) == 0
                   or getattr(p, 'name', None) != 'turbopump_impeller'
                   for p in gl.loaded)

    def test_origin_planes_survive_the_first_blank_load_part(self, window):
        """N2 — F5 of the blank buffer must not hide XY / XZ / YZ."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.sketch_overlay import plane_is_visible
        window.new_document()
        part = window._last_part
        assert plane_is_visible(part.XY_plane)
        result = KenformaRunner().run_source(window._editor.text())
        assert result.success, result.errors
        window._last_part = result.part
        window._viewport.load_part(result.part)
        shown = window._last_part
        assert shown.n_features == 0
        assert plane_is_visible(shown.XY_plane)
        assert plane_is_visible(shown.XZ_plane)
        assert plane_is_visible(shown.YZ_plane)
        assert tree_is_datums_only(_tree_labels(window))
        assert scene_is_empty_field(window._viewport.scene_glsl())

    def test_new_forgets_suppressed_names(self, window):
        """N3 — suppress scratchpad must not leak across File → New."""
        _load_impeller(window)
        tree = window._viewport._feature_tree_widget
        tree._suppressed_names.add('ImpellerBody')
        window.new_document()
        assert tree._suppressed_names == set()

    def test_origin_planes_survive_f5_run(self, window):
        """N2 — the window's F5 path re-shows planes after load_part."""
        from kenforma.ui.sketch_overlay import plane_is_visible
        window.new_document()
        window._run_now()
        shown = window._last_part
        assert shown is not None
        assert shown.n_features == 0
        assert plane_is_visible(shown.XY_plane)
        assert plane_is_visible(shown.XZ_plane)
        assert plane_is_visible(shown.YZ_plane)
        assert scene_is_empty_field(window._viewport.scene_glsl())


class _OneRebuildGL(QWidget):
    """What ``KenformaGLViewport.load_part`` does for the shader: once.

    ``clear`` does not rebuild. File → New must not rebuild again
    after ``load_part``.
    """

    def __init__(self):
        super().__init__()
        self.rebuilds = 0
        self.loaded = []
        self._sdf_glsl = ''
        self._overlay = SimpleNamespace(
            load_part=lambda part: None, update=lambda: None)

    def clear(self):
        self.loaded.clear()
        self._sdf_glsl = ''

    def load_part(self, part, *, keep_camera: bool = False):
        del keep_camera
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        self.loaded.append(part)
        self._sdf_glsl = GlslSdfCompiler().compile(part)
        self._rebuild_shader()
        self._overlay.load_part(part)

    def _rebuild_shader(self):
        self.rebuilds += 1


class TestFileNewRebuildsOnce:

    def test_new_rebuilds_the_shader_once(self, window):
        gl = _OneRebuildGL()
        window._viewport._gl_widget = gl
        window._viewport._get_or_create_gl = lambda: gl
        window.new_document()
        assert gl.rebuilds == 1
        assert gl.loaded[-1].n_features == 0
        assert PLACEHOLDER_SOLID not in gl._sdf_glsl
        assert '1e9' in gl._sdf_glsl

    def test_a_rebuild_error_is_not_swallowed(self, window):
        class Boom(_OneRebuildGL):
            def _rebuild_shader(self):
                raise RuntimeError('shader failed')

        gl = Boom()
        with pytest.raises(RuntimeError, match='shader failed'):
            window._viewport._upload_part_scene(gl, blank_part())
