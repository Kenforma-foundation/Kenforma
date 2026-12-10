"""Tests for Contiguous SoA Mesh Memory Arena with Free-List Coalescing."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.mesh_memory_arena import MeshMemoryArena


def _dummy_mesh(n_verts: int, val: float):
    pos = np.full((n_verts, 3), val, dtype=np.float32)
    nrm = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (n_verts, 1))
    idx = np.arange(n_verts, dtype=np.uint32)
    return pos, nrm, idx


def test_arena_allocate_zero_copy_views_and_coalescing() -> None:
    arena = MeshMemoryArena(vertex_capacity=100, index_capacity=200)
    a1 = arena.allocate(*_dummy_mesh(20, 1.0))
    a2 = arena.allocate(*_dummy_mesh(30, 2.0))
    a3 = arena.allocate(*_dummy_mesh(20, 3.0))

    v2 = arena.get_views(a2.alloc_id)
    assert np.shares_memory(v2.positions, arena._positions)
    assert np.shares_memory(v2.indices, arena._indices)
    assert np.allclose(v2.positions, 2.0)

    # Free a1 and a2 -> their adjacent free blocks [0,20) and [20,50) must coalesce into [0,50)
    arena.free(a1.alloc_id)
    arena.free(a2.alloc_id)
    st = arena.stats()
    assert st.vertex_used == 20
    assert st.vertex_free_blocks == 2  # [0, 50) and [70, 100)

    # Re-allocating 45 vertices fits inside the coalesced [0, 50) hole!
    a4 = arena.allocate(*_dummy_mesh(45, 4.0))
    assert a4.vertex_offset == 0
    assert arena.get_views(a4.alloc_id).positions[0, 0] == pytest.approx(4.0)

    # Free a3, compact, and verify zero fragmentation
    arena.free(a3.alloc_id)
    arena.compact()
    assert arena.stats().vertex_fragmentation == pytest.approx(0.0)


def test_arena_compaction_preserves_data_and_overflow_raises() -> None:
    arena = MeshMemoryArena(vertex_capacity=50, index_capacity=50)
    a1 = arena.allocate(*_dummy_mesh(15, 1.0))
    a2 = arena.allocate(*_dummy_mesh(15, 2.0))
    a3 = arena.allocate(*_dummy_mesh(15, 3.0))
    arena.free(a2.alloc_id)

    # Without compaction, 20 vertices cannot fit in two separate holes (15 + 5)
    with pytest.raises(MemoryError):
        arena.allocate(*_dummy_mesh(20, 9.0))

    updated = arena.compact()
    assert updated[a1.alloc_id].vertex_offset == 0
    assert updated[a3.alloc_id].vertex_offset == 15
    assert np.allclose(arena.get_views(a3.alloc_id).positions, 3.0)

    # Now 20 vertices fit cleanly
    a4 = arena.allocate(*_dummy_mesh(20, 9.0))
    assert a4.vertex_offset == 30
