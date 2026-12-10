"""
Tint settings as the running app applies them. Display tier.

``tests/test_ui_emphasis_settings.py`` covers parse / store / apply
against a fake store. This file covers the two joints that only exist
on this side:

* creating the GL widget reads the window's QSettings and calls
  ``set_emphasis_colors``;
* View ▸ Appearance ▸ Selection Tint / Highlight Tint / Part Tint
  writes the store and applies.

The GL widget is stubbed: a real one offscreen has no context, and
what is under test is that the settings reach ``set_emphasis_colors``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtGui import QColor                                # noqa: E402
from PyQt6.QtWidgets import QApplication, QColorDialog, QWidget  # noqa: E402

from kenforma.ui.emphasis import (                            # noqa: E402
    DEFAULT_EMPHASIS_RGB,
    HIGHLIGHT_TINT,
    PART_TINT,
    SELECTION_TINT,
    emphasis_rgb,
)
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.viewport import KenformaViewport             # noqa: E402
from ._ui_window import (                                     # noqa: E402
    closing, dispose_window, _flush_deferred_delete,
)
from .test_ui_emphasis_settings import Store                  # noqa: E402

pytestmark = pytest.mark.display


class RecordingGL(QWidget):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.colors = dict(DEFAULT_EMPHASIS_RGB)

    def set_emphasis_colors(self, **colors):
        self.calls.append(dict(colors))
        self.colors.update(colors)
        return dict(self.colors)


class FakeGL(QWidget):
    """What ``_get_or_create_gl`` constructs under the monkeypatch."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.calls = []

    def set_emphasis_colors(self, **colors):
        self.calls.append(dict(colors))
        return dict(colors)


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

    w = KenformaMainWindow()
    try:
        yield w
    finally:
        dispose_window(w)


def test_creating_the_gl_widget_applies_a_stored_part_tint(qapp, monkeypatch):
    """The leftover GPU slot reaches set_emphasis_colors the same way."""

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self.store = Store({'emphasisSelectedPart': '0,0,1'})

        def _settings(self):
            return self.store

    import kenforma.ui.gl as gl_api
    import kenforma.ui.gl_viewport as gl_mod

    monkeypatch.setattr(gl_mod, '_GL_AVAILABLE', True)
    monkeypatch.setattr(gl_mod, 'KenformaGLViewport', FakeGL)
    # This test is about emphasis-settings wiring, not the GL-widget
    # platform probe. ``_new_gl_widget`` looks this name up in
    # ``kenforma.ui.gl``.
    monkeypatch.setattr(
        gl_api, 'platform_supports_opengl_widget', lambda: True)

    host = Window()
    viewport = KenformaViewport(host)
    try:
        gl = viewport._get_or_create_gl()
        assert isinstance(gl, FakeGL)
        assert gl.calls
        assert gl.calls[0][PART_TINT] == pytest.approx((0.0, 0.0, 1.0))
        assert SELECTION_TINT not in gl.calls[0]
        assert HIGHLIGHT_TINT not in gl.calls[0]
    finally:
        viewport.close()
        host.close()


def test_creating_the_gl_widget_applies_stored_tints(qapp, monkeypatch):
    """The joint: building the widget reads the parent window's store.

    The production path pre-creates the GL widget in ``_setup_ui``
    when OpenGL is available; ``_get_or_create_gl`` only builds one
    if that failed. Both call ``_apply_emphasis_settings``.
    """

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self.store = Store({'emphasisSelectedFace': '1,0,0'})

        def _settings(self):
            return self.store

    import kenforma.ui.gl as gl_api
    import kenforma.ui.gl_viewport as gl_mod

    monkeypatch.setattr(gl_mod, '_GL_AVAILABLE', True)
    monkeypatch.setattr(gl_mod, 'KenformaGLViewport', FakeGL)
    # This test is about emphasis-settings wiring, not the GL-widget
    # platform probe. ``_new_gl_widget`` looks this name up in
    # ``kenforma.ui.gl``.
    monkeypatch.setattr(
        gl_api, 'platform_supports_opengl_widget', lambda: True)

    host = Window()
    viewport = KenformaViewport(host)
    try:
        gl = viewport._get_or_create_gl()
        assert isinstance(gl, FakeGL)
        assert gl.calls
        assert gl.calls[0][SELECTION_TINT] == pytest.approx((1.0, 0.0, 0.0))
        assert HIGHLIGHT_TINT not in gl.calls[0]
        assert PART_TINT not in gl.calls[0]
    finally:
        viewport.close()
        host.close()


def test_a_viewport_with_no_window_does_not_open_the_machine_store(
        qapp, monkeypatch):
    """A test that builds a viewport alone must not write QSettings."""
    import kenforma.ui.gl as gl_api
    import kenforma.ui.gl_viewport as gl_mod
    import kenforma.ui.settings as settings_mod

    monkeypatch.setattr(gl_mod, '_GL_AVAILABLE', True)
    monkeypatch.setattr(gl_mod, 'KenformaGLViewport', FakeGL)
    # This test is about emphasis-settings wiring, not the GL-widget
    # platform probe. ``_new_gl_widget`` looks this name up in
    # ``kenforma.ui.gl``.
    monkeypatch.setattr(
        gl_api, 'platform_supports_opengl_widget', lambda: True)

    def boom(factory=None):
        raise AssertionError('app_settings must not be called')

    monkeypatch.setattr(settings_mod, 'app_settings', boom)

    viewport = KenformaViewport()
    try:
        gl = viewport._get_or_create_gl()
        assert isinstance(gl, FakeGL)
        assert gl.calls == []
    finally:
        viewport.close()


def test_picking_a_highlight_tint_stores_and_applies(window, monkeypatch):
    gl = RecordingGL()
    window._viewport._gl_widget = gl
    monkeypatch.setattr(
        QColorDialog, 'getColor',
        staticmethod(lambda *a, **k: QColor(0, 255, 0)))

    window._pick_highlight_tint()

    stored = emphasis_rgb(window._settings(), HIGHLIGHT_TINT)
    assert stored == pytest.approx((0.0, 1.0, 0.0))
    assert gl.calls[-1][HIGHLIGHT_TINT] == pytest.approx((0.0, 1.0, 0.0))
    assert SELECTION_TINT not in gl.calls[-1]


def test_picking_a_selection_tint_stores_and_applies(window, monkeypatch):
    gl = RecordingGL()
    window._viewport._gl_widget = gl
    monkeypatch.setattr(
        QColorDialog, 'getColor',
        staticmethod(lambda *a, **k: QColor(255, 0, 0)))

    window._pick_selection_tint()

    stored = emphasis_rgb(window._settings(), SELECTION_TINT)
    assert stored == pytest.approx((1.0, 0.0, 0.0))
    assert gl.calls
    assert gl.calls[-1][SELECTION_TINT] == pytest.approx((1.0, 0.0, 0.0))


def test_picking_a_part_tint_stores_and_applies(window, monkeypatch):
    gl = RecordingGL()
    window._viewport._gl_widget = gl
    monkeypatch.setattr(
        QColorDialog, 'getColor',
        staticmethod(lambda *a, **k: QColor(0, 0, 255)))

    window._pick_part_tint()

    stored = emphasis_rgb(window._settings(), PART_TINT)
    assert stored == pytest.approx((0.0, 0.0, 1.0))
    assert gl.calls[-1][PART_TINT] == pytest.approx((0.0, 0.0, 1.0))
    assert SELECTION_TINT not in gl.calls[-1]
    assert HIGHLIGHT_TINT not in gl.calls[-1]


def test_cancelling_the_picker_writes_nothing(window, monkeypatch):
    gl = RecordingGL()
    window._viewport._gl_widget = gl
    cancelled = QColor()
    assert not cancelled.isValid()
    monkeypatch.setattr(
        QColorDialog, 'getColor',
        staticmethod(lambda *a, **k: cancelled))

    window._pick_highlight_tint()
    assert gl.calls == []
    assert emphasis_rgb(window._settings(), HIGHLIGHT_TINT) == \
        DEFAULT_EMPHASIS_RGB[HIGHLIGHT_TINT]
    assert 'emphasisHoverFace' not in window._settings().allKeys()


def _appearance_menu(window):
    view = next(a.menu() for a in window.menuBar().actions()
                if a.text().replace('&', '') == 'View')
    return next(a.menu() for a in view.actions()
                if a.text().replace('&', '') == 'Appearance')


def test_the_view_menu_exposes_all_three_tints(window):
    """Decision 3c shipped two; this seat exposes the leftover part
    slot the same way. Captions are not pinned — Andrew's 2026-09-13
    string rule is critical behaviour only — but the slots have to
    be reachable from the menu the user opens."""
    view = next(a.menu() for a in window.menuBar().actions()
                if a.text().replace('&', '') == 'View')
    texts = [a.text().replace('&', '') for a in view.actions()]
    assert 'Appearance' in texts
    assert not any('Selection Tint' in t for t in texts)
    assert not any(t.replace('&', '') == 'Theme' for t in texts)
    appearance = _appearance_menu(window)
    nested = [a.text().replace('&', '') for a in appearance.actions()]
    assert any('Selection Tint' in t for t in nested)
    assert any('Highlight Tint' in t for t in nested)
    assert any('Part Tint' in t for t in nested)
    assert any(t.replace('&', '') == 'Theme' for t in nested)
    theme = next(a.menu() for a in appearance.actions()
                 if a.text().replace('&', '') == 'Theme')
    labels = [a.text().replace('&', '') for a in theme.actions()]
    assert 'Futuristic Blue' in labels
    assert 'Ubuntu Purple' in labels


@pytest.mark.xdist_group('app_chrome')
def test_clicking_view_theme_switches_the_palette(
        window, monkeypatch, settings_file):
    """Acceptance 2/3. ``menunoswitch`` writes QSettings and skips the table."""
    import kenforma.ui.theme as theme_mod
    from kenforma.ui.theme import (
        PALETTE_A, PALETTE_A_NAME, PALETTE_B, current_theme, set_current_theme,
    )

    # ``_repaint_application`` walks ``app.allWidgets()``. Leftover sip
    # wrappers from earlier tests on this worker make that a SIGSEGV
    # (hardware full 43677435241). Record the request; do not walk.
    _flush_deferred_delete()
    calls = []
    monkeypatch.setattr(
        theme_mod, '_repaint_application',
        lambda theme: calls.append(theme.name))
    previous = current_theme()
    try:
        set_current_theme(PALETTE_A_NAME, settings=None)
        calls.clear()
        appearance = _appearance_menu(window)
        theme = next(a.menu() for a in appearance.actions()
                     if a.text().replace('&', '') == 'Theme')
        purple = next(a for a in theme.actions()
                      if a.text().replace('&', '') == 'Ubuntu Purple')
        purple.trigger()
        assert calls == ['ubuntu_purple']
        assert current_theme() is PALETTE_B
        blue = next(a for a in theme.actions()
                    if a.text().replace('&', '') == 'Futuristic Blue')
        blue.trigger()
        assert calls == ['ubuntu_purple', 'futuristic_blue']
        assert current_theme() is PALETTE_A
        stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
        assert stored.value('uiPalette') == 'futuristic_blue'
    finally:
        set_current_theme(previous, settings=None)
        assert current_theme() is previous


def _call_name(node):
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ''


def _assert_window_fixture_dispose(source: str) -> None:
    tree = ast.parse(source)
    fixture = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == 'window')
    finally_names = []
    for node in ast.walk(fixture):
        if not isinstance(node, ast.Try):
            continue
        for stmt in node.finalbody:
            for child in ast.walk(stmt):
                if isinstance(child, ast.Call):
                    finally_names.append(_call_name(child))
    assert 'dispose_window' in finally_names
    all_names = [
        _call_name(child) for child in ast.walk(fixture)
        if isinstance(child, ast.Call)
    ]
    assert 'closing' not in all_names


def _assert_theme_test_isolates_repaint(source: str) -> None:
    tree = ast.parse(source)
    func = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        and node.name == 'test_clicking_view_theme_switches_the_palette')
    flush_at = []
    stub_at = []
    trigger_at = []
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name == '_flush_deferred_delete':
                flush_at.append(node.lineno)
            if name == 'trigger':
                trigger_at.append(node.lineno)
            constants = [
                arg.value for arg in node.args
                if isinstance(arg, ast.Constant)
            ]
            constants.extend(
                kw.value.value for kw in node.keywords
                if isinstance(kw.value, ast.Constant)
            )
            if '_repaint_application' in constants:
                stub_at.append(node.lineno)
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (isinstance(target, ast.Attribute)
                        and target.attr == '_repaint_application'):
                    stub_at.append(node.lineno)
    assert flush_at, 'theme test must call _flush_deferred_delete'
    assert stub_at, 'theme test must patch _repaint_application'
    assert trigger_at, 'theme test must trigger a Theme action'
    assert min(flush_at) < min(trigger_at)
    assert min(stub_at) < min(trigger_at)


@pytest.mark.xdist_group('app_chrome')
def test_theme_switch_mutants(window, monkeypatch, settings_file):
    """Each mutant dies on the live pins, then the patch is reverted."""
    import kenforma.ui.theme as theme_mod
    from kenforma.ui.theme import current_theme, set_current_theme

    source = Path(__file__).read_text(encoding='utf-8')
    real_chosen = KenformaMainWindow._on_theme_chosen
    killed = 0
    previous = current_theme()
    _flush_deferred_delete()
    monkeypatch.setattr(
        theme_mod, '_repaint_application',
        lambda theme: None)
    try:
        KenformaMainWindow._on_theme_chosen = lambda self, name: None
        try:
            with pytest.raises(AssertionError):
                test_clicking_view_theme_switches_the_palette(
                    window, monkeypatch, settings_file)
            killed += 1
        finally:
            KenformaMainWindow._on_theme_chosen = real_chosen

        def _no_persist(self, name):
            set_current_theme(name, settings=None)

        KenformaMainWindow._on_theme_chosen = _no_persist
        try:
            with pytest.raises(AssertionError):
                test_clicking_view_theme_switches_the_palette(
                    window, monkeypatch, settings_file)
            killed += 1
        finally:
            KenformaMainWindow._on_theme_chosen = real_chosen

        closing_src = source.replace(
            'dispose_window(w)', f'{closing.__name__}(w)')
        assert f'{closing.__name__}(w)' in closing_src
        with pytest.raises(AssertionError):
            _assert_window_fixture_dispose(closing_src)
        killed += 1

        late_stub = (
            'def test_clicking_view_theme_switches_the_palette'
            '(window, monkeypatch):\n'
            '    _flush_deferred_delete()\n'
            '    purple.trigger()\n'
            "    monkeypatch.setattr(mod, '_repaint_application',"
            ' lambda theme: None)\n'
            '    blue.trigger()\n'
        )
        with pytest.raises(AssertionError):
            _assert_theme_test_isolates_repaint(late_stub)
        killed += 1

        _assert_window_fixture_dispose(source)
        _assert_theme_test_isolates_repaint(source)
        assert killed == 4
    finally:
        KenformaMainWindow._on_theme_chosen = real_chosen
        set_current_theme(previous, settings=None)
        assert current_theme() is previous
