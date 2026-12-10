"""Contiguous SoA Mesh Memory Arena with Free-List Coalescing & Zero-Copy Views.

Pure-Python + NumPy GPU-buffer-ready Structure-of-Arrays (SoA) slab allocator
for vertex positions, vertex normals, and triangle indices:
- First-fit free-list sub-allocator with automatic adjacent-block coalescing.
- Zero-copy NumPy slice views directly backed by the arena slabs.
- Explicit compaction / defragmentation returning updated allocation handles.
- Utilization and fragmentation telemetry.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple
import numpy as np


@dataclass(frozen=True)
class ArenaAllocation:
    alloc_id: int
    vertex_offset: int
    vertex_count: int
    index_offset: int
    index_count: int


@dataclass(frozen=True)
class MeshArenaView:
    alloc_id: int
    positions: np.ndarray  # zero-copy view (V, 3) float32
    normals: np.ndarray    # zero-copy view (V, 3) float32
    indices: np.ndarray    # zero-copy view (I,) uint32


@dataclass(frozen=True)
class ArenaStats:
    vertex_capacity: int
    vertex_used: int
    index_capacity: int
    index_used: int
    active_allocations: int
    vertex_free_blocks: int
    index_free_blocks: int
    vertex_fragmentation: float


class _FreeList:
    """Sorted interval free-list with first-fit allocation & adjacent coalescing."""

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = int(capacity)
        self.used = 0
        self._blocks: List[Tuple[int, int]] = [(0, int(capacity))]  # (offset, length)

    @property
    def block_count(self) -> int:
        return len(self._blocks)

    @property
    def largest_free(self) -> int:
        return max((length for _, length in self._blocks), default=0)

    def allocate(self, count: int) -> int:
        if count < 0:
            raise ValueError("count must be non-negative")
        if count == 0:
            return 0
        for idx, (off, length) in enumerate(self._blocks):
            if length >= count:
                if length == count:
                    self._blocks.pop(idx)
                else:
                    self._blocks[idx] = (off + count, length - count)
                self.used += count
                return off
        raise MemoryError(f"Arena out of contiguous space for {count} elements (largest free: {self.largest_free})")

    def free(self, offset: int, count: int) -> None:
        if count == 0:
            return
        self.used -= count
        # Insert in sorted offset order and coalesce neighbors
        ins = 0
        while ins < len(self._blocks) and self._blocks[ins][0] < offset:
            ins += 1
        self._blocks.insert(ins, (offset, count))

        # Coalesce with next
        if ins + 1 < len(self._blocks):
            o1, l1 = self._blocks[ins]
            o2, l2 = self._blocks[ins + 1]
            if o1 + l1 == o2:
                self._blocks[ins] = (o1, l1 + l2)
                self._blocks.pop(ins + 1)

        # Coalesce with previous
        if ins > 0:
            o0, l0 = self._blocks[ins - 1]
            o1, l1 = self._blocks[ins]
            if o0 + l0 == o1:
                self._blocks[ins - 1] = (o0, l0 + l1)
                self._blocks.pop(ins)

    def reset_used(self, used: int) -> None:
        self.used = int(used)
        rem = self.capacity - self.used
        self._blocks = [(self.used, rem)] if rem > 0 else []


class MeshMemoryArena:
    """Contiguous SoA vertex/normal/index slab allocator with zero-copy NumPy views."""

    def __init__(self, vertex_capacity: int = 65536, index_capacity: int = 196608) -> None:
        if vertex_capacity < 1 or index_capacity < 1:
            raise ValueError("vertex_capacity and index_capacity must be >= 1")
        self._positions = np.zeros((vertex_capacity, 3), dtype=np.float32)
        self._normals = np.zeros((vertex_capacity, 3), dtype=np.float32)
        self._indices = np.zeros((index_capacity,), dtype=np.uint32)
        self._v_free = _FreeList(vertex_capacity)
        self._i_free = _FreeList(index_capacity)
        self._allocs: Dict[int, ArenaAllocation] = {}
        self._next_id = 1

    def allocate(
        self,
        positions: np.ndarray,
        normals: np.ndarray,
        indices: np.ndarray,
    ) -> ArenaAllocation:
        pos = np.asarray(positions, dtype=np.float32)
        nrm = np.asarray(normals, dtype=np.float32)
        idx = np.asarray(indices, dtype=np.uint32).reshape(-1)
        if pos.ndim != 2 or pos.shape[1] != 3:
            raise ValueError(f"positions must have shape (V, 3), got {pos.shape}")
        if nrm.shape != pos.shape:
            raise ValueError(f"normals must match positions shape {pos.shape}, got {nrm.shape}")

        v_cnt = int(pos.shape[0])
        i_cnt = int(idx.size)
        v_off = self._v_free.allocate(v_cnt)
        try:
            i_off = self._i_free.allocate(i_cnt)
        except MemoryError:
            self._v_free.free(v_off, v_cnt)
            raise

        self._positions[v_off : v_off + v_cnt] = pos
        self._normals[v_off : v_off + v_cnt] = nrm
        self._indices[i_off : i_off + i_cnt] = idx

        aid = self._next_id
        self._next_id += 1
        rec = ArenaAllocation(aid, v_off, v_cnt, i_off, i_cnt)
        self._allocs[aid] = rec
        return rec

    def get_views(self, alloc_id: int) -> MeshArenaView:
        if alloc_id not in self._allocs:
            raise KeyError(f"Unknown allocation id {alloc_id}")
        a = self._allocs[alloc_id]
        return MeshArenaView(
            alloc_id=alloc_id,
            positions=self._positions[a.vertex_offset : a.vertex_offset + a.vertex_count],
            normals=self._normals[a.vertex_offset : a.vertex_offset + a.vertex_count],
            indices=self._indices[a.index_offset : a.index_offset + a.index_count],
        )

    def free(self, alloc_id: int) -> None:
        if alloc_id not in self._allocs:
            raise KeyError(f"Unknown allocation id {alloc_id}")
        a = self._allocs.pop(alloc_id)
        self._v_free.free(a.vertex_offset, a.vertex_count)
        self._i_free.free(a.index_offset, a.index_count)

    def compact(self) -> Dict[int, ArenaAllocation]:
        """Defragment all live allocations to contiguous prefix of slabs."""
        def _by_voff(item: Tuple[int, ArenaAllocation]) -> int:
            return item[1].vertex_offset

        ordered = sorted(self._allocs.items(), key=_by_voff)
        new_allocs: Dict[int, ArenaAllocation] = {}
        v_cursor = 0
        i_cursor = 0
        # Stage index copies in order to prevent overlap clobbering
        staged_idx = [(aid, self._indices[a.index_offset : a.index_offset + a.index_count].copy()) for aid, a in ordered]

        for (aid, a), (_, idx_copy) in zip(ordered, staged_idx):
            if a.vertex_offset != v_cursor:
                self._positions[v_cursor : v_cursor + a.vertex_count] = self._positions[a.vertex_offset : a.vertex_offset + a.vertex_count]
                self._normals[v_cursor : v_cursor + a.vertex_count] = self._normals[a.vertex_offset : a.vertex_offset + a.vertex_count]
            self._indices[i_cursor : i_cursor + a.index_count] = idx_copy
            new_allocs[aid] = ArenaAllocation(aid, v_cursor, a.vertex_count, i_cursor, a.index_count)
            v_cursor += a.vertex_count
            i_cursor += a.index_count

        self._allocs = new_allocs
        self._v_free.reset_used(v_cursor)
        self._i_free.reset_used(i_cursor)
        return dict(self._allocs)

    def stats(self) -> ArenaStats:
        free_v = self._v_free.capacity - self._v_free.used
        frag = 0.0 if free_v == 0 else (1.0 - (self._v_free.largest_free / float(free_v)))
        return ArenaStats(
            vertex_capacity=self._v_free.capacity,
            vertex_used=self._v_free.used,
            index_capacity=self._i_free.capacity,
            index_used=self._i_free.used,
            active_allocations=len(self._allocs),
            vertex_free_blocks=self._v_free.block_count,
            index_free_blocks=self._i_free.block_count,
            vertex_fragmentation=frag,
        )
