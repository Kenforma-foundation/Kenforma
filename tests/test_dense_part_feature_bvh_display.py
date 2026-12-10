"""G26 dense single-part feature BVH — live ``pick_face_at`` on one instance.

End-to-end viewport pick on a 1-instance assembly of
``dense_pick_plate``. Face ids must match the linear ``FaceResolver``.
No lone-part pick pass. Display / xvfb; not castle; not the 1M path.
"""

from __future__ import annotations

import os

import numpy as np
import pytest

from ._qt import release_current_gl_context_after_test  # noqa: F401

from tests.dense_part_pick_fixture import (
    make_one_instance_dense_pick_assembly, placeable_entries, sample_point_m,
)


pytestmark = pytest.mark.display


def _display_available() -> bool:
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    if plat in ('offscreen', 'minimal', 'vnc', 'linuxfb'):
        return False
    return bool(os.environ.get('DISPLAY'))


def _frame(view, target, *, azimuth, elevation, distance):
    view._camera.target = np.asarray(target, dtype=np.float64)
    view._camera.azimuth = float(azimuth)
    view._camera.elevation = float(elevation)
    view._camera.distance = float(distance)


def _project_widget(view, world):
    from kenforma.ui.box_select import project_point
    from kenforma.ui.gl.camera import screen_up

    cam = view._camera
    return project_point(
        world, cam.position(), cam.target, cam.fov,
        view.width(), view.height(),
        up=screen_up(cam) or (0.0, 0.0, 1.0),
    )


@pytest.mark.skipif(not _display_available(), reason='no OpenGL display')
def test_pick_face_at_one_instance_assembly(monkeypatch):
    pytest.importorskip('OpenGL.GL')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtWidgets import QApplication

    from kenforma.gpu.face_pick import FaceResolver, world_to_local
    from kenforma.gpu.feature_bvh import FeatureBvh
    from kenforma.ui.gl import (
        configure_opengl_for_application, platform_supports_opengl_widget,
    )
    from kenforma.ui.gl.viewport import (
        KenformaGLViewport, instance_pick_transform,
    )
    collect_n = {'n': 0}
    orig_collect = FeatureBvh.collect

    def _collect(self, local_point_m):
        collect_n['n'] += 1
        return orig_collect(self, local_point_m)

    monkeypatch.setattr(FeatureBvh, 'collect', _collect)
    app = QApplication.instance()
    if app is None:
        configure_opengl_for_application()
        app = QApplication([])
    if not platform_supports_opengl_widget():
        pytest.skip(
            'no offscreen GL widget context on this Qt platform '
            f'({app.platformName()!r}); QOpenGLWidget would abort'
        )

    assembly, part, inst = make_one_instance_dense_pick_assembly(64)
    linear = FaceResolver(part, use_bvh=False)
    view = KenformaGLViewport()
    try:
        view.resize(320, 240)
        view.show()
        app.processEvents()
        ctx = view.context()
        if ctx is None or not ctx.isValid():
            pytest.skip('QOpenGLWidget has no valid GL context')
        view.load_assembly(assembly)
        for _ in range(3):
            app.processEvents()
            view.repaint()
        if getattr(view, '_error', None) or not view.isValid():
            pytest.skip(getattr(view, '_error', None) or 'no GL context')

        samples = []
        for ident, attrs in placeable_entries(part):
            if attrs.get('kind') not in ('plane', 'cylinder'):
                continue
            pt = sample_point_m(attrs)
            if pt is None:
                continue
            if linear.resolve(pt)[0] is None:
                continue
            samples.append((ident, pt))
        assert len(samples) >= 65

        poses = (
            (0.0, 89.0, 0.18),
            (0.0, 20.0, 0.18),
            (35.0, 35.0, 0.22),
        )
        target = (0.034, 0.034, 0.004)
        hits = []
        for azimuth, elevation, distance in poses:
            _frame(view, target, azimuth=azimuth, elevation=elevation,
                   distance=distance)
            app.processEvents()
            view.repaint()
            app.processEvents()
            for _ident, pt in samples:
                xy = _project_widget(view, pt)
                if xy is None:
                    continue
                mx, my = int(round(xy[0])), int(round(xy[1]))
                if not (0 <= mx < view.width() and 0 <= my < view.height()):
                    continue
                result = view.pick_face_at(mx, my)
                if result.face is None or result.point is None:
                    continue
                local = world_to_local(
                    result.point, instance_pick_transform(inst))
                got_l, why_l = linear.resolve(local)
                assert result.face == got_l, (
                    result.face, got_l, why_l, result.reason, mx, my)
                hits.append(result.face)
        assert hits, 'pick_face_at named no on-solid face'
        assert len(set(hits)) >= 2
        assert collect_n['n'] >= len(hits)
        cached = view._face_resolver(part)
        assert cached.uses_feature_bvh
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.close()
        app.processEvents()
