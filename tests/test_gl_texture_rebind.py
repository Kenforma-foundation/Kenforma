"""A paint rebinds the uploaded tables, so a cleared unit does not stick.

Offscreen Qt (``QT_QPA_PLATFORM=offscreen`` and the other platforms
without a GL widget) skips: constructing ``QOpenGLWidget`` there
aborts. The same ``display`` marker and
:func:`kenforma.ui.gl.platform_supports_opengl_widget` guard the other
viewport proofs use.

The negative control turns the rebind into a no-op in this process
only. If that frame still matches, the driver ignored the unbound
units and the control is an xfail rather than a silent pass.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from ._qt import release_current_gl_context_after_test  # noqa: F401

pytestmark = pytest.mark.display


def _display_available() -> bool:
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    if plat in ('offscreen', 'minimal', 'vnc', 'linuxfb'):
        return False
    return bool(os.environ.get('DISPLAY'))


def _five_boxes():
    """Five translated copies of one box. Above the BVH threshold, so
    the paint samples the node table and the transform table.
    """
    from kenforma.assembly import Assembly, PartInstance
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, inch

    units = UnitSystem(length=inch, angle=degree)
    part = Part(units=units, name='box', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (1 * inch, 0 * inch),
            (1 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk

    part.extrude(sk_, depth=0.5 * inch, name='Box')
    assembly = Assembly('five_boxes', units)
    for i in range(5):
        inst = PartInstance(f'box_{i}', Path('box.kenforma'), part, units)
        inst.translate(i * 2.0 * inch, 0 * inch, 0 * inch)
        assembly._instances.append(inst)
    return assembly


def _framebuffer(view) -> np.ndarray:
    image = view.grabFramebuffer()
    width, height = image.width(), image.height()
    ptr = image.bits()
    ptr.setsize(width * height * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape(height, width, 4)
    return np.array(arr)


def _repaint(view, app) -> None:
    for _ in range(3):
        app.processEvents()
        view.repaint()


def _sabotage(view) -> None:
    """Bind texture name 0 on every unit this viewport uses.

    The stored target is what the upload used. The active unit is
    then left off 0, so a paint that does not restore it is visible.
    """
    from OpenGL.GL import (
        GL_TEXTURE0, GL_TEXTURE_2D, GL_TEXTURE_3D,
        glActiveTexture, glBindTexture,
    )

    units = (
        (view.MATERIAL_TEXTURE_UNIT,
         getattr(view, '_material_tex_target', None) or GL_TEXTURE_2D),
        (view.BRICK_ATLAS_UNIT, GL_TEXTURE_3D),
        (view.BRICK_INDEX_UNIT, GL_TEXTURE_3D),
        (view.BRICK_PARAM_UNIT, GL_TEXTURE_2D),
        (view.BVH_NODE_UNIT,
         getattr(view, '_bvh_tex_target', None) or GL_TEXTURE_2D),
        (view.INSTANCE_XF_UNIT,
         getattr(view, '_transform_tex_target', None) or GL_TEXTURE_2D),
        (view.LOD_CUT_UNIT,
         getattr(view, '_lod_tex_target', None) or GL_TEXTURE_2D),
    )
    view.makeCurrent()
    for unit, target in units:
        glActiveTexture(GL_TEXTURE0 + unit)
        glBindTexture(target, 0)
    glActiveTexture(GL_TEXTURE0 + view.BRICK_PARAM_UNIT)


def _active_unit_is_zero(view) -> bool:
    from OpenGL.GL import GL_ACTIVE_TEXTURE, GL_TEXTURE0, glGetIntegerv
    view.makeCurrent()
    found = glGetIntegerv(GL_ACTIVE_TEXTURE)
    try:
        found = int(found)
    except TypeError:
        found = int(found[0])
    return found == int(GL_TEXTURE0)


def _renderer(view) -> str:
    from OpenGL.GL import GL_RENDERER, glGetString
    view.makeCurrent()
    raw = glGetString(GL_RENDERER)
    if isinstance(raw, bytes):
        return raw.decode('utf-8', 'replace')
    return str(raw)


@pytest.mark.skipif(not _display_available(), reason='no OpenGL display')
def test_a_cleared_binding_does_not_change_the_next_frame(monkeypatch):
    pytest.importorskip('OpenGL.GL')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.gl import (
        configure_opengl_for_application,
        platform_supports_opengl_widget,
    )
    from kenforma.ui.gl.viewport import KenformaGLViewport

    app = QApplication.instance()
    if app is None:
        configure_opengl_for_application()
        app = QApplication([])
    if not platform_supports_opengl_widget():
        pytest.skip(
            'no offscreen GL widget context on this Qt platform '
            f'({app.platformName()!r}); QOpenGLWidget would abort'
        )

    view = KenformaGLViewport()
    try:
        view.resize(64, 64)
        view.show()
        app.processEvents()
        ctx = view.context()
        if ctx is None or not ctx.isValid():
            pytest.skip('QOpenGLWidget has no valid GL context')
        view.load_assembly(_five_boxes())
        _repaint(view, app)
        frame_a = _framebuffer(view)
        assert view._error is None, view._error
        assert view._bvh_tex and view._transform_tex
        from kenforma.ui.theme import current_theme
        background = np.array(
            current_theme().rgb8('gradient_bottom'), dtype=np.int16)
        drawn = np.abs(
            frame_a[:, :, :3].astype(np.int16) - background).sum(axis=2) > 30
        assert drawn.mean() > 0.02, 'the fixed camera drew no geometry'

        _sabotage(view)
        _repaint(view, app)
        assert _active_unit_is_zero(view)
        frame_b = _framebuffer(view)
        assert frame_b.shape == frame_a.shape
        assert np.array_equal(frame_b, frame_a)

        monkeypatch.setattr(
            KenformaGLViewport, '_rebind_resident_textures',
            lambda self: None)
        _sabotage(view)
        _repaint(view, app)
        frame_c = _framebuffer(view)
        renderer = _renderer(view)
        control_matches = np.array_equal(frame_c, frame_a)
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        app.processEvents()

    if control_matches:
        pytest.xfail(
            'negative control: with the rebind disabled, '
            f'{renderer!r} still matched frame A. '
            'The unbound tables did not change this driver\'s image, '
            'so the control cannot prove the rebind.'
        )
