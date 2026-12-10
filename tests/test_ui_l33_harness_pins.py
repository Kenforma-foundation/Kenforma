"""L33 #2: #4000 follow-ups FU-2 and FU-3 (test harness only).

FU-2: the L31 GL fixes are pinned: AA_ShareOpenGLContexts, a 3.3 Core
      default format with samples=0 on the pinned app,
      ``release_current_gl_context`` drops a current context, and a
      leftover current context does not break the rollback stub's
      ``load_part``.
FU-3: the Hole Wizard undo test releases Ctrl on the success and
      failure paths.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

_GL_CONFIG_PROBE = r'''
import sys
sys.path.insert(0, sys.argv[1])
from kenforma.ui import gl as kgl
if not kgl._GL_AVAILABLE:
    print('NOGL')
    raise SystemExit(0)
import tests._qt as q
q.require_qt()
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QSurfaceFormat
from PyQt6.QtWidgets import QApplication
f = QSurfaceFormat.defaultFormat()
print(int(QApplication.testAttribute(
    Qt.ApplicationAttribute.AA_ShareOpenGLContexts)),
    f.majorVersion(), f.minorVersion(),
    int(f.profile() == QSurfaceFormat.OpenGLContextProfile.CoreProfile),
    int(f.samples()))
'''


def make_current_offscreen_gl_context():
    """Current ``QOpenGLContext`` on a ``QOffscreenSurface``.

    Skip only when ``kenforma.ui.gl`` reports no GL. Format, share
    context, and ``setFormat`` match the hardware GL tests; a create
    or ``makeCurrent`` miss with GL present is a failure, not a skip.
    """
    from kenforma.ui import gl as kgl
    if not kgl._GL_AVAILABLE:
        pytest.skip('kenforma.ui.gl reports no GL (PyOpenGL missing)')
    from kenforma.ui.gl import gl_surface_format
    from PyQt6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat

    fmt = QSurfaceFormat.defaultFormat()
    if (
        fmt.majorVersion() < 3
        or fmt.profile() != QSurfaceFormat.OpenGLContextProfile.CoreProfile
        or fmt.samples() not in (0, -1)
    ):
        fmt = gl_surface_format()
    surface = QOffscreenSurface()
    surface.setFormat(fmt)
    surface.create()
    if not surface.isValid():
        pytest.fail('QOffscreenSurface.create failed with GL available')
    ctx = QOpenGLContext()
    ctx.setFormat(fmt)
    share = QOpenGLContext.globalShareContext()
    if share is not None:
        ctx.setShareContext(share)
    if not ctx.create() or not ctx.isValid():
        ctx = QOpenGLContext()
        ctx.setFormat(fmt)
        if not ctx.create() or not ctx.isValid():
            pytest.fail('QOpenGLContext.create failed with GL available')
    if not ctx.makeCurrent(surface):
        pytest.fail('QOpenGLContext.makeCurrent failed with GL available')
    return surface, ctx


def _pin_part():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name='l33_pin',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=5.0 * mm, name='Boss')
    return part


def _walk_list(nodes):
    for node in nodes:
        yield from ast.walk(node)


def test_fu2_pinned_app_shares_contexts_and_defaults_to_33_core():
    env = dict(os.environ)
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    out = subprocess.run(
        [sys.executable, '-c', _GL_CONFIG_PROBE, str(ROOT)],
        capture_output=True, text=True, env=env, timeout=120, check=True,
    ).stdout.strip().splitlines()[-1]
    if out == 'NOGL':
        pytest.skip('kenforma.ui.gl reports no GL (PyOpenGL missing)')
    assert out.split() == ['1', '3', '3', '1', '0'], (
        'pinned app must be AA_ShareOpenGLContexts + 3.3 Core samples=0, '
        f'got {out!r}'
    )


@pytest.mark.display
def test_fu2_release_current_gl_context_drops_a_current_context():
    from ._qt import release_current_gl_context, require_qt
    require_qt(allow_module_level=False)
    from PyQt6.QtGui import QOpenGLContext

    surface, ctx = make_current_offscreen_gl_context()
    try:
        assert QOpenGLContext.currentContext() is not None
        release_current_gl_context()
        assert QOpenGLContext.currentContext() is None
    finally:
        ctx.doneCurrent()
        surface.destroy()


@pytest.mark.display
def test_fu2_leftover_context_does_not_break_stub_load_part():
    """A leftover Qt GL context must not AttributeError stub ``load_part``."""
    from ._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtGui import QOpenGLContext

    from tests.test_ui_rollback_camera import _CameraGL

    part = _pin_part()
    surface, ctx = make_current_offscreen_gl_context()
    try:
        assert QOpenGLContext.currentContext() is ctx
        current = _CameraGL()
        assert current.load_part(part) is True
        assert current.keep_flags == [False]
        ctx.doneCurrent()
        assert QOpenGLContext.currentContext() is None
        present = _CameraGL()
        assert present.load_part(part) is True
        assert present.keep_flags == [False]
    finally:
        ctx.doneCurrent()
        surface.destroy()


def test_fu2_rollback_stub_defines_context():
    tree = ast.parse(
        (ROOT / 'tests/test_ui_rollback_camera.py').read_text(encoding='utf-8'))
    classes = {
        n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)
    }
    cls = classes.get('_CameraGL')
    assert cls is not None, '_CameraGL is missing from test_ui_rollback_camera.py'

    def _has_context(node, seen=None):
        seen = set() if seen is None else seen
        if node.name in seen:
            return False
        seen.add(node.name)
        if any(
            isinstance(n, ast.FunctionDef) and n.name == 'context'
            for n in node.body
        ):
            return True
        for base in node.bases:
            name = getattr(base, 'id', None)
            if name and name in classes and _has_context(classes[name], seen):
                return True
        return False

    assert _has_context(cls), (
        '_CameraGL.context must exist so a leftover current QOpenGLContext '
        'does not AttributeError in KenformaGLViewport._release_scale_target_if_unused'
    )


def test_fu3_ctrl_keyclick_is_released():
    """Ctrl from QTest.keyClick is released; runs on hardware Pure-Python."""
    from ._qt import require_qt
    require_qt(allow_module_level=False)
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QWidget

    app = QApplication.instance()
    assert app is not None
    widget = QWidget()
    try:
        QTest.keyClick(
            widget, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        assert app.keyboardModifiers() == Qt.KeyboardModifier.ControlModifier
        try:
            raise AssertionError('injected failure path')
        finally:
            QTest.keyRelease(widget, Qt.Key.Key_Control)
            app.processEvents()
    except AssertionError as exc:
        assert 'injected failure path' in str(exc)
    else:
        pytest.fail('injected failure path did not raise')
    finally:
        widget.close()
        widget.deleteLater()
        app.processEvents()
    assert app.keyboardModifiers() == Qt.KeyboardModifier.NoModifier


def test_fu3_hole_undo_releases_ctrl_before_close():
    rel = 'tests/test_ui_hole_emit.py'
    tree = ast.parse((ROOT / rel).read_text(encoding='utf-8'))
    fn = next(
        (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
         and n.name == 'test_one_undo_restores_the_pre_commit_source'),
        None,
    )
    assert fn is not None, (
        'test_one_undo_restores_the_pre_commit_source is missing from '
        + rel
    )
    tries = [n for n in ast.walk(fn) if isinstance(n, ast.Try)]
    assert tries, (
        'test_one_undo_restores_the_pre_commit_source must use try/finally'
    )
    release = []
    close = []
    for tr in tries:
        for n in _walk_list(tr.finalbody):
            if not isinstance(n, ast.Call):
                continue
            if (
                getattr(n.func, 'attr', '') == 'keyRelease'
                and any(getattr(a, 'attr', '') == 'Key_Control' for a in n.args)
            ):
                release.append(n.lineno)
            if getattr(n.func, 'id', '') == 'closing':
                close.append(n.lineno)
    assert release, (
        'QTest.keyRelease(..., Key_Control) must run in the finally so Ctrl '
        'is released on the failure path, not only after a passing undo'
    )
    assert close, 'closing(...) must run in the finally'
    assert min(release) < min(close), (
        'Key_Control must be released before closing in the finally'
    )
    saw_ctrl = False
    saw_nomod = False
    for n in ast.walk(fn):
        if not isinstance(n, ast.Compare):
            continue
        left = n.left
        if not (isinstance(left, ast.Call)
                and getattr(left.func, 'attr', '') == 'keyboardModifiers'):
            continue
        attrs = [getattr(c, 'attr', '') for c in n.comparators]
        if 'ControlModifier' in attrs:
            saw_ctrl = True
        if 'NoModifier' in attrs:
            saw_nomod = True
    assert saw_ctrl, (
        'must assert keyboardModifiers() == ControlModifier after Ctrl+Z '
        'so a Key_Shift release cannot silently pass'
    )
    assert saw_nomod, (
        'must assert keyboardModifiers() == NoModifier after the finally'
    )
