"""Wave 45 P0 tests: Assembly GLSL SDF line-cap auto-route, wheel LOD/anchor cache, and Linux Wayland fallback."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.part import Part
from kenforma.ui import configure_linux_wayland_fallback
from kenforma.units import UnitSystem, mm

QtCore = pytest.importorskip('PyQt6.QtCore')
Qt = QtCore.Qt

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl import viewport as vp_mod
from kenforma.ui.gl.viewport import (
    KenformaGLViewport,
    MAX_ASSEMBLY_SDF_GLSL_LINES,
    _EMPTY_ASSEMBLY_SDF_GLSL,
    max_assembly_sdf_glsl_lines,
)


def _make_two_box_assembly(tmp_path) -> Assembly:
    box_src = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.part import Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='box', units=UnitSystem('mm', 'degree'))\n"
        "@part.sketch(part.XY_plane)\n"
        "def prof(sk):\n"
        "    sk.polyline([(0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm), "
        "(10.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm)], name='rect')\n"
        "    return sk\n"
        "part.extrude(prof, depth=10.0 * mm, name='Box')\n"
    )
    (tmp_path / 'box.kenforma').write_text(box_src, encoding='utf-8')
    units = UnitSystem('mm', 'degree')
    asm = Assembly(name='two_box', units=units, base_path=tmp_path)
    asm.insert('box.kenforma', name='box_a')
    b = asm.insert('box.kenforma', name='box_b')
    b.translate(20.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm


def _make_stub_load_host(giant_glsl: str):
    vp = SimpleNamespace()
    vp._camera = OrbitCamera()
    vp._would_refit = lambda _asm: False
    vp._first_paint_lod_wanted = lambda _asm: False
    vp._show_undrawn_notice = lambda rows: setattr(vp, 'shown_undrawn', list(rows))
    vp.note_tlas_changed = lambda: None
    vp._rebuild_shader = lambda: setattr(vp, 'rebuilt_glsl', vp._sdf_glsl)
    vp._fit_to_bbox = lambda *_a, **_k: True
    vp.update = lambda: None
    vp._refresh_overlay = lambda: None
    vp._sync_camera_bounds = lambda *_a, **_k: None
    vp._compiler = SimpleNamespace(
        update_assembly=lambda _asm, **_k: giant_glsl,
        last_undrawn=[],
        last_compile_stats=None,
        last_bvh_nodes=[(0.0,) * 6],
        last_instance_transforms=[np.eye(4, dtype=np.float32)],
        last_part_bounds={},
    )
    vp._context_ready = True
    vp._gl_ready = True
    vp._initialized = False
    vp._overlay = None
    vp._sdf_glsl = ''
    vp.shown_undrawn = []
    vp.rebuilt_glsl = None
    return vp


def _fake_occ_meshes(asm: Assembly) -> ImportedMeshSet:
    pos = np.array([[0.0, 0.0, 0.0], [0.01, 0.0, 0.0], [0.0, 0.01, 0.0]], dtype=np.float32)
    nrm = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.int32)
    return ImportedMeshSet([
        TessellationMesh(feature_name=f'{inst.name}.box', positions=pos, normals=nrm, indices=idx)
        for inst in asm.instances
    ])


def test_sdf_line_cap_routes_large_assembly_to_occ_meshes_and_skips_giant_shader(
    tmp_path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    asm = _make_two_box_assembly(tmp_path)
    giant_glsl = '\n'.join(f'// line {i}' for i in range(150)) + '\nfloat sdf_scene(vec3 p) { return 1.0; }\n'
    fake_meshes = _fake_occ_meshes(asm)

    def _fake_collect(_asm, undrawn=()):
        if any(r[1] == 'loft' for r in undrawn):
            return fake_meshes, []
        return ImportedMeshSet(), list(undrawn)

    monkeypatch.setenv('KENFORMA_MAX_SDF_GLSL_LINES', '100')
    monkeypatch.setattr(vp_mod, '_occ_mesh_routing_available', lambda: True)
    monkeypatch.setattr(
        'kenforma.ui.gl.imported_mesh.collect_assembly_imported_meshes',
        _fake_collect,
    )

    assert max_assembly_sdf_glsl_lines() == 100
    vp = _make_stub_load_host(giant_glsl)
    KenformaGLViewport.load_assembly(vp, asm, keep_camera=True)

    assert vp._sdf_glsl == _EMPTY_ASSEMBLY_SDF_GLSL
    assert vp._assembly_occ_mesh_routed is True
    assert vp._bvh_nodes_pending is None
    assert vp._transforms_pending is None
    assert vp._imported_meshes is fake_meshes
    assert vp.shown_undrawn == []

    # Wave 47 P0 regression: orbit / pan / zoom / LOD relink must NOT rebuild
    # the giant SDF shader when the assembly is routed to OCC meshes!
    rebuild_calls = {'n': 0}
    vp._rebuild_shader = lambda: rebuild_calls.__setitem__('n', rebuild_calls['n'] + 1)
    vp.isValid = lambda: True
    vp._camera.orbit(10.0, 5.0)
    vp._camera.pan(2.0, -1.0)
    vp._camera.zoom(1.0)
    assert KenformaGLViewport.begin_interactive_lod(vp, relink=True) is False
    KenformaGLViewport._relink_lod_shader(vp)
    assert rebuild_calls['n'] == 0
    assert vp._sdf_glsl == _EMPTY_ASSEMBLY_SDF_GLSL


def test_sdf_line_cap_zero_disables_routing_and_small_assembly_stays_on_sdf(
    tmp_path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    asm = _make_two_box_assembly(tmp_path)
    giant_glsl = '\n'.join(f'// line {i}' for i in range(150)) + '\nfloat sdf_scene(vec3 p) { return 1.0; }\n'
    small_glsl = 'float sdf_scene(vec3 p) { return 1.0; }\n'

    monkeypatch.setattr(vp_mod, '_occ_mesh_routing_available', lambda: True)
    monkeypatch.setattr(
        'kenforma.ui.gl.imported_mesh.collect_assembly_imported_meshes',
        lambda _asm, undrawn=(): (ImportedMeshSet(), list(undrawn)),
    )

    # Cap == 0 disables routing completely.
    monkeypatch.setenv('KENFORMA_MAX_SDF_GLSL_LINES', '0')
    assert max_assembly_sdf_glsl_lines() == 0
    vp_off = _make_stub_load_host(giant_glsl)
    KenformaGLViewport.load_assembly(vp_off, asm, keep_camera=True)
    assert vp_off._sdf_glsl == giant_glsl

    # Default cap (1200) keeps small assemblies on the SDF raymarcher, and
    # _EMPTY_ASSEMBLY_SDF_GLSL defines both sdf_scene and sdf_instance_id.
    monkeypatch.delenv('KENFORMA_MAX_SDF_GLSL_LINES', raising=False)
    assert max_assembly_sdf_glsl_lines() == MAX_ASSEMBLY_SDF_GLSL_LINES == 1200
    assert 'int sdf_instance_id(vec3 p)' in _EMPTY_ASSEMBLY_SDF_GLSL
    assert 'float sdf_scene(vec3 p)' in _EMPTY_ASSEMBLY_SDF_GLSL
    vp_small = _make_stub_load_host(small_glsl)
    KenformaGLViewport.load_assembly(vp_small, asm, keep_camera=True)
    assert vp_small._sdf_glsl == small_glsl


class _FakeDelta:
    def __init__(self, x: int, y: int) -> None:
        self._x, self._y = int(x), int(y)

    def x(self) -> int:
        return self._x

    def y(self) -> int:
        return self._y


class _FakeWheelEvent:
    def __init__(self, dx: int, dy: int, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        self._angle = _FakeDelta(dx, dy)
        self._pixel = _FakeDelta(0, 0)
        self._mods = modifiers

    def angleDelta(self):
        return self._angle

    def pixelDelta(self):
        return self._pixel

    def modifiers(self):
        return self._mods


def test_wheel_burst_caches_cursor_anchor_and_settles_lod() -> None:
    vp = KenformaGLViewport.__new__(KenformaGLViewport)
    vp._camera = OrbitCamera()
    vp._dense_paint_interacting = False
    vp._assembly_materials = []
    vp._camera_drag = None
    vp._mouse_btn = None
    vp._overlay = None
    vp.updates = 0
    vp.update = lambda: setattr(vp, 'updates', vp.updates + 1)
    vp._refresh_overlay = lambda: None
    vp._log_wheel_pose = lambda _dy: None

    anchor_calls = {'n': 0}

    def _fake_anchor(_e):
        anchor_calls['n'] += 1
        return (np.array([0.0, 0.0, 0.0]), 1.5)

    vp._wheel_cursor_anchor = _fake_anchor

    timer_starts: list[int] = []
    vp._wheel_settle_timer = SimpleNamespace(start=lambda ms: timer_starts.append(int(ms)))

    # 5 rapid zoom-in ticks: cursor anchor raymarch runs ONCE, timer restarts 5 times!
    for _ in range(5):
        KenformaGLViewport.wheelEvent(vp, _FakeWheelEvent(dx=0, dy=120))

    assert anchor_calls['n'] == 1
    assert len(timer_starts) == 5
    assert all(ms == 150 for ms in timer_starts)
    assert vp._wheel_anchor_cache is not None

    # Settle callback clears burst anchor cache and ends interactive LOD.
    KenformaGLViewport._on_wheel_settled(vp)
    assert vp._wheel_anchor_cache is None

    # Next burst re-queries cursor anchor cleanly.
    KenformaGLViewport.wheelEvent(vp, _FakeWheelEvent(dx=0, dy=120))
    assert anchor_calls['n'] == 2


def test_linux_wayland_xcb_fallback_helper() -> None:
    # Linux + WAYLAND_DISPLAY + DISPLAY + no QT_QPA_PLATFORM -> sets xcb.
    env1 = {'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0'}
    assert configure_linux_wayland_fallback(env1, platform='linux') == 'xcb'
    assert env1['QT_QPA_PLATFORM'] == 'xcb'

    # Respects explicit QT_QPA_PLATFORM (offscreen / wayland).
    env2 = {'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0', 'QT_QPA_PLATFORM': 'offscreen'}
    assert configure_linux_wayland_fallback(env2, platform='linux') is None
    assert env2['QT_QPA_PLATFORM'] == 'offscreen'

    env3 = {'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0', 'QT_QPA_PLATFORM': 'wayland'}
    assert configure_linux_wayland_fallback(env3, platform='linux') is None
    assert env3['QT_QPA_PLATFORM'] == 'wayland'

    # Non-Linux or missing DISPLAY -> no-op.
    env4 = {'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0'}
    assert configure_linux_wayland_fallback(env4, platform='win32') is None
    assert 'QT_QPA_PLATFORM' not in env4

    env5 = {'WAYLAND_DISPLAY': 'wayland-0'}
    assert configure_linux_wayland_fallback(env5, platform='linux') is None
    assert 'QT_QPA_PLATFORM' not in env5
