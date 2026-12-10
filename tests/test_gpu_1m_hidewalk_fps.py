"""1M-fps proxy: compact TLAS swaps must not re-walk instances.

The Oct 1 card (100.7 ms / 9.9 fps on main 6b33fc50) paid a
full ``_product_hide_drawn`` walk whenever the compact live
TLAS list identity changed, even though visibility had not.
On this box that walk is ~170 ms at N=1e6 — enough to explain
the drop from the Sep 17 64.242 ms / 15.6 fps card.

Still-camera paints already returned before the walk when the
full hide gate matched. A 15° refill / first compact bind did
not. The walk is now keyed on the visibility stamp alone; a
source-list swap rebuilds the hidden tree from the cached
snapshot.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from kenforma.bvh import AABB, BVHBuilder
from kenforma.ui.gl.viewport import KenformaGLViewport

# Large enough that a Python hide walk is tens of milliseconds.
# 1e6 matches the 1m-fps synthetic; the same proto is reused so
# construction is O(1) and the loop is what we time.
_N = 1_000_000

# Generous CI bound: eight compact-source swaps after the first
# walk. The shipping loop is ~170 ms each on this box; the cached
# path is <0.1 ms. 40 ms leaves room for a noisy worker.
_SWAP_BUDGET_MS = 40.0


def _grid_ids(ids, pitch=3.0):
    return BVHBuilder().build(
        [(i, AABB(min=[i * pitch, 0.0, 0.0],
                  max=[i * pitch + 0.1, 0.1, 0.1]))
         for i in ids])


def _inst():
    return SimpleNamespace(
        part=object(), hidden=False, visible=True, transparency=1.0)


def _view(nodes, instances):
    return SimpleNamespace(
        _assembly_instances=instances,
        _bvh_nodes_pending=nodes,
        _hidden_tlas_nodes=None,
        _hidden_tlas_key=None,
        _hidden_source=None,
        _hidden_sync_gen=None,
        _hidden_vis_stamp=None,
        _hide_cache=None,
        _node_texture_builds=0,
        _bvh_uploaded='resident',
        _shader_builds=3,
        _orbit_fill_cache=None,
        _tlas_generation=0,
        _visibility_generation=0,
        _assembly=None,
    )


class TestHideWalkIsNotPerCompactSwap:
    def test_compact_source_swap_does_not_re_walk(self, monkeypatch):
        calls = {'n': 0}
        real = KenformaGLViewport._product_hide_drawn

        def counting(self):
            calls['n'] += 1
            return real(self)

        monkeypatch.setattr(
            KenformaGLViewport, '_product_hide_drawn', counting)

        proto = _inst()
        instances = [proto] * _N
        nodes_a = _grid_ids((0, 1))
        nodes_b = _grid_ids((0, 1, 2))
        view = _view(nodes_a, instances)
        compact = SimpleNamespace(used=True, nodes=nodes_a)
        view._orbit_fill_cache = SimpleNamespace(compact=compact)

        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1

        compact.nodes = nodes_b
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1

        compact.nodes = nodes_a
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1

    def test_a_visibility_bump_still_walks(self, monkeypatch):
        calls = {'n': 0}
        real = KenformaGLViewport._product_hide_drawn

        def counting(self):
            calls['n'] += 1
            return real(self)

        monkeypatch.setattr(
            KenformaGLViewport, '_product_hide_drawn', counting)

        instances = [_inst() for _ in range(8)]
        view = _view(_grid_ids(range(8)), instances)
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1
        instances[0].hidden = True
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert calls['n'] == 2

    @pytest.mark.timing
    def test_compact_swap_frame_prep_stays_under_budget(self):
        proto = _inst()
        instances = [proto] * _N
        nodes_a = _grid_ids((0, 1))
        nodes_b = _grid_ids((0, 1, 2))
        view = _view(nodes_a, instances)
        compact = SimpleNamespace(used=True, nodes=nodes_a)
        view._orbit_fill_cache = SimpleNamespace(compact=compact)

        KenformaGLViewport.sync_product_hide(view)
        swaps = (nodes_b, nodes_a, nodes_b, nodes_a,
                 nodes_b, nodes_a, nodes_b, nodes_a)
        t0 = time.perf_counter()
        for nodes in swaps:
            compact.nodes = nodes
            KenformaGLViewport.sync_product_hide(view)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < _SWAP_BUDGET_MS, (
            f'{elapsed_ms:.3f} ms for {len(swaps)} compact-source '
            f'syncs at N={_N} (budget {_SWAP_BUDGET_MS:.1f} ms). '
            f'A hide-walk per swap is the 1M-fps regression.')
