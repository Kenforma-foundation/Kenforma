"""
tests/test_gpu_lbvh_pack.py
===========================
Parity, topological invariant, and 100k / 1M performance tests for the
two-tier LBVH builder and zero-loop RGBA32F texel packer
(``kenforma.gpu._lbvh`` + ``kenforma.gpu.bvh_texture.pack_bvh_nodes``).
"""

from __future__ import annotations

from pathlib import Path
import time

import numpy as np
import pytest

from kenforma.bvh import AABB, BVHNode, SUBTREE_CULLED
from kenforma.gpu._lbvh import (
    SoABVH,
    build_lbvh,
    build_lbvh_native,
    build_lbvh_numpy,
    build_native,
    load_native,
    morton_codes_30bit,
    pack_bvh_soa,
)
from kenforma.gpu.bvh_texture import (
    MAX_NODES,
    pack_bvh_nodes,
    unpack_node,
)


def _soa_to_bvh_nodes(soa: SoABVH) -> list[BVHNode]:
    return [
        BVHNode(
            bbox=AABB(soa.mins[i].astype(np.float64), soa.maxs[i].astype(np.float64)),
            left=int(soa.left[i]),
            right=int(soa.right[i]),
            part_idx=int(soa.part_idx[i]),
        )
        for i in range(soa.n_nodes)
    ]


def _assert_bvh_invariants(soa: SoABVH, inst_mins: np.ndarray, inst_maxs: np.ndarray) -> None:
    n = int(inst_mins.shape[0])
    assert soa.n_instances == n
    if n == 0:
        assert soa.n_nodes == 0
        return
    assert soa.n_nodes == 2 * n - 1

    # Reachability from root 0, no cycles, exact leaf set
    visited = np.zeros(soa.n_nodes, dtype=np.bool_)
    leaves_seen: list[int] = []
    stack = [0]
    while stack:
        u = stack.pop()
        assert 0 <= u < soa.n_nodes
        assert not visited[u], f'cycle or duplicate parent at node {u}'
        visited[u] = True
        lc, rc = int(soa.left[u]), int(soa.right[u])
        if lc < 0 and rc < 0:
            pidx = int(soa.part_idx[u])
            assert pidx >= 0
            leaves_seen.append(pidx)
            assert np.allclose(soa.mins[u], inst_mins[pidx], atol=1e-6)
            assert np.allclose(soa.maxs[u], inst_maxs[pidx], atol=1e-6)
        else:
            assert int(soa.part_idx[u]) == -1
            assert np.all(soa.mins[u] <= soa.mins[lc] + 1e-6)
            assert np.all(soa.mins[u] <= soa.mins[rc] + 1e-6)
            assert np.all(soa.maxs[u] >= soa.maxs[lc] - 1e-6)
            assert np.all(soa.maxs[u] >= soa.maxs[rc] - 1e-6)
            stack.append(lc)
            stack.append(rc)

    assert bool(np.all(visited)), 'unreachable nodes in BVH'
    assert sorted(leaves_seen) == list(range(n))


def _query_point_overlap(soa: SoABVH, point: np.ndarray) -> set[int]:
    if soa.n_nodes == 0:
        return set()
    hits: set[int] = set()
    stack = [0]
    while stack:
        u = stack.pop()
        if np.any(point < soa.mins[u]) or np.any(point > soa.maxs[u]):
            continue
        lc, rc = int(soa.left[u]), int(soa.right[u])
        if lc < 0 and rc < 0:
            hits.add(int(soa.part_idx[u]))
        else:
            stack.append(lc)
            stack.append(rc)
    return hits


@pytest.fixture(scope='module')
def native_so(tmp_path_factory) -> Path:
    out_dir = tmp_path_factory.mktemp('kf_lbvh_native')
    return build_native(out_dir / 'libkf_lbvh.so', force=True)


class TestPackBitExactParity:
    """Bit-exact parity between Tier 1 NumPy, Tier 2 C++, and legacy pack_bvh_nodes."""

    @pytest.mark.parametrize('force_array', [False, True])
    def test_2d_and_array_parity_with_culled_mask(self, native_so, force_array):
        rng = np.random.default_rng(123)
        n = 513  # spans multiple rows (> NODES_PER_ROW=256)
        centers = rng.uniform(-10.0, 10.0, size=(n, 3)).astype(np.float32)
        half = rng.uniform(0.05, 0.5, size=(n, 3)).astype(np.float32)
        soa = build_lbvh_numpy(centers - half, centers + half)
        nodes = _soa_to_bvh_nodes(soa)

        # Mark every 3rd node culled — includes both interior nodes and leaves
        culled = np.zeros(soa.n_nodes, dtype=np.bool_)
        culled[::3] = True

        tex_legacy = pack_bvh_nodes(nodes, culled=culled, force_array=force_array)
        tex_np = pack_bvh_soa(soa, culled=culled, force_array=force_array, use_native=False)
        tex_cpp = pack_bvh_soa(
            soa, culled=culled, force_array=force_array,
            use_native=True, so_path=native_so,
        )
        tex_dispatch = pack_bvh_nodes(soa, culled=culled, force_array=force_array)

        assert tex_np.shape == tex_legacy.shape
        assert tex_cpp.shape == tex_legacy.shape
        assert tex_dispatch.shape == tex_legacy.shape
        assert np.allclose(tex_np, tex_legacy, atol=1e-6, rtol=1e-6)
        assert np.array_equal(tex_cpp, tex_np)
        assert np.array_equal(tex_dispatch, tex_cpp)

        # Verify unpack_node round-trip and leaf cull protection
        for i in (0, 3, 6, n - 1, n, soa.n_nodes - 1):
            u_leg = unpack_node(tex_legacy, i)
            u_np = unpack_node(tex_np, i)
            assert u_np['part_idx'] == u_leg['part_idx']
            assert u_np['left'] == u_leg['left']
            assert u_np['right'] == u_leg['right']
            if soa.part_idx[i] >= 0:
                assert u_np['part_idx'] != SUBTREE_CULLED
                assert u_np['part_idx'] == int(soa.part_idx[i])
            elif culled[i]:
                assert u_np['part_idx'] == SUBTREE_CULLED

    def test_multi_tile_sampler2darray_layout_parity(self, native_so):
        # Exceed MAX_NODES (262,144) to exercise multi-layer sampler2DArray layout
        n = (MAX_NODES // 2) + 500  # M = 263,143 -> 2 tiles
        rng = np.random.default_rng(9)
        c = rng.uniform(-20.0, 20.0, size=(n, 3)).astype(np.float32)
        h = np.full((n, 3), 0.1, dtype=np.float32)
        soa = build_lbvh_native(c - h, c + h, so_path=native_so)
        tex_np = pack_bvh_soa(soa, use_native=False)
        tex_cpp = pack_bvh_soa(soa, use_native=True, so_path=native_so)
        assert tex_np.ndim == 4 and tex_np.shape[0] == 2
        assert np.array_equal(tex_cpp, tex_np)
        # Spot-check node across tile boundary
        u_tile0 = unpack_node(tex_cpp, MAX_NODES - 1)
        u_tile1 = unpack_node(tex_cpp, MAX_NODES)
        assert u_tile0['part_idx'] == int(soa.part_idx[MAX_NODES - 1])
        assert u_tile1['part_idx'] == int(soa.part_idx[MAX_NODES])


class TestLBVHInvariantsAndFallback:
    """Topological invariants, duplicate centroids, traversal parity, fallback."""

    @pytest.mark.parametrize('n', [0, 1, 2, 7, 257])
    def test_invariants_both_tiers(self, native_so, n):
        rng = np.random.default_rng(100 + n)
        c = rng.uniform(-5.0, 5.0, size=(n, 3)).astype(np.float32)
        h = rng.uniform(0.05, 0.3, size=(n, 3)).astype(np.float32)
        mins, maxs = c - h, c + h

        soa_np = build_lbvh_numpy(mins, maxs)
        soa_cpp = build_lbvh_native(mins, maxs, so_path=native_so)
        _assert_bvh_invariants(soa_np, mins, maxs)
        _assert_bvh_invariants(soa_cpp, mins, maxs)

        if n > 0:
            for q in rng.uniform(-5.5, 5.5, size=(10, 3)).astype(np.float32):
                brute = set(np.nonzero(
                    np.all(q >= mins, axis=1) & np.all(q <= maxs, axis=1)
                )[0].tolist())
                assert _query_point_overlap(soa_np, q) == brute
                assert _query_point_overlap(soa_cpp, q) == brute

    def test_duplicate_coincident_centroids_do_not_degenerate(self, native_so):
        # All 64 instances share identical centroids — tests 64-bit LCP tie-breaking
        mins = np.zeros((64, 3), dtype=np.float32)
        maxs = np.ones((64, 3), dtype=np.float32)
        assert morton_codes_30bit(0.5 * (mins + maxs)).shape == (64,)
        _assert_bvh_invariants(build_lbvh_numpy(mins, maxs), mins, maxs)
        _assert_bvh_invariants(build_lbvh_native(mins, maxs, so_path=native_so), mins, maxs)

    def test_missing_native_so_falls_back_cleanly_to_numpy(self, tmp_path):
        missing = tmp_path / 'does_not_exist.so'
        assert load_native(missing) is None
        mins = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]], dtype=np.float32)
        maxs = mins + np.float32(0.5)
        soa = build_lbvh_native(mins, maxs, so_path=missing)
        _assert_bvh_invariants(soa, mins, maxs)
        tex = pack_bvh_soa(soa, use_native=True, so_path=missing)
        assert tex.ndim == 3


class TestLBVHBenchmarks:
    """100k and 1M instance build + pack performance benchmarks."""

    @pytest.mark.timing
    def test_100k_and_1m_build_and_pack_speed(self, native_so):
        rng = np.random.default_rng(7)
        for n, cpp_budget_ms, np_pack_budget_ms in (
            (100_000, 100.0, 150.0),
            (1_000_000, 250.0, 400.0),
        ):
            c = rng.uniform(-50.0, 50.0, size=(n, 3)).astype(np.float32)
            h = rng.uniform(0.02, 0.2, size=(n, 3)).astype(np.float32)
            mins, maxs = c - h, c + h

            t0 = time.perf_counter()
            soa_cpp = build_lbvh_native(mins, maxs, so_path=native_so)
            tex_cpp = pack_bvh_soa(soa_cpp, use_native=True, so_path=native_so)
            cpp_total_ms = (time.perf_counter() - t0) * 1000.0

            t1 = time.perf_counter()
            tex_np = pack_bvh_soa(soa_cpp, use_native=False)
            np_pack_ms = (time.perf_counter() - t1) * 1000.0

            assert np.array_equal(tex_cpp, tex_np)
            assert np.allclose(soa_cpp.mins[0], mins.min(axis=0), atol=1e-5)
            assert np.allclose(soa_cpp.maxs[0], maxs.max(axis=0), atol=1e-5)
            assert cpp_total_ms < cpp_budget_ms, (
                f'N={n}: Tier 2 C++ build+pack {cpp_total_ms:.1f} ms >= {cpp_budget_ms} ms'
            )
            assert np_pack_ms < np_pack_budget_ms, (
                f'N={n}: Tier 1 NumPy pack {np_pack_ms:.1f} ms >= {np_pack_budget_ms} ms'
            )
