"""Graded Triply Periodic Minimal Surface (TPMS) hybrid B-Rep lattice generator.

Supports Gyroid, Schwarz-P, Diamond, and Lidinoid implicit fields with spatial
wall-thickness grading, bounding inside analytic or live OCC B-Rep solids,
watertight Marching Tetrahedra surface extraction, and binary/ASCII STL export.
"""

from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

import numpy as np

Vec3 = tuple[float, float, float]


class TPMSType(str, Enum):
    """Supported triply periodic minimal surface families."""

    GYROID = "gyroid"
    SCHWARZ_P = "schwarz_p"
    DIAMOND = "diamond"
    LIDINOID = "lidinoid"


@dataclass(frozen=True)
class TPMSFieldSpec:
    """Parameters defining a graded TPMS implicit field."""

    tpms_type: TPMSType = TPMSType.GYROID
    cell_size_mm: float = 10.0
    isovalue_base: float = 0.45
    gradient_axis: str = "none"
    gradient_slope: float = 0.0
    shell_skin_mm: float = 0.0

    def __post_init__(self) -> None:
        if self.cell_size_mm <= 0.0:
            raise ValueError("cell_size_mm must be strictly positive.")
        if self.isovalue_base <= 0.0:
            raise ValueError("isovalue_base must be strictly positive.")
        if self.gradient_axis not in ("none", "x", "y", "z", "radial"):
            raise ValueError(f"Unsupported gradient_axis: {self.gradient_axis!r}")
        if self.shell_skin_mm < 0.0:
            raise ValueError("shell_skin_mm must be non-negative.")


def evaluate_tpms_raw(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    spec: TPMSFieldSpec,
) -> np.ndarray:
    """Evaluate the raw periodic TPMS scalar field on coordinate arrays."""
    k = 2.0 * math.pi / spec.cell_size_mm
    kx, ky, kz = k * x, k * y, k * z
    if spec.tpms_type == TPMSType.GYROID:
        return np.sin(kx) * np.cos(ky) + np.sin(ky) * np.cos(kz) + np.sin(kz) * np.cos(kx)
    if spec.tpms_type == TPMSType.SCHWARZ_P:
        return np.cos(kx) + np.cos(ky) + np.cos(kz)
    if spec.tpms_type == TPMSType.DIAMOND:
        return (
            np.sin(kx) * np.sin(ky) * np.sin(kz)
            + np.sin(kx) * np.cos(ky) * np.cos(kz)
            + np.cos(kx) * np.sin(ky) * np.cos(kz)
            + np.cos(kx) * np.cos(ky) * np.sin(kz)
        )
    # Lidinoid
    term1 = (
        np.sin(2.0 * kx) * np.cos(ky) * np.sin(kz)
        + np.sin(2.0 * ky) * np.cos(kz) * np.sin(kx)
        + np.sin(2.0 * kz) * np.cos(kx) * np.sin(ky)
    )
    term2 = (
        np.cos(2.0 * kx) * np.cos(2.0 * ky)
        + np.cos(2.0 * ky) * np.cos(2.0 * kz)
        + np.cos(2.0 * kz) * np.cos(2.0 * kx)
    )
    return 0.5 * term1 - 0.5 * term2 + 0.15


def evaluate_tpms_sdf(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    spec: TPMSFieldSpec,
) -> np.ndarray:
    """Evaluate sheet-solid TPMS signed field (negative = solid material)."""
    raw = evaluate_tpms_raw(x, y, z, spec)
    if spec.gradient_axis == "x":
        g = x
    elif spec.gradient_axis == "y":
        g = y
    elif spec.gradient_axis == "z":
        g = z
    elif spec.gradient_axis == "radial":
        g = np.sqrt(x * x + y * y + z * z)
    else:
        g = np.zeros_like(x)
    iso = np.maximum(0.05, spec.isovalue_base + spec.gradient_slope * g)
    return np.abs(raw) - iso


def box_domain_sdf(
    bounds_min: Vec3,
    bounds_max: Vec3,
) -> Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]:
    """Return an exact signed-distance function for an axis-aligned box."""
    cx = 0.5 * (bounds_min[0] + bounds_max[0])
    cy = 0.5 * (bounds_min[1] + bounds_max[1])
    cz = 0.5 * (bounds_min[2] + bounds_max[2])
    hx = 0.5 * (bounds_max[0] - bounds_min[0])
    hy = 0.5 * (bounds_max[1] - bounds_min[1])
    hz = 0.5 * (bounds_max[2] - bounds_min[2])

    def _sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        qx = np.abs(x - cx) - hx
        qy = np.abs(y - cy) - hy
        qz = np.abs(z - cz) - hz
        outside = np.sqrt(
            np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2 + np.maximum(qz, 0.0) ** 2
        )
        inside = np.minimum(np.maximum(qx, np.maximum(qy, qz)), 0.0)
        return outside + inside

    return _sdf


def occ_shape_domain_mask(
    occ_shape: Any,
    xs: np.ndarray,
    ys: np.ndarray,
    zs: np.ndarray,
) -> np.ndarray:
    """Classify a 3D grid against a live OCC solid (negative inside, positive outside)."""
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON

    nx, ny, nz = len(xs), len(ys), len(zs)
    sdf = np.ones((nx, ny, nz), dtype=np.float64)
    clf = BRepClass3d_SolidClassifier(occ_shape)
    for ix, xv in enumerate(xs):
        for iy, yv in enumerate(ys):
            for iz, zv in enumerate(zs):
                clf.Perform(gp_Pnt(float(xv), float(yv), float(zv)), 1e-6)
                state = clf.State()
                if state in (TopAbs_IN, TopAbs_ON):
                    sdf[ix, iy, iz] = -1.0
    return sdf


# Six-tetrahedra Kuhn triangulation of the unit cube (consistent across shared faces)
_CUBE_TETS: tuple[tuple[int, int, int, int], ...] = (
    (0, 5, 1, 6),
    (0, 1, 2, 6),
    (0, 2, 3, 6),
    (0, 3, 7, 6),
    (0, 7, 4, 6),
    (0, 4, 5, 6),
)
_CUBE_OFFSETS: tuple[tuple[int, int, int], ...] = (
    (0, 0, 0),
    (1, 0, 0),
    (1, 1, 0),
    (0, 1, 0),
    (0, 0, 1),
    (1, 0, 1),
    (1, 1, 1),
    (0, 1, 1),
)


def _extract_isosurface_marching_tets(
    field: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    zs: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract a guaranteed-watertight triangle mesh at isovalue 0 via Marching Tetrahedra."""
    nx, ny, nz = field.shape
    vert_map: dict[tuple[tuple[int, int, int], tuple[int, int, int]], int] = {}
    verts: list[Vec3] = []
    tris: list[tuple[int, int, int]] = []

    def _interp(
        a: tuple[int, int, int],
        b: tuple[int, int, int],
        fa: float,
        fb: float,
    ) -> int:
        key = (a, b) if a < b else (b, a)
        existing = vert_map.get(key)
        if existing is not None:
            return existing
        denom = fa - fb
        t = 0.5 if abs(denom) < 1e-12 else fa / denom
        t = max(0.0, min(1.0, t))
        pa = (float(xs[a[0]]), float(ys[a[1]]), float(zs[a[2]]))
        pb = (float(xs[b[0]]), float(ys[b[1]]), float(zs[b[2]]))
        pt = (
            pa[0] + t * (pb[0] - pa[0]),
            pa[1] + t * (pb[1] - pa[1]),
            pa[2] + t * (pb[2] - pa[2]),
        )
        idx = len(verts)
        verts.append(pt)
        vert_map[key] = idx
        return idx

    def _oriented_tri(i0: int, i1: int, i2: int, out_dir: Vec3) -> tuple[int, int, int]:
        p0, p1, p2 = verts[i0], verts[i1], verts[i2]
        e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        n = (
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        )
        if n[0] * out_dir[0] + n[1] * out_dir[1] + n[2] * out_dir[2] < 0.0:
            return (i0, i2, i1)
        return (i0, i1, i2)

    def _pt(c: tuple[int, int, int]) -> Vec3:
        return (float(xs[c[0]]), float(ys[c[1]]), float(zs[c[2]]))

    for ix in range(nx - 1):
        for iy in range(ny - 1):
            for iz in range(nz - 1):
                c_idx = [
                    (ix + dx, iy + dy, iz + dz) for dx, dy, dz in _CUBE_OFFSETS
                ]
                c_val = [float(field[p]) for p in c_idx]
                if all(v >= 0.0 for v in c_val) or all(v < 0.0 for v in c_val):
                    continue
                for t0, t1, t2, t3 in _CUBE_TETS:
                    corners = [c_idx[t0], c_idx[t1], c_idx[t2], c_idx[t3]]
                    vals = [c_val[t0], c_val[t1], c_val[t2], c_val[t3]]
                    inside = [i for i, v in enumerate(vals) if v < 0.0]
                    outside = [i for i, v in enumerate(vals) if v >= 0.0]
                    n_in = len(inside)
                    if n_in == 0 or n_in == 4:
                        continue
                    in_pts = [_pt(corners[i]) for i in inside]
                    out_pts = [_pt(corners[i]) for i in outside]
                    in_c = (
                        sum(p[0] for p in in_pts) / len(in_pts),
                        sum(p[1] for p in in_pts) / len(in_pts),
                        sum(p[2] for p in in_pts) / len(in_pts),
                    )
                    out_c = (
                        sum(p[0] for p in out_pts) / len(out_pts),
                        sum(p[1] for p in out_pts) / len(out_pts),
                        sum(p[2] for p in out_pts) / len(out_pts),
                    )
                    out_dir = (out_c[0] - in_c[0], out_c[1] - in_c[1], out_c[2] - in_c[2])
                    if n_in == 1:
                        a = inside[0]
                        b, c, d = outside
                        v0 = _interp(corners[a], corners[b], vals[a], vals[b])
                        v1 = _interp(corners[a], corners[c], vals[a], vals[c])
                        v2 = _interp(corners[a], corners[d], vals[a], vals[d])
                        tris.append(_oriented_tri(v0, v1, v2, out_dir))
                    elif n_in == 3:
                        a = outside[0]
                        b, c, d = inside
                        v0 = _interp(corners[a], corners[b], vals[a], vals[b])
                        v1 = _interp(corners[a], corners[c], vals[a], vals[c])
                        v2 = _interp(corners[a], corners[d], vals[a], vals[d])
                        tris.append(_oriented_tri(v0, v1, v2, out_dir))
                    else:
                        a, b = inside
                        c, d = outside
                        v_ac = _interp(corners[a], corners[c], vals[a], vals[c])
                        v_ad = _interp(corners[a], corners[d], vals[a], vals[d])
                        v_bc = _interp(corners[b], corners[c], vals[b], vals[c])
                        v_bd = _interp(corners[b], corners[d], vals[b], vals[d])
                        tris.append(_oriented_tri(v_ac, v_ad, v_bd, out_dir))
                        tris.append(_oriented_tri(v_ac, v_bd, v_bc, out_dir))

    v_arr = np.asarray(verts, dtype=np.float64).reshape((-1, 3))
    t_arr = np.asarray(tris, dtype=np.int64).reshape((-1, 3))
    return v_arr, t_arr


def check_mesh_watertight(vertices: np.ndarray, triangles: np.ndarray) -> tuple[bool, float, float]:
    """Return (is_watertight, surface_area_mm2, signed_volume_mm3)."""
    if len(triangles) == 0:
        return False, 0.0, 0.0
    directed: dict[tuple[int, int], int] = {}
    for tri in triangles:
        a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] = directed.get((u, v), 0) + 1
    watertight = all(directed.get((v, u), 0) == cnt for (u, v), cnt in directed.items())

    p0 = vertices[triangles[:, 0]]
    p1 = vertices[triangles[:, 1]]
    p2 = vertices[triangles[:, 2]]
    cross = np.cross(p1 - p0, p2 - p0)
    area = float(0.5 * np.sum(np.linalg.norm(cross, axis=1)))
    vol = float(np.sum(np.einsum("ij,ij->i", p0, cross)) / 6.0)
    return watertight, area, abs(vol)


def encode_binary_stl(vertices: np.ndarray, triangles: np.ndarray, header_text: str = "Kenforma TPMS") -> bytes:
    """Serialize a triangle mesh into a deterministic binary STL byte buffer."""
    header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    out = bytearray(header)
    out.extend(struct.pack("<I", len(triangles)))
    for tri in triangles:
        p0, p1, p2 = vertices[tri[0]], vertices[tri[1]], vertices[tri[2]]
        n = np.cross(p1 - p0, p2 - p0)
        norm = float(np.linalg.norm(n))
        if norm > 1e-12:
            n = n / norm
        out.extend(
            struct.pack(
                "<12fH",
                float(n[0]), float(n[1]), float(n[2]),
                float(p0[0]), float(p0[1]), float(p0[2]),
                float(p1[0]), float(p1[1]), float(p1[2]),
                float(p2[0]), float(p2[1]), float(p2[2]),
                0,
            )
        )
    return bytes(out)


@dataclass(frozen=True)
class TPMSHybridResult:
    """Output of a bounded graded TPMS hybrid lattice build."""

    tpms_type: TPMSType
    relative_density: float
    surface_area_mm2: float
    volume_mm3: float
    vertex_count: int
    triangle_count: int
    is_watertight: bool
    bounding_box_mm: tuple[Vec3, Vec3]
    stl_bytes: bytes
    sha256: str


def generate_tpms_hybrid(
    spec: TPMSFieldSpec,
    bounds_min: Vec3 = (0.0, 0.0, 0.0),
    bounds_max: Vec3 = (10.0, 10.0, 10.0),
    resolution: int = 12,
    occ_shape: Any = None,
) -> TPMSHybridResult:
    """Build a watertight graded TPMS lattice bounded by a box or live OCC B-Rep."""
    if resolution < 4 or resolution > 64:
        raise ValueError("resolution must be between 4 and 64.")
    pad = (
        (bounds_max[0] - bounds_min[0]) / resolution,
        (bounds_max[1] - bounds_min[1]) / resolution,
        (bounds_max[2] - bounds_min[2]) / resolution,
    )
    xs = np.linspace(bounds_min[0] - pad[0], bounds_max[0] + pad[0], resolution + 3)
    ys = np.linspace(bounds_min[1] - pad[1], bounds_max[1] + pad[1], resolution + 3)
    zs = np.linspace(bounds_min[2] - pad[2], bounds_max[2] + pad[2], resolution + 3)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")

    tpms_val = evaluate_tpms_sdf(X, Y, Z, spec)
    if occ_shape is not None:
        dom_val = occ_shape_domain_mask(occ_shape, xs, ys, zs)
    else:
        dom_val = box_domain_sdf(bounds_min, bounds_max)(X, Y, Z)

    if spec.shell_skin_mm > 0.0:
        skin_val = np.maximum(dom_val, -(dom_val + spec.shell_skin_mm))
        combined = np.minimum(np.maximum(tpms_val, dom_val), skin_val)
    else:
        combined = np.maximum(tpms_val, dom_val)

    # Guarantee positive outer boundary layer and avoid exact 0.0 grid zeros
    combined = np.where(combined == 0.0, 1e-9, combined)
    combined[0, :, :] = 1.0
    combined[-1, :, :] = 1.0
    combined[:, 0, :] = 1.0
    combined[:, -1, :] = 1.0
    combined[:, :, 0] = 1.0
    combined[:, :, -1] = 1.0

    inside_domain = dom_val <= 0.0
    solid_voxels = np.logical_and(inside_domain, combined < 0.0)
    denom = max(1, int(np.sum(inside_domain)))
    rel_density = float(np.sum(solid_voxels)) / float(denom)

    verts, tris = _extract_isosurface_marching_tets(combined, xs, ys, zs)
    watertight, area, vol = check_mesh_watertight(verts, tris)
    stl_bytes = encode_binary_stl(verts, tris, header_text=f"Kenforma TPMS {spec.tpms_type.value}")
    digest = hashlib.sha256(stl_bytes).hexdigest()

    return TPMSHybridResult(
        tpms_type=spec.tpms_type,
        relative_density=rel_density,
        surface_area_mm2=area,
        volume_mm3=vol,
        vertex_count=int(len(verts)),
        triangle_count=int(len(tris)),
        is_watertight=watertight,
        bounding_box_mm=(bounds_min, bounds_max),
        stl_bytes=stl_bytes,
        sha256=digest,
    )
