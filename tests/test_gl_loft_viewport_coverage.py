"""Display coverage and the 33 ms blade-row budget.

Qt and GL stay inside the tests. Collecting this module does not
import PyQt. Nothing here reads ``docs/`` or ``examples/``.
"""

from __future__ import annotations

import os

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


def _framebuffer(view):
    image = view.grabFramebuffer()
    width, height = image.width(), image.height()
    ptr = image.bits()
    ptr.setsize(width * height * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape(height, width, 4)
    return np.array(arr)


def _repaint(view, app, n=3):
    for _ in range(n):
        app.processEvents()
        view.repaint()


def _snapshot(cam):
    return (
        float(cam.azimuth),
        float(cam.elevation),
        float(cam.distance),
        np.array(cam.target, dtype=np.float64).copy(),
    )


def _restore(cam, snap):
    cam.azimuth, cam.elevation, cam.distance = snap[0], snap[1], snap[2]
    cam.target = snap[3]


def _view(app, part, width, height):
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport()
    view.resize(width, height)
    view.show()
    app.processEvents()
    ctx = view.context()
    if ctx is None or not ctx.isValid():
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        pytest.skip('QOpenGLWidget has no valid GL context')
    view.load_part(part)
    _repaint(view, app)
    assert view._error is None, view._error
    return view


def _close(view, app):
    try:
        view.doneCurrent()
    except Exception:
        pass
    view.hide()
    view.deleteLater()
    app.processEvents()


def test_twisted_blade_covers_more_than_the_hub():
    app = _skip_without_gl()
    from tests.test_gl_compiler_loft_polyline import (
        blade_row_part, hub_only_part,
    )

    view = _view(app, blade_row_part(pattern=False), 1280, 720)
    try:
        snap = _snapshot(view._camera)
        blade_frame = _framebuffer(view)
        view.load_part(_empty_part())
        _restore(view._camera, snap)
        _repaint(view, app)
        empty = _framebuffer(view)
        blade = _vs_empty(blade_frame, empty)
        view.load_part(hub_only_part())
        _restore(view._camera, snap)
        _repaint(view, app)
        hub = _vs_empty(_framebuffer(view), empty)
        extra = np.logical_and(blade, np.logical_not(hub)).sum()
        assert int(extra) > 200, int(extra)
    finally:
        _close(view, app)


def test_patterned_row_covers_more_than_one_blade():
    app = _skip_without_gl()
    from tests.test_gl_compiler_loft_polyline import blade_row_part

    view = _view(app, blade_row_part(), 1280, 720)
    try:
        snap = _snapshot(view._camera)
        row_frame = _framebuffer(view)
        view.load_part(_empty_part())
        _restore(view._camera, snap)
        _repaint(view, app)
        empty = _framebuffer(view)
        row = _vs_empty(row_frame, empty)
        view.load_part(blade_row_part(pattern=False))
        _restore(view._camera, snap)
        _repaint(view, app)
        one = _vs_empty(_framebuffer(view), empty)
        extra = np.logical_and(row, np.logical_not(one)).sum()
        assert int(extra) > 200, int(extra)
    finally:
        _close(view, app)


@pytest.mark.occ
def test_viewport_notice_is_visible():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from PyQt6.QtWidgets import QLabel
    from tests.test_gl_loft_fallback import guided_pipe_loft

    view = _view(app, guided_pipe_loft(), 640, 480)
    try:
        label = view.findChild(QLabel, 'undrawnNotice')
        meshes = getattr(view, '_loft_fallback_meshes', None)
        assert label is not None
        text = label.text()
        assert 'Reducer' in text and 'guides' in text
        assert meshes is not None and not meshes.is_empty()
        assert label.isVisible()
        assert 'Not drawn' not in text
        assert 'drawn as a mesh' in text
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
        src = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE': view._sdf_glsl,
            'SDF_INSTANCE_ID_STUB': (
                '\nint sdf_instance_id(vec3 p) { return 0; }\n'),
            'BRICK_FETCH': BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT': face_highlight_glsl(),
            'MATERIAL_FETCH': material_fetch_glsl(n_instances=0),
        })
        injected = view._fallback_frag(src)
        assert '#define WRITE_FRAG_DEPTH 1' in injected
    finally:
        _close(view, app)


def _front_camera(view, distance=0.18, azimuth=0.0):
    view._camera.azimuth = float(azimuth)
    view._camera.elevation = 0.0
    view._camera.distance = float(distance)
    view._camera.target = np.array([0.0, 0.02, 0.0], dtype=np.float64)


def _vs_empty(frame, empty) -> np.ndarray:
    return np.abs(
        frame[:, :, :3].astype(np.int16) - empty[:, :, :3].astype(np.int16)
    ).sum(axis=2) > 30


def _empty_part():
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm
    return Part(
        name='empty',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


@pytest.mark.occ
def test_hub_hides_a_refused_loft_behind_it():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.loft_fallback import collect_loft_fallback_meshes
    from tests.test_gl_loft_fallback import hub_in_front_of_guided_loft

    both_part = hub_in_front_of_guided_loft()
    assert both_part.name == 'hub_loft'
    compiler = GlslSdfCompiler()
    compiler.compile(both_part)
    meshes = collect_loft_fallback_meshes(both_part, compiler.last_undrawn)
    assert not meshes.is_empty()
    assert all(item[0] != 'Hub' for item in compiler.last_undrawn)

    both = _view(app, both_part, 1280, 720)
    try:
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
        src = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE': both._sdf_glsl,
            'SDF_INSTANCE_ID_STUB': (
                '\nint sdf_instance_id(vec3 p) { return 0; }\n'),
            'BRICK_FETCH': BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT': face_highlight_glsl(),
            'MATERIAL_FETCH': material_fetch_glsl(n_instances=0),
        })
        assert '#define WRITE_FRAG_DEPTH 1' in both._fallback_frag(src)
        _front_camera(both, distance=0.22)
        _repaint(both, app)
        snap = _snapshot(both._camera)
        both_frame = _framebuffer(both)
        both.load_part(hub_in_front_of_guided_loft(loft=False))
        _restore(both._camera, snap)
        _repaint(both, app)
        hub_frame = _framebuffer(both)
        both.load_part(hub_in_front_of_guided_loft(hub=False))
        _restore(both._camera, snap)
        _repaint(both, app)
        loft_frame = _framebuffer(both)
        both.load_part(_empty_part())
        _restore(both._camera, snap)
        _repaint(both, app)
        empty_frame = _framebuffer(both)

        loft_mask = _vs_empty(loft_frame, empty_frame)
        hub_mask = _vs_empty(hub_frame, empty_frame)
        both_mask = _vs_empty(both_frame, empty_frame)
        blade_pixels = int(loft_mask.sum())
        # 1280×720 / d=0.22 measures ~5930 device px at dpr=1. The old
        # 3000–4600 cap was the 640×480 / d=0.18 bound. Area scales
        # with dpr² on HiDPI grabFramebuffer.
        dpr = float(both.devicePixelRatioF())
        scale = dpr * dpr
        lo, hi = 4700.0 * scale, 7200.0 * scale
        assert lo <= blade_pixels <= hi, (blade_pixels, dpr, lo, hi)
        hidden = int(np.logical_and(loft_mask, hub_mask).sum())
        leaked = int((loft_mask & ~hub_mask & both_mask).sum())
        extra = int((both_mask & ~hub_mask).sum())
        assert hidden / max(blade_pixels, 1) >= 0.98, (hidden, blade_pixels)
        assert leaked <= 10, leaked
        assert extra <= 10, extra
        assert np.array_equal(both_frame[:, :, :3], hub_frame[:, :, :3])

        from tests.test_gl_loft_fallback import sdf_twin_blade
        both.load_part(hub_in_front_of_guided_loft(hub=False))
        _front_camera(both, distance=0.22, azimuth=180.0)
        _repaint(both, app)
        loft_front = _framebuffer(both)
        both.load_part(sdf_twin_blade())
        _front_camera(both, distance=0.22, azimuth=180.0)
        _repaint(both, app)
        twin_frame = _framebuffer(both)
        both.load_part(_empty_part())
        _front_camera(both, distance=0.22, azimuth=180.0)
        _repaint(both, app)
        empty_front = _framebuffer(both)
        loft_s = _vs_empty(loft_front, empty_front)
        twin_s = _vs_empty(twin_frame, empty_front)
        inter = int(np.logical_and(loft_s, twin_s).sum())
        union = int(np.logical_or(loft_s, twin_s).sum())
        assert union > 0 and inter / union >= 0.9, (inter, union)
        assert int((~loft_s & _vs_empty(loft_front, empty_front)).sum()) == 0
    finally:
        _close(both, app)


def _boolean_camera(view):
    # Pocket opens on the block bottom (z=0). Elevation +90 looks at
    # the closed top; about −89 looks through the hole.
    view._camera.azimuth = 0.0
    view._camera.elevation = -89.0
    view._camera.distance = 0.16
    view._camera.target = np.array([0.025, 0.0, 0.012], dtype=np.float64)


@pytest.mark.occ
def test_difference_draws_the_block_minus_the_reducer():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from tests.test_gl_loft_fallback import (
        block_only, difference_block_reducer, guided_pipe_loft,
    )

    view = _view(app, difference_block_reducer(), 640, 480)
    try:
        meshes = getattr(view, '_loft_fallback_meshes', None)
        assert meshes is not None and not meshes.is_empty()
        assert getattr(meshes, 'replace_sdf', False)
        from PyQt6.QtWidgets import QLabel
        label = view.findChild(QLabel, 'undrawnNotice')
        assert label is not None
        assert 'Not drawn' not in label.text()
        _boolean_camera(view)
        _repaint(view, app)
        pocket_frame = _framebuffer(view)
        # Same camera for every swap so sky/grid stay pixel-identical
        # (corners match; QA2 6091690223). keep_camera skips the fit.
        view.load_part(block_only(), keep_camera=True)
        _repaint(view, app)
        block_frame = _framebuffer(view)
        view.load_part(_empty_part(), keep_camera=True)
        _repaint(view, app)
        empty_frame = _framebuffer(view)
        pocket = _vs_empty(pocket_frame, empty_frame)
        block = _vs_empty(block_frame, empty_frame)
        view.load_part(guided_pipe_loft(), keep_camera=True)
        _repaint(view, app)
        reducer = _vs_empty(_framebuffer(view), empty_frame)
        pocket_n = int(pocket.sum())
        block_n = int(block.sum())
        reducer_n = int(reducer.sum())

        def _luma(frame):
            return (
                0.299 * frame[:, :, 0].astype(np.float64)
                + 0.587 * frame[:, :, 1].astype(np.float64)
                + 0.114 * frame[:, :, 2].astype(np.float64)
            )

        # Diagnosis (xvfb+llvmpipe + OCC): the pocket renders — centre
        # luma 191 vs the solid block 99. Raw pocket-vs-block is 122770
        # on both the tip and a no-cut loft (fallback mesh shading vs
        # SDF), so it cannot kill blockonly. Opened is the block
        # silhouette where the pocket frame is brighter than the block
        # (the opening). blockonly / no-cut → opened_n 0.
        opened = np.logical_and(
            block, _luma(pocket_frame) > _luma(block_frame) + 40.0)
        opened_n = int(opened.sum())
        hole = np.logical_and(block, np.logical_not(pocket))
        hole_n = int(hole.sum())
        assert opened_n > 200, (opened_n, block_n)
        assert pocket_n > reducer_n, (pocket_n, reducer_n)
        assert hole_n > 80, hole_n
        # Dark pixels inside the lit block face where the pocket opens.
        # QA2: 5596 with the pocket, 0 when the pocket is missing.
        lit_face = np.logical_and(block, _luma(block_frame) >= 80.0)
        dark_open = int(np.logical_and(
            lit_face, _luma(pocket_frame) < 80.0).sum())
        assert dark_open >= 2000, dark_open
    finally:
        _close(view, app)


@pytest.mark.occ
def test_intersection_draws_only_the_overlap():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from tests.test_gl_loft_fallback import (
        block_only, guided_pipe_loft, intersection_block_reducer,
    )

    view = _view(app, intersection_block_reducer(), 640, 480)
    try:
        meshes = getattr(view, '_loft_fallback_meshes', None)
        assert meshes is not None and not meshes.is_empty()
        assert getattr(meshes, 'replace_sdf', False)
        from PyQt6.QtWidgets import QLabel
        label = view.findChild(QLabel, 'undrawnNotice')
        assert label is not None
        assert 'Not drawn' not in label.text()
        _boolean_camera(view)
        _repaint(view, app)
        snap = _snapshot(view._camera)
        keep_frame = _framebuffer(view)
        view.load_part(_empty_part())
        _restore(view._camera, snap)
        _repaint(view, app)
        empty_frame = _framebuffer(view)
        keep = _vs_empty(keep_frame, empty_frame)
        view.load_part(block_only())
        _restore(view._camera, snap)
        _repaint(view, app)
        block = _vs_empty(_framebuffer(view), empty_frame)
        view.load_part(guided_pipe_loft())
        _restore(view._camera, snap)
        _repaint(view, app)
        reducer = _vs_empty(_framebuffer(view), empty_frame)
        keep_n = int(keep.sum())
        block_n = int(block.sum())
        assert keep_n > 80, keep_n
        assert keep_n < block_n, (keep_n, block_n)
        inter = int(np.logical_and(keep, reducer).sum())
        union = int(np.logical_or(keep, reducer).sum())
        assert union > 0 and inter / union >= 0.75, (inter, union)
        extra_block = int((keep & ~block).sum())
        assert extra_block <= 20, extra_block
    finally:
        _close(view, app)


@pytest.mark.occ
def test_fallback_height_matches_sdf_twin():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from tests.test_gl_loft_fallback import guided_pipe_loft, sdf_twin_pipe

    def height(mask):
        rows = np.where(mask.any(axis=1))[0]
        return 0 if len(rows) == 0 else int(rows[-1] - rows[0] + 1)

    view = _view(app, _empty_part(), 640, 480)
    try:
        for az, el in ((0.0, 0.0), (45.0, 35.0)):
            view._camera.azimuth = az
            view._camera.elevation = el
            view._camera.distance = 0.12
            view._camera.target = np.array([0.025, 0.0, 0.01])
            _repaint(view, app)
            snap = _snapshot(view._camera)
            empty_frame = _framebuffer(view)
            view.load_part(guided_pipe_loft())
            _restore(view._camera, snap)
            _repaint(view, app)
            mesh_h = height(_vs_empty(_framebuffer(view), empty_frame))
            view.load_part(sdf_twin_pipe())
            _restore(view._camera, snap)
            _repaint(view, app)
            sdf_h = height(_vs_empty(_framebuffer(view), empty_frame))
            assert sdf_h > 10, sdf_h
            ratio = mesh_h / sdf_h
            assert abs(ratio - 1.0) <= 0.02, (az, el, ratio, mesh_h, sdf_h)
            view.load_part(_empty_part())
            _restore(view._camera, snap)
    finally:
        _close(view, app)


@pytest.mark.occ
def test_sky_and_grid_survive_with_fallback():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from OpenGL.GL import (
        GL_DEPTH_COMPONENT, GL_FLOAT, glReadPixels,
    )
    from tests.test_gl_loft_fallback import guided_pipe_loft

    empty = _view(app, _empty_part(), 640, 480)
    try:
        empty._camera.azimuth = 0.0
        empty._camera.elevation = 20.0
        empty._camera.distance = 0.25
        _repaint(empty, app)
        snap = _snapshot(empty._camera)
        empty_frame = _framebuffer(empty)
        empty.load_part(guided_pipe_loft())
        _restore(empty._camera, snap)
        _repaint(empty, app)
        mesh_frame = _framebuffer(empty)
        # _vs_empty-style: content vs the empty scene's sky corner.
        # After #3511, fallback albedo is live theme ``faces`` (Palette
        # A #5E7898), not fixed aluminium. Lit faces can sit ≤30 from
        # this corner, so mesh-covered former empty-scene pixels look
        # "lost". Carve those out with depth < 0.95 (same spirit as
        # test_fallback_depth_readback_is_not_half). Lost is then
        # empty-scene grid/sky that vanished *outside* the mesh.
        # Keep ≤10; the old `> 200` only passed when the background
        # was lost.
        sky = empty_frame[0, 0, :3].astype(np.int16)

        def _content(frame):
            return np.abs(
                frame[:, :, :3].astype(np.int16) - sky).sum(axis=2) > 30

        empty.makeCurrent()
        try:
            w, h = empty.framebuffer_size()
            buf = glReadPixels(0, 0, w, h, GL_DEPTH_COMPONENT, GL_FLOAT)
        finally:
            empty.doneCurrent()
        # grabFramebuffer is top-left; glReadPixels is bottom-left
        # (same flip as tests/test_gl_section_display.py).
        depth = np.flipud(
            np.frombuffer(buf, dtype=np.float32).reshape(h, w))
        assert depth.shape == empty_frame.shape[:2], (
            depth.shape, empty_frame.shape[:2])
        mesh_cover = depth < 0.95
        vanished = np.logical_and(
            _content(empty_frame), np.logical_not(_content(mesh_frame)))
        lost = np.logical_and(vanished, np.logical_not(mesh_cover))
        assert int(lost.sum()) <= 10, int(lost.sum())
        assert np.array_equal(
            empty_frame[0, 0, :3], mesh_frame[0, 0, :3])
    finally:
        _close(empty, app)


@pytest.mark.occ
def test_fallback_depth_readback_is_not_half():
    app = _skip_without_gl()
    pytest.importorskip('OCC.Core', reason='pythonocc-core 8.0.1.2 required')
    from OpenGL.GL import (
        GL_DEPTH_COMPONENT, GL_FLOAT, glReadPixels,
    )
    from tests.test_gl_loft_fallback import guided_pipe_loft

    view = _view(app, guided_pipe_loft(), 320, 240)
    try:
        view.makeCurrent()
        try:
            w, h = view.framebuffer_size()
            buf = glReadPixels(0, 0, w, h, GL_DEPTH_COMPONENT, GL_FLOAT)
        finally:
            view.doneCurrent()
        depth = np.frombuffer(buf, dtype=np.float32).reshape(h, w)
        hits = depth < 0.95
        assert int(hits.sum()) > 20, int(hits.sum())
        assert float(np.median(depth[hits])) != pytest.approx(0.5, abs=0.01)
    finally:
        _close(view, app)


@pytest.mark.occ
def test_nearer_overlay_wins_over_fallback():
    app = _skip_without_gl()
    from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
    from tests.test_gl_loft_fallback import guided_pipe_loft

    view = _view(app, guided_pipe_loft(), 320, 240)
    try:
        meshes = getattr(view, '_loft_fallback_meshes', None)
        assert meshes is not None and not meshes.is_empty()
        # Pipe along +Z at x=25 mm. Overlay sits closer (−Y) and covers
        # that span so a removed fallback path leaves no loft pixels.
        view._camera.azimuth = 0.0
        view._camera.elevation = 0.0
        view._camera.distance = 0.12
        view._camera.target = np.array([0.025, 0.0, 0.01])
        near = TessellationMesh(
            feature_name='Housing',
            positions=[
                (0.005, -0.02, -0.01), (0.045, -0.02, -0.01),
                (0.045, -0.02, 0.03), (0.005, -0.02, 0.03),
            ],
            indices=[(0, 1, 2), (0, 2, 3)],
            normals=[(0.0, -1.0, 0.0), (0.0, -1.0, 0.0)],
            bbox_si=((0.005, -0.02, -0.01), (0.045, -0.02, 0.03)),
        )
        view._imported_meshes = ImportedMeshSet(meshes=[near])
        _repaint(view, app)
        snap = _snapshot(view._camera)
        both = _framebuffer(view)
        mid = both[both.shape[0] // 2, both.shape[1] // 2, :3]
        # Overlay albedo ~ (0.72, 0.74, 0.78) * ndotl; not the loft metal.
        assert int(mid[1]) >= 80
        view._imported_meshes = None
        _restore(view._camera, snap)
        _repaint(view, app)
        loft = _framebuffer(view)
        view.load_part(_empty_part())
        _restore(view._camera, snap)
        _repaint(view, app)
        empty = _framebuffer(view)
        loft_px = int(_vs_empty(loft, empty).sum())
        assert loft_px > 80, loft_px
    finally:
        _close(view, app)


@pytest.mark.gpu
def test_blade_row_frame_budget():
    app = _skip_without_gl()
    from tests.test_gl_compiler_loft_polyline import blade_row_part

    part = blade_row_part()
    view = _view(app, part, 1280, 720)
    try:
        view.makeCurrent()
        try:
            from OpenGL.GL import GL_RENDERER, glGetString
            raw = glGetString(GL_RENDERER)
        finally:
            view.doneCurrent()
        if isinstance(raw, bytes):
            renderer = raw.decode('utf-8', 'replace')
        else:
            renderer = '' if raw is None else str(raw)
        lowered = renderer.lower()
        for token in (
            'llvmpipe',
            'softpipe',
            'swrast',
            'lavapipe',
            'microsoft basic render',
            'warp',
        ):
            if token in lowered:
                pytest.skip(
                    '33 ms blade-row budget is a hardware number; '
                    f'software renderer {renderer}')
        assert '// loft_pattern sector' in view._sdf_glsl
        view.enable_gpu_timing('auto')
        _repaint(view, app, n=2)
        view._gpu_times_ms.clear()
        _repaint(view, app, n=60)
        times = list(view._gpu_times_ms)
        assert times, 'no GPU time samples in _gpu_times_ms'
        median = float(np.median(times))
        method = view.gpu_timing_method()
        print(f'blade row median {median:.3f} ms via {method}')
        assert median <= 33.0, (median, method, times)
        builds = view._shader_builds
        view.use_loft_orbit_program(True)
        assert view._shader_builds == builds
        assert view._program is view._program_loft_orbit
        print(f'orbit sagitta {view._loft_orbit_sagitta}')
        assert view._loft_orbit_sagitta > 0.0
    finally:
        _close(view, app)
