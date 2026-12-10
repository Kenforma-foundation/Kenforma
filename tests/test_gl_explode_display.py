"""Live explode apply/clear must move the GL framebuffer without reload.

QA1 on #3453: apply/clear bumped ``_visibility_clock`` and repainted
but changed 0 pixels until ``load_assembly(keep_camera=True)``. This
paint uses the transform texture the compiler already knows how to
refit; it must not call ``load_assembly``.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from ._qt import release_current_gl_context_after_test  # noqa: F401

from kenforma.units import inch

pytestmark = pytest.mark.display


def _display_available() -> bool:
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    if plat in ('offscreen', 'minimal', 'vnc', 'linuxfb'):
        return False
    return bool(os.environ.get('DISPLAY'))


def _skip_without_gl():
    if not _display_available():
        pytest.skip('no OpenGL display')
    pytest.importorskip('OpenGL.GL')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.gl import (
        configure_opengl_for_application,
        platform_supports_opengl_widget,
    )

    app = QApplication.instance()
    if app is None:
        configure_opengl_for_application()
        app = QApplication([])
    if not platform_supports_opengl_widget():
        pytest.skip(
            'no offscreen GL widget context on this Qt platform '
            f'({app.platformName()!r}); QOpenGLWidget would abort')
    return app


def _five_boxes():
    from kenforma.assembly import Assembly, PartInstance
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree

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
    assembly = Assembly('explode_boxes', units)
    for i in range(5):
        inst = PartInstance(f'box_{i}', Path('box.kenforma'), part, units)
        inst.translate(i * 2.0 * inch, 0 * inch, 0 * inch)
        inst._assembly = assembly
        assembly._bind_visibility_clock(inst)
        inst._slot_index = i
        assembly._instances.append(inst)
    assembly.explode_view('linear').step(
        instances=['box_4'], direction='+X', distance=3.0 * inch,
    )
    return assembly


def _framebuffer(view) -> np.ndarray:
    image = view.grabFramebuffer()
    width, height = image.width(), image.height()
    ptr = image.bits()
    ptr.setsize(width * height * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape(height, width, 4)
    return np.array(arr)


def _repaint(view, app, n=3) -> None:
    for _ in range(n):
        app.processEvents()
        view.repaint()


def _changed_px(a, b, threshold=8) -> int:
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return int(np.any(delta > threshold, axis=2).sum())


def _screen_centroid(view, inst) -> tuple[float, float]:
    from kenforma.ui.box_select import project_gl
    from kenforma.ui.gl.compiler import instance_world_transform

    T = instance_world_transform(inst)
    part = inst.part
    lo, hi = part.bbox_si()
    center = T[:3, :3] @ (
        (np.asarray(lo, dtype=float) + np.asarray(hi, dtype=float)) * 0.5
    ) + T[:3, 3]
    cam = view._camera
    fb_w, fb_h = view.framebuffer_size()
    xy = project_gl(
        center, cam.position(), cam.target, float(cam.fov), fb_w, fb_h,
    )
    assert xy is not None
    return xy


@pytest.mark.skipif(not _display_available(), reason='no OpenGL display')
def test_apply_explode_moves_framebuffer_without_load_assembly(monkeypatch):
    app = _skip_without_gl()
    from kenforma.ui.gl.viewport import KenformaGLViewport

    assembly = _five_boxes()
    cover = assembly.instances[-1]
    loads = []
    real_load = KenformaGLViewport.load_assembly

    def counting_load(self, asm, **kwargs):
        loads.append(kwargs)
        return real_load(self, asm, **kwargs)

    monkeypatch.setattr(KenformaGLViewport, 'load_assembly', counting_load)

    view = KenformaGLViewport()
    try:
        view.resize(640, 400)
        view.show()
        app.processEvents()
        ctx = view.context()
        if ctx is None or not ctx.isValid():
            pytest.skip('QOpenGLWidget has no valid GL context')
        view.load_assembly(assembly)
        view._camera.distance *= 2.2
        _repaint(view, app)
        assert view._error is None, view._error
        collapsed = _framebuffer(view)
        from kenforma.ui.theme import current_theme
        background = np.array(
            current_theme().rgb8('gradient_bottom'), dtype=np.int16)
        drawn = np.abs(
            collapsed[:, :, :3].astype(np.int16) - background).sum(axis=2) > 30
        assert drawn.mean() > 0.01, 'the camera drew no geometry'
        collapsed_xy = _screen_centroid(view, cover)
        assert loads, 'first load_assembly did not run'

        assembly.apply_explode('linear')
        _repaint(view, app)
        exploded = _framebuffer(view)
        exploded_xy = _screen_centroid(view, cover)
        assert loads == [{}]
        assert _changed_px(collapsed, exploded) > 100
        shift = np.hypot(
            exploded_xy[0] - collapsed_xy[0],
            exploded_xy[1] - collapsed_xy[1],
        )
        assert shift > 8.0

        assembly.clear_explode()
        _repaint(view, app)
        restored = _framebuffer(view)
        assert loads == [{}]
        assert np.array_equal(restored, collapsed)
        restored_xy = _screen_centroid(view, cover)
        assert restored_xy == pytest.approx(collapsed_xy, abs=1e-6)
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        app.processEvents()
