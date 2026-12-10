"""Theme repaint never getattr's a dead allWidgets wrapper (L30 #2).

``_repaint_application`` used to call ``getattr(widget, 'apply_theme')``
on every widget before the type-name filter. That hits
``QObject.__getattr__`` on a stale wrapper: RuntimeError when sip
knows, SIGSEGV when it does not (hardware 43677435241 at theme.py:423).
"""

from __future__ import annotations

import ast
import inspect
import os
import textwrap

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6 import sip  # noqa: E402
from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QScrollArea,
    QWidget,
)

import kenforma.ui.theme as theme_mod  # noqa: E402
from kenforma.ui.qt_alive import qt_alive  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A_NAME,
    PALETTE_B,
    PALETTE_B_NAME,
    _GL_VIEWPORT,
    _THEMED_WIDGETS,
    _repaint_application,
    current_theme,
    set_current_theme,
)


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])


def _snapshot_chrome(app):
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _restore_chrome(app, snap):
    sheet, palette, font, theme = snap
    previous = theme_mod._repaint_application
    theme_mod._repaint_application = lambda _theme: None
    try:
        set_current_theme(theme, settings=None)
    finally:
        theme_mod._repaint_application = previous
    app.setStyleSheet(sheet)
    app.setPalette(QPalette(palette))
    app.setFont(QFont(font))
    app.processEvents()


def _assert_chrome(app, snap):
    sheet, palette, font, theme = snap
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _flush(app):
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app.processEvents()


def _sip_delete(widget):
    if widget is None:
        return
    if qt_alive(widget):
        sip.delete(widget)


def _themed(name, calls):
    return type(name, (QWidget,), {
        'apply_theme': lambda self, theme: calls.append(
            (type(self).__name__, theme.name)),
    })()


def _gl_viewport(calls):
    def update(self):
        calls.append(('KenformaGLViewport', 'update'))
        return QWidget.update(self)

    return type('KenformaGLViewport', (QWidget,), {'update': update})()


def _build_listed(calls):
    scroll = QScrollArea()
    vbar = scroll.verticalScrollBar()
    label = QLabel()
    sip.delete(scroll)
    sip.delete(label)
    dead_vp = _themed('KenformaViewport', calls)
    sip.delete(dead_vp)
    live_vp = _themed('KenformaViewport', calls)
    live_bar = _themed('BoxSelectFilterBar', calls)
    live_preview = _themed('SketchPreviewWidget', calls)
    live_gl = _gl_viewport(calls)
    other = _themed('OtherPanel', calls)
    listed = [
        vbar, label, dead_vp,
        live_vp, live_bar, live_preview, live_gl, other,
    ]
    fakes = [live_vp, live_bar, live_preview, live_gl, other]
    return listed, fakes, dead_vp, other


def _teardown_listed(app, fakes):
    for widget in fakes:
        _sip_delete(widget)
    _flush(app)


def _patch_all_widgets(monkeypatch, listed):
    monkeypatch.setattr(
        QApplication, 'allWidgets',
        staticmethod(lambda: list(listed)),
    )


def _m1_getattr_before_name(theme, widgets):
    """main's walk: getattr on every widget before the type-name test."""
    for widget in widgets:
        name = type(widget).__name__
        apply = getattr(widget, 'apply_theme', None)
        if callable(apply) and name in (
            'KenformaViewport', 'BoxSelectFilterBar', 'SketchPreviewWidget',
        ):
            try:
                apply(theme)
            except Exception:
                pass
        if name != 'KenformaGLViewport':
            continue
        update = getattr(widget, 'update', None)
        if callable(update):
            try:
                update()
            except Exception:
                continue


def _product_like_walk(theme, widgets, themed, gl, gate=True, every_apply=False):
    for widget in list(widgets):
        name = type(widget).__name__
        if every_apply:
            if gate and not qt_alive(widget):
                continue
            apply = getattr(widget, 'apply_theme', None)
            if callable(apply):
                apply(theme)
            if name == gl:
                update = getattr(widget, 'update', None)
                if callable(update):
                    update()
            continue
        if name not in themed and name != gl:
            continue
        if gate and not qt_alive(widget):
            continue
        if name in themed:
            try:
                apply = getattr(widget, 'apply_theme', None)
                if callable(apply):
                    apply(theme)
            except Exception:
                pass
            continue
        try:
            update = getattr(widget, 'update', None)
            if callable(update):
                update()
        except Exception:
            pass


@pytest.mark.xdist_group('app_chrome')
def test_repaint_application_skips_stale_wrappers(qapp, monkeypatch):
    snap = _snapshot_chrome(qapp)
    calls = []
    listed, fakes, dead_vp, other = _build_listed(calls)
    _patch_all_widgets(monkeypatch, listed)
    try:
        _repaint_application(PALETTE_B)
        assert calls == [
            ('KenformaViewport', 'ubuntu_purple'),
            ('BoxSelectFilterBar', 'ubuntu_purple'),
            ('SketchPreviewWidget', 'ubuntu_purple'),
            ('KenformaGLViewport', 'update'),
        ]
        assert 'OtherPanel' not in [name for name, _ in calls]
        assert not qt_alive(dead_vp)
        assert other is fakes[-1]
    finally:
        _teardown_listed(qapp, fakes)
        _restore_chrome(qapp, snap)
        _assert_chrome(qapp, snap)


@pytest.mark.xdist_group('app_chrome')
def test_set_current_theme_skips_stale_wrappers(qapp, monkeypatch):
    snap = _snapshot_chrome(qapp)
    previous = current_theme()
    calls = []
    listed, fakes, dead_vp, other = _build_listed(calls)
    real = theme_mod._repaint_application
    try:
        theme_mod._repaint_application = lambda _theme: None
        set_current_theme(PALETTE_A_NAME, settings=None)
        theme_mod._repaint_application = real
        _patch_all_widgets(monkeypatch, listed)
        calls.clear()
        set_current_theme(PALETTE_B_NAME, settings=None)
        assert calls == [
            ('KenformaViewport', 'ubuntu_purple'),
            ('BoxSelectFilterBar', 'ubuntu_purple'),
            ('SketchPreviewWidget', 'ubuntu_purple'),
            ('KenformaGLViewport', 'update'),
        ]
        assert 'OtherPanel' not in [name for name, _ in calls]
        assert not qt_alive(dead_vp)
    finally:
        theme_mod._repaint_application = lambda _theme: None
        try:
            set_current_theme(previous, settings=None)
            assert current_theme() is previous
        finally:
            theme_mod._repaint_application = real
        _teardown_listed(qapp, fakes)
        _restore_chrome(qapp, snap)
        _assert_chrome(qapp, snap)


def test_repaint_getattr_after_type_name_and_qt_alive():
    assert _THEMED_WIDGETS == (
        'KenformaViewport', 'BoxSelectFilterBar', 'SketchPreviewWidget')
    assert _GL_VIEWPORT == 'KenformaGLViewport'
    src = textwrap.dedent(inspect.getsource(theme_mod._repaint_application))
    tree = ast.parse(src)
    func = tree.body[0]
    assert isinstance(func, ast.FunctionDef)
    for_node = next(n for n in func.body if isinstance(n, ast.For))
    assert isinstance(for_node.target, ast.Name)
    loop_var = for_node.target.id
    themed_lines = []
    alive_lines = []
    getattr_on_loop = []
    for node in ast.walk(for_node):
        if isinstance(node, ast.Compare):
            names = []
            if isinstance(node.left, ast.Name):
                names.append(node.left.id)
            for cmp_ in node.comparators:
                if isinstance(cmp_, ast.Name):
                    names.append(cmp_.id)
            if 'name' in names and '_THEMED_WIDGETS' in names:
                themed_lines.append(node.lineno)
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == 'qt_alive'):
            alive_lines.append(node.lineno)
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == 'getattr'
                and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == loop_var):
            getattr_on_loop.append(node.lineno)
    assert themed_lines, 'type-name gate missing'
    assert alive_lines, 'qt_alive gate missing'
    assert getattr_on_loop, 'expected getattr on the loop variable'
    assert min(getattr_on_loop) > min(themed_lines)
    assert min(getattr_on_loop) > min(alive_lines)
    imports = [
        n for n in ast.walk(func)
        if isinstance(n, ast.ImportFrom)
        and n.module == 'kenforma.ui.qt_alive'
    ]
    assert imports, 'qt_alive must be imported inside _repaint_application'


@pytest.mark.xdist_group('app_chrome')
def test_repaint_mutants(qapp):
    snap = _snapshot_chrome(qapp)
    calls = []
    listed, fakes, dead_vp, other = _build_listed(calls)
    # B-1: vbar is a C++ child of sip.delete(scroll). sip never marks
    # that QScrollBar wrapper deleted, so getattr is SIGSEGV (hardware
    # 43723112850 gw5). Live tests still list it first; the product
    # type-name filter skips it. Mutant replays drop it and keep the
    # sip.delete'd QLabel, which raises RuntimeError.
    listed = listed[1:]
    killed = 0
    themed = _THEMED_WIDGETS
    gl = _GL_VIEWPORT
    try:
        calls.clear()
        with pytest.raises(RuntimeError):
            _m1_getattr_before_name(PALETTE_B, listed)
        killed += 1

        calls.clear()
        try:
            _product_like_walk(
                PALETTE_B, listed, themed, gl, gate=False)
        except RuntimeError:
            killed += 1
        else:
            with pytest.raises(AssertionError):
                assert calls == [
                    ('KenformaViewport', 'ubuntu_purple'),
                    ('BoxSelectFilterBar', 'ubuntu_purple'),
                    ('SketchPreviewWidget', 'ubuntu_purple'),
                    ('KenformaGLViewport', 'update'),
                ]
            killed += 1

        calls.clear()
        dropped = tuple(
            n for n in themed if n != 'SketchPreviewWidget')
        _product_like_walk(PALETTE_B, listed, dropped, gl, gate=True)
        with pytest.raises(AssertionError):
            assert calls == [
                ('KenformaViewport', 'ubuntu_purple'),
                ('BoxSelectFilterBar', 'ubuntu_purple'),
                ('SketchPreviewWidget', 'ubuntu_purple'),
                ('KenformaGLViewport', 'update'),
            ]
        killed += 1

        calls.clear()
        _product_like_walk(
            PALETTE_B, listed, themed, gl, gate=True, every_apply=True)
        with pytest.raises(AssertionError):
            assert calls == [
                ('KenformaViewport', 'ubuntu_purple'),
                ('BoxSelectFilterBar', 'ubuntu_purple'),
                ('SketchPreviewWidget', 'ubuntu_purple'),
                ('KenformaGLViewport', 'update'),
            ]
        assert any(name == 'OtherPanel' for name, _ in calls)
        killed += 1

        assert killed == 4
        assert not qt_alive(dead_vp)
        assert other is fakes[-1]
    finally:
        _teardown_listed(qapp, fakes)
        _restore_chrome(qapp, snap)
        _assert_chrome(qapp, snap)
