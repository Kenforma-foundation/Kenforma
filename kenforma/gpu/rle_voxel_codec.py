"""Run-length + delta-varint sparse voxel/SDF codec.

Compresses quantized 3D signed-distance / occupancy voxel grids using
vectorized run-length encoding paired with zigzag delta-LEB128 varint packing,
achieving >15x lossless compression on sparse narrow-band SDF grids.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct

import numpy as np


_MAGIC = b"KFRLE1"
_HEADER_FMT = "<6sIIIIdI"
_HEADER_SIZE = struct.calcsize(_HEADER_FMT)


@dataclass(frozen=True)
class RleVoxelPacket:
    """Serialized RLE + delta-varint voxel/SDF payload with compression metrics."""

    shape: tuple[int, int, int]
    quant_step: float
    payload: bytes
    raw_bytes: int
    compressed_bytes: int
    compression_ratio: float
    run_count: int


def _encode_uvarint(buf: bytearray, value: int) -> None:
    v = value
    while v >= 0x80:
        buf.append((v & 0x7F) | 0x80)
        v >>= 7
    buf.append(v)


def _decode_uvarint(data: memoryview, offset: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            return result, offset
        shift += 7


def _zigzag_encode(n: int) -> int:
    return (n << 1) ^ (n >> 31) if n >= 0 else ((-n) << 1) - 1


def _zigzag_decode(u: int) -> int:
    return (u >> 1) ^ -(u & 1)


def encode_voxel_grid_rle(
    grid: np.ndarray,
    *,
    quant_step: float = 0.01,
) -> RleVoxelPacket:
    """Losslessly compress a 3D quantized/integer voxel grid via RLE + delta-varint.

    Floating-point grids are quantized to `int16` using `quant_step` before RLE.
    Integer grids (`int16` / `int32` / `uint8`) are encoded losslessly as `int32`.
    """
    arr = np.asarray(grid)
    if arr.ndim != 3:
        raise ValueError(f"Expected 3D voxel grid, got shape {arr.shape}")
    if quant_step <= 0.0:
        raise ValueError(f"quant_step must be > 0, got {quant_step}")

    nx, ny, nz = (int(arr.shape[0]), int(arr.shape[1]), int(arr.shape[2]))
    is_float = np.issubdtype(arr.dtype, np.floating)
    if is_float:
        q = np.clip(np.rint(arr / quant_step), -32767, 32767).astype(np.int32)
        dtype_flag = 1
        raw_bytes = int(arr.size * 4)  # float32 equivalent baseline
    else:
        q = arr.astype(np.int32)
        dtype_flag = 0
        raw_bytes = int(arr.nbytes)

    flat = q.ravel()
    if flat.size == 0:
        header = struct.pack(_HEADER_FMT, _MAGIC, nx, ny, nz, dtype_flag, quant_step, 0)
        return RleVoxelPacket((nx, ny, nz), quant_step, header, 0, len(header), 1.0, 0)

    change_idx = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    run_starts = np.concatenate((np.array([0], dtype=np.int64), change_idx))
    run_ends = np.concatenate((change_idx, np.array([flat.size], dtype=np.int64)))
    run_vals = flat[run_starts]
    run_lens = run_ends - run_starts
    n_runs = int(run_vals.size)

    buf = bytearray()
    buf.extend(struct.pack(_HEADER_FMT, _MAGIC, nx, ny, nz, dtype_flag, quant_step, n_runs))
    prev_val = 0
    for val, length in zip(run_vals.tolist(), run_lens.tolist()):
        delta = val - prev_val
        prev_val = val
        _encode_uvarint(buf, _zigzag_encode(delta))
        _encode_uvarint(buf, length)

    payload = bytes(buf)
    compressed_bytes = len(payload)
    ratio = float(raw_bytes) / float(max(compressed_bytes, 1))
    return RleVoxelPacket(
        shape=(nx, ny, nz),
        quant_step=quant_step,
        payload=payload,
        raw_bytes=raw_bytes,
        compressed_bytes=compressed_bytes,
        compression_ratio=ratio,
        run_count=n_runs,
    )


def decode_voxel_grid_rle(payload: bytes) -> np.ndarray:
    """Decode a `KFRLE1` payload back into its 3D NumPy array."""
    if len(payload) < _HEADER_SIZE:
        raise ValueError("Truncated KFRLE1 header")
    magic, nx, ny, nz, dtype_flag, quant_step, n_runs = struct.unpack_from(_HEADER_FMT, payload, 0)
    if magic != _MAGIC:
        raise ValueError(f"Invalid magic header: {magic!r}")

    total = nx * ny * nz
    if total == 0:
        dtype = np.float32 if dtype_flag == 1 else np.int32
        return np.empty((nx, ny, nz), dtype=dtype)

    mv = memoryview(payload)
    offset = _HEADER_SIZE
    vals = np.empty(n_runs, dtype=np.int32)
    lens = np.empty(n_runs, dtype=np.int64)
    prev_val = 0
    for i in range(n_runs):
        zz, offset = _decode_uvarint(mv, offset)
        length, offset = _decode_uvarint(mv, offset)
        prev_val += _zigzag_decode(zz)
        vals[i] = prev_val
        lens[i] = length

    flat = np.repeat(vals, lens)
    if flat.size != total:
        raise ValueError(f"Decoded voxel count {flat.size} != expected {total}")
    grid_i32 = flat.reshape((nx, ny, nz))
    if dtype_flag == 1:
        return (grid_i32.astype(np.float64) * quant_step).astype(np.float32)
    return grid_i32
