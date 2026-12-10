"""Tests for Sprint 12 Track 3 — Live Viewport LBVH Fast-Path Wiring.

Verifies:
- Bit-exact RGBA32F texel parity between ``build_and_pack_tlas_fast`` and
  ``pack_bvh_nodes`` (both 2-D and ``force_array=True`` tiled layouts)
- ``culled`` internal-node masking (leaving leaf ``part_idx`` intact)
- Graceful Tier-1 NumPy fallback when ``prefer_native=False`` or native ``.so``
  is absent, plus live_tlas fast-path wrapper parity
- Fresh-subprocess zero-OCC / zero-OpenGL import probe
- ``@pytest.mark.timing`` 100k-instance fast-TLAS build+pack timing test
  (0 findings in ``tests/test_timing_marker_audit.py``)
"""

from __future__ import annotations

import subprocess
import sys
import time

import numpy as np
import pytest

from kenforma.bvh import AABB, BVHNode, SUBTREE_CULLED
from kenforma.gpu._lbvh import SoABVH, build_and_pack_tlas_fast
from kenforma.gpu.bvh_texture import pack_bvh_nodes, unpack_node, upload_spec
from kenforma.gpu.live_tlas import build_and_pack_live_tlas_fast


def _soa_to_bvh_nodes(soa: SoABVH) -> list[BVHNode]:
    return [
        BVHNode(
            bbox=AABB(min=soa.mins[i].astype(np.float64), max=soa.maxs[i].astype(np.float64)),
            left=int(soa.left[i]),
            right=int(soa.right[i]),
            part_idx=int(soa.part_idx[i]),
        )
        for i in range(soa.n_nodes)
    ]


def _random_boxes(n: int, seed: int = 42) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    lo = rng.uniform(-50.0, 50.0, size=(n, 3)).astype(np.float32)
    hi = lo + rng.uniform(0.1, 2.0, size=(n, 3)).astype(np.float32)
    pidx = np.arange(n, dtype=np.int32)
    return lo, hi, pidx


def test_fast_tlas_import_requires_no_occ_or_opengl():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "OpenGL", "PyQt6"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.gpu._lbvh import build_and_pack_tlas_fast\n'
        'from kenforma.gpu.live_tlas import build_and_pack_live_tlas_fast\n'
        'assert callable(build_and_pack_tlas_fast)\n'
        'assert callable(build_and_pack_live_tlas_fast)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize('force_array', [False, True])
def test_build_and_pack_tlas_fast_bit_exact_with_pack_bvh_nodes(force_array):
    lo, hi, pidx = _random_boxes(64, seed=7)
    soa, texels, backend = build_and_pack_tlas_fast(
        lo, hi, pidx, prefer_native=False, force_array=force_array
    )
    assert backend == 'numpy'
    assert soa.n_instances == 64
    assert soa.n_nodes == 127

    # Bit-exact against pack_bvh_nodes(soa) and float32-exact against legacy BVHNode list
    assert np.array_equal(texels, pack_bvh_nodes(soa, force_array=force_array))
    ref_nodes = _soa_to_bvh_nodes(soa)
    ref_texels = pack_bvh_nodes(ref_nodes, force_array=force_array)

    assert texels.shape == ref_texels.shape
    assert texels.dtype == np.float32
    assert np.allclose(texels, ref_texels, atol=1e-6, rtol=1e-6)

    spec = upload_spec(texels)
    assert spec['target'] == ('2d_array' if force_array else '2d')

    # live_tlas wrapper produces bit-exact output
    soa2, texels2, backend2 = build_and_pack_live_tlas_fast(
        lo, hi, pidx, prefer_native=False, force_array=force_array
    )
    assert backend2 == 'numpy'
    assert soa2.n_nodes == soa.n_nodes
    assert np.array_equal(texels2, texels)


def test_build_and_pack_tlas_fast_culled_masking_and_fallback(tmp_path):
    lo, hi, pidx = _random_boxes(32, seed=19)
    n_nodes = 2 * 32 - 1
    culled = np.zeros(n_nodes, dtype=np.bool_)
    # Mark an internal node (index 0) and a leaf node (index n_nodes - 1) as culled
    culled[0] = True
    culled[-1] = True

    missing_so = tmp_path / 'does_not_exist.so'
    soa, texels, backend = build_and_pack_tlas_fast(
        lo, hi, pidx, culled=culled, prefer_native=True, so_path=missing_so
    )
    assert backend == 'numpy'

    assert np.array_equal(texels, pack_bvh_nodes(soa, culled=culled))
    ref_texels = pack_bvh_nodes(_soa_to_bvh_nodes(soa), culled=culled)
    assert np.allclose(texels, ref_texels, atol=1e-6, rtol=1e-6)

    # Internal node 0 must carry SUBTREE_CULLED; leaf node must keep its part_idx >= 0
    root = unpack_node(texels, 0)
    leaf = unpack_node(texels, n_nodes - 1)
    assert root['part_idx'] == SUBTREE_CULLED
    assert leaf['part_idx'] >= 0


def test_build_and_pack_tlas_fast_empty_and_single():
    empty_lo = np.empty((0, 3), dtype=np.float32)
    empty_hi = np.empty((0, 3), dtype=np.float32)
    soa0, tex0, b0 = build_and_pack_tlas_fast(empty_lo, empty_hi, prefer_native=False)
    assert soa0.n_nodes == 0 and b0 == 'numpy' and tex0.shape[0] == 1

    one_lo = np.array([[1.0, 2.0, 3.0]], dtype=np.float32)
    one_hi = np.array([[4.0, 5.0, 6.0]], dtype=np.float32)
    soa1, tex1, _ = build_and_pack_tlas_fast(one_lo, one_hi, np.array([7], dtype=np.int32), prefer_native=False)
    assert soa1.n_nodes == 1
    assert unpack_node(tex1, 0)['part_idx'] == 7


@pytest.mark.timing
def test_100k_instance_fast_tlas_timing():
    lo, hi, pidx = _random_boxes(100_000, seed=101)
    t0 = time.perf_counter()
    soa, texels, backend = build_and_pack_tlas_fast(lo, hi, pidx, prefer_native=True)
    elapsed = time.perf_counter() - t0

    assert soa.n_instances == 100_000
    assert soa.n_nodes == 199_999
    assert backend in ('native', 'numpy')
    assert texels.dtype == np.float32
    assert upload_spec(texels)['target'] == '2d'
    # 100k instances should build + pack well under 2.0s even on pure-NumPy Tier 1
    assert elapsed < 2.0, f'100k fast TLAS took {elapsed:.3f}s (backend={backend})'
