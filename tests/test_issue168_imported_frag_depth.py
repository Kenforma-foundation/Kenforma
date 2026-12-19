"""Tests for Issue #168: gl_FragDepth injection & depth parity for _imported_meshes."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.camera import OrbitCamera, screen_up
from kenforma.ui.gl.imported_mesh import look_at_mvp
from kenforma.ui.gl.loft_fallback import _MARCH_COUNTED, sdf_match_mvp
from kenforma.ui.viewcube import home_angles


def _glsl_frag_depth(cam: OrbitCamera, point_m: np.ndarray) -> float:
    """Exact Python mirror of ``loft_fallback._FRAG_DEPTH_BLOCK``."""
    eye = np.asarray(cam.position(), dtype=np.float64)
    target = np.asarray(cam.target, dtype=np.float64)
    ref_up = screen_up(cam) or (0.0, 0.0, 1.0)
    fwd, _right, _up = pole_safe_basis(eye, target, ref_up)
    view_dist = float(np.linalg.norm(target - eye))

    rel = np.asarray(point_m, dtype=np.float64) - eye
    t = float(np.linalg.norm(rel))
    assert t > 0.0
    rd = rel / t

    nd = max(0.001, view_dist * 0.05)
    fd = max(nd + 1.0, view_dist * 20.0)
    ez = t * max(float(np.dot(fwd, rd)), 1e-6)
    cz = ((fd + nd) * (-ez) + 2.0 * fd * nd) / (nd - fd)
    return float((cz / ez) * 0.5 + 0.5)


def _mvp_window_depth(mvp: np.ndarray, point_m: np.ndarray) -> float:
    clip = mvp.astype(np.float64) @ np.array(
        [float(point_m[0]), float(point_m[1]), float(point_m[2]), 1.0],
        dtype=np.float64,
    )
    assert clip[3] > 0.0
    return float((clip[2] / clip[3]) * 0.5 + 0.5)


def test_fallback_frag_injects_frag_depth_for_imported_meshes_only() -> None:
    """_fallback_frag must inject WRITE_FRAG_DEPTH when _imported_meshes is non-empty."""
    from kenforma.ui.gl.viewport import KenformaGLViewport

    base_src = f"#version 330 core\nvoid main() {{\n    {_MARCH_COUNTED}\n}}\n"
    tri = TessellationMesh(
        'Body', [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]], [[0, 0, 1]],
    )
    non_empty = ImportedMeshSet(meshes=[tri])
    empty = ImportedMeshSet()

    class _Host:
        _part_has_sketch_pictures = KenformaGLViewport._part_has_sketch_pictures

        def __init__(self, imported):
            self._loft_fallback_meshes = None
            self._imported_meshes = imported
            self._part_ref = None

    # 1. Non-empty _imported_meshes alone triggers gl_FragDepth injection
    injected = KenformaGLViewport._fallback_frag(_Host(non_empty), base_src)
    assert '#define WRITE_FRAG_DEPTH 1' in injected
    assert 'gl_FragDepth = 1.0;' in injected

    # 2. Empty or None _imported_meshes leaves shader untouched
    assert KenformaGLViewport._fallback_frag(_Host(empty), base_src) == base_src
    assert KenformaGLViewport._fallback_frag(_Host(None), base_src) == base_src

    # 3. Uninitialized __new__ stub does not raise SIP RuntimeError
    stub = KenformaGLViewport.__new__(KenformaGLViewport)
    assert KenformaGLViewport._fallback_frag(stub, base_src) == base_src


@pytest.mark.parametrize(
    'azimuth,elevation',
    [
        home_angles(),
        (0.0, 0.0),
        (137.5, 28.0),
    ],
)
@pytest.mark.parametrize('width,height', [(1280, 720), (692, 818)])
def test_frag_depth_block_matches_look_at_mvp_window_depth(
    azimuth: float,
    elevation: float,
    width: int,
    height: int,
) -> None:
    """SDF _FRAG_DEPTH_BLOCK depth matches look_at_mvp window depth (< 1e-5) at 1..40 m."""
    cam = OrbitCamera()
    cam.azimuth = float(azimuth)
    cam.elevation = float(elevation)
    cam.target = np.array([1.5, 0.0, 0.8], dtype=np.float64)
    cam.distance = 6.0  # near = 0.30 m, far = 120.0 m -> covers 1, 5, 15, 40 m

    eye = np.asarray(cam.position(), dtype=np.float64)
    fwd, right, up = pole_safe_basis(eye, cam.target, screen_up(cam) or (0.0, 0.0, 1.0))

    mvp_imp = look_at_mvp(cam, width, height)
    mvp_loft = sdf_match_mvp(cam, width, height)

    prev_z = 0.0
    for depth_m in (1.0, 5.0, 15.0, 40.0):
        # Test both on-axis and off-axis points at this depth along fwd
        for off_r, off_u in ((0.0, 0.0), (0.15 * depth_m, -0.10 * depth_m)):
            pt = eye + depth_m * fwd + off_r * right + off_u * up
            z_sdf = _glsl_frag_depth(cam, pt)
            z_imp = _mvp_window_depth(mvp_imp, pt)
            z_loft = _mvp_window_depth(mvp_loft, pt)

            assert abs(z_sdf - z_imp) < 1e-5, f'depth mismatch at {depth_m}m: {z_sdf} vs {z_imp}'
            assert abs(z_imp - z_loft) < 1e-6
            # Must strictly pass GL_LEQUAL against sky gl_FragDepth = 1.0
            assert 0.0 < z_imp < 1.0
        assert z_imp > prev_z
        prev_z = z_imp


def test_clash_subprocess_prepares_nested_subassembly_leaves(monkeypatch, tmp_path) -> None:
    """_prepare_document walks nested subassemblies via iter_world_leaves."""
    from kenforma.tools import clash_subprocess as cs

    leaf_a = SimpleNamespace(name='sub_a.part_1', part=object(), suppressed=False)
    leaf_b = SimpleNamespace(name='sub_b.part_2', part=object(), suppressed=False)
    sub_a = SimpleNamespace(suppressed=False, assembly=SimpleNamespace(instances=[leaf_a], subassemblies=[]))
    sub_b = SimpleNamespace(suppressed=False, assembly=SimpleNamespace(instances=[leaf_b], subassemblies=[]))
    master = SimpleNamespace(instances=[], subassemblies=[sub_a, sub_b])

    class _FakeRunner:
        def __init__(self, verbose: bool = False) -> None:
            pass

        def run(self, path, source=None):
            return SimpleNamespace(success=True, assembly=master, errors=[])

    import importlib
    import kenforma.runner as runner_mod

    clash_mod = importlib.import_module('kenforma.assembly.clash')
    written: list[str] = []
    monkeypatch.setattr(clash_mod, '_placed_solid', lambda inst, local: f'solid:{inst.name}')
    monkeypatch.setattr(cs, '_write_brep', lambda solid, out: (written.append(solid), out.write_text('ok', encoding='utf-8')))
    monkeypatch.setattr(runner_mod, 'KenformaRunner', _FakeRunner)

    shapes, kind = cs._write_placed_shapes('', tmp_path, str(tmp_path / 'master.kenasm'))
    assert kind == 'assembly'
    assert [s['name'] for s in shapes] == ['sub_a.part_1', 'sub_b.part_2']
    assert written == ['solid:sub_a.part_1', 'solid:sub_b.part_2']
