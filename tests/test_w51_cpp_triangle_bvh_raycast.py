"""Wave 51 PR 1/3 tests: C++20/OpenMP flat SAH Triangle-BVH raycast & vertex snap engine."""

from __future__ import annotations

import math
from pathlib import Path
import re
import shutil

import numpy as np
import pytest

from kenforma._native.raycast_bridge import (
    DISABLE_NATIVE_ENV,
    NATIVE_LIB_ENV,
    TriangleBVH,
    is_raycast_native_available,
    raycast_native_info,
    reset_raycast_native_cache,
)
from kenforma.ui.gl._ray_aabb_pick import pick_instanced_mesh_triangle
from scripts.build_native import build_native_library

REPO_ROOT = Path(__file__).resolve().parent.parent
RAYCAST_CPP_SRC = REPO_ROOT / 'kenforma' / '_native' / 'src' / 'mesh_raycast.cpp'


@pytest.fixture(scope='module')
def compiled_native_lib(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not (shutil.which('g++') or shutil.which('clang++') or shutil.which('cl')):
        pytest.skip('No C++20 compiler available on PATH')
    out_dir = tmp_path_factory.mktemp('w51_mesh_raycast')
    return build_native_library(out_dir=out_dir)


def _make_grid_mesh(nx: int, ny: int, *, dtype=np.float32) -> tuple[np.ndarray, np.ndarray]:
    xs = np.linspace(-1.0, 1.0, nx + 1, dtype=np.float64)
    ys = np.linspace(-1.0, 1.0, ny + 1, dtype=np.float64)
    gx, gy = np.meshgrid(xs, ys, indexing='ij')
    gz = 0.1 * np.sin(gx * math.pi) * np.cos(gy * math.pi)
    verts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=1).astype(dtype)

    ii, jj = np.meshgrid(np.arange(nx, dtype=np.int32), np.arange(ny, dtype=np.int32), indexing='ij')
    v00 = (ii * (ny + 1) + jj).ravel()
    v10 = ((ii + 1) * (ny + 1) + jj).ravel()
    v01 = (ii * (ny + 1) + (jj + 1)).ravel()
    v11 = ((ii + 1) * (ny + 1) + (jj + 1)).ravel()
    t1 = np.stack([v00, v10, v11], axis=1)
    t2 = np.stack([v00, v11, v01], axis=1)
    tris = np.vstack([t1, t2]).astype(np.int32)
    return verts, tris


def _make_unit_quad(*, dtype=np.float64) -> tuple[np.ndarray, np.ndarray]:
    verts = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
        ],
        dtype=dtype,
    )
    tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
    return verts, tris


def test_mesh_raycast_openmp_loops_use_msvc_int() -> None:
    text = RAYCAST_CPP_SRC.read_text(encoding='utf-8')
    omp_loops = re.findall(r'#pragma\s+omp\s+parallel\s+for[^\n]*\n\s*for\s*\(([^;]+);', text)
    assert len(omp_loops) >= 2
    for init_clause in omp_loops:
        assert init_clause.strip().startswith('int '), (
            f'MSVC OpenMP 2.0 requires signed int loop variable, got: {init_clause!r}'
        )


def test_raycast_native_info_and_disable_env(
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_raycast_native_cache()
    try:
        assert is_raycast_native_available() is True
        info = raycast_native_info()
        assert info is not None
        assert info['max_threads'] >= 1

        verts, tris = _make_unit_quad()
        with TriangleBVH(verts, tris) as bvh:
            assert bvh.using_native is True
            st = bvh.stats()
            assert st['native'] is True
            assert st['n_tris'] == 2
            assert st['n_nodes'] >= 1

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_raycast_native_cache()
        assert is_raycast_native_available() is False
        with TriangleBVH(verts, tris) as bvh_fb:
            assert bvh_fb.using_native is False
            assert bvh_fb.stats()['native'] is False
    finally:
        reset_raycast_native_cache()


@pytest.mark.parametrize('dtype', [np.float32, np.float64])
def test_single_and_batch_raycast_parity_vs_numpy(
    dtype,
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verts, tris = _make_grid_mesh(12, 12, dtype=dtype)
    rng = np.random.default_rng(42)
    n_rays = 96
    origins = np.column_stack([
        rng.uniform(-1.3, 1.3, size=n_rays),
        rng.uniform(-1.3, 1.3, size=n_rays),
        np.full(n_rays, 2.5),
    ])
    dirs = np.tile(np.array([0.0, 0.0, -1.0], dtype=np.float64), (n_rays, 1))

    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_raycast_native_cache()
    try:
        with TriangleBVH(verts, tris) as bvh_nat:
            assert bvh_nat.using_native is True
            res_nat = bvh_nat.raycast_batch(origins, dirs)
            single_nat = bvh_nat.raycast(origins[0], dirs[0])

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_raycast_native_cache()
        with TriangleBVH(verts, tris) as bvh_np:
            assert bvh_np.using_native is False
            res_np = bvh_np.raycast_batch(origins, dirs)
            single_np = bvh_np.raycast(origins[0], dirs[0])

        np.testing.assert_array_equal(res_nat['hit'], res_np['hit'])
        hit_mask = res_nat['hit']
        assert int(np.count_nonzero(hit_mask)) > 0
        assert int(np.count_nonzero(~hit_mask)) > 0

        np.testing.assert_array_equal(res_nat['tri_idx'][hit_mask], res_np['tri_idx'][hit_mask])
        np.testing.assert_allclose(res_nat['t'][hit_mask], res_np['t'][hit_mask], atol=1e-9)
        np.testing.assert_allclose(res_nat['u'][hit_mask], res_np['u'][hit_mask], atol=1e-9)
        np.testing.assert_allclose(res_nat['v'][hit_mask], res_np['v'][hit_mask], atol=1e-9)
        np.testing.assert_allclose(res_nat['point'][hit_mask], res_np['point'][hit_mask], atol=1e-9)
        np.testing.assert_allclose(res_nat['normal'][hit_mask], res_np['normal'][hit_mask], atol=1e-9)
        np.testing.assert_array_equal(
            res_nat['nearest_vertex_idx'][hit_mask],
            res_np['nearest_vertex_idx'][hit_mask],
        )
        np.testing.assert_allclose(
            res_nat['nearest_vertex_dist'][hit_mask],
            res_np['nearest_vertex_dist'][hit_mask],
            atol=1e-9,
        )

        assert single_nat.hit == single_np.hit
        if single_nat.hit:
            assert single_nat.tri_idx == single_np.tri_idx
            assert single_nat.t == pytest.approx(single_np.t, abs=1e-9)
    finally:
        reset_raycast_native_cache()


def test_barycentric_hit_point_normal_and_vertex_snap_exact(
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verts, tris = _make_unit_quad(dtype=np.float64)
    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_raycast_native_cache()
    try:
        with TriangleBVH(verts, tris) as bvh:
            # Hit near vertex 1 (1, 0, 0) inside triangle 0 = (0, 1, 2)
            hit = bvh.raycast(np.array([0.85, 0.10, 3.0]), np.array([0.0, 0.0, -1.0]))
            assert hit.hit is True
            assert hit.tri_idx == 0
            assert hit.t == pytest.approx(3.0, abs=1e-12)
            np.testing.assert_allclose(hit.point, [0.85, 0.10, 0.0], atol=1e-12)
            np.testing.assert_allclose(hit.normal, [0.0, 0.0, 1.0], atol=1e-12)
            # Reconstruct point from barycentrics: (1-u-v)*v0 + u*v1 + v*v2
            recon = (1.0 - hit.u - hit.v) * verts[0] + hit.u * verts[1] + hit.v * verts[2]
            np.testing.assert_allclose(recon, hit.point, atol=1e-12)
            assert hit.nearest_vertex_idx == 1
            assert hit.nearest_vertex_dist == pytest.approx(math.hypot(0.15, 0.10), abs=1e-12)

            miss = bvh.raycast(np.array([5.0, 5.0, 3.0]), np.array([0.0, 0.0, -1.0]))
            assert miss.hit is False
            assert miss.tri_idx == -1
            assert miss.nearest_vertex_idx == -1
    finally:
        reset_raycast_native_cache()


def test_multi_instance_4x4_pick_parity(
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verts, tris = _make_unit_quad(dtype=np.float64)
    # 3 instances stacked along Z; instance 1 is rotated 90 deg about X and shifted, instance 2 is closest to ray
    mats = np.repeat(np.eye(4, dtype=np.float64)[None, :, :], 3, axis=0)
    mats[0, :3, 3] = [0.0, 0.0, 0.0]
    mats[1, :3, 3] = [0.0, 0.0, 2.0]
    # Rotate instance 2 by 180 deg around X so world normal flips to -Z, placed at z=4.0
    mats[2, :3, :3] = np.diag([1.0, -1.0, -1.0])
    mats[2, :3, 3] = [0.0, 1.0, 4.0]

    ray_o = np.array([0.6, 0.4, 10.0], dtype=np.float64)
    ray_d = np.array([0.0, 0.0, -1.0], dtype=np.float64)

    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_raycast_native_cache()
    try:
        hit_nat = pick_instanced_mesh_triangle(ray_o, ray_d, verts, tris, mats)
        assert hit_nat.hit is True
        assert hit_nat.instance_idx == 2
        assert hit_nat.t == pytest.approx(6.0, abs=1e-12)
        np.testing.assert_allclose(hit_nat.point, [0.6, 0.4, 4.0], atol=1e-12)
        np.testing.assert_allclose(hit_nat.normal, [0.0, 0.0, -1.0], atol=1e-12)

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_raycast_native_cache()
        hit_np = pick_instanced_mesh_triangle(ray_o, ray_d, verts, tris, mats)
        assert hit_np.hit is True
        assert hit_np.instance_idx == hit_nat.instance_idx
        assert hit_np.tri_idx == hit_nat.tri_idx
        assert hit_np.t == pytest.approx(hit_nat.t, abs=1e-12)
        np.testing.assert_allclose(hit_np.point, hit_nat.point, atol=1e-12)
        np.testing.assert_allclose(hit_np.normal, hit_nat.normal, atol=1e-12)
        assert hit_np.nearest_vertex_idx == hit_nat.nearest_vertex_idx
        assert hit_np.nearest_vertex_dist == pytest.approx(hit_nat.nearest_vertex_dist, abs=1e-12)
    finally:
        reset_raycast_native_cache()


def test_empty_mesh_and_empty_instances_safe() -> None:
    empty_v = np.empty((0, 3), dtype=np.float32)
    empty_i = np.empty((0, 3), dtype=np.int32)
    with TriangleBVH(empty_v, empty_i) as bvh:
        hit = bvh.raycast(np.zeros(3), np.array([0.0, 0.0, -1.0]))
        assert hit.hit is False
        inst_hit = bvh.raycast_instances(
            np.zeros(3), np.array([0.0, 0.0, -1.0]), np.empty((0, 4, 4), dtype=np.float64),
        )
        assert inst_hit.hit is False
