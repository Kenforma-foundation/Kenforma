"""Master-hull mesh loaders (.glb/.stl/.obj), frame alignment, and discrete curvature segmentation.

Computes discrete Gaussian (K) and Mean (H) curvature on triangle meshes to classify
hull regions into manufacturable sheet-metal processes:
  - ``press_brake``: |K| < eps_k and |H| < eps_h  (planar / faceted)
  - ``slip_roll``:   |K| < eps_k and |H| >= eps_h (single-axis developable / ruled)
  - ``stamp``:       |K| >= eps_k                 (doubly-curved draw-stamped)
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

UNIT_TO_MM: dict[str, float] = {
    'mm': 1.0, 'millimeter': 1.0, 'millimeters': 1.0,
    'cm': 10.0, 'm': 1000.0, 'meter': 1000.0, 'meters': 1000.0,
    'in': 25.4, 'inch': 25.4, 'inches': 25.4, 'ft': 304.8,
}


def quantity_to_mm(val: Any) -> float:
    """Convert a Pint Quantity or bare float/int into millimetres."""
    if hasattr(val, 'to'):
        return float(val.to('mm').magnitude)
    return float(val)


@dataclass
class HullMesh:
    """Watertight or open triangle mesh representing a vehicle/product master styling hull."""

    vertices: np.ndarray  # (N, 3) float64 in target_units (mm)
    faces: np.ndarray  # (M, 3) int32
    units: str = 'mm'
    source_path: str | None = None

    @property
    def n_vertices(self) -> int:
        return int(self.vertices.shape[0])

    @property
    def n_faces(self) -> int:
        return int(self.faces.shape[0])

    @property
    def bbox_min(self) -> np.ndarray:
        return np.min(self.vertices, axis=0)

    @property
    def bbox_max(self) -> np.ndarray:
        return np.max(self.vertices, axis=0)

    @property
    def bbox_size(self) -> np.ndarray:
        return self.bbox_max - self.bbox_min


@dataclass(frozen=True)
class CurvatureField:
    """Discrete Gaussian (K) and Mean (H) curvature per vertex and per face."""

    vertex_k: np.ndarray  # (N,) Gaussian curvature (1/mm^2)
    vertex_h: np.ndarray  # (N,) Mean curvature (1/mm)
    face_k: np.ndarray  # (M,) per-face |K|
    face_h: np.ndarray  # (M,) per-face |H|
    face_process: tuple[str, ...]  # 'press_brake' | 'slip_roll' | 'stamp'
    eps_k: float
    eps_h: float

    @property
    def summary_counts(self) -> dict[str, int]:
        counts = {'press_brake': 0, 'slip_roll': 0, 'stamp': 0}
        for p in self.face_process:
            counts[p] = counts.get(p, 0) + 1
        return counts


def _deduplicate_vertices(verts: np.ndarray, faces: np.ndarray, tol: float = 1e-6) -> tuple[np.ndarray, np.ndarray]:
    """Weld coincident vertices so STL soup meshes have shared topological edges."""
    if verts.size == 0:
        return verts.reshape(0, 3), faces.reshape(0, 3).astype(np.int32)
    keys = np.round(verts / tol).astype(np.int64)
    _, unique_idx, inv = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(unique_idx)
    remap = np.empty_like(order)
    remap[order] = np.arange(order.size)
    new_verts = verts[unique_idx[order]]
    new_faces = remap[inv[faces]].astype(np.int32)
    # Drop degenerate triangles
    valid = (new_faces[:, 0] != new_faces[:, 1]) & (new_faces[:, 1] != new_faces[:, 2]) & (new_faces[:, 2] != new_faces[:, 0])
    return new_verts.astype(np.float64), new_faces[valid]


def _scale_factor(source_units: str | None, target_units: str) -> float:
    src = UNIT_TO_MM.get((source_units or target_units).lower(), 1.0)
    dst = UNIT_TO_MM.get(target_units.lower(), 1.0)
    return src / dst


def apply_yup_to_zup(verts: np.ndarray) -> np.ndarray:
    """Convert right-handed Y-up glTF coordinates to Z-up CAD coordinates: (x, y, z) -> (x, -z, y)."""
    if verts.size == 0:
        return verts.reshape(0, 3).astype(np.float64)
    out = np.empty_like(verts, dtype=np.float64)
    out[:, 0] = verts[:, 0]
    out[:, 1] = -verts[:, 2]
    out[:, 2] = verts[:, 1]
    return out


def load_mesh_glb(
    path: str | Path,
    *,
    target_units: str = 'mm',
    source_units: str | None = None,
    yup_to_zup: bool = False,
) -> HullMesh:
    """Load triangle geometry from a binary glTF 2.0 (``.glb``) file."""
    raw = Path(path).read_bytes()
    if len(raw) < 20 or raw[:4] != b'glTF':
        raise ValueError(f'Invalid GLB header in {path}')
    _, version, total_len = struct.unpack_from('<III', raw, 0)
    if version != 2 or total_len > len(raw):
        raise ValueError(f'Unsupported GLB version {version} in {path}')

    offset = 12
    gltf_json: dict[str, Any] = {}
    bin_chunk = b''
    while offset + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack_from('<II', raw, offset)
        offset += 8
        chunk_data = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            gltf_json = json.loads(chunk_data.decode('utf-8'))
        elif chunk_type == 0x004E4942:  # BIN
            bin_chunk = chunk_data

    accessors = gltf_json.get('accessors', [])
    views = gltf_json.get('bufferViews', [])
    comp_dtype = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    type_width = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}

    def _read_accessor(idx: int) -> np.ndarray:
        acc = accessors[idx]
        bv = views[acc['bufferView']]
        byte_off = int(bv.get('byteOffset', 0)) + int(acc.get('byteOffset', 0))
        dtype = comp_dtype[int(acc['componentType'])]
        width = type_width[str(acc['type'])]
        count = int(acc['count'])
        arr = np.frombuffer(bin_chunk, dtype=dtype, count=count * width, offset=byte_off)
        return arr.reshape(count, width) if width > 1 else arr

    all_verts: list[np.ndarray] = []
    all_faces: list[np.ndarray] = []
    v_offset = 0
    for mesh_obj in gltf_json.get('meshes', []):
        for prim in mesh_obj.get('primitives', []):
            attrs = prim.get('attributes', {})
            if 'POSITION' not in attrs:
                continue
            pos = _read_accessor(int(attrs['POSITION'])).astype(np.float64)
            if 'indices' in prim:
                idx = _read_accessor(int(prim['indices'])).astype(np.int32).reshape(-1, 3)
            else:
                idx = np.arange(pos.shape[0], dtype=np.int32).reshape(-1, 3)
            all_verts.append(pos)
            all_faces.append(idx + v_offset)
            v_offset += pos.shape[0]

    if not all_verts:
        raise ValueError(f'No triangle primitives found in GLB {path}')

    verts = np.vstack(all_verts)
    faces = np.vstack(all_faces)
    # glTF 2.0 spec uses meters by default; scale to target_units unless source_units given
    eff_source = source_units if source_units is not None else 'm'
    verts = verts * _scale_factor(eff_source, target_units)
    if yup_to_zup:
        verts = apply_yup_to_zup(verts)
    verts, faces = _deduplicate_vertices(verts, faces)
    return HullMesh(vertices=verts, faces=faces, units=target_units, source_path=str(path))


def load_mesh_stl(path: str | Path, *, target_units: str = 'mm', source_units: str | None = None) -> HullMesh:
    """Load binary or ASCII ``.stl`` triangle mesh with vertex welding."""
    raw = Path(path).read_bytes()
    is_binary = False
    if len(raw) >= 84:
        n_tris = struct.unpack_from('<I', raw, 80)[0]
        if 84 + 50 * n_tris == len(raw):
            is_binary = True

    verts_list: list[tuple[float, float, float]] = []
    if is_binary:
        n_tris = struct.unpack_from('<I', raw, 80)[0]
        off = 84
        for _ in range(n_tris):
            # skip 12-byte normal, read 3x3 float32 vertices, skip 2-byte attr
            coords = struct.unpack_from('<9f', raw, off + 12)
            verts_list.append((coords[0], coords[1], coords[2]))
            verts_list.append((coords[3], coords[4], coords[5]))
            verts_list.append((coords[6], coords[7], coords[8]))
            off += 50
    else:
        text = raw.decode('utf-8', errors='replace')
        for line in text.splitlines():
            parts = line.strip().split()
            if len(parts) == 4 and parts[0].lower() == 'vertex':
                verts_list.append((float(parts[1]), float(parts[2]), float(parts[3])))

    if len(verts_list) < 3 or len(verts_list) % 3 != 0:
        raise ValueError(f'No valid triangles found in STL {path}')

    verts = np.asarray(verts_list, dtype=np.float64) * _scale_factor(source_units, target_units)
    faces = np.arange(verts.shape[0], dtype=np.int32).reshape(-1, 3)
    verts, faces = _deduplicate_vertices(verts, faces)
    return HullMesh(vertices=verts, faces=faces, units=target_units, source_path=str(path))


def load_mesh_obj(path: str | Path, *, target_units: str = 'mm', source_units: str | None = None) -> HullMesh:
    """Load Wavefront ``.obj`` mesh (triangulating quads/n-gons via fan split)."""
    verts_list: list[tuple[float, float, float]] = []
    faces_list: list[tuple[int, int, int]] = []
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        parts = s.split()
        if parts[0] == 'v' and len(parts) >= 4:
            verts_list.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif parts[0] == 'f' and len(parts) >= 4:
            idxs = [int(tok.split('/')[0]) - 1 for tok in parts[1:]]
            for k in range(1, len(idxs) - 1):
                faces_list.append((idxs[0], idxs[k], idxs[k + 1]))

    if not verts_list or not faces_list:
        raise ValueError(f'No valid triangles found in OBJ {path}')

    verts = np.asarray(verts_list, dtype=np.float64) * _scale_factor(source_units, target_units)
    faces = np.asarray(faces_list, dtype=np.int32)
    verts, faces = _deduplicate_vertices(verts, faces)
    return HullMesh(vertices=verts, faces=faces, units=target_units, source_path=str(path))


def load_hull_mesh(
    source: str | Path | tuple[Any, Any],
    *,
    target_units: str = 'mm',
    source_units: str | None = None,
    yup_to_zup: bool = False,
) -> HullMesh:
    """Load a hull mesh from ``.glb``, ``.stl``, ``.obj``, or ``(vertices, faces)``."""
    if isinstance(source, tuple) and len(source) == 2:
        verts = np.asarray(source[0], dtype=np.float64) * _scale_factor(source_units, target_units)
        if yup_to_zup:
            verts = apply_yup_to_zup(verts)
        faces = np.asarray(source[1], dtype=np.int32)
        verts, faces = _deduplicate_vertices(verts, faces)
        return HullMesh(vertices=verts, faces=faces, units=target_units, source_path=None)

    p = Path(source)
    ext = p.suffix.lower()
    if ext == '.glb':
        return load_mesh_glb(p, target_units=target_units, source_units=source_units, yup_to_zup=yup_to_zup)
    if ext == '.stl':
        mesh = load_mesh_stl(p, target_units=target_units, source_units=source_units)
    elif ext == '.obj':
        mesh = load_mesh_obj(p, target_units=target_units, source_units=source_units)
    else:
        raise ValueError(f'Unsupported hull mesh format {ext!r} (expected .glb, .stl, or .obj)')
    if yup_to_zup:
        mesh.vertices = apply_yup_to_zup(mesh.vertices)
    return mesh


def align_mesh_to_frame(mesh: HullMesh, wheelbase_x: Sequence[Any], track_y: Any, floor_z: Any = 0.0) -> HullMesh:
    """Align and scale ``mesh`` in-place to vehicle frame ``(wheelbase_x, track_y, floor_z)``."""
    wb_vals = [quantity_to_mm(x) for x in wheelbase_x]
    if not wb_vals:
        raise ValueError('wheelbase_x must contain at least one X coordinate')
    target_x_min, target_x_max = min(wb_vals), max(wb_vals)
    target_track = abs(quantity_to_mm(track_y))
    target_floor = quantity_to_mm(floor_z)

    v = mesh.vertices.copy()
    cur_min = np.min(v, axis=0)
    cur_max = np.max(v, axis=0)
    cur_size = np.maximum(cur_max - cur_min, 1e-9)

    # Center Y around 0 and place bottom at target_floor
    v[:, 1] -= 0.5 * (cur_min[1] + cur_max[1])
    v[:, 2] -= cur_min[2]

    # Uniformly scale if wheelbase span is given and positive
    target_span_x = target_x_max - target_x_min
    if target_span_x > 1e-6:
        scale_x = target_span_x / cur_size[0]
        v *= scale_x
        v[:, 0] += target_x_min - float(np.min(v[:, 0]))
    else:
        v[:, 0] += target_x_min - cur_min[0]

    # Optionally rescale Y width if track_y > 0 and mesh is non-degenerate in Y
    cur_half_y = 0.5 * float(np.max(v[:, 1]) - np.min(v[:, 1]))
    if target_track > 1e-6 and cur_half_y > 1e-6:
        v[:, 1] *= target_track / cur_half_y

    v[:, 2] += target_floor
    mesh.vertices = v
    return mesh


def compute_discrete_curvature(mesh: HullMesh, *, eps_k: float = 1e-5, eps_h: float = 2e-3) -> CurvatureField:
    """Compute discrete Gaussian (angle-defect) and Mean (cotangent-Laplacian) curvature."""
    v = mesh.vertices
    f = mesh.faces
    n_v = v.shape[0]
    n_f = f.shape[0]

    v_area = np.zeros(n_v, dtype=np.float64)
    angle_sum = np.zeros(n_v, dtype=np.float64)
    laplacian = np.zeros((n_v, 3), dtype=np.float64)
    edge_counts: dict[tuple[int, int], int] = {}

    for tri in f:
        i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
        p0, p1, p2 = v[i0], v[i1], v[i2]
        e01 = p1 - p0
        e20 = p0 - p2
        area = 0.5 * float(np.linalg.norm(np.cross(e01, -e20)))
        if area <= 1e-12:
            continue
        tri_a = area / 3.0
        v_area[i0] += tri_a
        v_area[i1] += tri_a
        v_area[i2] += tri_a

        for a, b in ((i0, i1), (i1, i2), (i2, i0)):
            key = (a, b) if a < b else (b, a)
            edge_counts[key] = edge_counts.get(key, 0) + 1

        def _angle(u: np.ndarray, w: np.ndarray) -> float:
            nu = float(np.linalg.norm(u))
            nw = float(np.linalg.norm(w))
            if nu < 1e-12 or nw < 1e-12:
                return 0.0
            c = max(-1.0, min(1.0, float(np.dot(u, w)) / (nu * nw)))
            return math.acos(c)

        a0 = _angle(p1 - p0, p2 - p0)
        a1 = _angle(p0 - p1, p2 - p1)
        a2 = _angle(p0 - p2, p1 - p2)
        angle_sum[i0] += a0
        angle_sum[i1] += a1
        angle_sum[i2] += a2

        # Cotangent weights clamped for numerical stability on skinny triangles
        def _cot(ang: float) -> float:
            s = math.sin(ang)
            return max(-50.0, min(50.0, math.cos(ang) / max(s, 1e-6)))

        c0, c1, c2 = _cot(a0), _cot(a1), _cot(a2)
        laplacian[i0] += c2 * (p1 - p0) + c1 * (p2 - p0)
        laplacian[i1] += c0 * (p2 - p1) + c2 * (p0 - p1)
        laplacian[i2] += c1 * (p0 - p2) + c0 * (p1 - p2)

    boundary_verts = np.zeros(n_v, dtype=bool)
    for (a, b), cnt in edge_counts.items():
        if cnt == 1:
            boundary_verts[a] = True
            boundary_verts[b] = True

    safe_area = np.maximum(v_area, 1e-9)
    vertex_k = np.where(boundary_verts, 0.0, (2.0 * math.pi - angle_sum) / safe_area)
    vertex_h = np.where(boundary_verts, 0.0, 0.25 * np.linalg.norm(laplacian, axis=1) / safe_area)

    # Propagate interior curvature estimates to boundary vertices from adjacent interior neighbors
    if np.any(boundary_verts) and not np.all(boundary_verts):
        adj: list[list[int]] = [[] for _ in range(n_v)]
        for a, b in edge_counts:
            adj[a].append(b)
            adj[b].append(a)
        for idx in np.where(boundary_verts)[0]:
            nbrs = [n for n in adj[int(idx)] if not boundary_verts[n]]
            if nbrs:
                vertex_k[idx] = float(np.mean(vertex_k[nbrs]))
                vertex_h[idx] = float(np.mean(vertex_h[nbrs]))

    face_k = np.zeros(n_f, dtype=np.float64)
    face_h = np.zeros(n_f, dtype=np.float64)
    face_proc: list[str] = []
    for fi, tri in enumerate(f):
        fk = float(np.mean(np.abs(vertex_k[tri])))
        fh = float(np.mean(np.abs(vertex_h[tri])))
        face_k[fi] = fk
        face_h[fi] = fh
        if fk >= eps_k:
            face_proc.append('stamp')
        elif fh >= eps_h:
            face_proc.append('slip_roll')
        else:
            face_proc.append('press_brake')

    return CurvatureField(
        vertex_k=vertex_k,
        vertex_h=vertex_h,
        face_k=face_k,
        face_h=face_h,
        face_process=tuple(face_proc),
        eps_k=eps_k,
        eps_h=eps_h,
    )
