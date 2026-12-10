"""Display-tier triad paint. Constructs KenformaGLViewport() for xvfb.

Hardware quick's xvfb step collects this file via
``tests/gl_viewport_files.py``. The handles are
``draw_triad_gl``, not the Qt ViewCube overlay. ``paintGL`` itself
must call that function — a hand call is not the proof.

Offscreen Qt (hardware full's serial ``-n 1`` display step,
``KENFORMA_REQUIRE_XVFB=0``) cannot bind the widget's own
context/FBO. After expose and ``makeCurrent``, and before
``begin_move`` / ``paintGL``, a capability miss skips — unless
``KENFORMA_REQUIRE_XVFB=1`` or ``QT_QPA_PLATFORM=xcb`` with
``DISPLAY`` not ``:1``, when it fails so the xvfb proof stays honest.
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_editor_qt
from ._qt import release_current_gl_context_after_test  # noqa: F401

require_editor_qt()

from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.color import ColorRegistry                     # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.gl.camera import screen_up                  # noqa: E402
from kenforma.ui.triad_input import begin_move               # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display

_BOUND_GL_REASON = (
    'QOpenGLWidget cannot bind its own context/FBO on this Qt platform; '
    'checked in the xvfb display step'
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _part():
    return Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _capability_miss_fails() -> bool:
    if os.environ.get('KENFORMA_REQUIRE_XVFB') == '1':
        return True
    platform = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    display = os.environ.get('DISPLAY') or ''
    return platform == 'xcb' and display != ':1'


def _require_bound_widget_gl(gl) -> None:
    """Skip (or fail) when this widget did not bind its own context/FBO."""
    from PyQt6.QtGui import QOpenGLContext

    ctx = gl.context()
    invalid = ctx is None or not ctx.isValid()
    current = QOpenGLContext.currentContext()
    fbo = gl.defaultFramebufferObject() if not invalid else 0
    if current is ctx and not invalid and fbo != 0:
        return
    if _capability_miss_fails():
        pytest.fail(_BOUND_GL_REASON)
    pytest.skip(_BOUND_GL_REASON)


class _StubContext:
    def __init__(self, valid=True):
        self._valid = valid

    def isValid(self):
        return self._valid


class _StubWidget:
    def __init__(self, ctx, fbo):
        self._ctx = ctx
        self._fbo = fbo

    def context(self):
        return self._ctx

    def defaultFramebufferObject(self):
        return self._fbo


def test_bound_widget_gl_skip_and_fail_branches(monkeypatch):
    """A stubbed miss skips offscreen and fails when xvfb proof is required.

    The three capability predicates are pinned separately: a valid
    context that is not current, a current valid context with FBO 0,
    and a bound widget that returns None.
    """
    from PyQt6.QtGui import QOpenGLContext

    own = _StubContext(True)
    other = _StubContext(True)

    monkeypatch.delenv('KENFORMA_REQUIRE_XVFB', raising=False)
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    monkeypatch.setenv('DISPLAY', ':1')

    monkeypatch.setattr(
        QOpenGLContext, 'currentContext', staticmethod(lambda: other))
    with pytest.raises(pytest.skip.Exception, match=_BOUND_GL_REASON):
        _require_bound_widget_gl(_StubWidget(own, 3))

    monkeypatch.setattr(
        QOpenGLContext, 'currentContext', staticmethod(lambda: own))
    with pytest.raises(pytest.skip.Exception, match=_BOUND_GL_REASON):
        _require_bound_widget_gl(_StubWidget(own, 0))

    assert _require_bound_widget_gl(_StubWidget(own, 7)) is None

    monkeypatch.setenv('KENFORMA_REQUIRE_XVFB', '1')
    with pytest.raises(pytest.fail.Exception, match=_BOUND_GL_REASON):
        _require_bound_widget_gl(_StubWidget(own, 0))

    monkeypatch.delenv('KENFORMA_REQUIRE_XVFB', raising=False)
    monkeypatch.setenv('QT_QPA_PLATFORM', 'xcb')
    monkeypatch.setenv('DISPLAY', ':99')
    with pytest.raises(pytest.fail.Exception, match=_BOUND_GL_REASON):
        _require_bound_widget_gl(_StubWidget(own, 0))


def test_body_triad_compiles_and_paints_on_the_real_widget(qapp, monkeypatch):
    pytest.importorskip('OpenGL.GL', reason='no OpenGL display')
    from kenforma.ui.gl import triad_draw
    from kenforma.ui.gl.triad_draw import screen_primitives
    from kenforma.ui.gl.viewport import KenformaGLViewport

    calls = []
    real = triad_draw.draw_triad_gl

    def spy(widget):
        calls.append(widget)
        return real(widget)

    monkeypatch.setattr(triad_draw, 'draw_triad_gl', spy)

    gl = KenformaGLViewport()
    try:
        gl.resize(400, 300)
        gl.show()
        qapp.processEvents()
        if not QTest.qWaitForWindowExposed(gl, 3000):
            pytest.fail('GL viewport never exposed')
        gl.makeCurrent()
        _require_bound_widget_gl(gl)
        status = begin_move(gl, assembly=None, instance=None, part=_part())
        assert status == (
            'Move. Drag a handle or type a number. Enter commits. Esc cancels.')
        assert gl._triad_session is not None
        assert gl._triad_session.kind == 'body'
        assert gl._triad_session.active is True

        assert gl._program is not None
        calls.clear()
        before = gl.paint_count()
        gl.paintGL()
        assert gl.paint_count() == before + 1
        assert calls == [gl]
        assert getattr(gl, '_triad_compile_failed', False) is not True
        assert gl._triad_program is not None

        gl._program = None
        calls.clear()
        before = gl.paint_count()
        gl.paintGL()
        assert gl.paint_count() == before + 1
        assert calls == [gl]
        assert getattr(gl, '_triad_compile_failed', False) is not True
        assert gl._triad_program is not None

        primitives = screen_primitives(
            origin=gl._triad_session.origin,
            eye=gl._camera.position(),
            target=gl._camera.target,
            fov_deg=gl._camera.fov,
            width=float(gl.width()),
            height=float(gl.height()),
            up=screen_up(gl._camera),
        )
        assert [item.key for item in primitives] == [
            'x', 'y', 'z', 'rx', 'ry', 'rz', 'xy', 'yz', 'zx']
        assert any(item.hittable for item in primitives)
    finally:
        try:
            gl.doneCurrent()
        except Exception:
            pass
        gl.hide()
        gl.deleteLater()
        qapp.processEvents()
