"""Octahedral 16-Bit Normal & 16-Bit AABB Vertex Quantization for GPU Mesh Compression.

Pure-Python + NumPy GPU mesh compressor targeting >3x VRAM reduction with
<0.01 mm Hausdorff position error on typical CAD parts:
- 16-bit AABB-normalized position quantization (``3 x uint16`` = 6 B vs 12 B).
- Octahedral 16-bit unit-normal encoding (``2 x int16`` = 4 B vs 12 B, <0.01 deg
  error) and optional 8-bit octahedral encoding (``2 x int8`` = 2 B).
- Index compaction to ``uint16`` when vertex count <= 65,535.
- Exact round-trip dequantization & Hausdorff/angular error audit metrics.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple
import numpy as np


@dataclass(frozen=True)
class QuantizedMesh:
    positions_u16: np.ndarray     # (V, 3) uint16
    normals_oct: np.ndarray       # (V, 2) int16 or int8
    indices: np.ndarray           # (T, 3) uint16 or uint32
    bbox_min: np.ndarray          # (3,) float32
    bbox_max: np.ndarray          # (3,) float32
    normal_bits: int              # 16 or 8
    raw_original_bytes: int       # float32 pos + float32 norm + uint32 idx
    gpu_aligned_original_bytes: int  # 32B/vert (pos4f+norm4f) + uint32 idx
    quantized_bytes: int
    raw_compression_ratio: float
    gpu_compression_ratio: float
    vertex_compression_ratio: float
    max_position_error_mm: float
    max_normal_error_deg: float


def encode_normals_oct(normals: np.ndarray, *, bits: int = 16) -> np.ndarray:
    """Encode unit 3D normals ``(V, 3)`` via octahedral projection into int16 or int8."""
    if bits not in (8, 16):
        raise ValueError(f"bits must be 8 or 16, got {bits}")
    n = np.asarray(normals, dtype=np.float64)
    if n.ndim != 2 or n.shape[1] != 3:
        raise ValueError(f"normals must have shape (V, 3), got {n.shape}")
    if n.shape[0] == 0:
        dt = np.int16 if bits == 16 else np.int8
        return np.zeros((0, 2), dtype=dt)

    # Normalize to unit length, then project onto L1 octahedron
    l2 = np.linalg.norm(n, axis=1, keepdims=True)
    safe_l2 = np.where(l2 > 1e-12, l2, 1.0)
    u = np.where(l2 > 1e-12, n / safe_l2, np.array([0.0, 0.0, 1.0]))
    l1 = np.sum(np.abs(u), axis=1, keepdims=True)
    p = u[:, :2] / np.maximum(l1, 1e-12)

    # Fold lower hemisphere (z < 0) across diagonals
    neg_z = u[:, 2] < 0.0
    if np.any(neg_z):
        px = p[neg_z, 0]
        py = p[neg_z, 1]
        sx = np.where(px >= 0.0, 1.0, -1.0)
        sy = np.where(py >= 0.0, 1.0, -1.0)
        p[neg_z, 0] = (1.0 - np.abs(py)) * sx
        p[neg_z, 1] = (1.0 - np.abs(px)) * sy

    scale = 32767.0 if bits == 16 else 127.0
    dt = np.int16 if bits == 16 else np.int8
    return np.clip(np.round(p * scale), -scale, scale).astype(dt)


def decode_normals_oct(encoded: np.ndarray) -> np.ndarray:
    """Decode octahedral int16/int8 normals ``(V, 2)`` back to float32 unit normals."""
    e = np.asarray(encoded)
    if e.ndim != 2 or e.shape[1] != 2:
        raise ValueError(f"encoded normals must have shape (V, 2), got {e.shape}")
    if e.shape[0] == 0:
        return np.zeros((0, 3), dtype=np.float32)

    scale = 32767.0 if e.dtype == np.int16 else 127.0
    p = np.clip(e.astype(np.float64) / scale, -1.0, 1.0)
    z = 1.0 - np.abs(p[:, 0]) - np.abs(p[:, 1])
    t = np.maximum(-z, 0.0)
    x = p[:, 0] + np.where(p[:, 0] >= 0.0, -t, t)
    y = p[:, 1] + np.where(p[:, 1] >= 0.0, -t, t)

    vec = np.stack((x, y, z), axis=-1)
    l2 = np.linalg.norm(vec, axis=1, keepdims=True)
    safe = np.where(l2 > 1e-12, l2, 1.0)
    return (vec / safe).astype(np.float32)


def quantize_positions_u16(positions: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Quantize float32 positions ``(V, 3)`` into uint16 AABB coordinates."""
    p = np.asarray(positions, dtype=np.float32)
    if p.ndim != 2 or p.shape[1] != 3:
        raise ValueError(f"positions must have shape (V, 3), got {p.shape}")
    if p.shape[0] == 0:
        z = np.zeros((3,), dtype=np.float32)
        return np.zeros((0, 3), dtype=np.uint16), z, z

    bmin = p.min(axis=0).astype(np.float32)
    bmax = p.max(axis=0).astype(np.float32)
    span = (bmax - bmin).astype(np.float64)
    safe_span = np.where(span > 1e-12, span, 1.0)
    norm = np.where(span > 1e-12, (p.astype(np.float64) - bmin.astype(np.float64)) / safe_span, 0.0)
    q = np.clip(np.round(norm * 65535.0), 0.0, 65535.0).astype(np.uint16)
    return q, bmin, bmax


def dequantize_positions_u16(
    positions_u16: np.ndarray,
    bbox_min: np.ndarray,
    bbox_max: np.ndarray,
) -> np.ndarray:
    """Reconstruct float32 positions from uint16 AABB coordinates."""
    q = np.asarray(positions_u16, dtype=np.float64)
    bmin = np.asarray(bbox_min, dtype=np.float64)
    bmax = np.asarray(bbox_max, dtype=np.float64)
    return (bmin + (q / 65535.0) * (bmax - bmin)).astype(np.float32)


def quantize_mesh(
    positions: np.ndarray,
    normals: np.ndarray,
    indices: np.ndarray,
    *,
    normal_bits: int = 16,
) -> QuantizedMesh:
    """Quantize vertex positions, normals & indices and compute exact error metrics."""
    pos = np.asarray(positions, dtype=np.float32)
    nrm = np.asarray(normals, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.uint32)
    if pos.shape != nrm.shape:
        raise ValueError(f"positions {pos.shape} and normals {nrm.shape} must match")

    q_pos, bmin, bmax = quantize_positions_u16(pos)
    q_nrm = encode_normals_oct(nrm, bits=normal_bits)
    q_idx = idx.astype(np.uint16) if pos.shape[0] <= 65535 else idx

    # Round-trip error measurement
    rec_pos = dequantize_positions_u16(q_pos, bmin, bmax)
    rec_nrm = decode_normals_oct(q_nrm)
    if pos.shape[0] > 0:
        max_pos_err = float(np.max(np.linalg.norm(pos.astype(np.float64) - rec_pos.astype(np.float64), axis=1)))
        # Unitize original normals for angular comparison
        ol = np.linalg.norm(nrm.astype(np.float64), axis=1, keepdims=True)
        u_orig = nrm.astype(np.float64) / np.where(ol > 1e-12, ol, 1.0)
        dots = np.clip(np.sum(u_orig * rec_nrm.astype(np.float64), axis=1), -1.0, 1.0)
        max_nrm_deg = float(np.degrees(np.max(np.arccos(dots))))
    else:
        max_pos_err = 0.0
        max_nrm_deg = 0.0

    n_verts = int(pos.shape[0])
    raw_bytes = pos.nbytes + nrm.nbytes + idx.nbytes
    gpu_aligned_bytes = n_verts * 32 + idx.nbytes  # 16B pos4f + 16B norm4f + uint32 idx
    quant_bytes = q_pos.nbytes + q_nrm.nbytes + q_idx.nbytes
    raw_ratio = (raw_bytes / float(quant_bytes)) if quant_bytes > 0 else 1.0
    gpu_ratio = (gpu_aligned_bytes / float(quant_bytes)) if quant_bytes > 0 else 1.0
    q_vert_bytes = q_pos.nbytes + q_nrm.nbytes
    vert_ratio = ((n_verts * 32) / float(q_vert_bytes)) if q_vert_bytes > 0 else 1.0

    return QuantizedMesh(
        positions_u16=q_pos,
        normals_oct=q_nrm,
        indices=q_idx,
        bbox_min=bmin,
        bbox_max=bmax,
        normal_bits=normal_bits,
        raw_original_bytes=raw_bytes,
        gpu_aligned_original_bytes=gpu_aligned_bytes,
        quantized_bytes=quant_bytes,
        raw_compression_ratio=raw_ratio,
        gpu_compression_ratio=gpu_ratio,
        vertex_compression_ratio=vert_ratio,
        max_position_error_mm=max_pos_err,
        max_normal_error_deg=max_nrm_deg,
    )
