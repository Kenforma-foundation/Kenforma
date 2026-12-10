"""xvfb readback: the sketch-picture underlay is drawn at a known pixel.

Hardware quick's xvfb leg constructs ``KenformaGLViewport()``. A
solid-red PNG sits on XY, larger than the pad, so a top-down sample
on the overhang cannot be the aluminium SDF.
"""

from __future__ import annotations

import os
import struct
import zlib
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


def _write_png(path: Path, width: int, height: int, rgb=(255, 0, 0)):
    row = bytes(rgb) * width
    raw = b''.join(b'\x00' + row for _ in range(height))

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xffffffff
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', ihdr)
        + chunk(b'IDAT', zlib.compress(raw, 9))
        + chunk(b'IEND', b'')
    )
    return path


def _picture_part(root: Path):
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    _write_png(root / 'trace.png', 4, 4, rgb=(255, 0, 0))
    part = Part(
        name='picture_readback',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        sk.picture('trace.png', (0 * mm, 0 * mm), 40 * mm, 0, name='Scan')
        return sk

    part.extrude(profile, depth=2 * mm, name='Pad')
    for feature in part.features:
        if feature.kind == 'sketch':
            feature.visible = True
    return part


def _framebuffer(view) -> np.ndarray:
    from PyQt6.QtGui import QImage

    image = view.grabFramebuffer().convertToFormat(
        QImage.Format.Format_RGBA8888)
    width, height = image.width(), image.height()
    ptr = image.bits()
    ptr.setsize(width * height * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape(height, width, 4)
    return np.array(arr)


def _repaint(view, app, n=3) -> None:
    for _ in range(n):
        app.processEvents()
        view.repaint()


def _is_red(rgb) -> bool:
    r, g, b = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
    return r >= 180 and g <= 80 and b <= 80


@pytest.mark.skipif(not _display_available(), reason='no OpenGL display')
def test_picture_underlay_is_red_at_known_pixel(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = _skip_without_gl()
    from kenforma.ui.box_select import project_point
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.viewcube import snap_elevation

    part = _picture_part(tmp_path)
    view = KenformaGLViewport()
    try:
        view.resize(640, 400)
        view.show()
        app.processEvents()
        ctx = view.context()
        if ctx is None or not ctx.isValid():
            pytest.skip('QOpenGLWidget has no valid GL context')
        view.load_part(part)
        # Top-ish look at the picture overhang (25, 25) mm. The pad
        # stops at 10 mm, so this sample cannot be aluminium.
        cam = view._camera
        cam.target = np.array([0.025, 0.025, 0.0])
        cam.azimuth = 0.0
        cam.elevation = snap_elevation(90.0)
        cam.distance = 0.08
        _repaint(view, app)
        assert view._error is None, view._error
        assert view._sketch_picture_drawer is not None

        fb = _framebuffer(view)
        height, width = fb.shape[:2]
        xy = project_point(
            (0.025, 0.025, 0.0),
            cam.position(), cam.target, float(cam.fov),
            width, height,
        )
        assert xy is not None
        col = int(round(xy[0]))
        row = int(round(xy[1]))
        assert 2 <= col < width - 2 and 2 <= row < height - 2, (col, row, width, height)

        neighborhood = fb[row - 2:row + 3, col - 2:col + 3, :3]
        assert any(_is_red(pix) for pix in neighborhood.reshape(-1, 3)), (
            f'no red picture texel near ({col},{row}); '
            f'centre={tuple(int(v) for v in fb[row, col, :3])}'
        )
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        app.processEvents()
