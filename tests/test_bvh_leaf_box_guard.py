"""A packed leaf radius of 0 must not turn the starfighter into AABB slabs.

Opening ``examples/starfighter.kenforma`` frames the camera at
1.99403 m. The march substitutes a leaf's box distance past
``K·radius``. That radius is the alpha of the BVH min texel. With it
at 0, ``K·r`` is 0 and the march stops on the box: the fitted centre
ray hits 208 mm off the real hull. ``scene_distance(..., exact_k=0)``
is that radius. The guard evaluates the exact leaf instead.

A display test, skipped without an OpenGL widget, zeros the radius
channel on the GPU and checks the fuselage frame does not become a
slab.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from ._qt import release_current_gl_context_after_test  # noqa: F401

from kenforma.bvh import (
    AABB,
    BVH_BOX_EPS,
    BVH_EXACT_K,
    BVHBuilder,
    BVHGlslEmitter,
    scene_distance,
)
from kenforma.runner import KenformaRunner
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler


ROOT = Path(__file__).resolve().parents[1]
STARFIGHTER = ROOT / 'examples' / 'starfighter.kenforma'
EPS = 5e-5


def _instance_transform(inst) -> np.ndarray:
    T = np.asarray(inst.transform, dtype=float)
    init_T = getattr(inst, '_initial_transform', None)
    if init_T is None:
        return T
    eye = np.eye(4)
    if (np.allclose(T, eye, atol=1e-6)
            and not np.allclose(np.asarray(init_T, dtype=float), eye, atol=1e-6)):
        return np.asarray(init_T, dtype=float)
    return T


def _fit_like_the_app(compiler, assembly) -> OrbitCamera:
    """``KenformaGLViewport.load_assembly`` on a rebuild: margin 2,
    minimum distance 0.05, azimuth and elevation left at the default.
    """
    xs, ys, zs = [], [], []
    for inst in assembly.instances:
        if inst.part is None:
            continue
        bb = compiler._part_world_bbox(inst.part, _instance_transform(inst))
        xs += [bb.min[0], bb.max[0]]
        ys += [bb.min[1], bb.max[1]]
        zs += [bb.min[2], bb.max[2]]
    cam = OrbitCamera()
    cam.fit((min(xs), min(ys), min(zs)),
            (max(xs), max(ys), max(zs)),
            margin=2.0, min_distance=0.05)
    return cam


def _view_ray(cam: OrbitCamera):
    pos = np.asarray(cam.position(), dtype=np.float64)
    target = np.asarray(cam.target, dtype=np.float64)
    fwd = target - pos
    n = np.linalg.norm(fwd)
    return pos, fwd / n


@pytest.fixture(scope='module')
def starfighter():
    result = KenformaRunner().run(str(STARFIGHTER))
    assert result.errors == [], result.errors
    assembly = result.assembly
    compiler = GlslSdfCompiler()
    compiler.compile_assembly(assembly)
    nodes = compiler.last_bvh_nodes
    assert nodes

    from kenforma.gpu.glsl_eval import compile_field

    fields = {}
    rows = []
    for inst in assembly.instances:
        if inst.part is None:
            rows.append(None)
            continue
        key = id(inst.part)
        if key not in fields:
            fields[key] = compile_field(compiler.compile(inst.part))
        T = _instance_transform(inst)
        R = T[:3, :3]
        t = T[:3, 3]
        rows.append((inst.name, R.T, -R.T @ t, fields[key]))

    def leaf_sdf(part_idx, p):
        _name, Ri, ti, field = rows[part_idx]
        local = Ri @ np.asarray(p, dtype=np.float64) + ti
        return float(field(local.reshape(1, 3))[0])

    def truth(p):
        return min(leaf_sdf(i, p) for i, row in enumerate(rows) if row)

    cam = _fit_like_the_app(compiler, assembly)
    return {
        'assembly': assembly,
        'compiler': compiler,
        'nodes': nodes,
        'rows': rows,
        'leaf_sdf': leaf_sdf,
        'truth': truth,
        'camera': cam,
    }


def _march(nodes, leaf_sdf, ro, rd, exact_k):
    t = 0.0
    for _step in range(256):
        p = ro + rd * t
        d = scene_distance(
            nodes, leaf_sdf, p, exact_k=exact_k, near_first=True)
        if d < EPS * (1.0 + t * 0.05):
            return t, np.asarray(p, dtype=np.float64)
        t += d * 0.75
        if t > 20.0:
            break
    return -1.0, None


def test_zero_radius_march_stays_on_the_starfighter_surface(starfighter):
    """``exact_k=0`` is a packed radius of 0. The centre ray from the
    open view must still land on the solid.

    Before the guard, this march stopped at t=1.679 m with the true
    union 208 mm away — the hull AABB, shaded as the fuselage.
    """
    nodes = starfighter['nodes']
    leaf_sdf = starfighter['leaf_sdf']
    fitted = _fit_like_the_app(starfighter['compiler'], starfighter['assembly'])
    # #3277: main's wing box was mis-axed; correct XZ throw is 1.99403 m.
    assert fitted.distance == pytest.approx(1.9940298423643075)
    ro, rd = _view_ray(fitted)
    t, hit = _march(nodes, leaf_sdf, ro, rd, exact_k=0.0)
    assert t > 0.0 and hit is not None
    assert starfighter['truth'](hit) < 1e-3
    # The same ray with a healthy radius hits the same surface.
    _t_ok, hit_ok = _march(nodes, leaf_sdf, ro, rd, exact_k=BVH_EXACT_K)
    assert hit_ok is not None
    assert abs(t - _t_ok) < 1e-3


def test_a_zero_radius_query_is_not_the_box_distance(starfighter):
    """Five centimetres outside the hull's +X face. The box distance
    is 50 mm; the solid is 327 mm away. A zero radius must report the
    solid.
    """
    nodes = starfighter['nodes']
    hull = next(n for n in nodes if n.part_idx == 0)
    p = np.array(hull.bbox.max, dtype=np.float64)
    p[0] += 0.05
    boxed = scene_distance(
        nodes, starfighter['leaf_sdf'], p, exact_k=0.0, near_first=True)
    exact = scene_distance(
        nodes, starfighter['leaf_sdf'], p,
        exact_k=float('inf'), near_first=True)
    assert hull.bbox.distance_to(p) == pytest.approx(0.05)
    assert exact == pytest.approx(starfighter['truth'](p), abs=1e-9)
    assert exact > 0.2
    assert boxed == pytest.approx(exact, abs=1e-6)


def test_the_emitted_leaf_rule_refuses_a_zero_radius():
    parts = [(i, AABB(min=[-0.1, -0.1, -0.1], max=[0.1, 0.1, 0.1]))
             for i in range(4)]
    nodes = BVHBuilder().build(parts)
    bodies = ['return sdf_sphere(p, 0.05);'] * 4
    pre, scene = BVHGlslEmitter(nodes, bodies).emit()
    assert '_bvh_leaf_or_box(_pi, _nmin.w, _bd2, p)' in scene
    assert '_bd2 > _rad * _rad * _BVH_K2' in pre
    assert '_rad * _BVH_K > 0.00005' in pre
    assert '_bd > 0.00005' in pre
    assert BVH_BOX_EPS == pytest.approx(5e-5)


def _display_available() -> bool:
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    if plat in ('offscreen', 'minimal', 'vnc', 'linuxfb'):
        return False
    return bool(os.environ.get('DISPLAY'))


@pytest.mark.display
@pytest.mark.skipif(not _display_available(), reason='no OpenGL display')
def test_starfighter_radius_zero_frame_is_not_a_slab():
    """Zero the packed radius alpha and paint again.

    On the unfixed march that frame is a cyan AABB slab (about 64% of
    a 480×300 view, mean abs diff ~100 from the healthy frame). The
    leaf rule evaluates the real SDF instead, so the frame stays the
    starfighter. llvmpipe does not drop the binding by itself; the
    zeroed alpha is the NVIDIA failure mode.
    """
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
        pytest.skip('QOpenGLWidget aborts on this Qt platform')

    result = KenformaRunner().run(str(STARFIGHTER))
    assert result.errors == [], result.errors
    view = KenformaGLViewport()
    try:
        view.resize(480, 300)
        view.show()
        app.processEvents()
        view.load_assembly(result.assembly)
        for _ in range(4):
            app.processEvents()
            view.repaint()
        assert view._error is None, view._error
        assert view._bvh_tex
        before = _framebuffer_rgb(view)
        _zero_bvh_radii(view)
        view.repaint()
        app.processEvents()
        after = _framebuffer_rgb(view)
        # The paint must not have rewritten the texel store.
        assert _radius_channel_max(view) == 0.0
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        app.processEvents()

    assert before.shape == after.shape
    # The open view actually drew the model, not an empty clear.
    from kenforma.ui.theme import current_theme
    background = np.array(
        current_theme().rgb8('gradient_bottom'), dtype=np.int16)
    drawn = np.abs(before.astype(np.int16) - background).sum(axis=2) > 30
    assert drawn.mean() > 0.02
    diff = np.abs(before.astype(np.int16) - after.astype(np.int16)).mean()
    # A radius-zero slab moves ~100 levels. The real surface stays put.
    assert diff < 12.0


def _framebuffer_rgb(view) -> np.ndarray:
    image = view.grabFramebuffer()
    w, h = image.width(), image.height()
    ptr = image.bits()
    ptr.setsize(w * h * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape(h, w, 4)
    return np.array(arr[:, :, :3])


def _bvh_level(view):
    import ctypes
    from OpenGL.GL import (
        GL_FLOAT, GL_RGBA, GL_TEXTURE0, GL_TEXTURE_2D,
        GL_TEXTURE_HEIGHT, GL_TEXTURE_WIDTH,
        glActiveTexture, glBindTexture, glGetTexImage,
        glGetTexLevelParameteriv,
    )
    view.makeCurrent()
    glActiveTexture(GL_TEXTURE0 + view.BVH_NODE_UNIT)
    glBindTexture(GL_TEXTURE_2D, view._bvh_tex)
    width = ctypes.c_int()
    height = ctypes.c_int()
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, width)
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, height)
    raw = glGetTexImage(GL_TEXTURE_2D, 0, GL_RGBA, GL_FLOAT)
    arr = np.frombuffer(raw, np.float32).reshape(height.value, width.value, 4)
    return arr


def _radius_channel_max(view) -> float:
    arr = _bvh_level(view)
    return float(arr[:, 0::3, 3].max())


def _zero_bvh_radii(view) -> None:
    from OpenGL.GL import (
        GL_FLOAT, GL_RGBA, GL_RGBA32F, GL_TEXTURE_2D, glTexImage2D,
    )
    arr = np.array(_bvh_level(view), copy=True)
    assert float(arr[:, 0::3, 3].max()) > 0.1
    arr[:, 0::3, 3] = 0.0
    glTexImage2D(
        GL_TEXTURE_2D, 0, GL_RGBA32F,
        arr.shape[1], arr.shape[0], 0,
        GL_RGBA, GL_FLOAT, arr)
